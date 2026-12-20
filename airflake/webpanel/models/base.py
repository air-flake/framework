"""
Core web panel models: `Tab`, `Page` and `PageScreen`.

A plugin registers a `Tab` with the web panel. Each tab owns a `Page`, whose
`onRender()` fills a fresh `PageScreen` with elements every time the tab is
opened or an interaction happens.

    class Welcome(Page):
        def onRender(self, screen: PageScreen) -> PageScreen:
            screen.add(Text("Hello!"))
            return screen

    wcp.registerTab(Tab(self, "Welcome", Welcome))
"""

from abc import ABC, abstractmethod
from typing import Iterator

from ...plugins.base import Plugin
from ..ext import randomStr

from .elements import Element, Container

class PushNotification:
    """
    A toast notification queued by `Page.sendNotification()`.

    Args:
        content: The notification's message.
    """
    def __init__(self, content: str):
        self.content = content

class PageScreen:
    """
    The set of top-level elements produced by one render of a `Page`.

    A new, empty screen is passed to `Page.onRender()` on every render.
    """
    def __init__(self) -> None:
        self.elements: list[Element] = []

    def add(self, *elements: Element):
        """Appends elements to the screen, in order."""
        for el in elements:
            self.elements.append(el)

    def walk(self) -> Iterator[Element]:
        """Yields every element on the screen, including those nested in containers (depth-first)."""
        for el in self.elements:
            yield el
            if isinstance(el, Container):
                yield from el.walk()

    def _serialize(self) -> list[dict]:
        return [el.toComp() for el in self.elements]

class Page(ABC):
    """
    Base class for a tab's content. Subclass it and implement `onRender()`.

    The instance lives as long as its `Tab`, so attributes set on it (such as
    a counter) persist between renders.

    Attributes:
        tab: The `Tab` this page belongs to.
        plugin: The plugin that owns the tab (alias for `tab.pl`).
    """
    def __init__(self, tab: Tab):
        self.tab: Tab = tab
        self.plugin: Plugin = tab.pl #just an alias, makes things a bit easier

        self.notifs: list[PushNotification] = []

    def sendNotification(self, message: str):
        """
        Queues a toast notification for the user.

        Queued notifications are sent after the next render of this page
        (an interaction handler's notifications are shown right away, since
        every interaction triggers a re-render). The toast's title is the
        plugin's display name.

        Args:
            message: The notification's text.
        """
        self.notifs.append(
            PushNotification(message)
        )

    @abstractmethod
    def onRender(self, screen: PageScreen) -> PageScreen:
        """
        Builds the page. Called when the tab is opened and after every interaction.

        Args:
            screen: An empty screen to add elements to.

        Returns:
            The same `screen`, filled.
        """
        pass


class Tab:
    """
    A tab in the web panel's sidebar.

    Register it with `WebPanel.registerTab()`.

    Args:
        pl: The plugin that owns the tab. Its display name is shown next to the tab.
        label: The tab's name in the sidebar.
        renderer: The `Page` subclass (not an instance) that renders the tab.
            It is instantiated once, here.
    """
    def __init__(self, pl: Plugin, label: str, renderer: type[Page]):
        self.pl: Plugin = pl

        self._id: str = f"{pl.myManifest().getId()}-{randomStr(8)}"
        self.label: str = label
        self.renderer: Page = renderer(self)
