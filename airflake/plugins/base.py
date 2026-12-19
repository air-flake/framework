from __future__ import annotations
from typing import TYPE_CHECKING, Coroutine, Any
if TYPE_CHECKING:
    from airflake.logging import Logger
    from .manager import PluginManager

from abc import ABC, abstractmethod
from enum import IntEnum
from collections.abc import Awaitable

from .manifest import Manifest

class CycleState(IntEnum):
    INACTIVE = 0
    STARTING = 1
    ACTIVE = 2
    STOPPING = -1

class Plugin(ABC):
    def __init__(self, plugman: PluginManager) -> None:
        self.plugman: PluginManager = plugman
        self.logger: Logger = plugman.logger
        self.state: int = CycleState.INACTIVE.value

    @abstractmethod
    def myManifest(self) -> Manifest:
        pass

    @abstractmethod
    def onInstall(self) -> Awaitable[None] | None:
        """
        **Called in the installation/repair phase, usually from CLI input.**\n
        Use for creating configuration files and creating directories,
        """
        pass

    @abstractmethod
    def onStart(self) -> Awaitable[None] | None:
        """
        **Called in the starting phase, before the plugins are ready to initialize.**\n
        Use for hooking in dependencies or preparing connections.
        """
        pass

    @abstractmethod
    def onReady(self) -> Awaitable[None] | None:
        """
        **Called after all plugins are initialized.**\n
        Use for opening ports, connections, starting threads or similar.
        """
        pass

    @abstractmethod
    def onExit(self) -> Awaitable[None] | None:
        """
        **Called when the app is exiting**
        Use for closing connections, stopping threads, etc.
        """
        pass

