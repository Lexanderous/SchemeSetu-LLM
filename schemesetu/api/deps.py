"""Request-scoped dependencies: service access, authentication, roles, CSRF and rate limits."""

from __future__ import annotations

import secrets
from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Header, HTTPException, Request

from schemesetu.db.models import User
from schemesetu.security import keyring

COOKIE = "ss_session"
CSRF_HEADER = "x-schemesetu"


def get_service(request: Request) -> Any:
    return request.app.state.service


def client_address(request: Request) -> str:
    if request.app.state.service.settings.trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[-1].strip()  # the hop added by the proxy we trust
    return request.client.host if request.client else "local"


def current_user_optional(request: Request) -> User | None:
    user = get_service(request).accounts.authenticate(request.cookies.get(COOKIE))
    # A custom header cannot be sent cross-origin without a CORS preflight, so requiring it on every
    # state-changing request made with the cookie blocks cross-site request forgery.
    if user is not None and request.method not in ("GET", "HEAD", "OPTIONS") and not request.headers.get(CSRF_HEADER):
        raise HTTPException(403, "missing X-SchemeSetu header")
    return user


OptionalUser = Annotated[User | None, Depends(current_user_optional)]


def current_user(user: OptionalUser) -> User:
    if user is None:
        raise HTTPException(401, "sign in or continue as a guest first")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require_role(*roles: str) -> Callable[..., User | None]:
    """Allow the given roles, or the operator holding SCHEMESETU_ADMIN_TOKEN (the v1 mechanism)."""

    def dependency(
        request: Request, user: OptionalUser, x_api_key: Annotated[str | None, Header()] = None
    ) -> User | None:
        token = get_service(request).settings.admin_token
        if token and x_api_key and secrets.compare_digest(x_api_key.encode(), token.encode()):
            return None
        if user is None:
            raise HTTPException(401, "administrator sign-in required")
        if user.role not in roles:
            raise HTTPException(403, "your account does not have access to this")
        return user

    return dependency


AdminUser = Annotated[User | None, Depends(require_role("admin"))]
ReviewerUser = Annotated[User | None, Depends(require_role("admin", "reviewer"))]


def rate_limit(bucket: str, limit: int, window_s: float) -> Callable[[Request], None]:
    def dependency(request: Request) -> None:
        service = get_service(request)
        wait = service.limiter.check(f"{bucket}:{client_address(request)}", limit, window_s)
        if wait is not None:
            raise HTTPException(429, "too many requests; try again shortly", headers={"Retry-After": str(int(wait))})

    return dependency


def client_pseudonym(request: Request) -> str:
    return keyring().pseudonym(client_address(request))
