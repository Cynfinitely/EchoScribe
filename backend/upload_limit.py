from starlette.datastructures import Headers
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class UploadLimit:
    """Bound the request before multipart parsing can spool an entire large upload."""

    def __init__(self, app: ASGIApp, limit: int):
        self.app = app
        self.limit = limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            {"detail": "Upload exceeds the request size limit"}, status_code=413
        )
        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > self.limit:
            await response(scope, receive, send)
            return

        total = 0

        async def limited_receive() -> Message:
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > self.limit:
                # The multipart parser closes its open temporary files on this exception.
                raise MultiPartException("Upload exceeds the request size limit")
            return message

        async def limited_send(message: Message) -> None:
            if total <= self.limit:
                await send(message)
            elif message["type"] == "http.response.start":
                await response(scope, receive, send)

        await self.app(scope, limited_receive, limited_send)
