"""
UI elements that a `Page` can place on its `PageScreen`.

Every element is serialized with `toComp()` into a plain dict that the web
panel frontend renders. Styling is applied by passing attribute enums
(see `attributes.py`) positionally after an element's main argument:

    Text("Hello", TextColor.PRIMARY, TextSize.XL, TextStyle.BOLD)
"""

import builtins
from typing import Callable, Iterator
from ..ext import hashStr

from .attributes import (
    TextColor,
    BackgroundColor,
    Preset,
    TextSize,
    TextStyle,

    Gap,
    Padding,
    Align,
    Justify,
    Flex
)

ContainerAttribute = TextColor | BackgroundColor | Preset | TextSize | TextStyle | Gap | Padding | Align | Justify | Flex
"""Any attribute that can be passed to a container (`Card`, `GroupRow`, `GroupCol`)."""

class Element:
    """
    Base class for all web panel elements.

    Subclasses set `type` (the identifier the frontend switches on) and
    override `toComp()` to add their own fields.
    """
    type: str = "element"

    def __init__(self) -> None:
        pass

    def toComp(self):
        """Serializes the element into the dict sent to the frontend."""
        return {"type": self.type}

class InteractableElement(Element):
    """
    Base class for elements that can send interactions back to the server
    (clicks, submissions, ...).

    Each instance has an interaction id (`_hash`). The frontend sends it back
    when the user interacts, and the bridge calls `runInteraction()` on the
    matching element from the last render, then re-renders the page.
    """
    def __init__(self) -> None:
        self._hash: str = ""

    def toComp(self):
        return super().toComp()

    def runInteraction(self, value: str | None):
        """
        Handles an interaction coming from the frontend.

        Args:
            value: Data sent with the interaction, such as an input's text,
                or `None` if the interaction carries none.
        """
        pass

class Text(Element):
    """
    A paragraph of text.

    Args:
        content: The text to display.
        *attributes: Styling: `TextColor`, `BackgroundColor`, `TextSize`, `TextStyle`.

    Example:
        Text("Counter", TextColor.PRIMARY, TextSize.XL3, TextStyle.BOLD)
    """
    type = "text"

    def __init__(self,
        content: str,

        # attrs
        *attributes: TextColor | BackgroundColor | TextSize | TextStyle
    ):
        self.content: str = content
        self.classList: list[str] = [c.value for c in attributes]

    def toComp(self):
        return {
            "type": self.type,

            "content": self.content,
            "classList": self.classList
        }


class Button(InteractableElement):
    """
    A clickable button.

    Args:
        label: The button's text.
        *attributes: Styling: `Preset`, `TextColor`, `BackgroundColor`, `TextSize`, `TextStyle`.
            A `Preset` passed here sets the button's color (the last one wins).
        preset: Keyword alternative to a positional `Preset`; takes precedence
            over it. Defaults to `Preset.PRIMARY`.
        onClick: Called with no arguments when the button is clicked. The page
            is re-rendered afterwards. If `None`, the button does nothing.

    Example:
        Button("+", Preset.SUCCESS, TextStyle.BOLD, onClick=self.increment)
    """
    type = "button"

    def __init__(self,
        label: str,

        # attrs (a Preset may be passed here too, e.g. Button("Go", Preset.SUCCESS, TextStyle.BOLD))
        *attributes: Preset | TextColor | BackgroundColor | TextSize | TextStyle,

        preset: Preset | None = None,
        onClick: Callable | None = None,
    ):
        positionalPresets: list[Preset] = [a for a in attributes if isinstance(a, Preset)]
        if preset is None:
            preset = positionalPresets[-1] if positionalPresets else Preset.PRIMARY

        self.label: str = label
        self.preset: str = preset.value
        self.classList: list[str] = [c.value for c in attributes if not isinstance(c, Preset)]

        self._hash: str = hashStr(f"{self.label}{self.preset}{self.classList}{onClick}")
        self._onClick: Callable | None = onClick

    def runInteraction(self, value: str | None):
        """Calls `onClick`. `value` is ignored."""
        if self._onClick:
            self._onClick()

    def toComp(self):
        return {
            "type": self.type,

            "label": self.label,
            "preset": self.preset,
            "onClick": self._hash if self._onClick else None,

            "classList": self.classList,
        }

class Input(InteractableElement):
    """
    A single-line text field with a label. Submitted when the user presses Enter.

    Args:
        label: Text shown above the field.
        *attributes: Styling: `TextColor`, `BackgroundColor`, `TextSize`, `TextStyle`.
        placeholder: Hint text shown while the field is empty.
        onSubmit: Called with the field's current text (`str`) on submit.
            The page is re-rendered afterwards. If `None`, submitting does nothing.

    Example:
        Input("Your Name", placeholder="john doe", onSubmit=self.setName)
    """
    type = "input"

    def __init__(self,
        label: str,

        # attrs
        *attributes: TextColor | BackgroundColor | TextSize | TextStyle,

        placeholder: str | None = None,
        onSubmit: Callable | None = None,
    ):
        self.label: str = label
        self.placeholder: str | None = placeholder
        self.classList: list[str] = [c.value for c in attributes]

        self._hash: str = hashStr(f"{self.label}{self.placeholder}{self.classList}{onSubmit}")
        self._onSubmit: Callable | None = onSubmit

    def runInteraction(self, value: str | None):
        """Calls `onSubmit` with the submitted text."""
        if self._onSubmit:
            self._onSubmit(value)

    def toComp(self):
        return {
            "type": self.type,

            "label": self.label,
            "placeholder": self.placeholder,
            "onSubmit": self._hash if self._onSubmit else None,

            "classList": self.classList
        }
    
class Select(InteractableElement):
    type = "select"

    def __init__(self,
        label: str,

        # attrs
        *attributes: TextColor | BackgroundColor | TextSize | TextStyle,

        options: list[str] | None = None,
        onSubmit: Callable | None = None,
    ):
        self.label: str = label
        self.options: list[str] = options or []
        self.classList: list[str] = [c.value for c in attributes]

        self._hash: str = hashStr(f"{self.label}{options}{self.classList}{onSubmit}")
        self._onSubmit: Callable | None = onSubmit

    def runInteraction(self, value: str | None):
        """Calls `onSubmit` with the submitted text."""
        if self._onSubmit:
            self._onSubmit(value)

    def toComp(self):
        return {
            "type": self.type,

            "label": self.label,
            "options": self.options,
            "onSubmit": self._hash if self._onSubmit else None,

            "classList": self.classList
        }






class Container(Element):
    """
    Base class for elements that hold other elements.

    Children and attributes can be passed positionally in any order; elements
    become children, everything else is treated as an attribute:

        GroupRow(Button("A"), Button("B"), Gap.LG, Justify.BETWEEN)

    Each subclass has default classes (`_defaults`, keyed by attribute type).
    Passing an attribute of the same type replaces that default.
    Containers can be nested, and interactive elements inside them keep working.

    Args:
        *items: Child elements and/or `ContainerAttribute`s.
    """
    type = "container"

    _defaults: dict[builtins.type, str] = {}
    
    def __init__(self, *items: Element | ContainerAttribute) -> None:
        self.children: list[Element] = [i for i in items if isinstance(i, Element)]
        attributes: list[ContainerAttribute] = [i for i in items if not isinstance(i, Element)]

        given: set[builtins.type] = {builtins.type(a) for a in attributes}
        self.classList: list[str] = [
            default for kind, default in self._defaults.items() if kind not in given
        ] + [a.value for a in attributes]

    def add(self, *elements: Element):
        """
        Appends child elements.

        Returns:
            The container itself, so calls can be chained.
        """
        self.children.extend(elements)
        return self

    def walk(self) -> Iterator[Element]:
        """Yields every descendant element (depth-first)."""
        for child in self.children:
            yield child
            if isinstance(child, Container):
                yield from child.walk()

    def toComp(self):
        return {
            "type": self.type,

            "children": [c.toComp() for c in self.children],
            "classList": self.classList
        }

class Card(Container):
    """
    A padded box with a background. Children are stacked vertically.

    Defaults: surface background, `Padding.MD`, `Gap.SM`.
    Pass a `Preset` or `BackgroundColor` to change the background, `Padding`
    or `Gap` to change spacing.

    Example:
        Card(Text("Status"), Text("Online", TextColor.SUCCESS), Padding.LG)
    """
    type = "card"
    _defaults = {
        Preset: "preset-filled-surface-100-900",
        Padding: Padding.MD.value,
        Gap: Gap.SM.value,
    }

class GroupRow(Container):
    """
    Lays out children horizontally (flexbox row).

    Defaults: `Gap.SM`, `Align.CENTER`.
    Use `Justify` to spread children along the row, `Align` for vertical
    alignment, `Flex.WRAP` to wrap onto multiple lines.

    Example:
        GroupRow(Button("Save"), Button("Cancel", Preset.SURFACE), Justify.END)
    """
    type = "grouprow"
    _defaults = {
        Gap: Gap.SM.value,
        Align: Align.CENTER.value,
    }

class GroupCol(Container):
    """
    Lays out children vertically (flexbox column).

    Defaults: `Gap.SM`.
    Use `Align` for horizontal alignment and `Justify` for vertical distribution.

    Example:
        GroupCol(Text("Name"), Input("Name", onSubmit=self.setName), Gap.XS)
    """
    type = "groupcol"
    _defaults = {
        Gap: Gap.SM.value,
    }
