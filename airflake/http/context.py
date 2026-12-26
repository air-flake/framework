from __future__ import annotations
from typing import TYPE_CHECKING, Any
if TYPE_CHECKING:
    from . import _HTTPServer

from starlette.requests import Request
from starlette.datastructures import URL, UploadFile
from datetime import datetime

from ..logging import LogGroup

from .ext.device import (
    Device as DEVICE,
    Browser as BROWSER,
    get_device, get_browser
)

class Client:
    def __init__(self,
        server: _HTTPServer,
        request: Request
    ):
        host: str | None = request.client.host if request.client is not None else None
        self.ip: str | None = host
        self.proxyIp: str | None = None
        
        if server.config.realIpHeader: #load proxy data
            self.ip = request.headers.get(server.config.realIpHeader, host)
            if self.ip != host: self.proxyIp = host

        agent: str | None = request.headers.get("user-agent")
        self.device: DEVICE | None = get_device(agent) if agent else None
        self.browser: BROWSER | None = get_browser(agent) if agent else None

    def toDict(self) -> dict[str, str | None]:
        return {
            "ip": self.ip,
            "proxyIp": self.proxyIp,
            "device": self.device,
            "browser": self.browser
        }


class Context:
    Device = DEVICE
    Browser = BROWSER

    def __init__(self,
        server: _HTTPServer,
        request: Request,
    ):  
        #attrs
        self.logger: LogGroup
        self.request: Request = request

        #request info    
        self.client: Client = Client(server, request)
        self.url: URL = request.url
        self.receivedAt: datetime = datetime.now()

        #request content
        self.params: dict[str, Any] = {}
        self.query: dict[str, Any] = {}
        self.headers: dict[str, Any] = {}
        self.cookies: dict[str, Any] = {}
        self.body: Any = None
        self.files: list[UploadFile] | None = None

__all__ = [
    "Context",
    "Client",
    "Device",
    "Browser"
]