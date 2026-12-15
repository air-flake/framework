from __future__ import annotations

import re
from typing import Any

from airflake.validation.base import Requirement, ValidationResult, coerce_requirement


class Optional(Requirement):
    """Allows a field to be omitted or None; validates against 'inner' otherwise."""

    def __init__(self, inner: Any) -> None:
        self.inner = coerce_requirement(inner)

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        if value is None:
            return ValidationResult.ok()
        return self.inner.validate(value, path)

    def to_openapi_schema(self) -> dict[str, Any]:
        schema = self.inner.to_openapi_schema()
        schema["nullable"] = True
        return schema


class TypeOf(Requirement):
    _OPENAPI_TYPES: dict[type, dict[str, Any]] = {
        str: {"type": "string"},
        int: {"type": "integer"},
        float: {"type": "number"},
        bool: {"type": "boolean"},
        dict: {"type": "object"},
        list: {"type": "array"},
    }

    def __init__(self, *types: type) -> None:
        if not types:
            raise ValueError("TypeOf requires at least one type.")
        self.types = types

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        for expected in self.types:
            # Bool inherits from int
            if expected is int and isinstance(value, bool):
                continue
            if isinstance(value, expected):
                return ValidationResult.ok()

        expected_names = " | ".join(t.__name__ for t in self.types)
        return ValidationResult.fail(
            path=path,
            message=f"Expected type {expected_names}, got {type(value).__name__}",
            expected=expected_names,
        )

    def to_openapi_schema(self) -> dict[str, Any]:
        schemas = [self._OPENAPI_TYPES.get(t, {}) for t in self.types]
        return schemas[0] if len(schemas) == 1 else {"anyOf": schemas}


class ExactMatch(Requirement):
    def __init__(self, expected: Any) -> None:
        self.expected = expected

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        # Strict type check (Prevents 1 == True or 0 == False false positives)
        if type(value) is not type(self.expected) or value != self.expected:
            return ValidationResult.fail(
                path=path,
                message=f"Expected exact value {self.expected!r}, got {value!r}",
                expected=repr(self.expected),
            )
        return ValidationResult.ok()

    def to_openapi_schema(self) -> dict[str, Any]:
        return {"enum": [self.expected]}



class AnyOf(Requirement):
    def __init__(self, *options: Any) -> None:
        if not options:
            raise ValueError("AnyOf requires at least one option.")
        self.options = [coerce_requirement(opt) for opt in options]

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        for option in self.options:
            if option.validate(value, path).valid:
                return ValidationResult.ok()

        expected_desc = " | ".join(
            repr(opt.expected) if isinstance(opt, ExactMatch) else opt.__class__.__name__
            for opt in self.options
        )
        return ValidationResult.fail(
            path=path,
            message=f"Value {value!r} did not match any allowed option",
            expected=expected_desc,
        )

    def to_openapi_schema(self) -> dict[str, Any]:
        return {"anyOf": [opt.to_openapi_schema() for opt in self.options]}


class RegExMatch(Requirement):
    def __init__(self, pattern: str | re.Pattern[str], *, full_match: bool = True) -> None:
        self.regex = re.compile(pattern) if isinstance(pattern, str) else pattern
        self.full_match = full_match

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        if not isinstance(value, str):
            return ValidationResult.fail(
                path=path,
                message=f"Expected str for regex match, got {type(value).__name__}",
                expected="str",
            )

        matched = (
            self.regex.fullmatch(value) is not None
            if self.full_match
            else self.regex.search(value) is not None
        )
        if not matched:
            return ValidationResult.fail(
                path=path,
                message=f"String {value!r} does not match pattern {self.regex.pattern!r}",
                expected=f"regex({self.regex.pattern})",
            )
        return ValidationResult.ok()
    
    def to_openapi_schema(self) -> dict[str, Any]:
        return {"type": "string", "pattern": self.regex.pattern}