from typing import Any, Iterable, Literal
from ..validation import ValidationResult


def _name(obj: Any) -> str:
    return getattr(obj, "__qualname__", None) or getattr(obj, "__name__", None) or repr(obj)


class HTTPError(Exception):
    pass

class UnknownMethod(HTTPError):
    def __init__(self, methods: Iterable[str] | str):
        self.methods: set[str] = {methods} if isinstance(methods, str) else set(methods)
        listed = ", ".join(sorted(m.upper() for m in self.methods))
        super().__init__(f"Unknown HTTP method(s): {listed}")


class EndpointAlreadyExists(HTTPError):
    def __init__(self, message: str, func: Any):
        self.message = message
        self.func = func
        super().__init__(f"{message}: '{_name(func)}'")


class PrematureHookRegister(HTTPError):
    def __init__(self, handler: Any, hook: Any):
        self.handler = handler
        self.hook = hook
        super().__init__(f"Cannot attach hook '{_name(hook)}' to '{_name(handler)}': '{_name(handler)}' is not registered as an endpoint yet (register the endpoint before attaching hooks)" )

class FailedRequirements(HTTPError):
    def __init__(self, field: Literal['body', 'query', 'params', 'headers', 'cookies'], result: ValidationResult):
        self.field = field
        self.result = result

        super().__init__(f"Validation of endpoint requirements failed")