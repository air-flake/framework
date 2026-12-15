from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

@dataclass(slots=True, frozen=True)
class ValidationIssue:
    path: str
    message: str
    expected: str | None = None

    def to_dict(self, *, hide_details: bool = False) -> dict[str, Any]:
        if hide_details:
            return {"path": self.path, "message": "Invalid value"}
        data: dict[str, Any] = {"path": self.path, "message": self.message}
        if self.expected is not None:
            data["expected"] = self.expected
        return data


@dataclass(slots=True)
class ValidationResult:
    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)

    @classmethod
    def ok(cls) -> ValidationResult:
        return cls(valid=True)

    @classmethod
    def fail(cls, path: str, message: str, expected: str | None = None) -> ValidationResult:
        return cls(
            valid=False,
            issues=[ValidationIssue(path=path, message=message, expected=expected)],
        )

    def merge(self, other: ValidationResult) -> None:
        if not other.valid:
            self.valid = False
            self.issues.extend(other.issues)

    def to_dict(self, *, hide_details: bool = False) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "issues": [issue.to_dict(hide_details=hide_details) for issue in self.issues],
        }


class Requirement(ABC):
    """Abstract base class for all Airflake validation rules."""

    @abstractmethod
    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        """Validates 'value' and returns a structured ValidationResult."""

    @abstractmethod
    def to_openapi_schema(self) -> dict[str, Any]:
        """Exports the rule as an OpenAPI 3.1 compatible JSON Schema dict."""


def coerce_requirement(spec: Any) -> Requirement:
    """Normalizes raw Python types, dicts, or literals into Requirement instances."""
    from airflake.validation.primitives import ExactMatch, TypeOf
    from airflake.validation.structures import Nested

    if isinstance(spec, Requirement):
        return spec
    if isinstance(spec, dict):
        return Nested(spec)
    if isinstance(spec, type):
        return TypeOf(spec)
    return ExactMatch(spec)