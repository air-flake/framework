import os
import re
import sys
import asyncio
import uvicorn
import importlib.util
import socket

from typing import Callable
from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.routing import Route, WebSocketRoute
from starlette.requests import Request as StarRequest
from starlette.exceptions import HTTPException

from dataclasses import dataclass

from ..plugins.manager import PluginManager
from ..plugins import Plugin, Manifest, Dependency

from .models import FlakeRoute, HandlerType
from .decorator import EndpointDecorator
from .endpoint import EndpointHandler

from .serializer import Reply, Error, isServerError
from .context import Context
from .ext.device import Browser, Device
from .ext.util import randomStr

SRC_DIR: str = "http"
HTTP: EndpointDecorator

@dataclass
class _HTTPServerSettings:
    host: str = "127.0.0.1"
    port: int = 5000
    debug: bool = True

    realIpHeader: str = ""
    maxBodySize: int = 10 * 1024 * 1024 #in bytes, 0 = unlimited

class _UvicornServer(uvicorn.Server):
    """Reports the start only once the port is bound, uvicorn runs the lifespan before that."""

    def __init__(self, config: uvicorn.Config, onStarted: Callable[[], None]) -> None:
        super().__init__(config)
        self._onStarted = onStarted

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if self.started: self._onStarted()

class _HTTPServer(Plugin):
    def __init__(self, plugman: PluginManager) -> None:
        super().__init__(plugman)

        self.config: _HTTPServerSettings = self.plugman.settings.load_plugin_config(
            "af.http", _HTTPServerSettings
        )

                        #handler: FlakeRoute
        self.routes: dict[HandlerType, FlakeRoute] = {}
        self.starletteRoutes: list[Route] = []

                        #relPath: routes defined in modules imported by that file
        self._helperRoutes: dict[str, list[FlakeRoute]] = {}

    def myManifest(self) -> Manifest:
        return Manifest("af.http").version(1, 0, 0) \
            .displayName("HTTP") \
            .dependencies(
                Dependency("af.wcp"),
            ) \
            .sourceDir(SRC_DIR)

    def _walk(self, dir_path: str, subtract: str = "") -> list[tuple[str, str]]:
        subtract = subtract.replace("\\", "/")
        tree = []
        entries = os.listdir(dir_path)
        
        for file in entries:
            absPath: str = os.path.join(dir_path, file).replace("\\", "/")
            relPath: str = absPath.replace(subtract, "")

            if os.path.isdir(absPath):
                tree += self._walk(absPath, subtract)
                continue
            tree.append((absPath, relPath))

        return tree

    @staticmethod
    def _moduleName(relPath: str) -> str:
        #prefixed, so a route file can't be mistaken for another module (http/json.py -> json)
        return f"airflake_http_routes/{os.path.splitext(relPath)[0]}"

    def _importSourceFile(self, path: str, relPath: str):
        name: str = self._moduleName(relPath)

        root: str = self.plugman.paths.root.as_posix()
        added = False
        if root not in sys.path:
            sys.path.insert(0, root)
            added = True

        try:
            spec = importlib.util.spec_from_file_location(name, path)
            if spec is None or spec.loader is None: raise ImportError("Failed to get module spec")

            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module #dataclasses, pickle, etc. look the module up here
            try: spec.loader.exec_module(module)
            except BaseException:
                sys.modules.pop(name, None)
                raise
            return module
        finally:
            if added and root in sys.path:
                sys.path.remove(root)

    def _restoreHelperRoutes(self, relPath: str) -> None:
        """Python runs an imported module only once, so on a plugin restart its decorators don't run again."""
        for old in self._helperRoutes.get(relPath, []):
            if old.handler is None: continue
            module = sys.modules.get(old.source["__name__"])
            if module is None or vars(module) is not old.source: continue #will be imported again

            route = FlakeRoute(old.pathname, old.handler, set(old.methods or ()))
            route.requirements = old.requirements
            route.source = old.source

            #hooks from the route file itself get registered again
            route._beforeHooks = [h for h in old._beforeHooks if h.__module__ != self._moduleName(relPath)]
            route._afterHooks = [h for h in old._afterHooks if h.__module__ != self._moduleName(relPath)]
            HTTP._routes[old.handler] = route

    def _registerRoute(self, r: FlakeRoute) -> None:
        if not r.isValid():
            self.logger.warn(f"{str(r)} is not a reachable endpoint, since it is missing pathname, methods or handler")
            return

        self.logger.debug(f"Registering '{r.pathname}', route={str(r)}")
        endpoint: Route = Route(
            path = str(r.pathname),
            methods = r.methods,
            endpoint = EndpointHandler(r, self).onRequest
        )

        #parameter names don't matter for matching, /{a:int} and /{b:int} are the same path
        shape = re.sub(r"{\w+", "{", endpoint.path)
        for other in self.starletteRoutes:
            shadowed = {m.upper() for m in r.methods or ()} & (other.methods or set())
            if shadowed and re.sub(r"{\w+", "{", other.path) == shape:
                self.logger.warn(f"{', '.join(sorted(shadowed))} '{endpoint.path}' is already registered as '{other.path}', {str(r)} won't receive those requests")

        self.starletteRoutes.append(endpoint)

    @asynccontextmanager
    async def lifespan(self, app):
        self.logger.info(f"Started HTTP Server on {self.config.host}:{self.config.port}")
        yield
        if self.server.started: self.logger.info("HTTP Server stopped")

    async def _serve(self) -> None:
        #uvicorn calls sys.exit() if it can't start, which would take the other plugins down too
        try: await self.server.serve()
        except SystemExit:
            self.logger.error(f"Failed to start HTTP Server on {self.config.host}:{self.config.port}, is the port already in use?")

    def onInstall(self) -> None:
        self.config = self.plugman.settings.ensure_plugin_config(
            "af.http", _HTTPServerSettings()
        )

    async def onStart(self) -> None:
        global HTTP

        srcDir: str = self.plugman.path(SRC_DIR)
        if not os.path.isdir(srcDir):
            raise NotADirectoryError(f"No source directory for http routes exists")

        for absPath, relPath in self._walk(srcDir, subtract=f"{srcDir}/"):
            if not absPath.endswith(".py"): continue

            HTTP = EndpointDecorator(relPath, self)
            self._restoreHelperRoutes(relPath)
            self._importSourceFile(absPath, relPath)
            self.logger.debug(f"Imported '{relPath}'")

            self._helperRoutes[relPath] = [
                r for r in HTTP._routes.values()
                if r.source and r.source["__name__"] != self._moduleName(relPath)
            ]

            for r in HTTP._routes.values(): self._registerRoute(r)

    def onReady(self) -> None:
        self.app: Starlette = Starlette(
            routes = self.starletteRoutes,
            lifespan = self.lifespan,
            exception_handlers={
                HTTPException: self.handleError
            }
        )

        config = uvicorn.Config(self.app, self.config.host, self.config.port, log_config=None, server_header=False)
        self.server: uvicorn.Server = uvicorn.Server(config)
        self.serverTask = asyncio.create_task(self._serve())
    
    async def onExit(self) -> None:
        if hasattr(self, "server"):
            self.server.should_exit = True
            await self.serverTask

        self.routes = {}
        self.starletteRoutes = []

    async def handleError(self, req: StarRequest, err: Exception):
        if not isinstance(err, HTTPException): raise err

        ctx: Context = Context(self, req)
        ctx.logger = self.logger.group(f"{req.method}-{randomStr(32)}",
            metadata = {
                "url": str(ctx.url),
                "client": ctx.client.toDict(),
            })

        res = EndpointHandler.httpExceptionReply(err)

        if isServerError(err.status_code): ctx.logger.exception(str(err), exc=err)
        EndpointHandler.logRequest( ctx, req, res )

        EndpointHandler.setServerBrand(res)
        return res

__all__ = [
    "HTTP",
    "Reply",
    "Error",
    "Context",
    "Browser",
    "Device"
]