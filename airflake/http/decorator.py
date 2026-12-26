from __future__ import annotations
import sys
from typing import TYPE_CHECKING, Any
if TYPE_CHECKING:
    from . import _HTTPServer

from ..validation import Requirement

from .models import (
    FlakeRoute,
    HandlerType,
    File as FileType,
    RouteRequirements
)
from .exceptions import UnknownMethod, EndpointAlreadyExists, PrematureHookRegister

VALID_METHODS = frozenset({"get", "query", "head", "post", "put", "delete", "options", "trace", "patch"})


class EndpointDecorator:    
    def __init__(self, fileloc: str, server: _HTTPServer) -> None:
        self._fileloc: str = fileloc.replace(".py", "")
        self._server: _HTTPServer = server

        self._routes: dict[HandlerType, FlakeRoute] = {}

    def _pathname(self, func, name: str | None) -> str:
        return f"/{self._fileloc}/{name if name is not None else func.__name__}"

    #CREATING ROUTES---------
    def _register(self, methods: set[str], name: str | None, *, merge: bool):
        unknown = methods - VALID_METHODS
        if unknown:
            raise UnknownMethod(unknown)

        source: dict[str, Any] = sys._getframe(2).f_globals #the module using @HTTP.GET, .POST, etc.

        def decorator(func: HandlerType) -> HandlerType:
            route = self._routes.get(func)
            if route is None:
                route = self._routes[func] = FlakeRoute(
                    pathname=self._pathname(func, name),
                    methods=set(methods),
                    handler=func,
                )
                route.source = source
                return func

            if route.isValid() and not merge:
                raise EndpointAlreadyExists(f"A valid endpoint already exists for '{str(route)}'", func)

            #stacked decorators add methods to the same route, a route can't have two pathnames though
            if route.pathname is None or name is not None:
                pathname = self._pathname(func, name)
                if route.pathname not in (None, pathname):
                    raise EndpointAlreadyExists(f"Can't also register '{pathname}', a valid endpoint already exists for '{str(route)}'", func)
                route.pathname = pathname

            route.handler = func
            route.source = source
            route.methods = (route.methods or set()) | methods

            return func
        return decorator

    def Endpoint(self, methods: list[str], name: str | None = None):
        return self._register({m.lower() for m in methods}, name, merge=False)

    def GET(self, name: str | None = None):    return self._register({"get"}, name, merge=True)
    def POST(self, name: str | None = None):   return self._register({"post"}, name, merge=True)
    def PUT(self, name: str | None = None):    return self._register({"put"}, name, merge=True)
    def PATCH(self, name: str | None = None):  return self._register({"patch"}, name, merge=True)
    def DELETE(self, name: str | None = None): return self._register({"delete"}, name, merge=True)

    #HOOK ATTACHMENTS------------------
    def Before(self, handler: HandlerType):
        def decorator(hook: HandlerType) -> HandlerType:
            route: FlakeRoute | None = self._routes.get(handler)
            if route is None: raise PrematureHookRegister(handler, hook)

            route.hookBefore(hook)
            return hook
        return decorator
    
    def After(self, handler: HandlerType):
        def decorator(hook: HandlerType) -> HandlerType:
            route: FlakeRoute | None = self._routes.get(handler)
            if route is None: raise PrematureHookRegister(handler, hook)

            route.hookAfter(hook)
            return hook
        return decorator

    #REQUIREMENTS------------------
    def Require(self,
        params: dict[str, type | Requirement] | Requirement | None = None,
        query: dict[str, type[str] | Requirement] | Requirement | None = None,
        headers: dict[str, type | Requirement] | type | Requirement | None = None,
        body: dict[str, type | Requirement] | type | Requirement | None = None,
        cookies: dict[str, type | Requirement] | type | Requirement | None = None,
        files: dict[str, FileType] | None = None
    ):
        def decorator(func: HandlerType) -> HandlerType:
            reqs: RouteRequirements = RouteRequirements( params, query, headers, body, cookies, files )
            # if not reqs.isValid(): raise TypeError(f"Type check for requirements failed")

            route: FlakeRoute | None = self._routes.get(func)
            if route is None:
                route = FlakeRoute(handler=func)
                self._routes[func] = route

            route.requirements = reqs

            return func
        return decorator