from typing import Any

import httpx
from fastapi import status

from app.config import Settings
from app.schemas.auth import UserOut


class SupabaseAuthError(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def map_supabase_user(raw_user: dict[str, Any]) -> UserOut:
    metadata = raw_user.get("user_metadata") or {}
    email = str(raw_user.get("email") or "")
    name = str(metadata.get("full_name") or metadata.get("name") or email.split("@")[0])
    email_verified = bool(
        raw_user.get("email_confirmed_at") or raw_user.get("confirmed_at")
    )
    return UserOut(
        id=str(raw_user.get("id") or ""),
        email=email,
        name=name,
        email_verified=email_verified,
    )


def _extract_error(response: httpx.Response) -> tuple[int, str, str]:
    try:
        payload = response.json()
    except ValueError:
        payload = {}

    raw_code = str(
        payload.get("error_code") or payload.get("code") or payload.get("error") or ""
    ).lower()
    raw_msg = str(
        payload.get("msg")
        or payload.get("error_description")
        or payload.get("message")
        or ""
    )
    lowered_msg = raw_msg.lower()

    if "email_not_confirmed" in raw_code or "email not confirmed" in lowered_msg:
        return (
            status.HTTP_403_FORBIDDEN,
            "email_not_confirmed",
            "Please verify your email address before signing in.",
        )

    if (
        "invalid_credentials" in raw_code
        or "invalid_grant" in raw_code
        or "invalid login credentials" in lowered_msg
    ):
        return (
            status.HTTP_401_UNAUTHORIZED,
            "invalid_credentials",
            "Invalid email or password.",
        )

    if (
        "user_already_exists" in raw_code
        or "email_exists" in raw_code
        or "already registered" in lowered_msg
    ):
        return (
            status.HTTP_409_CONFLICT,
            "email_exists",
            "An account with this email already exists.",
        )

    if (
        response.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        or "rate_limit" in raw_code
        or "rate limit" in lowered_msg
    ):
        return (
            status.HTTP_429_TOO_MANY_REQUESTS,
            "rate_limited",
            "Too many requests. Please wait a moment and try again.",
        )

    if (
        "otp_expired" in raw_code
        or (
            response.status_code != status.HTTP_401_UNAUTHORIZED
            and ("expired" in lowered_msg or "invalid token" in lowered_msg)
        )
    ):
        return (
            status.HTTP_400_BAD_REQUEST,
            "invalid_verification_token",
            "That verification link or code is invalid or expired. Request a new email below.",
        )

    if "weak_password" in raw_code or "password should be" in lowered_msg:
        return (
            status.HTTP_400_BAD_REQUEST,
            "weak_password",
            "Password does not meet security requirements. Use at least 8 characters.",
        )

    if response.status_code == status.HTTP_401_UNAUTHORIZED:
        return (
            status.HTTP_401_UNAUTHORIZED,
            "unauthorized",
            "Your session has expired. Please sign in again.",
        )

    if 400 <= response.status_code < 500:
        safe_msg = raw_msg or "Authentication request was rejected."
        return (response.status_code, raw_code or "auth_error", safe_msg)

    return (
        status.HTTP_502_BAD_GATEWAY,
        "auth_service_unavailable",
        "Authentication service is temporarily unavailable.",
    )


class SupabaseAuthClient:
    def __init__(self, http_client: httpx.AsyncClient, settings: Settings) -> None:
        self._http = http_client
        self._settings = settings

    def _ensure_configured(self) -> tuple[str, str]:
        if not self._settings.supabase_configured:
            raise SupabaseAuthError(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "auth_not_configured",
                "Backend authentication is not configured yet.",
            )
        return (
            self._settings.normalized_supabase_url,
            self._settings.supabase_service_role_key.strip(),
        )

    def _headers(self, api_key: str, access_token: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": api_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        access_token: str | None = None,
        allow_empty: bool = False,
    ) -> dict[str, Any]:
        base_url, api_key = self._ensure_configured()
        url = f"{base_url}{path}"
        try:
            response = await self._http.request(
                method,
                url,
                headers=self._headers(api_key, access_token),
                json=json_body,
                params=params,
            )
        except httpx.RequestError as exc:
            raise SupabaseAuthError(
                status.HTTP_502_BAD_GATEWAY,
                "auth_service_unreachable",
                "Could not reach the authentication service. Please try again.",
            ) from exc

        if response.status_code >= 400:
            code_status, error_code, message = _extract_error(response)
            raise SupabaseAuthError(code_status, error_code, message)

        if allow_empty and not response.content:
            return {}

        try:
            data = response.json()
        except ValueError as exc:
            raise SupabaseAuthError(
                status.HTTP_502_BAD_GATEWAY,
                "invalid_auth_response",
                "Received an invalid response from the authentication service.",
            ) from exc

        return data if isinstance(data, dict) else {}

    async def sign_up(
        self, name: str, email: str, password: str, redirect_to: str
    ) -> tuple[UserOut | None, dict[str, Any] | None, bool]:
        payload = await self._request(
            "POST",
            "/auth/v1/signup",
            json_body={
                "email": email,
                "password": password,
                "data": {"full_name": name},
            },
            params={"redirect_to": redirect_to},
        )

        # Supabase returns top-level tokens when Confirm Email is disabled,
        # or nests `session` under payload when present.
        session: dict[str, Any] | None = None
        if payload.get("access_token") and payload.get("refresh_token"):
            session = payload
        elif isinstance(payload.get("session"), dict):
            session = payload["session"]

        raw_user = payload.get("user") if isinstance(payload.get("user"), dict) else payload
        if not isinstance(raw_user, dict) or not raw_user.get("id"):
            return None, None, True

        # With Confirm Email enabled, Supabase obfuscates duplicate emails by
        # returning an empty `identities` list and no session.
        identities = raw_user.get("identities")
        if session is None and isinstance(identities, list) and len(identities) == 0:
            return None, None, True

        user = map_supabase_user(raw_user)
        needs_verification = session is None or not user.email_verified
        return user, session, needs_verification

    async def sign_in(self, email: str, password: str) -> tuple[UserOut, dict[str, Any]]:
        payload = await self._request(
            "POST",
            "/auth/v1/token",
            params={"grant_type": "password"},
            json_body={"email": email, "password": password},
        )
        raw_user = payload.get("user")
        if not isinstance(raw_user, dict) or not payload.get("access_token"):
            raise SupabaseAuthError(
                status.HTTP_502_BAD_GATEWAY,
                "invalid_auth_response",
                "Authentication service did not return a valid session.",
            )
        return map_supabase_user(raw_user), payload

    async def refresh_session(self, refresh_token: str) -> tuple[UserOut, dict[str, Any]]:
        payload = await self._request(
            "POST",
            "/auth/v1/token",
            params={"grant_type": "refresh_token"},
            json_body={"refresh_token": refresh_token},
        )
        raw_user = payload.get("user")
        if not isinstance(raw_user, dict) or not payload.get("access_token"):
            raise SupabaseAuthError(
                status.HTTP_401_UNAUTHORIZED,
                "session_expired",
                "Your session has expired. Please sign in again.",
            )
        return map_supabase_user(raw_user), payload

    async def get_user(self, access_token: str) -> UserOut:
        payload = await self._request(
            "GET",
            "/auth/v1/user",
            access_token=access_token,
        )
        if not payload.get("id"):
            raise SupabaseAuthError(
                status.HTTP_401_UNAUTHORIZED,
                "session_expired",
                "Your session has expired. Please sign in again.",
            )
        return map_supabase_user(payload)

    async def update_user_full_name(
        self, access_token: str, full_name: str
    ) -> UserOut:
        payload = await self._request(
            "PUT",
            "/auth/v1/user",
            access_token=access_token,
            json_body={"data": {"full_name": full_name}},
        )
        if not payload.get("id"):
            raise SupabaseAuthError(
                status.HTTP_502_BAD_GATEWAY,
                "profile_update_failed",
                "Could not update account display name.",
            )
        return map_supabase_user(payload)

    async def sign_out(self, access_token: str) -> None:
        try:
            await self._request(
                "POST",
                "/auth/v1/logout",
                access_token=access_token,
                allow_empty=True,
            )
        except SupabaseAuthError as exc:
            if exc.status_code in (
                status.HTTP_401_UNAUTHORIZED,
                status.HTTP_403_FORBIDDEN,
                status.HTTP_404_NOT_FOUND,
            ):
                return
            raise

    async def resend_signup_verification(self, email: str, redirect_to: str) -> None:
        await self._request(
            "POST",
            "/auth/v1/resend",
            json_body={"type": "signup", "email": email},
            params={"redirect_to": redirect_to},
            allow_empty=True,
        )

    async def verify_email(
        self,
        *,
        otp_type: str,
        token_hash: str | None = None,
        email: str | None = None,
        token: str | None = None,
    ) -> tuple[UserOut, dict[str, Any]]:
        if token_hash:
            body = {"type": otp_type, "token_hash": token_hash}
        else:
            body = {"type": otp_type, "email": email, "token": token}

        payload = await self._request("POST", "/auth/v1/verify", json_body=body)
        raw_user = payload.get("user")
        if not isinstance(raw_user, dict) or not payload.get("access_token"):
            raise SupabaseAuthError(
                status.HTTP_400_BAD_REQUEST,
                "invalid_verification_token",
                "Verification failed. Request a new verification email and try again.",
            )
        return map_supabase_user(raw_user), payload
