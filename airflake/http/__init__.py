import os
import sys
import asyncio
import uvicorn
import importlib.util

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

from .serializer import Reply, Error, getMessage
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

class _HTTPServer(Plugin):
    def __init__(self, plugman: PluginManager) -> None:
        super().__init__(plugman)

        self.config: _HTTPServerSettings = self.plugman.settings.load_plugin_config(
            "af.http", _HTTPServerSettings
        )

                        #handler: FlakeRoute
        self.routes: dict[HandlerType, FlakeRoute] = {}
        self.starletteRoutes: list[Route] = []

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

    def _importSourceFile(self, path: str):
        name: str = os.path.splitext(os.path.basename(path))[0]

        root: str = self.plugman.paths.root.as_posix()
        added = False
        if root not in sys.path:
            sys.path.insert(0, root)
            added = True

        try:
            spec = importlib.util.spec_from_file_location(name, path)
            if spec is None or spec.loader is None: raise ImportError("Failed to get module spec")

            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
        finally:
            if added and root in sys.path:
                sys.path.remove(root)

    @asynccontextmanager
    async def lifespan(self, app):
        self.logger.info(f"Started HTTP Server on {self.config.host}:{self.config.port}")
        yield
        self.logger.info("HTTP Server stopped")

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
            self._importSourceFile(absPath)
            self.logger.debug(f"Imported '{relPath}'")

            for r in HTTP._routes.values():
                if not r.isValid(): self.logger.warn(f"{str(r)} is not a reachable endpoint, since it is missing pathname, methods or handler")

                self.logger.debug(f"Registering '{r.pathname}', route={str(r)}")
                endpoint: Route = Route(
                    path = str(r.pathname),
                    methods = r.methods, #method checking is inside onRequest
                    endpoint = EndpointHandler(r, self).onRequest
                )

                self.starletteRoutes.append(endpoint)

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
        self.serverTask = asyncio.create_task(self.server.serve())
    
    async def onExit(self) -> None:
        if hasattr(self, "server"):
            self.server.should_exit = True
            await self.serverTask

        self.routes = {}
        self.starletteRoutes = []

    async def handleError(self, req: StarRequest, err: HTTPException):
        ctx: Context = Context(self, req)
        ctx.logger = self.logger.group(f"{req.method}-{randomStr(32)}",
            metadata = {
                "url": str(ctx.url),
                "client": ctx.client.toDict(),
            })

        res = Reply.JSON(error=getMessage(err.status_code), details={}).SetStatus(err.status_code)()

        ctx.logger.exception(str(err), exc=err)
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