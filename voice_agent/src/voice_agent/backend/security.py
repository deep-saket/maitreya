"""Bound request bodies even when Content-Length is absent or inaccurate."""

from fastapi import HTTPException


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
