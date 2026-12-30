"""Browser protections added to every response, and the rule that stops other websites from sending requests as a signed-in user."""
from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

HEADER = "x-requested-with"  # another website cannot add this header, so it cannot act for a signed-in user


def is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").split(",")[0].strip() == "https"


def _script_hashes(web: Path) -> str:
    """The pages contain a few small inline scripts. Only those exact scripts may run."""
    found = {m for p in web.rglob("*.html") for m in re.findall(r"<script(?![^>]*\ssrc=)[^>]*>(.*?)</script>", p.read_bytes().decode("utf-8"), re.S) if m}
    return " ".join(sorted(f"'sha256-{base64.b64encode(hashlib.sha256(m.encode()).digest()).decode()}'" for m in found))


def protect(app: FastAPI, web: Path) -> None:
    index, made = web / "index.html", {}

    def policy() -> str:
        built = index.stat().st_mtime_ns if index.exists() else 0
        if built not in made:  # worked out again only when the pages are rebuilt
            made[built] = (f"default-src 'none'; script-src 'self' {_script_hashes(web) if built else ''}; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                           "font-src 'self' data:; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        return made[built]

    @app.middleware("http")
    async def headers(request: Request, call_next):
        api = request.url.path.startswith("/api/")
        if api and request.method not in ("GET", "HEAD", "OPTIONS") and HEADER not in request.headers:
            response = JSONResponse({"detail": "This request did not come from the MuleTrace screens."}, status_code=403)
        else:
            response = await call_next(request)
        h = response.headers
        h["X-Content-Type-Options"], h["X-Frame-Options"], h["Referrer-Policy"] = "nosniff", "DENY", "same-origin"
        h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
        if api:
            h["Cache-Control"] = "no-store"
        if request.url.path not in ("/docs", "/docs/oauth2-redirect", "/redoc"):  # the API reference loads its viewer from a CDN
            h["Content-Security-Policy"] = policy()
        if is_https(request):
            h["Strict-Transport-Security"] = "max-age=31536000"
        return response
