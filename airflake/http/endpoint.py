from __future__ import annotations
from typing import TYPE_CHECKING, Literal, Any
if TYPE_CHECKING:
    from . import _HTTPServer

from starlette.requests import Request as StarRequest
from starlette.responses import ( Response as StarResponse, JSONResponse )
from starlette.exceptions import HTTPException
import inspect
import re

from .. import __version__
from ..validation import (
    Requirement,
    Nested,
    Optional,

    ValidationResult
)

from .models import HandlerType, FlakeRoute, RouteRequirements
from .serializer import Reply, Error, getMessage, isServerError, isClientError, STATUS_CODES_DICT
from .context import Context
from .coercion import coerceBody, coerceFields, coerceText
from .exceptions import FailedRequirements
from .ext.util import randomStr
from .limits import limitBody

SUPPORTED_DATA_TYPES = str | int | float | dict | list | None
STATUS_CODES: list[int] = list(STATUS_CODES_DICT.keys())
HandlerResponse = StarResponse | Reply | Error | tuple[StarResponse | Reply | SUPPORTED_DATA_TYPES, int] | SUPPORTED_DATA_TYPES

BODILESS_STATUS_CODES = (204, 304) #HTTP forbids sending a body with these
CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f]")

RequirementField = Literal["body", "query", "params", "headers", "cookies"]

SERVER_BRAND = f"AirFlake/{__version__}"

class EndpointHandler:
    def __init__(self, route: FlakeRoute, server: _HTTPServer) -> None:
        if not route.isValid() or route.handler is None:
            raise TypeError(f"Route is invalid")

        self.route = route
        self.server: _HTTPServer = server
        self.handler: HandlerType = route.handler

    async def onRequest(self, req: StarRequest) -> StarResponse:
        req = limitBody(req, self.server.config.maxBodySize)

        #create context
        ctx: Context = Context(
            self.server,
            request = req
        )
        ctx.logger = self.server.logger.group(f"{req.method}-{randomStr(32)}",
            metadata = {
                "url": str(ctx.url),
                "client": ctx.client.toDict(),
            }
        )

        try:
            res: StarResponse = await self.processRequest(req, ctx)
        except FailedRequirements as err:
            details: dict[str, str] = {}
            if self.server.config.debug:
                for issue in err.result.issues:
                    details[issue.path] = issue.message

            res = self.sendGenericError(422, ctx, details={
                err.field: details
            })
        except Error as err:
            res = err.toReply()()
            self.logRequest(ctx, req, res)

        except HTTPException as err:
            res = self.httpExceptionReply(err)
            self.logRequest(ctx, req, res)

        except Exception as err:
            ctx.logger.exception(str(err), exc=err)
            res = self.send500Error(err, ctx)

        self.setServerBrand(res)
        return res

    @staticmethod
    def setServerBrand(res: StarResponse) -> None: res.headers["Server"] = SERVER_BRAND

    async def processRequest(self, req: StarRequest, ctx: Context) -> StarResponse:
        if self.route.handler is None: raise TypeError

        #parse requirements
        await self.parseArguments(ctx, req)

        #TODO: path params, files

        #run before hooks
        for hook in self.route._beforeHooks:
            res: HandlerResponse = await self.runHandler(hook, ctx, "beforeHook")
            if res is not None: #exit prematurely if before hook cancels request (sends response)
                res = self.createReply(res)

                self.logRequest(ctx, req, res)
                return res

        #run hook
        res = await self.runHandler(self.route.handler, ctx, "endpointExec")

        #run after hooks
        for hook in self.route._afterHooks:
            await self.runHandler(hook, ctx, "afterHook")

        #send response

        res = self.createReply((None, 204) if res is None else res)

        self.logRequest(ctx, req, res)
        return res    

    @staticmethod
    def logRequest(ctx: Context, req: StarRequest, res: StarResponse) -> None:
        #escape control characters, so a request can't write terminal codes into the logs
        path: str = CONTROL_CHARS.sub(lambda m: f"\\x{ord(m[0]):02x}", ctx.url.path)
        msg: str = f"{req.method.upper()} ({res.status_code}) -> {path}"

        if isServerError(res.status_code): ctx.logger.error(msg)
        elif isClientError(res.status_code): ctx.logger.warn(msg)
        else: ctx.logger.info(msg)

    def createReply(self, res: HandlerResponse) -> StarResponse:
        status: int | None = None
        if isinstance(res, tuple):
            res, status = res
            if status not in STATUS_CODES: raise ValueError("Status code is not valid")
            if not isinstance(res, (StarResponse, Reply, Error, str, int, float, dict, list, type(None))):
                raise TypeError("Reply content type is not supported")

        reply: StarResponse
        if isinstance(res, StarResponse): reply = res
        elif isinstance(res, Reply): reply = res()
        elif isinstance(res, Error): reply = res.toReply()()
        elif isinstance(res, (dict, list)): reply = JSONResponse(res)
        else: reply = Reply.PlainText("" if res is None else str(res))()

        if status is not None: reply.status_code = status
        if reply.status_code in BODILESS_STATUS_CODES: return self.dropBody(reply)
        return reply

    @staticmethod
    def dropBody(res: StarResponse) -> StarResponse:
        """Returns the same response without a body, keeping its other headers and cookies."""
        empty = StarResponse(status_code=res.status_code, background=res.background)
        empty.raw_headers = [
            (key, value) for key, value in res.raw_headers
            if key.lower() not in (b"content-length", b"content-type")
        ]
        return empty

    @staticmethod
    def httpExceptionReply(err: HTTPException) -> StarResponse:
        res: StarResponse = Reply.JSON(
            error = err.detail or getMessage(err.status_code),
            details = {}
        ).SetStatus(err.status_code)()

        res.headers.update(err.headers or {}) #e.g. Allow for 405
        if res.status_code in BODILESS_STATUS_CODES: return EndpointHandler.dropBody(res)
        return res

    async def parseArguments(self, ctx: Context, req: StarRequest) -> None:
        """Fills ctx with the request data, coerced and validated against the route's requirements."""
        #raw values, available even if the route doesn't declare requirements
        ctx.params = dict(req.path_params)
        ctx.query = dict(req.query_params)
        ctx.headers = dict(req.headers)
        ctx.cookies = dict(req.cookies)

        reqs = self.route.requirements
        if not reqs: return

        #body goes last, so a request with bad headers is rejected without reading it
        if reqs.headers is not None:
            ctx.headers = self.parseNamed("headers", reqs.headers, ctx.headers, ignoreCase=True)

        if reqs.cookies is not None:
            ctx.cookies = self.parseNamed("cookies", reqs.cookies, ctx.cookies)

        if reqs.params is not None:
            params: Any = ctx.params
            if isinstance(reqs.params, Nested): params = coerceFields(reqs.params, params)
            self.check("params", reqs.params, params)
            ctx.params = params

        if reqs.query is not None:
            rule = reqs.query.inner if isinstance(reqs.query, Optional) else reqs.query
            query: Any = req.url.query #non-dict requirements validate the whole query string
            if isinstance(rule, Nested): query = coerceFields(rule, ctx.query, req.query_params.getlist)
            self.check("query", reqs.query, query)
            ctx.query = query

        if reqs.body is not None:
            raw: bytes = await req.body()
            try: body = coerceBody(reqs.body, raw)
            except (ValueError, RecursionError) as err: #invalid JSON or UTF-8
                if self.server.config.debug: ctx.logger.exception(str(err), exc=err)
                raise FailedRequirements("body", ValidationResult.fail("$", "Got empty or malformed body content")) from err

            self.check("body", reqs.body, body)
            ctx.body = body

    @staticmethod
    def check(field: RequirementField, requirement: Requirement, value: Any) -> None:
        result = requirement.validate(value)
        if not result.valid: raise FailedRequirements(field, result)

    def parseNamed(self,
        field: RequirementField,
        requirement: Requirement,
        values: dict[str, Any],
        ignoreCase: bool = False
    ) -> dict[str, Any]:
        """Validates headers or cookies.

        Clients always send ones the route didn't ask for, so those don't count as extra fields.
        """
        if not isinstance(requirement, Nested):
            self.check(field, requirement, values)
            return values

        keys = {name: name.lower() if ignoreCase else name for name in requirement.fields}
        declared = coerceFields(requirement, {name: values[key] for name, key in keys.items() if key in values})

        self.check(field, requirement, declared)
        return {**values, **{keys[name]: value for name, value in declared.items()}}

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

        except HTTPException as err:
            return self.httpExceptionReply(err)

        except Exception as err:
            ctx.logger.exception(f"Failed to run {phase} for {str(self.route)}", exc=err)
            return self.send500Error(err, ctx, log=False) #processRequest logs the response

    def send500Error(self, exc: Exception, ctx: Context, log: bool = True) -> StarResponse:
        res: StarResponse = Reply.JSON(
            error = "Internal Server Error",
            details = {
                "exception": str(exc) if self.server.config.debug else None
            }
        ).SetStatus(500)()

        if log: self.logRequest(ctx, ctx.request, res)
        return res

    def sendGenericError(self, status_code: int, ctx: Context, details: dict[str, Any] | None = None, log: bool = True) -> StarResponse:
        res: StarResponse = Reply.JSON(
            error = getMessage(status_code),
            details = details or {}
        ).SetStatus(status_code)()

        if log: self.logRequest(ctx, ctx.request, res)
        return res