from airflake.plugins.manager import PluginManager

from ..plugins import Plugin, Manifest
from ..secrets import SecretProvider

from .bridge import WebSocketBridge
from .index import serve_panel
from .models import (
    Tab,
    Page,
    PageScreen,

    Text,
    Button,

    TextColor,
    BackgroundColor,
    Preset,
    TextSize,
    TextStyle
)

from contextlib import asynccontextmanager
from starlette.applications import Starlette
from starlette.routing import Route, WebSocketRoute

import asyncio
import uvicorn
from dataclasses import dataclass, field

from .builtin.overview import Overview
from .builtin.plugins import Plugins

@dataclass
class WebPanelSettings:
    """
    Web panel configuration, stored as the `af.wcp` plugin config.

    Attributes:
        host: Address the panel's HTTP/WebSocket server binds to.
        port: Port the panel is served on.
    """
    host: str = "127.0.0.1"
    port: int = 9090

class WebPanelSecrets(SecretProvider):
    def __init__(self) -> None:
        super().__init__()

class WebPanel(Plugin):
    """
    The Web Control Panel plugin (`af.wcp`).

    Serves a browser UI where other plugins can show their own tabs. To add a
    tab, depend on `af.wcp`, then register a `Tab` once the plugin has started:

        def onStart(self) -> None:
            self.wcp: WebPanel = self.plugman.get_plugin("af.wcp")
            self.wcp.registerTab(Tab(self, "Counter", CounterPage))
    """
    def __init__(self, plugman: PluginManager) -> None:
        super().__init__(plugman)
        self.config: WebPanelSettings = self.plugman.settings.load_plugin_config(
            "af.wcp", WebPanelSettings
        )

        self._tabs: list[Tab] = []

    def myManifest(self) -> Manifest:
        return Manifest("af.wcp").version(1, 0, 0) \
            .displayName("AirFlake Panel") \

    @asynccontextmanager
    async def lifespan(self, app):
        self.logger.info(f"Started WCP on {self.config.host}:{self.config.port}")
        yield
        self.logger.info("WCP exited")

    async def onInstall(self) -> None:
        self.config = self.plugman.settings.ensure_plugin_config(
            "af.wcp", WebPanelSettings()
        )

    async def onStart(self) -> None:
        # self.logger.info("started plugin")
        self.app: Starlette = Starlette(
            # debug = True,
            routes = [
                Route("/", serve_panel),
                WebSocketRoute("/ws", WebSocketBridge(self).handler),
            ],
            lifespan=self.lifespan
        )

        if not self._tabs:
            self.registerTab(Tab(self, "Overview", Overview))
            self.registerTab(Tab(self, "Plugins", Plugins))        

    async def onReady(self) -> None:
        config = uvicorn.Config(self.app, self.config.host, self.config.port, log_config=None)
        
        self.server: uvicorn.Server = uvicorn.Server(config)
        self.serverTask = asyncio.create_task(self.server.serve())

    async def onExit(self) -> None:
        if hasattr(self, "server"):
            self.server.should_exit = True
            await self.serverTask

    #public api
    def registerTab(self, tab: Tab):
        """
        Adds a tab to the panel's sidebar. Tabs appear in registration order.

        Args:
            tab: The tab to show.
        """
        for i, t in enumerate(self._tabs):
            if t.pl is tab.pl and t.label == tab.label:
                self._tabs[i] = tab
                break
        else:
            self._tabs.append(tab)


__all__ = [
    "WebPanel",

    "Tab",
    "Page",
    "PageScreen",

    "Text",
    "Button",

    "TextColor",
    "BackgroundColor",
    "Preset",
    "TextSize",
    "TextStyle"
]