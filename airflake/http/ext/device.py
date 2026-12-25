import re
from enum import StrEnum

#yes this is vibecoded, cba to make this shit
class Device(StrEnum):
    DESKTOP = "desktop"
    MOBILE = "mobile"
    TABLET = "tablet"
    TV = "tv"
    CONSOLE = "console"
    BOT = "bot"
    UNKNOWN = "unknown"

class Browser(StrEnum):
    CHROME = "chrome"
    FIREFOX = "firefox"
    SAFARI = "safari"
    EDGE = "edge"
    OPERA = "opera"
    SAMSUNG = "samsung"
    VIVALDI = "vivaldi"
    YANDEX = "yandex"
    DUCKDUCKGO = "duckduckgo"
    IE = "ie"
    UNKNOWN = "unknown"

def _compile(rules: list[tuple]) -> list[tuple]:
    return [(re.compile(pattern, re.IGNORECASE), result) for pattern, result in rules]

#order matters in both lists, the first match wins
_DEVICE_RULES: list[tuple[re.Pattern[str], Device]] = _compile([
    #(?<!cu) skips CUBOT, which is a phone brand
    (r"(?<!cu)bot\b|crawler|spider|slurp|facebookexternalhit|headlesschrome|^(curl|wget|python|go-http-client)\b", Device.BOT),
    (r"playstation|xbox|nintendo", Device.CONSOLE),
    (r"smart-?tv|\btv\b|google ?tv|apple ?tv|hbbtv|web0s|bravia|crkey|roku|; aft\w+", Device.TV),
    (r"windows phone", Device.MOBILE),
    #android tablets leave out "Mobile"; "Tablet PC" is sent by IE on desktops
    (r"ipad|tablet(?! pc)|kindle|android(?!.*mobile)", Device.TABLET),
    (r"mobile|iphone|ipod|android|blackberry|opera mini", Device.MOBILE),
    (r"windows|macintosh|linux|x11|cros", Device.DESKTOP),
])

#most browsers also claim to be Chrome and/or Safari, so those two go last
_BROWSER_RULES: list[tuple[re.Pattern[str], Browser]] = _compile([
    (r"\b(edge|edg|edga|edgios)/", Browser.EDGE),
    (r"\b(opr|opt|opios|opera)\b", Browser.OPERA),
    (r"samsungbrowser/", Browser.SAMSUNG),
    (r"vivaldi/", Browser.VIVALDI),
    (r"yabrowser/", Browser.YANDEX),
    (r"\b(duckduckgo|ddg)/", Browser.DUCKDUCKGO),
    (r"\b(firefox|fxios)/", Browser.FIREFOX),
    (r"msie |trident/", Browser.IE),
    (r"\b(chrome|chromium|crios|headlesschrome)/", Browser.CHROME),
    (r"^(?!.*android).*version/.*safari/", Browser.SAFARI),
])

def get_device(user_agent: str) -> Device:
    """Best guess of the device type. iPads on iPadOS 13+ send a Mac user agent by default, so they show up as DESKTOP."""
    for pattern, device in _DEVICE_RULES:
        if pattern.search(user_agent): return device
    return Device.UNKNOWN

def get_browser(user_agent: str) -> Browser:
    """Best guess of the browser. Chromium forks that don't identify themselves (e.g. Brave) show up as CHROME."""
    for pattern, browser in _BROWSER_RULES:
        if pattern.search(user_agent): return browser
    return Browser.UNKNOWN
