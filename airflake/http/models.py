from typing import Callable, Any

from starlette.routing import Route

from ..validation import Requirement, TypeOf, Nested, coerce_requirement

HandlerType = Callable[..., Any]


class FlakeRoute:
    def __init__(self, pathname: str | None = None, handler: HandlerType | None = None, methods: set[str] | None = None):
        self.pathname: str | None = pathname
        self.methods: set[str] | None = methods
        self.handler: HandlerType | None = handler

        self._beforeHooks: set[HandlerType] = set()
        self._afterHooks: set[HandlerType] = set()

        self.requirements: RouteRequirements | None = None
        self.endpoint: Route | None = None

    def __str__(self):
        return f"FlakeRoute('{self.pathname}', handler={self.handler}, methods={self.methods})"

    def isValid(self):
        return \
            isinstance(self.pathname, str) \
                and isinstance(self.methods, (set, list)) \
                and len(self.methods) > 0 \
                and self.handler

    def hookBefore(self, fn: HandlerType) -> None: self._beforeHooks.add(fn)
    def unhookBefore(self, fn: HandlerType) -> None: self._beforeHooks.remove(fn)

    def hookAfter(self, fn: HandlerType) -> None: self._afterHooks.add(fn)
    def unhookAfter(self, fn: HandlerType) -> None: self._afterHooks.remove(fn)

class File:
    def __init__(self, max_size: int, mime_type: str):
        self.max_size = max_size
        self.mime_type = mime_type

RequirementType = dict[str, type | Requirement] | type | Requirement | None
class RouteRequirements:
    def __init__(
        self,
        params: RequirementType = None,
        query: RequirementType = None,
        headers: RequirementType = None,
        body: RequirementType = None,
        cookies: RequirementType = None,
        files: dict[str, File] | None = None
    ):
        self.params: Requirement | None = self.convertArg(params)
        self.query: Requirement | None = self.convertArg(query)
        self.headers: Requirement | None = self.convertArg(headers)
        self.body: Requirement | None = self.convertArg(body)
        self.cookies: Requirement | None = self.convertArg(cookies)

        self.files: dict[str, File] = files or {}

    def convertArg(self, arg: RequirementType) -> Requirement | None:
        if arg is None: return None
        return coerce_requirement(arg)