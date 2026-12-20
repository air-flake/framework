from __future__ import annotations
from typing import TYPE_CHECKING, Any
if TYPE_CHECKING:
    from . import WebPanel

from .ext import randomStr
from .models import Tab, Page, PageScreen
from .models.elements import InteractableElement

from collections.abc import Callable
from starlette.websockets import WebSocket, WebSocketDisconnect
from starlette.datastructures import Address

from ..logging import LogGroup

import json
import time

AUTH_ATTEMPT_COOLDOWN: int = 3

def getClientData(client: Address | None) -> tuple[str | None, int | None]:
    host: str | None = client.host if client else None
    port: int | None = client.port if client else None
    return host, port

class WebSocketBridge:
    def __init__(self, panel: WebPanel):
        self.panel: WebPanel = panel
        self.blacklistedHosts: dict[str, float] = {}

    async def handler(self, ws: WebSocket):
        h: Handler = Handler(ws, self.panel)
        #verify blacklist status
        
        if h.host in self.blacklistedHosts.keys():
            until: float = self.blacklistedHosts[h.host]
            if until > time.time():
                await self.close(ws, 1008)
                h.logger.warn(f"Blacklisted host '{h.host}' attempted to reconnect", metadata={"blockUntil": until})
                return
        
        #connect
        try:
            await h.onConnect()

        except BridgeError as e:
            h.logger.error(e.message, metadata=e.metadata)
            await self.close(ws, 1011)

        except BridgeAuthenticationFailure as e:
            h.logger.error(f"Blacklisted {e.host} for {e.blockUntil-time.time():.1f} seconds, because of '{e.reason}'", metadata={
                "blockUntil": e.blockUntil
            })
            self.blacklistedHosts[e.host] = e.blockUntil

        except WebSocketDisconnect:
            h.logger.info(f"DISCONN / {h.address}")

        except Exception as e:
            h.logger.exception(f"Handler failure: {e}", exc=e)
            await self.close(ws, 1011)

    async def close(self, ws, code: int = 1000):
        try:
            await ws.close(code)
        except Exception as e:
            self.panel.logger.warn(f"Unable to close connection: {e}")
            

class Handler:
    def __init__(self, ws: WebSocket, panel: WebPanel) -> None:
        self.ws: WebSocket = ws
        self.panel: WebPanel = panel
        
        host, port = getClientData(self.ws.client)
        self.address: str = f"{host}:{port}"
        self.host: str = f"{host}"

        self.logger: LogGroup = self.panel.logger.group(f"af.panel.wsb-{randomStr(12)}", metadata={
            "client": {
                "ip": self.host,
                "port": port,
            }
        })

        self.authed: bool = False
        self.authAttempts: int = 3
        self.authLastAttempt: float = 0

        self.__endpoints: dict[str, Callable] = {
            "login": self.p_login,

            "tabs": self.p_tabs,
            "getpage": self.p_getpage,
            "interact": self.p_interact,
        }

        self.__lastRender: PageScreen | None = None

    async def onConnect(self) -> None:
        await self.ws.accept()
        self.logger.info(f"CONN / {self.address}")

        async for rawPacket in self.ws.iter_text():
            try: packet: dict = json.loads(rawPacket)
            except:
                raise BridgeError("Unable to decode packet", metadata={ "content": rawPacket })

            packetId: str = packet.get("id", "")
            if packetId not in self.__endpoints.keys():
                raise BridgeError(f"Unknown packet ID", metadata={ "packetId": packetId })

            if packetId != "login" and not self.authed:
                raise BridgeAuthenticationFailure(
                    self.host,
                    blockUntil = time.time()+60,
                    reason = f"Attempted to access unauthorized reason"
                )

            endpoint: Callable = self.__endpoints[packetId]
            await endpoint(packet)
        else:
            raise WebSocketDisconnect

    # helpers
    async def sendPacket(self, _id: str, **kw):
        await self.ws.send_json({
            "id": _id,
            **kw,
        })

    async def sendErrorPacket(self, content: str):
        await self.ws.send_json({
            "id": "error", "content": content
        })

    #packet handlers-------------
    async def p_interact(self, p: dict):
        interactionId: str = p["interaction"]
        tabId: str = p["tab"]
        value: str | None = p.get("value")

        if self.__lastRender is None:
            return await self.sendErrorPacket("No page rendered")

        for el in self.__lastRender.walk():
            if isinstance(el, InteractableElement) and el._hash == interactionId:
                el.runInteraction(value)
                return await self.p_getpage({"tabId": tabId})

        await self.sendErrorPacket("Interaction not found")

    async def p_getpage(self, p: dict):
        if "tabId" not in p.keys(): raise BridgeError("Invalid packet structure")

        tabId: str = p["tabId"]

        for t in self.panel._tabs:
            if t._id == tabId:
                screen: PageScreen = PageScreen()
                t.renderer.onRender(screen)

                await self.sendPacket("getpage",
                    content = screen._serialize()                      
                )

                for pushNotif in t.renderer.notifs:
                    await self.sendPacket("toast",
                        title = t.pl.myManifest().getDisplayName(),
                        description = pushNotif.content
                    )
                t.renderer.notifs.clear()

                self.__lastRender = screen
                return

    async def p_tabs(self, p: dict):
        await self.sendPacket("tabs",
            tabs = [
                {"id": t._id, "name": t.label, "plugin": t.pl.myManifest().getDisplayName()} for t in self.panel._tabs
            ]
        )

    async def p_login(self, p: dict):
        username: str = p["username"]
        password: str = p["password"]

        if time.time() - self.authLastAttempt <= AUTH_ATTEMPT_COOLDOWN:
            await self.sendPacket("loginBlock", seconds=60)
            raise BridgeAuthenticationFailure(
                self.host,
                blockUntil = time.time() + 60,
                reason = "Attempted too soon"
            )

        if username == "admin" and password == "admin": #TODO: implement actual auth
            self.authed = True
            self.logger.info(f"Authenticated client")
            await self.sendPacket("login")
        else:
            self.authAttempts -= 1
            self.authLastAttempt = time.time()
            self.logger.warn(f"Client attempted login ({self.authAttempts}/3 retries remaining)")

            await self.sendErrorPacket("Failed to authenticate")
            await self.sendPacket("loginBlock", seconds=3)

            if self.authAttempts <= 0:
                await self.sendPacket("loginBlock", seconds=300)
                raise BridgeAuthenticationFailure(
                    self.host,
                    blockUntil = time.time() + 300,
                    reason = "Attempts exceeded"
                )
            

class BridgeAuthenticationFailure(Exception):
    def __init__(self, host: str, blockUntil: float, reason: str) -> None:
        self.host: str = host
        self.blockUntil: float = blockUntil
        self.reason: str = reason

class BridgeError(Exception):
    def __init__(self, message: str, metadata: dict[str, Any]  | None = None, *args: object) -> None:
        self.message: str = message
        self.metadata: dict[str, Any] | None = metadata

        super().__init__(*args)
