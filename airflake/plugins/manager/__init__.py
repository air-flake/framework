import os
import asyncio

from ..base import Plugin, CycleState
from ..manifest import Manifest

#TODO: method for importing external plugins and registering them

class PluginManager:
    def __init__(self, rootDir: str) -> None:
        """
        :param rootDir (str): Absolute path to the project's root directory
        """

        self.activeDirectory: str = rootDir
        self.plugins: list[Plugin] = []

        self.__state: int = CycleState.INACTIVE.value

        if not (os.path.exists(self.activeDirectory) and os.path.isdir(self.activeDirectory)):
            raise NotADirectoryError("Active directory does not exist or is a file.")

    def path(self, *parts: str) -> str:
        """Returns a path relative to the project's root directory"""   
        return os.path.join(self.activeDirectory, *parts)

    #INTERNA PLUGIN LOGIC--------
    def register(self, pl: Plugin) -> None:
        """
        Register a plugin into a PluginManager system

        :param pl (Plugin): Plugin class (not instance)
        """
        if not isinstance(pl, Plugin): raise TypeError

        instance: Plugin = pl(self)
        self.plugins.append(instance)
        if self.__state >= CycleState.ACTIVE.value:
            self._startPlugin(instance)

    def _startPlugin(self, pl: Plugin) -> None:
        if pl.state != CycleState.ACTIVE.value: raise RuntimeError("Unable to start plugin as it is already busy.")

    #PUBLIC PLUGIN API-----------
    def run(self) -> None:
        """
        Starts the AirFlake Application
        """

        #set state
        if self.__state != CycleState.INACTIVE.value: raise RuntimeError("Unable to start application as it is already busy.")
        self.__state = CycleState.STARTING.value

        #resolve manifest
        manifest: dict[Manifest, Plugin] = {}

    