from typing import Any
from starlette.responses import (
    Response,
    JSONResponse,
    PlainTextResponse,
    HTMLResponse,
    FileResponse,
    RedirectResponse,
    StreamingResponse
)
from starlette.datastructures import URL
from lxml import etree

class Reply:
    """
    Wraps a Starlette response (kept in .res) with a chainable API.

    Create one with a static constructor (JSON, List, XML, HTML, PlainText, Redirect), then adjust it
    with SetStatus, SetHeader and SetCookie:

        Reply.HTML("<h1>Hi</h1>").SetStatus(CREATED).SetHeader("X-Example", "1")

    File and Stream are plain aliases of Starlette's FileResponse and StreamingResponse. They return
    those responses directly instead of a Reply, so the Set* methods aren't available on them.
    """

    def __init__(self, _res: Response) -> None:
        self.res: Response = _res

    def __call__(self) -> Response:
        return self.res

    #creates reply instance------------
    @staticmethod
    def JSON(**json: Any) -> Reply: 
        return Reply( JSONResponse( content = json ) )

    @staticmethod
    def List(*array: Any) -> Reply:
        return Reply( JSONResponse( content = list(array) ) )

    @staticmethod
    def XML(tag: str = "response", **data) -> Reply:
        def dict_to_xml(tag: str, data: dict) -> etree._Element:
            elem = etree.Element(tag)
            for key, val in data.items():
                if isinstance(val, dict):
                    elem.append(dict_to_xml(key, val))
                elif isinstance(val, list):
                    for item in val:
                        if isinstance(item, dict):
                            elem.append(dict_to_xml(key, item))
                        else:
                            child = etree.SubElement(elem, key)
                            child.text = str(item)
                else:
                    child = etree.SubElement(elem, key)
                    child.text = str(val)
            return elem

        root = dict_to_xml(tag, data)
        content: bytes = etree.tostring(root, encoding="utf-8", pretty_print=True)
        return Reply( Response(content=content, media_type="application/xml") )

    @staticmethod
    def HTML(content: str) -> Reply:
        return Reply( HTMLResponse(content=content) )

    @staticmethod
    def PlainText(content: str) -> Reply:
        return Reply( PlainTextResponse(content = content) )

    @staticmethod
    def Redirect(url: str | URL) -> Reply:
        return Reply( RedirectResponse(url=url) )

    File = FileResponse
    Stream = StreamingResponse

    #editors--------
    def SetStatus(self, status_code: int) -> Reply:
        self.res.status_code = status_code
        return self

    def SetHeader(self, key: str, value: str) -> Reply:
        self.res.headers[key] = value
        return self

    def SetCookie(self, name: str) -> Cookie:
        return Cookie(name, self)

class Cookie:
    """
    Fluent builder for a single Set-Cookie header, usually created through Reply.SetCookie().

    Nothing is sent until .build() is called, which writes the cookie onto the Reply and returns that Reply:

        Reply.PlainText("ok").SetCookie("session").value("abc").maxAge(3600).httpOnly().secure().build()

    By default it is a session cookie (no max age) with path "/", and no Secure, HttpOnly or SameSite attributes.
    """

    def __init__(self, name: str, reply: Reply):
        self._name = name
        self._reply = reply
        self._value = ""
        self._max_age: int | None = None
        self._path: str = "/"
        self._domain: str | None = None
        self._secure: bool = False
        self._http_only: bool = False
        self._same_site: str | None = None

    def value(self, v: str): return self._set("_value", v)
    def maxAge(self, seconds: int): return self._set("_max_age", seconds)
    def path(self, p: str): return self._set("_path", p)
    def domain(self, d: str): return self._set("_domain", d)
    def secure(self, v: bool = True): return self._set("_secure", v)
    def httpOnly(self, v: bool = True): return self._set("_http_only", v)
    def sameSite(self, v: str): return self._set("_same_site", v)

    def _set(self, attr: str, val):
        setattr(self, attr, val)
        return self

    def build(self):
        """Writes the cookie onto the parent Reply and returns it for further chaining."""
        self._reply.res.set_cookie(
            key = self._name,
            value = self._value,
            max_age = self._max_age,
            path = self._path,
            domain = self._domain,
            secure = self._secure,
            samesite = self._same_site,
            httponly = self._http_only
        )

        return self._reply

class Error(BaseException):
    def __init__(self, message: str, details: dict[str, Any] | None = None, status: int = 400):
        self.message: str = message
        self.details: dict[str, Any] = details or {}
        self.status: int = status

    def toReply(self) -> Reply:
        return Reply.JSON(
            error = self.message,
            details = self.details
        ).SetStatus(self.status)


STATUS_CODES_DICT: dict[int, str] = { #https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status
    100: "Continue",
    101: "Switching Protocols",
    102: "Processing",
    103: "Early Hints",
    
    200: "OK",
    201: "Created",
    202: "Accepted",
    203: "Non-Authoritative Information",
    204: "No Content",
    205: "Reset Content",
    206: "Partial Content",
    207: "Multi-Status",
    208: "Already Reported",
    226: "IM Used",
    
    300: "Multiple Choices",
    301: "Moved Permanently",
    302: "Found",
    303: "See Other",
    304: "Not Modified",
    305: "Use Proxy",
    306: "unused",
    307: "Temporary Redirect",
    308: "Permanent Redirect",
    
    400: "Bad Request",
    401: "Unauthorized",
    402: "Payment Required",
    403: "Forbidden",
    404: "Not Found",
    405: "Method Not Allowed",
    406: "Not Acceptable",
    407: "Proxy Authentication Required",
    408: "Request Timeout",
    409: "Conflict",
    410: "Gone",
    411: "Length Required",
    412: "Precondition Failed",
    413: "Content Too Large",
    414: "URI Too Long",
    415: "Unsupported Media Type",
    416: "Range Not Satisfiable",
    417: "Expectation Failed",
    418: "I'm a teapot",
    421: "Misdirected Request",
    422: "Unprocessable Content",
    423: "Locked",
    424: "Failed Dependency",
    425: "Too Early",
    426: "Upgrade Required",
    428: "Precondition Required",
    429: "Too Many Requests",
    431: "Request Header Fields Too Large",
    451: "Unavailable For Legal Reasons",
    
    500: "Internal Server Error",
    501: "Not Implemented",
    502: "Bad Gateway",
    503: "Service Unavailable",
    504: "Gateway Timeout",
    505: "HTTP Version Not Supported",
    506: "Variant Also Negotiates",
    507: "Insufficient Storage",
    508: "Loop Detected",
    510: "Not Extended",
    511: "Network Authentication Required"
}

#1xx Informational
CONTINUE = 100
SWITCHING_PROTOCOLS = 101
PROCESSING = 102
EARLY_HINTS = 103

#2xx Success
OK = 200
CREATED = 201
ACCEPTED = 202
NON_AUTHORITATIVE_INFORMATION = 203
NO_CONTENT = 204
RESET_CONTENT = 205
PARTIAL_CONTENT = 206
MULTI_STATUS = 207
ALREADY_REPORTED = 208
IM_USED = 226

#3xx Redirection
MULTIPLE_CHOICES = 300
MOVED_PERMANENTLY = 301
FOUND = 302
SEE_OTHER = 303
NOT_MODIFIED = 304
USE_PROXY = 305
TEMPORARY_REDIRECT = 307
PERMANENT_REDIRECT = 308

#4xx Client Errors
BAD_REQUEST = 400
UNAUTHORIZED = 401
PAYMENT_REQUIRED = 402
FORBIDDEN = 403
NOT_FOUND = 404
METHOD_NOT_ALLOWED = 405
NOT_ACCEPTABLE = 406
PROXY_AUTHENTICATION_REQUIRED = 407
REQUEST_TIMEOUT = 408
CONFLICT = 409
GONE = 410
LENGTH_REQUIRED = 411
PRECONDITION_FAILED = 412
CONTENT_TOO_LARGE = 413
URI_TOO_LONG = 414
UNSUPPORTED_MEDIA_TYPE = 415
RANGE_NOT_SATISFIABLE = 416
EXPECTATION_FAILED = 417
IM_A_TEAPOT = 418
MISDIRECTED_REQUEST = 421
UNPROCESSABLE_CONTENT = 422
LOCKED = 423
FAILED_DEPENDENCY = 424
TOO_EARLY = 425
UPGRADE_REQUIRED = 426
PRECONDITION_REQUIRED = 428
TOO_MANY_REQUESTS = 429
REQUEST_HEADER_FIELDS_TOO_LARGE = 431
UNAVAILABLE_FOR_LEGAL_REASONS = 451

#5xx Server Errors
INTERNAL_SERVER_ERROR = 500
NOT_IMPLEMENTED = 501
BAD_GATEWAY = 502
SERVICE_UNAVAILABLE = 503
GATEWAY_TIMEOUT = 504
HTTP_VERSION_NOT_SUPPORTED = 505
VARIANT_ALSO_NEGOTIATES = 506
INSUFFICIENT_STORAGE = 507
LOOP_DETECTED = 508
NOT_EXTENDED = 510
NETWORK_AUTHENTICATION_REQUIRED = 511

def getMessage(code: int) -> str | None:
    return STATUS_CODES_DICT.get(code)

def isSuccess(code: int) -> bool:
    return 200 <= code < 300

def isRedirect(code: int) -> bool:
    return 300 <= code < 400

def isClientError(code: int) -> bool:
    return 400 <= code < 500

def isServerError(code: int) -> bool:
    return 500 <= code < 600

__all__ = [
    "Reply",
    "Cookie",

    "STATUS_CODES_DICT",
    "getMessage",
    "isSuccess",
    "isRedirect",
    "isClientError",
    "isServerError",

    #1xx
    "CONTINUE",
    "SWITCHING_PROTOCOLS",
    "PROCESSING",
    "EARLY_HINTS",

    #2xx
    "OK",
    "CREATED",
    "ACCEPTED",
    "NON_AUTHORITATIVE_INFORMATION",
    "NO_CONTENT",
    "RESET_CONTENT",
    "PARTIAL_CONTENT",
    "MULTI_STATUS",
    "ALREADY_REPORTED",
    "IM_USED",

    #3xx
    "MULTIPLE_CHOICES",
    "MOVED_PERMANENTLY",
    "FOUND",
    "SEE_OTHER",
    "NOT_MODIFIED",
    "USE_PROXY",
    "TEMPORARY_REDIRECT",
    "PERMANENT_REDIRECT",

    #4xx
    "BAD_REQUEST",
    "UNAUTHORIZED",
    "PAYMENT_REQUIRED",
    "FORBIDDEN",
    "NOT_FOUND",
    "METHOD_NOT_ALLOWED",
    "NOT_ACCEPTABLE",
    "PROXY_AUTHENTICATION_REQUIRED",
    "REQUEST_TIMEOUT",
    "CONFLICT",
    "GONE",
    "LENGTH_REQUIRED",
    "PRECONDITION_FAILED",
    "CONTENT_TOO_LARGE",
    "URI_TOO_LONG",
    "UNSUPPORTED_MEDIA_TYPE",
    "RANGE_NOT_SATISFIABLE",
    "EXPECTATION_FAILED",
    "IM_A_TEAPOT",
    "MISDIRECTED_REQUEST",
    "UNPROCESSABLE_CONTENT",
    "LOCKED",
    "FAILED_DEPENDENCY",
    "TOO_EARLY",
    "UPGRADE_REQUIRED",
    "PRECONDITION_REQUIRED",
    "TOO_MANY_REQUESTS",
    "REQUEST_HEADER_FIELDS_TOO_LARGE",
    "UNAVAILABLE_FOR_LEGAL_REASONS",

    #5xx
    "INTERNAL_SERVER_ERROR",
    "NOT_IMPLEMENTED",
    "BAD_GATEWAY",
    "SERVICE_UNAVAILABLE",
    "GATEWAY_TIMEOUT",
    "HTTP_VERSION_NOT_SUPPORTED",
    "VARIANT_ALSO_NEGOTIATES",
    "INSUFFICIENT_STORAGE",
    "LOOP_DETECTED",
    "NOT_EXTENDED",
    "NETWORK_AUTHENTICATION_REQUIRED",
]
