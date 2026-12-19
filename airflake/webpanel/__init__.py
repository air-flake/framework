from airflake.plugins.manager import PluginManager

from ..plugins import Plugin, Manifest
from .bridge import ws_bridge

from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route, WebSocketRoute

from dataclasses import dataclass, field

@dataclass
class WebPanelSettings:
    port: int = 0

class WebPanel(Plugin):
    def __init__(self, plugman: PluginManager) -> None:
        super().__init__(plugman)
        self.config: WebPanelSettings = self.plugman.settings.load_plugin_config(
            "af.panel", WebPanelSettings
        )

    def myManifest(self) -> Manifest:
        return Manifest("webpanel").version(1, 0, 0) \
            .displayName("Web Control Panel") \

    @asynccontextmanager
    async def lifecycle(self, app):
        print("app listening on: port")
        yield

    async def onInstall(self) -> None:
        self.config = self.plugman.settings.ensure_plugin_config(
            "af.panel", WebPanelSettings()
        )

    async def onStart(self) -> None:
        self.app: Starlette = Starlette(
            debug = True,
            routes = [
                # Route("/"),
                WebSocketRoute("/ws", ws_bridge)
            ]
        )

    async def onReady(self) -> None:
        pass

    async def onExit(self) -> None:
        pass