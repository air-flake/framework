from abc import ABC, abstractmethod

from ...plugins.base import Plugin
from ..ext import randomStr

from .elements import Element

class PageScreen:
    def __init__(self) -> None:
        self.elements: list[Element] = []

    def add(self, *elements: Element):
        for el in elements:
            self.elements.append(el)

    def _serialize(self) -> list[dict]:
        return [el.toComp() for el in self.elements]

class Page(ABC):
    def __init__(self, tab: Tab):
        self.tab: Tab = tab
        self.plugin: Plugin = tab.pl #just an alias, makes things a bit easier

    @abstractmethod
    def onRender(self, screen: PageScreen) -> PageScreen:
        pass


class Tab:
    def __init__(self, pl: Plugin, label: str, renderer: type[Page]):
        self.pl: Plugin = pl

        self._id: str = f"{pl.myManifest().getId()}-{randomStr(8)}"
        self.label: str = label
        self.renderer: Page = renderer(self)

