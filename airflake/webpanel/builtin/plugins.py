from ..models import (
    Tab,
    Page,
    PageScreen,

    Text,
    Button,
    GroupCol,
    GroupRow,
    Card,

    TextColor,
    TextSize,
    TextStyle,
    Padding,
    Align,
    Gap,
    Justify,
    Preset
)
from ...plugins import Manifest, Plugin
from ...plugins.base import CycleState
import asyncio

class PluginController:
    def __init__(self, pl: Plugin, page: Page):
        self.pl: Plugin = pl
        self.page: Page = page

        self.name: str = pl.myManifest().getDisplayName()

    def start(self, value: str | None = None):
        if self.pl.state != CycleState.INACTIVE.value :
            self.page.sendNotification(f"{self.name} is already busy")
            return

        asyncio.create_task(
            self.pl.plugman._start_plugin(self.pl)
        )

    def stop(self, value: str | None = None):
        if self.pl.state not in [CycleState.ACTIVE.value, CycleState.STARTING.value]:
            self.page.sendNotification(f"{self.name} is already inactive or stopping")
            return

        asyncio.create_task(self.pl.plugman._stop_plugin(self.pl))
        self.page.sendNotification(f"Stopped {self.name}")

    def restart(self, value: str | None = None):
        asyncio.create_task(self.pl.plugman.restart_plugin(self.pl.myManifest().getId()))
        self.page.sendNotification(f"Restarted {self.name}")

class Plugins(Page):
    def __init__(self, tab: Tab):
        super().__init__(tab)

    def getPluginState(self, pl: Plugin) -> tuple[str, TextColor]:
        match pl.state:
            case CycleState.INACTIVE.value:
                return "INACTIVE", TextColor.ERROR_DARK
            case CycleState.STARTING.value:
                return "STARTING", TextColor.WARNING_DARK
            case CycleState.ACTIVE.value: 
                return "ACTIVE", TextColor.SUCCESS_DARK
            case CycleState.STOPPING.value:
                return "STOPPING", TextColor.ERROR_LIGHT

        return "(UNKNOWN)", TextColor.ERROR_DARK

    def onRender(self, sc: PageScreen) -> PageScreen:
        Text("Plugin List", TextStyle.SEMI_BOLD, TextSize.XL2),

        g: GroupCol = GroupCol(Gap.MD)

        for pl in self.plugin.plugman.plugins:
            man: Manifest = pl.myManifest()
            state, stateColor = self.getPluginState(pl)
            controller = PluginController(pl, self)

            g.add(
                GroupCol(
                    GroupRow(
                        Text(man.getDisplayName(), TextStyle.BOLD, TextSize.LG),
                        Text(state, stateColor),
                        Justify.BETWEEN, Align.END
                    ),
                    GroupRow(
                        Text(f"{man.getId()}/{man.getVersionString()}", TextSize.SM, TextStyle.ITALIC, TextColor.SURFACE_DARK),
                        GroupRow(
                            Button("Start", Preset.SUCCESS, onClick=controller.start) if pl.state == CycleState.INACTIVE.value else Button("Stop", Preset.ERROR, onClick=controller.stop),
                            Button("Restart", Preset.WARNING, onClick=controller.restart),
                            Gap.XS
                        ),
                        Justify.BETWEEN, Align.START
                    )
                )
            )

        sc.add(g)
        return sc