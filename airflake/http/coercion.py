"""Converts raw request data (always text or bytes) to the types a Requirement expects.

Nothing here rejects a value. When a conversion isn't possible the raw value is
returned, so Requirement.validate() reports it with a meaningful message.
Only a body that can't be parsed at all raises (ValueError or RecursionError).
"""
from __future__ import annotations

import json
from typing import Any, Callable

from ..validation import AnyOf, ExactMatch, ListOf, Nested, Optional, RegExMatch, Requirement, TypeOf

BOOL_VALUES: dict[str, bool] = {"1": True, "true": True, "0": False, "false": False}


def _unwrap(req: Requirement) -> Requirement:
    while isinstance(req, Optional): req = req.inner
    return req

def _alternatives(req: Requirement) -> list[Requirement] | None:
    """Options to try in order, or None if there is only one way to read the value."""
    if isinstance(req, AnyOf): return req.options
    if isinstance(req, TypeOf) and len(req.types) > 1: return [TypeOf(t) for t in req.types]
    return None

def _firstMatch(options: list[Requirement], raw: Any, coerce: Callable[[Requirement, Any], Any]) -> Any:
    for option in options:
        try: value = coerce(option, raw)
        except (ValueError, RecursionError): continue
        if option.validate(value).valid: return value
    return raw


def coerceText(req: Requirement, raw: Any) -> Any:
    """Coerces a single query, path, header or cookie value."""
    if not isinstance(raw, str): return raw #already converted, e.g. by a {id:int} path

    req = _unwrap(req)
    options = _alternatives(req)
    if options is not None: return _firstMatch(options, raw, coerceText)

    if isinstance(req, TypeOf): target = req.types[0]
    elif isinstance(req, ExactMatch): target = type(req.expected)
    else: return raw

    if target is bool: return BOOL_VALUES.get(raw.lower(), raw)
    if target in (int, float):
        try: return target(raw)
        except ValueError: return raw
    return raw


def coerceFields(req: Nested, values: dict[str, Any], lists: Callable[[str], list[str]] | None = None) -> dict[str, Any]:
    """Coerces the declared fields and keeps the others as they are.

    'lists' returns every value sent for a key, for sources that allow repeated keys.
    """
    result: dict[str, Any] = dict(values)
    for name, field in req.fields.items():
        if name not in values: continue

        inner = _unwrap(field)
        if lists is not None and isinstance(inner, ListOf):
            result[name] = [coerceText(inner.item_req, item) for item in lists(name)]
        else:
            result[name] = coerceText(field, values[name])
    return result


def coerceBody(req: Requirement, raw: bytes) -> Any:
    """Parses a body as JSON, text or raw bytes, depending on the requirement."""
    if isinstance(req, Optional) and not raw: return None
    req = _unwrap(req)

    if isinstance(req, TypeOf) and bytes in req.types: return raw

    options = _alternatives(req)
    if options is not None: return _firstMatch(options, raw, coerceBody)

    if isinstance(req, (Nested, ListOf)): return json.loads(raw)
    if isinstance(req, TypeOf) and req.types[0] in (dict, list): return json.loads(raw)
    if isinstance(req, ExactMatch):
        if isinstance(req.expected, bytes): return raw
        if isinstance(req.expected, (dict, list)): return json.loads(raw)

    if isinstance(req, (TypeOf, ExactMatch, RegExMatch)): return coerceText(req, raw.decode("utf-8"))
    return raw #custom requirements get the untouched body
#ew ai slop