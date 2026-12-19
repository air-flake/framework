from typing import Callable
from ..ext import randomStr

from .attributes import (
    TextColor,
    BackgroundColor,
    Preset,
    TextSize,
    TextStyle
)

class Element:
    def __init__(self) -> None: 
        pass

    def toComp(self):
        return {"type": self.type}

class Text(Element):
    def __init__(self,         
        content: str,

        # attrs
        *attributes: TextColor | BackgroundColor | TextSize | TextStyle
    ):
        self.content: str = content
        self.classList: list[str] = [c.value for c in attributes]

    def toComp(self):
        return {
            "type": "text",

            "content": self.content,
            "classList": self.classList
        }


class Button(Element):
    def __init__(self,
        label: str,
        preset: Preset = Preset.PRIMARY,
        onClick: Callable | None = None,

        *attributes: TextColor | BackgroundColor | TextSize | TextStyle
    ):
        self.label: str = label
        self.preset: str = preset.value

        self._onClick: dict[str, Callable] | None = {f"interaction-btn-{randomStr(16)}": onClick} if onClick else None

        self.classList: list[str] = [c.value for c in attributes]

    def toComp(self):
        return {
            "type": "button",
            
            "label": self.label,
            "preset": self.preset,
            "onClick": self._onClick.keys()[0] if self._onClick else None, 

            "classList": self.classList,
        }