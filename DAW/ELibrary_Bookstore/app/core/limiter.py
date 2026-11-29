import time
from fastapi import Request
from fastapi.responses import JSONResponse
from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter

from app.core.logger import logger

RATE_LIMIT = parse("100/minute")

NOT_COUNTED_PREFIXES = ("/static/", "/uploads/covers/")

_storage = MemoryStorage()
_rate_limiter = FixedWindowRateLimiter(_storage)


def reset_rate_limits() -> None:
    _storage.reset()


async def rate_limit_middleware(request: Request, call_next):
    if request.url.path.startswith(NOT_COUNTED_PREFIXES):
        return await call_next(request)

    client_ip = request.client.host if request.client else "unknown"

    if not _rate_limiter.hit(RATE_LIMIT, client_ip):
        window_end = _rate_limiter.get_window_stats(RATE_LIMIT, client_ip).reset_time
        retry_after = max(1, int(window_end - time.time()) + 1)

        logger.warning(f"RATE LIMIT EXCEEDED: {client_ip} was blocked on {request.method} {request.url.path}.")

        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests! You have exceeded the limit. Please wait a minute."},
            headers={"Retry-After": str(retry_after)}
        )

    return await call_next(request)
