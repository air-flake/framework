"""
Styling attributes for web panel elements.

Each member's value is a Tailwind / Skeleton CSS class. Pass members
positionally to an element to apply them:

    Text("Hi", TextColor.PRIMARY, TextStyle.BOLD)

Color variants: the plain name (e.g. `PRIMARY`) is the 500 shade in both
themes. `_LIGHT` is lighter in light mode and darker in dark mode (300/700),
and `_DARK` is the reverse (700/300).

Values must also be listed in the frontend's class safelist
(`PRELOAD_ATTR_NAMES` in `webpanel/src/routes/+layout.svelte`), or their CSS
will not be built.
"""

from enum import StrEnum

class TextColor(StrEnum):
    """Text color."""
    PRIMARY = "text-primary-500"
    PRIMARY_LIGHT = "text-primary-300-700"
    PRIMARY_DARK = "text-primary-700-300"
    SECONDARY = "text-secondary-500"
    SECONDARY_LIGHT = "text-secondary-300-700"
    SECONDARY_DARK = "text-secondary-700-300"
    TERTIARY = "text-tertiary-500"
    TERTIARY_LIGHT = "text-tertiary-300-700"
    TERTIARY_DARK = "text-tertiary-700-300"
    SUCCESS = "text-success-500"
    SUCCESS_LIGHT = "text-success-300-700"
    SUCCESS_DARK = "text-success-700-300"
    WARNING = "text-warning-500"
    WARNING_LIGHT = "text-warning-300-700"
    WARNING_DARK = "text-warning-700-300"
    ERROR = "text-error-500"
    ERROR_LIGHT = "text-error-300-700"
    ERROR_DARK = "text-error-700-300"
    SURFACE = "text-surface-500"
    SURFACE_LIGHT = "text-surface-300-700"
    SURFACE_DARK = "text-surface-700-300"

class BackgroundColor(StrEnum):
    """Background color."""
    PRIMARY = "bg-primary-500"
    PRIMARY_LIGHT = "bg-primary-300-700"
    PRIMARY_DARK = "bg-primary-700-300"
    SECONDARY = "bg-secondary-500"
    SECONDARY_LIGHT = "bg-secondary-300-700"
    SECONDARY_DARK = "bg-secondary-700-300"
    TERTIARY = "bg-tertiary-500"
    TERTIARY_LIGHT = "bg-tertiary-300-700"
    TERTIARY_DARK = "bg-tertiary-700-300"
    SUCCESS = "bg-success-500"
    SUCCESS_LIGHT = "bg-success-300-700"
    SUCCESS_DARK = "bg-success-700-300"
    WARNING = "bg-warning-500"
    WARNING_LIGHT = "bg-warning-300-700"
    WARNING_DARK = "bg-warning-700-300"
    ERROR = "bg-error-500"
    ERROR_LIGHT = "bg-error-300-700"
    ERROR_DARK = "bg-error-700-300"
    SURFACE = "bg-surface-500"
    SURFACE_LIGHT = "bg-surface-300-700"
    SURFACE_DARK = "bg-surface-700-300"

class Preset(StrEnum):
    """
    Filled color preset (background plus a matching, readable text color).
    Sets a `Button`'s color, or a `Card`'s background.
    """
    PRIMARY = "preset-filled-primary-500"
    PRIMARY_LIGHT = "preset-filled-primary-300-700"
    PRIMARY_DARK = "preset-filled-primary-700-300"
    SECONDARY = "preset-filled-secondary-500"
    SECONDARY_LIGHT = "preset-filled-secondary-300-700"
    SECONDARY_DARK = "preset-filled-secondary-700-300"
    TERTIARY = "preset-filled-tertiary-500"
    TERTIARY_LIGHT = "preset-filled-tertiary-300-700"
    TERTIARY_DARK = "preset-filled-tertiary-700-300"
    SUCCESS = "preset-filled-success-500"
    SUCCESS_LIGHT = "preset-filled-success-300-700"
    SUCCESS_DARK = "preset-filled-success-700-300"
    WARNING = "preset-filled-warning-500"
    WARNING_LIGHT = "preset-filled-warning-300-700"
    WARNING_DARK = "preset-filled-warning-700-300"
    ERROR = "preset-filled-error-500"
    ERROR_LIGHT = "preset-filled-error-300-700"
    ERROR_DARK = "preset-filled-error-700-300"
    SURFACE = "preset-filled-surface-500"
    SURFACE_LIGHT = "preset-filled-surface-300-700"
    SURFACE_DARK = "preset-filled-surface-700-300"

class TextSize(StrEnum):
    """Font size. Without one, text uses the base size."""
    XS = "text-xs"
    SM = "text-sm"
    LG = "text-lg"
    XL = "text-xl"
    XL2 = "text-2xl"
    XL3 = "text-3xl"
    XL9 = "text-9xl"

class TextStyle(StrEnum):
    """Font weight and decoration. Several can be combined."""
    BOLD = "font-bold"
    BLACK = "font-black"
    SEMI_BOLD = "font-semibold"
    THIN = "font-thin"

    UNDERLINED = "underline"
    ITALIC = "italic"

# layout (containers)
class Gap(StrEnum):
    """Space between a container's children (0 / 0.25 / 0.5 / 1 / 1.5 / 2 rem)."""
    NONE = "gap-0"
    XS = "gap-1"
    SM = "gap-2"
    MD = "gap-4"
    LG = "gap-6"
    XL = "gap-8"

class Padding(StrEnum):
    """Inner spacing on all sides of a container (0 / 0.25 / 0.5 / 1 / 1.5 / 2 rem)."""
    NONE = "p-0"
    XS = "p-1"
    SM = "p-2"
    MD = "p-4"
    LG = "p-6"
    XL = "p-8"

class Align(StrEnum):
    """
    How a container's children line up across its direction: vertically in a
    `GroupRow`, horizontally in a `GroupCol` or `Card`.
    """
    START = "items-start"
    CENTER = "items-center"
    END = "items-end"
    STRETCH = "items-stretch"
    BASELINE = "items-baseline"

class Justify(StrEnum):
    """
    How a container's children are spread along its direction: horizontally in
    a `GroupRow`, vertically in a `GroupCol` or `Card`.
    """
    START = "justify-start"
    CENTER = "justify-center"
    END = "justify-end"
    BETWEEN = "justify-between"
    AROUND = "justify-around"
    EVENLY = "justify-evenly"

class Flex(StrEnum):
    """
    Sizing and wrapping for containers.

    `WRAP`: wraps children onto new lines when they don't fit.
    `GROW`: makes this container fill the remaining space in its parent group.
    `FULL_WIDTH`: makes this container as wide as its parent.
    """
    WRAP = "flex-wrap"
    GROW = "grow"          # fill remaining space inside a parent group
    FULL_WIDTH = "w-full"

__all__ = [
    "TextColor",
    "BackgroundColor",
    "Preset",
    "TextSize",
    "TextStyle",

    "Gap",
    "Padding",
    "Align",
    "Justify",
    "Flex"
]