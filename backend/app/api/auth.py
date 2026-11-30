"""Sign-in with an emailed link.

`POST /api/auth/link` and `POST /api/auth/verify` are public; they are the only
API routes besides the health check that work without a session. Neither says
whether an account exists for an address: the link route never reads accounts.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from app.api.quotas import sign_out_quota
from app.auth import current_session_token
from app.refusals import refusal
from app.services import accounts, mailer
from app.services.disposable_domains import is_disposable
from app.services.rate_limit import RateLimitDecision, get_client_ip, rate_limiter

logger = logging.getLogger(__name__)

public_router = APIRouter()
session_router = APIRouter()


# No length bounds here: the 4 KiB body limit holds (app/middleware.py), and a
# value that is too long is an invalid address or link, with its Italian message.
class LinkRequest(BaseModel):
    email: str


class VerifyRequest(BaseModel):
    token: str


class SessionAccount(BaseModel):
    id: str
    email: str


class SessionResponse(BaseModel):
    token: str
    account: SessionAccount


def _limited(retry_after: int) -> HTTPException:
    return HTTPException(429, detail=refusal("sign_in_limited"), headers={"Retry-After": str(retry_after)})


def _require(decision: RateLimitDecision) -> None:
    if not decision.allowed:
        raise _limited(decision.retry_after_seconds)


def _unavailable(what: str, exc: Exception) -> HTTPException:
    logger.error("%s unavailable: %s", what, type(exc).__name__)
    return HTTPException(503, detail=refusal("auth_unavailable"))


@public_router.post("/api/auth/link", status_code=202)
async def request_link(body: LinkRequest, request: Request) -> dict[str, str]:
    """Email a sign-in link. New and known addresses get the same answer."""
    try:
        email = accounts.normalize_email(body.email)
    except accounts.InvalidEmail:
        raise HTTPException(400, detail=refusal("invalid_email")) from None
    _require(rate_limiter.check_sign_in_request(get_client_ip(request)))
    if not mailer.configured():
        logger.error("Sign-in is not configured: PUBLIC_URL, SMTP_HOST and SMTP_SENDER are required")
        raise HTTPException(503, detail=refusal("auth_unavailable"))
    try:
        disposable = await is_disposable(email)
    except Exception as exc:  # the domain list is unavailable: fail closed
        raise _unavailable("Disposable-domain list", exc) from None
    if disposable:
        raise HTTPException(403, detail=refusal("disposable_email"))
    try:
        token = await accounts.create_link(email)
    except accounts.LinkLimited as limited:
        raise _limited(limited.retry_after_seconds) from None
    except Exception as exc:
        raise _unavailable("Sign-in link store", exc) from None
    try:
        await mailer.send_sign_in_link(email, token)
    except mailer.DeliveryFailed as failed:
        if failed.certain:  # otherwise the email may arrive: its link works and counts
            try:
                await accounts.discard_link(token)
            except Exception as exc:  # the row stays and counts
                logger.error("An unsent link was not discarded: %s", type(exc).__name__)
        raise HTTPException(503, detail=refusal("sign_in_email_failed")) from None
    return {"status": "sent"}


@public_router.post("/api/auth/verify")
async def verify_link(body: VerifyRequest, request: Request) -> SessionResponse:
    """Exchange a link's token, once, for a session."""
    _require(rate_limiter.check_sign_in_attempt(get_client_ip(request)))
    try:
        session = await accounts.use_link(body.token)
    except accounts.SignInRefused as refused:
        status = 403 if refused.code == "disposable_email" else 400
        raise HTTPException(status, detail=refusal(refused.code)) from None
    except Exception as exc:
        raise _unavailable("Session store", exc) from None
    logger.info("Account %s signed in", session.account.id)
    return SessionResponse(
        token=session.token,
        account=SessionAccount(id=session.account.id, email=session.account.email),
    )


@session_router.post("/api/auth/sign-out", status_code=204, dependencies=[Depends(sign_out_quota)])
async def sign_out(token: str = Depends(current_session_token)) -> Response:
    """End this session on the server. The account's other sessions stay valid."""
    try:
        await accounts.end_session(token)
    except Exception as exc:
        raise _unavailable("Session store", exc) from None
    return Response(status_code=204)
