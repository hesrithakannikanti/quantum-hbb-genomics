from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import Settings, get_settings
from app.schemas.auth import (
    AuthSessionResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
    RegisterResponse,
    ResendVerificationRequest,
    VerifyEmailRequest,
)
from app.services.supabase_auth import SupabaseAuthClient, SupabaseAuthError

ACCESS_COOKIE_NAME = "qhb_access_token"
REFRESH_COOKIE_NAME = "qhb_refresh_token"
REFRESH_COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days

router = APIRouter()


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http_client


def get_auth_client(
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SupabaseAuthClient:
    return SupabaseAuthClient(http_client=http_client, settings=settings)


def verify_origin(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    origin = request.headers.get("origin")
    if origin and origin.rstrip("/") not in settings.allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "invalid_origin", "message": "Request origin not allowed."},
        )


def _set_session_cookies(
    response: Response, session: dict[str, Any], settings: Settings
) -> None:
    access_token = session.get("access_token")
    refresh_token = session.get("refresh_token")
    expires_in = int(session.get("expires_in") or 3600)
    access_max_age = max(60, min(expires_in, 60 * 60 * 24))

    if access_token:
        response.set_cookie(
            key=ACCESS_COOKIE_NAME,
            value=str(access_token),
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            max_age=access_max_age,
            path="/",
        )
    if refresh_token:
        response.set_cookie(
            key=REFRESH_COOKIE_NAME,
            value=str(refresh_token),
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            max_age=REFRESH_COOKIE_MAX_AGE,
            path="/",
        )


def _clear_session_cookies(response: Response, settings: Settings) -> None:
    for key in (ACCESS_COOKIE_NAME, REFRESH_COOKIE_NAME):
        response.delete_cookie(
            key=key,
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
            path="/",
        )


def _raise_auth_http_error(exc: SupabaseAuthError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(verify_origin)],
)
async def register(
    payload: RegisterRequest,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RegisterResponse:
    try:
        user, session, needs_verification = await auth.sign_up(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            redirect_to=settings.normalized_frontend_url,
        )
    except SupabaseAuthError as exc:
        raise _raise_auth_http_error(exc) from exc

    if session and not needs_verification and user is not None:
        _set_session_cookies(response, session, settings)
        return RegisterResponse(
            needs_verification=False,
            message="Account created and signed in.",
            user=user,
        )

    return RegisterResponse(
        needs_verification=True,
        message=(
            "We sent a verification link to your email address. "
            "Open the email and click the link to activate your account."
        ),
        user=user,
    )


@router.post(
    "/login",
    response_model=AuthSessionResponse,
    dependencies=[Depends(verify_origin)],
)
async def login(
    payload: LoginRequest,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthSessionResponse:
    try:
        user, session = await auth.sign_in(
            email=payload.email,
            password=payload.password,
        )
    except SupabaseAuthError as exc:
        raise _raise_auth_http_error(exc) from exc

    _set_session_cookies(response, session, settings)
    return AuthSessionResponse(user=user)


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(verify_origin)],
)
async def logout(
    request: Request,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MessageResponse:
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    if access_token:
        try:
            await auth.sign_out(access_token)
        except SupabaseAuthError:
            pass
    _clear_session_cookies(response, settings)
    return MessageResponse(message="Signed out.")


@router.get("/me", response_model=AuthSessionResponse)
async def get_me(
    request: Request,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthSessionResponse:
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)

    if not access_token and not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthenticated", "message": "Not signed in."},
        )

    if access_token:
        try:
            user = await auth.get_user(access_token)
            return AuthSessionResponse(user=user)
        except SupabaseAuthError as exc:
            if exc.status_code != status.HTTP_401_UNAUTHORIZED or not refresh_token:
                if exc.status_code == status.HTTP_401_UNAUTHORIZED:
                    _clear_session_cookies(response, settings)
                raise _raise_auth_http_error(exc) from exc

    if not refresh_token:
        _clear_session_cookies(response, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthenticated", "message": "Not signed in."},
        )

    try:
        user, session = await auth.refresh_session(refresh_token)
    except SupabaseAuthError as exc:
        _clear_session_cookies(response, settings)
        raise _raise_auth_http_error(exc) from exc

    _set_session_cookies(response, session, settings)
    return AuthSessionResponse(user=user)


@router.post(
    "/resend-verification",
    response_model=MessageResponse,
    dependencies=[Depends(verify_origin)],
)
async def resend_verification(
    payload: ResendVerificationRequest,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> MessageResponse:
    try:
        await auth.resend_signup_verification(
            email=payload.email,
            redirect_to=settings.normalized_frontend_url,
        )
    except SupabaseAuthError as exc:
        if exc.status_code in (
            status.HTTP_429_TOO_MANY_REQUESTS,
            status.HTTP_502_BAD_GATEWAY,
            status.HTTP_503_SERVICE_UNAVAILABLE,
        ):
            raise _raise_auth_http_error(exc) from exc
        # Return a generic message for other 4xx errors to avoid email enumeration.

    return MessageResponse(
        message="If an unverified account matches that email, a new verification link has been sent."
    )


@router.post(
    "/verify",
    response_model=AuthSessionResponse,
    dependencies=[Depends(verify_origin)],
)
async def verify_email(
    payload: VerifyEmailRequest,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AuthSessionResponse:
    try:
        user, session = await auth.verify_email(
            otp_type=payload.type,
            token_hash=payload.token_hash,
            email=payload.email,
            token=payload.token,
        )
    except SupabaseAuthError as exc:
        raise _raise_auth_http_error(exc) from exc

    _set_session_cookies(response, session, settings)
    return AuthSessionResponse(user=user)
