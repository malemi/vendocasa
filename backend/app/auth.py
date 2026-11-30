"""Account authentication for every API route except the public ones.

The frontend signs users in with an emailed link (app/api/auth.py) and sends
the session's token as `Authorization: Bearer <token>`. `AuthMiddleware` looks
that session up before the request body is read, so an unauthenticated request
never reaches body parsing or a route handler. Route handlers read the account
through the `current_account` and `require_owner` dependencies.

A session that is unknown, expired or signed out is refused, and so is every
request while the session store is unreachable. Cookies, CORS and forwarding
headers grant nothing.
"""

from __future__ import annotations

import json
import logging

from fastapi import Depends, HTTPException, Request
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from app.refusals import refusal
from app.services import accounts
from app.services.accounts import Account
from app.services.disposable_domains import is_disposable

logger = logging.getLogger(__name__)

PUBLIC_API_PATHS = frozenset({"/api/health", "/api/auth/link", "/api/auth/verify"})


class AuthFailure(Exception):
    def __init__(self, code: str, status_code: int = 401) -> None:
        super().__init__(code)
        self.code = code
        self.status_code = status_code


async def verify_session(token: str) -> Account:
    """The account of a session token, or AuthFailure."""
    try:
        account = await accounts.account_for_session(token)
    except accounts.SignInRefused as refused:
        raise AuthFailure(refused.code) from None
    except Exception as exc:  # the session store is unavailable: fail closed
        logger.error("Session store unavailable: %s", type(exc).__name__)
        raise AuthFailure("auth_unavailable", 503) from None
    try:
        disposable = await is_disposable(account.email)
    except Exception as exc:  # the domain list is unavailable: fail closed
        logger.error("Disposable-domain list unavailable: %s", type(exc).__name__)
        raise AuthFailure("auth_unavailable", 503) from None
    if disposable:
        raise AuthFailure("disposable_email", 403)
    return account


async def _send_refusal(send: Send, failure: AuthFailure) -> None:
    body = json.dumps({"detail": refusal(failure.code)}, ensure_ascii=False).encode()
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode()),
    ]
    if failure.status_code == 401:
        headers.append((b"www-authenticate", b"Bearer"))
    await send({"type": "http.response.start", "status": failure.status_code, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class AuthMiddleware:
    """Look up the session of every /api/ request except PUBLIC_API_PATHS.

    Runs before the route reads the body. CORS preflight requests are answered
    by the outer CORS middleware and never reach this one.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if (
            scope["type"] != "http"
            or not path.startswith("/api/")
            or path in PUBLIC_API_PATHS
            or scope.get("method") == "OPTIONS"
        ):
            await self.app(scope, receive, send)
            return

        scheme, _, value = Headers(scope=scope).get("authorization", "").partition(" ")
        token = value.strip()
        if scheme.lower() != "bearer" or not token:
            await _send_refusal(send, AuthFailure("not_authenticated"))
            return
        try:
            account = await verify_session(token)
        except AuthFailure as failure:
            await _send_refusal(send, failure)
            return

        state = scope.setdefault("state", {})
        state["account"] = account
        state["session_token"] = token
        await self.app(scope, receive, send)


def current_account(request: Request) -> Account:
    """The verified account of this request (set by AuthMiddleware)."""
    account = getattr(request.state, "account", None)
    if not isinstance(account, Account):
        raise HTTPException(status_code=401, detail=refusal("not_authenticated"))
    return account


def current_session_token(request: Request, _account: Account = Depends(current_account)) -> str:
    """The token of this request's verified session (set by AuthMiddleware)."""
    return request.state.session_token


def require_owner(account: Account = Depends(current_account)) -> Account:
    """Allow only the service owner (OWNER_EMAIL)."""
    if not account.is_owner:
        raise HTTPException(status_code=403, detail=refusal("owner_only"))
    return account
