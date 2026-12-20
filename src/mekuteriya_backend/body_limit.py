"""Refuses request bodies over a size limit, before they are read into memory.

The app only ever sends small JSON (a sign-in, a reminder, a church
suggestion), but FastAPI reads a whole body before checking it. Without a
limit, a few 100 MB requests at once would fill the server's memory and
restart it for everyone. nginx has the same limit on a server of our own
(deploy/nginx-mekuteriya.conf); this keeps it where there is no nginx, such
as Render.
"""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 64 * 1024


def _too_large() -> JSONResponse:
    return JSONResponse({"detail": "Request too large."}, status_code=413)


class LimitBodySize:
    def __init__(self, app: ASGIApp, max_bytes: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > self.max_bytes):
            await _too_large()(scope, receive, send)
            return

        # A body sent in pieces (no Content-Length) is counted as it comes.
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > self.max_bytes:
                # An HTTP error: FastAPI passes it on as it is (it turns any
                # other error while reading a body into 400 Bad Request).
                raise HTTPException(413, "Request too large.")
            return message

        await self.app(scope, counted, send)
