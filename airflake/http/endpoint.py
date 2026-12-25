from __future__ import annotations
from typing import TYPE_CHECKING, Literal
if TYPE_CHECKING:
    from . import _HTTPServer

from starlette.requests import Request as StarRequest
from starlette.responses import (
    Response as StarResponse,
    JSONResponse,
    PlainTextResponse,
    HTMLResponse,
    FileResponse,
    RedirectResponse,
    StreamingResponse
)
import inspect

from .. import __version__

from .models import HandlerType, FlakeRoute
from .serializer import getMessage, Reply, Error
from .context import Context
from .ext.util import randomStr

SUPPORTED_DATA_TYPES = str | int | float | dict | None
HandlerResponse = StarResponse | Reply | Error | tuple[Reply | SUPPORTED_DATA_TYPES, int] | SUPPORTED_DATA_TYPES

SERVER_BRAND = f"AirFlake/{__version__}"

class EndpointHandler:
    def __init__(self, route: FlakeRoute, server: _HTTPServer) -> None:
        if not route.isValid() or route.handler is None:
            raise TypeError(f"Route is invalid")

        self.route = route
        self.server: _HTTPServer = server
        self.handler: HandlerType = route.handler

    async def onRequest(self, req: StarRequest) -> StarResponse:
        try:
            res: StarResponse = await self.processRequest(req)
        except Exception as err:
            res = self.send500Error(err)

        res.headers["Server"] = SERVER_BRAND
        return res

    async def processRequest(self, req: StarRequest) -> StarResponse:
        if self.route.methods is None: raise TypeError
        if req.method.lower() not in self.route.methods:
            return self.sendGenericError(405)

        #create context
        ctx: Context = Context(
            self.server,
            request = req
        )

        #TODO: parse requirements

        #create logger
        ctx.logger = self.server.logger.group(f"{req.method}-{randomStr(32)}",
            metadata = {
                "url": str(ctx.url),
                "client": ctx.client.toDict(),
            }
        )

        #run before hooks
        for hook in self.route._beforeHooks:
            res: HandlerResponse = await self.runHandler(hook, ctx, "beforeHook")
            if res is not None: return self.createReply(res)

        #run hook
        res = await self.runHandler(hook, ctx, "endpointExec")

        #run after hooks
        for hook in self.route._afterHooks:
            await self.runHandler(hook, ctx, "afterHook")

        #send response

        if res is None: res = Reply.PlainText("").SetStatus(204)()
        else: res = self.createReply(res)

        ctx.logger.info(f"{req.method.upper()} ({res.status_code}) -> {ctx.url.path}") #TODO: make logging work even in before hooks
        return res    

    def createReply(self, res: HandlerResponse) -> StarResponse:
        if isinstance(res, StarResponse): return res
        if isinstance(res, Reply): return res()
        if isinstance(res, Error): return res.toReply()()
        if isinstance(res, tuple):
            reply, status = res
            if not isinstance(reply, (Reply, str, int, dict)): raise TypeError("Reply content type is not supported")
            if isinstance(reply, Reply):
                return reply.SetStatus(status)()
            elif isinstance(reply, dict):
                return Reply.JSON(**reply).SetStatus(status)()
            return Reply.PlainText(str(reply)).SetStatus(status)()

        return Reply.PlainText(str(reply))()
        

    async def runHandler(self,
        h: HandlerType,
        ctx: Context,
        phase: Literal['beforeHook', 'afterHook', 'endpointExec']
    ) -> HandlerResponse:
        try:
            res = h(ctx)
            if inspect.isawaitable(res): #async handlers return a coroutine when called
                res = await res
            return res
        except Error as errReply:
            return errReply

        except Exception as err:
            ctx.logger.exception(f"Failed to run {phase} for {str(self.route)}", exc=err)
            return self.send500Error(err)

    def send500Error(self, exc: Exception) -> StarResponse:
        return Reply.JSON(
            error = "Internal Server Error",
            details = {
                "exception": str(exc) if self.server.config.debug else None
            }
        ).SetStatus(500)()

    def sendGenericError(self, status_code: int) -> StarResponse:
        return Reply.JSON(
            error = getMessage(status_code),
            details = {}
        ).SetStatus(status_code)()
    