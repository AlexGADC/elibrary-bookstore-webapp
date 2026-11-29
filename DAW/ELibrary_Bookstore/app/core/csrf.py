import hashlib
import hmac
import secrets
from urllib.parse import urlparse
from fastapi import Request
from fastapi.responses import JSONResponse
from app.core.logger import logger
from app.core.security import SECRET_KEY

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _sign(nonce: str) -> str:
    return hmac.new(SECRET_KEY.encode("utf-8"), nonce.encode("utf-8"), hashlib.sha256).hexdigest()


def generate_csrf_token() -> str:
    nonce = secrets.token_urlsafe(32)
    return f"{nonce}.{_sign(nonce)}"


def is_valid_csrf_token(token: str | None) -> bool:
    if not token:
        return False
    nonce, _, signature = token.partition(".")
    if not nonce or not signature:
        return False
    return hmac.compare_digest(signature.encode("utf-8"), _sign(nonce).encode("utf-8"))


def is_same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True
    return urlparse(origin).netloc == request.headers.get("host")


def _reject(request: Request, reason: str) -> JSONResponse:
    client_ip = request.client.host if request.client else "necunoscut"
    logger.warning(f"CSRF BLOCKED: {request.method} {request.url.path} from {client_ip} ({reason}).")
    return JSONResponse(status_code=403, content={"detail": f"Request rejected (CSRF): {reason}"})


async def csrf_protection_middleware(request: Request, call_next):
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    has_valid_cookie = is_valid_csrf_token(cookie_token)

    if request.method not in SAFE_METHODS:
        if not is_same_origin(request):
            return _reject(request, "the request comes from another website.")

        header_token = request.headers.get(CSRF_HEADER_NAME)
        tokens_match = (
            has_valid_cookie
            and cookie_token is not None
            and header_token is not None
            and hmac.compare_digest(header_token.encode("utf-8"), cookie_token.encode("utf-8"))
        )
        if not tokens_match:
            return _reject(request, "missing or invalid CSRF token.")

    response = await call_next(request)

    if not has_valid_cookie:
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=generate_csrf_token(),
            httponly=False,  
            samesite="strict",
            secure=request.url.scheme == "https",
            path="/",
        )

    return response
