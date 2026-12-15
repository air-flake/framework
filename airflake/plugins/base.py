from abc import ABC, abstractmethod

from __future__ import annotations
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from .manager import PluginManager
#brah

from .manifest import Manifest


class Plugin(ABC):
    def __init__(self, manager: PluginManager) -> None:
        self.manager: PluginManager = manager

    @abstractmethod
    def myManifest(self) -> Manifest:
        pass

    @abstractmethod
    def onInstall(self) -> None:
        """
        **Called in the installation/repair phase, usually from CLI input.**\n
        Use for creating configuration files and creating directories,
        """
        pass

    @abstractmethod
    def onStart(self) -> None:
        """
        **Called in the starting phase, before the plugins are ready to initialize.**\n
        Use for hooking in dependencies or preparing connections.
        """
        pass

    @abstractmethod
    def onReady(self) -> None:
        """
        **Called after all plugins are initialized.**\n
        Use for opening ports, connections, or similar.
        """
        pass

