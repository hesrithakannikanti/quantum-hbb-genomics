import json
import sys
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import Settings, get_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.routers.auth import (  # noqa: E402
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    get_http_client,
)

SAMPLE_USER = {
    "id": "user-123",
    "email": "ada@example.com",
    "email_confirmed_at": "2026-12-26T10:00:00Z",
    "user_metadata": {"full_name": "Ada Lovelace"},
}

UNVERIFIED_USER = {
    "id": "user-456",
    "email": "new@example.com",
    "email_confirmed_at": None,
    "identities": [{"id": "id-1"}],
    "user_metadata": {"full_name": "Renée 張"},
}

SAMPLE_SESSION = {
    "access_token": "secret-access-token",
    "refresh_token": "secret-refresh-token",
    "expires_in": 3600,
    "user": SAMPLE_USER,
}


def make_settings() -> Settings:
    return Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="sb_secret_test_key",
        frontend_url="http://localhost:5173",
        cookie_secure=False,
        cookie_samesite="lax",
    )


class AuthApiTests(unittest.TestCase):
    def _build_client(self, handler):
        app = create_app()
        settings = make_settings()
        app.dependency_overrides[get_settings] = lambda: settings
        mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        app.dependency_overrides[get_http_client] = lambda: mock_http
        return TestClient(app), mock_http

    def test_health_exposes_no_secrets(self):
        client, _ = self._build_client(lambda req: httpx.Response(200, json={}))
        res = client.get("/api/health")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"status": "ok", "supabase_configured": True})
        self.assertNotIn("sb_secret_test_key", res.text)

    def test_register_requires_verification_with_unicode_name(self):
        captured = {}

        def handler(req: httpx.Request) -> httpx.Response:
            captured["path"] = req.url.path
            captured["body"] = json.loads(req.content)
            captured["apikey"] = req.headers.get("apikey")
            return httpx.Response(200, json={"user": UNVERIFIED_USER})

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/register",
            json={
                "name": "Renée 張",
                "email": "NEW@example.com",
                "password": "strongpassword123",
            },
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data["needs_verification"])
        self.assertEqual(data["user"]["name"], "Renée 張")
        self.assertEqual(captured["path"], "/auth/v1/signup")
        self.assertEqual(captured["apikey"], "sb_secret_test_key")
        self.assertEqual(captured["body"]["email"], "new@example.com")
        self.assertEqual(captured["body"]["data"]["full_name"], "Renée 張")
        self.assertNotIn(ACCESS_COOKIE_NAME, res.cookies)

    def test_register_obfuscates_duplicate_empty_identities(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"id": "x", "email": "dup@example.com", "identities": []}
            )

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/register",
            json={
                "name": "Dup User",
                "email": "dup@example.com",
                "password": "strongpassword123",
            },
        )
        self.assertEqual(res.status_code, 201)
        self.assertTrue(res.json()["needs_verification"])
        self.assertIsNone(res.json()["user"])

    def test_register_rejects_short_password(self):
        client, _ = self._build_client(lambda req: httpx.Response(200, json={}))
        res = client.post(
            "/api/auth/register",
            json={"name": "Ada", "email": "ada@example.com", "password": "short"},
        )
        self.assertEqual(res.status_code, 422)

    def test_login_sets_httponly_cookies_and_hides_raw_tokens(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=SAMPLE_SESSION)

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/login",
            json={"email": "ada@example.com", "password": "strongpassword123"},
            headers={"Origin": "http://localhost:5173"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json(),
            {
                "user": {
                    "id": "user-123",
                    "email": "ada@example.com",
                    "name": "Ada Lovelace",
                    "email_verified": True,
                }
            },
        )
        self.assertNotIn("secret-access-token", res.text)
        self.assertNotIn("secret-refresh-token", res.text)
        set_cookie_header = " ".join(res.headers.get_list("set-cookie")).lower()
        self.assertIn(ACCESS_COOKIE_NAME, set_cookie_header)
        self.assertIn(REFRESH_COOKIE_NAME, set_cookie_header)
        self.assertIn("httponly", set_cookie_header)

    def test_login_email_not_confirmed_returns_403_code(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={"error_code": "email_not_confirmed", "msg": "Email not confirmed"},
            )

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/login",
            json={"email": "ada@example.com", "password": "strongpassword123"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["detail"]["code"], "email_not_confirmed")

    def test_login_invalid_credentials_returns_401(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                400,
                json={
                    "error_code": "invalid_credentials",
                    "msg": "Invalid login credentials",
                },
            )

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/login",
            json={"email": "ada@example.com", "password": "wrong"},
        )
        self.assertEqual(res.status_code, 401)
        self.assertEqual(res.json()["detail"]["code"], "invalid_credentials")

    def test_me_refreshes_expired_access_token(self):
        def handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/auth/v1/user":
                return httpx.Response(401, json={"msg": "JWT expired"})
            if req.url.path == "/auth/v1/token":
                return httpx.Response(200, json=SAMPLE_SESSION)
            return httpx.Response(404)

        client, _ = self._build_client(handler)
        client.cookies.set(ACCESS_COOKIE_NAME, "expired-token")
        client.cookies.set(REFRESH_COOKIE_NAME, "valid-refresh-token")
        res = client.get("/api/auth/me")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["user"]["email"], "ada@example.com")
        self.assertIn(ACCESS_COOKIE_NAME, res.cookies)

    def test_me_without_cookies_returns_401(self):
        client, _ = self._build_client(lambda req: httpx.Response(200, json={}))
        res = client.get("/api/auth/me")
        self.assertEqual(res.status_code, 401)

    def test_verify_email_with_token_hash_and_otp(self):
        def handler(req: httpx.Request) -> httpx.Response:
            body = json.loads(req.content)
            self.assertEqual(req.url.path, "/auth/v1/verify")
            self.assertTrue("token_hash" in body or ("email" in body and "token" in body))
            return httpx.Response(200, json=SAMPLE_SESSION)

        client, _ = self._build_client(handler)
        res1 = client.post(
            "/api/auth/verify", json={"type": "signup", "token_hash": "hash-abc"}
        )
        self.assertEqual(res1.status_code, 200)
        self.assertIn(ACCESS_COOKIE_NAME, res1.cookies)

        res2 = client.post(
            "/api/auth/verify",
            json={"type": "signup", "email": "ada@example.com", "token": "123456"},
        )
        self.assertEqual(res2.status_code, 200)

    def test_resend_verification_returns_generic_message(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"msg": "User not found"})

        client, _ = self._build_client(handler)
        res = client.post(
            "/api/auth/resend-verification", json={"email": "nobody@example.com"}
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("If an unverified account", res.json()["message"])

    def test_logout_clears_cookies(self):
        def handler(req: httpx.Request) -> httpx.Response:
            return httpx.Response(204)

        client, _ = self._build_client(handler)
        client.cookies.set(ACCESS_COOKIE_NAME, "tok")
        client.cookies.set(REFRESH_COOKIE_NAME, "ref")
        res = client.post("/api/auth/logout")
        self.assertEqual(res.status_code, 200)
        set_cookie_header = " ".join(res.headers.get_list("set-cookie")).lower()
        self.assertIn("max-age=0", set_cookie_header)

    def test_rejects_disallowed_origin_on_post(self):
        client, _ = self._build_client(lambda req: httpx.Response(200, json={}))
        res = client.post(
            "/api/auth/login",
            json={"email": "ada@example.com", "password": "strongpassword123"},
            headers={"Origin": "https://evil.example.com"},
        )
        self.assertEqual(res.status_code, 403)
        self.assertEqual(res.json()["detail"]["code"], "invalid_origin")


if __name__ == "__main__":
    unittest.main()
