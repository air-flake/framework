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
    Justify,
    Preset
)

import time
import sys
from ... import __version__

class Overview(Page):
    def __init__(self, tab: Tab):
        super().__init__(tab)

        self.startedAt: float = time.time()
        self.pyVersion = sys.version_info

    def getUptime(self) -> str:
        sec = int(time.time() - self.startedAt)
        if sec < 60:
            return f"{sec} seconds"
        
        elif sec < 3600:
            return f"{sec // 60} minutes"
        
        elif sec < 24*3600:
            hours, rem = divmod(sec, 3600)
            minutes = rem // 60
            return f"{hours} hours, {minutes} minutes"
        else:
            days, rem = divmod(sec, 24*3600)
            hours = rem // 3600

        return f"{days} days, {hours} hours"

    def getWCPIntegratedPluginCount(self) -> int:
        from .. import WebPanel

        if isinstance(self.plugin, WebPanel):
            pl: list[str] = []
            for tab in self.plugin._tabs:
                plId: str = tab.pl.myManifest().getId()
                if plId not in pl: pl.append(plId)

            return len(pl)
        
        return -1
            

    def onRender(self, sc: PageScreen) -> PageScreen:
        sc.add(
            Text("Overview", TextStyle.SEMI_BOLD, TextSize.XL2),

            GroupCol(
                Text("SYSTEM INFO", TextSize.SM),
                Card(
                    GroupRow(
                        Text("AirFlake version"),
                        Text(__version__, TextStyle.BOLD),
                        Align.CENTER, Justify.BETWEEN
                    ),
                    GroupRow(
                        Text("Python version"),
                        Text(f"{self.pyVersion.major}.{self.pyVersion.minor}.{self.pyVersion.micro}", TextStyle.BOLD),
                        Align.CENTER, Justify.BETWEEN
                    ),
                    GroupRow(
                        Text("Uptime"),
                        Text(self.getUptime(), TextStyle.BOLD),
                        Align.CENTER, Justify.BETWEEN
                    ),
                    GroupRow(
                        Text("Plugins (all)"),
                        Text(str(len(self.plugin.plugman.plugins)), TextStyle.BOLD),
                        Align.CENTER, Justify.BETWEEN
                    ),
                    GroupRow(
                        Text("Plugins (WCP Integrated only)"),
                        Text(str(self.getWCPIntegratedPluginCount()), TextStyle.BOLD),
                        Align.CENTER, Justify.BETWEEN
                    ),

                    Preset.TERTIARY, Padding.SM
                )
            ),
        )

        return sc