import os
import httpx
from typing import Optional
from urllib.parse import urlparse
from dotenv import load_dotenv
from fastapi import HTTPException, Request, status

load_dotenv()

TEST_SITE_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
TEST_SECRET_KEY = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"

_site_key = os.getenv("RECAPTCHA_SITE_KEY", "").strip()
_secret_key = os.getenv("RECAPTCHA_SECRET_KEY", "").strip()

USING_REAL_KEYS = bool(_site_key and _secret_key)

RECAPTCHA_SITE_KEY = _site_key if USING_REAL_KEYS else TEST_SITE_KEY
RECAPTCHA_SECRET_KEY = _secret_key if USING_REAL_KEYS else TEST_SECRET_KEY

VERIFY_URL = "https://www.google.com/recaptcha/api/siteverify"

ALLOW_DOCS_LOGIN = os.getenv("ALLOW_DOCS_LOGIN", "").strip().lower() in ("1", "true", "yes", "on")
DOCS_PATHS = ("/docs", "/redoc")


def is_docs_request(request: Request) -> bool:
    if not ALLOW_DOCS_LOGIN:
        return False

    referer = urlparse(request.headers.get("referer", ""))
    return referer.netloc == request.headers.get("host") and referer.path.startswith(DOCS_PATHS)


async def verify_captcha(captcha_response: Optional[str]) -> None:
    if not captcha_response:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please complete the CAPTCHA."
        )

    async with httpx.AsyncClient() as client:
        google_response = await client.post(
            VERIFY_URL,
            data={"secret": RECAPTCHA_SECRET_KEY, "response": captcha_response}
        )

    if not google_response.json().get("success"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="CAPTCHA verification failed. Please try again."
        )
