from enum import StrEnum

class TextColor(StrEnum):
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
    XS = "text-xs"
    SM = "text-sm"
    LG = "text-lg"
    XL = "text-xl"
    XL2 = "text-2xl"
    XL3 = "text-3xl"

class TextStyle(StrEnum):
    BOLD = "font-bold"
    BLACK = "font-black"
    SEMI_BOLD = "font-semibold"
    THIN = "font-thin"

    UNDERLINED = "underline"
    ITALIC = "italic"

__all__ = [
    "TextColor",
    "BackgroundColor",
    "Preset",
    "TextSize",
    "TextStyle"
]