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

class Overview(Page):
    def __init__(self, tab: Tab):
        super().__init__(tab)

    def onRender(self, sc: PageScreen) -> PageScreen:
        sc.add(
            Text("Welcome to AirFlake", TextStyle.BOLD, TextSize.SM, TextColor.PRIMARY_DARK),
            Text("Overview", TextStyle.SEMI_BOLD, TextSize.XL),
            
            Card(
                Text("Something will be here"),
                Preset.SURFACE_LIGHT
            )
        )

        return sc