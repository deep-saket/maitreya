"""Explicit studio access boundaries and bounded HTTP request bodies."""

from urllib.parse import urlsplit

from fastapi import HTTPException
from pydantic import BaseModel, HttpUrl, field_validator

LOCAL_ORIGINS = frozenset(
    {
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    }
)
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1", "testserver"})


class StudioAccess(BaseModel):
    """Allow one optional HTTPS origin behind an authenticated tunnel."""

    public_origin: HttpUrl | None = None

    @field_validator("public_origin", mode="before")
    @classmethod
    def empty_is_unset(cls, value):
        return None if value == "" else value

    @field_validator("public_origin")
    @classmethod
    def require_https_origin(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value is not None and (
            value.scheme != "https"
            or value.path not in (None, "/")
            or value.query is not None
            or value.fragment is not None
            or value.username is not None
            or value.password is not None
            or "*" in (value.host or "")
        ):
            raise ValueError("STUDIO_PUBLIC_ORIGIN must be one HTTPS origin.")
        return value

    @property
    def origins(self) -> frozenset[str]:
        if self.public_origin is None:
            return LOCAL_ORIGINS
        return LOCAL_ORIGINS | {str(self.public_origin).removesuffix("/")}

    def allows_host(self, hostname: str | None, authority: str | None) -> bool:
        if hostname in LOCAL_HOSTS:
            return True
        if self.public_origin is None or authority is None:
            return False
        return authority.lower() == urlsplit(str(self.public_origin)).netloc


class BodyLimitMiddleware:
    def __init__(self, app, max_bytes=6 * 1024 * 1024):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        total = 0

        async def limited_receive():
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > self.max_bytes:
                    raise HTTPException(413, "Request exceeds 6 MiB.")
            return message

        await self.app(scope, limited_receive, send)
