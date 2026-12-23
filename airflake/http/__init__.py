from ..plugins.manager import PluginManager
from ..plugins import Plugin, Manifest, Dependency

from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.routing import Route, WebSocketRoute

from dataclasses import dataclass

from .models import RouteData
import os

SRC_DIR:str = "http"

@dataclass
class HTTPServerSettings:
    """
    Web panel configuration, stored as the `af.wcp` plugin config.

    Attributes:
        host: Address the panel's HTTP/WebSocket server binds to.
        port: Port the panel is served on.
    """
    host: str = "127.0.0.1"
    port: int = 5000

class HTTPServer(Plugin):
    def __init__(self, plugman: PluginManager) -> None:
        super().__init__(plugman)

        self.config: HTTPServerSettings = self.plugman.settings.load_plugin_config(
            "af.http", HTTPServerSettings
        )

        self.routes: list[RouteData] = []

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

    @asynccontextmanager
    async def lifespan(self, app):
        self.logger.info(f"Started HTTP Server on {self.config.host}:{self.config.port}")

    def onInstall(self) -> None:
        self.config = self.plugman.settings.ensure_plugin_config(
            "af.http", HTTPServerSettings()
        )

    async def onStart(self) -> None:
        srcDir: str = self.plugman.path(SRC_DIR)
        if not os.path.isdir(srcDir):
            raise NotADirectoryError(f"No source directory for http routes exists")

        for absPath, relPath in self._walk(srcDir, subtract=f"{srcDir}/"):
            self.logger.info(f"{absPath}, {relPath}")

    def onReady(self) -> None:
        self.app: Starlette = Starlette(
            routes = [],
            lifespan = self.lifespan
        )

    def onExit(self) -> None:
        return