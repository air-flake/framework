from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.types import Message


def limitBody(req: Request, maxSize: int) -> Request:
    """Returns the request with a body that raises a 413 once more than 'maxSize' bytes are read (0 = unlimited)."""
    if maxSize <= 0: return req

    receive = req.receive
    declared: int = int(req.headers.get("content-length", 0))
    received: int = 0

    async def limitedReceive() -> Message:
        nonlocal received
        if declared > maxSize: raise HTTPException(413) #no need to read any of it

        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b"")) #chunked requests don't declare a size
            if received > maxSize: raise HTTPException(413)
        return message

    return Request(req.scope, limitedReceive)
