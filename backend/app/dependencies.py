from typing import Annotated

import httpx
from fastapi import Depends, HTTPException, Request, Response, status

from app.config import Settings, get_settings
from app.routers.auth import (
    ACCESS_COOKIE_NAME,
    REFRESH_COOKIE_NAME,
    _clear_session_cookies,
    _raise_auth_http_error,
    _set_session_cookies,
    get_auth_client,
    get_http_client,
)
from app.schemas.auth import UserOut
from app.services.ml_engine import HbbModelService
from app.services.supabase_auth import SupabaseAuthClient, SupabaseAuthError
from app.services.supabase_db import SupabaseDbClient


async def get_current_user(
    request: Request,
    response: Response,
    auth: Annotated[SupabaseAuthClient, Depends(get_auth_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> UserOut:
    access_token = request.cookies.get(ACCESS_COOKIE_NAME)
    refresh_token = request.cookies.get(REFRESH_COOKIE_NAME)

    if not access_token and not refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthenticated", "message": "Not signed in."},
        )

    if access_token:
        try:
            return await auth.get_user(access_token)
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
    return user


def get_db_client(
    http_client: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SupabaseDbClient:
    return SupabaseDbClient(http_client=http_client, settings=settings)


def get_ml_engine(request: Request) -> HbbModelService:
    return request.app.state.ml_engine
