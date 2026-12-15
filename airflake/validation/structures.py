from __future__ import annotations

from typing import Any

from airflake.validation.base import Requirement, ValidationResult, coerce_requirement
from airflake.validation.primitives import Optional


class ListOf(Requirement):
    def __init__(
        self,
        item_schema: Any,
        *,
        min_items: int | None = None,
        max_items: int | None = None,
    ) -> None:
        self.item_req = coerce_requirement(item_schema)
        self.min_items = min_items
        self.max_items = max_items

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        if not isinstance(value, list):
            return ValidationResult.fail(
                path=path,
                message=f"Expected list, got {type(value).__name__}",
                expected="list",
            )

        if self.min_items is not None and len(value) < self.min_items:
            return ValidationResult.fail(
                path=path,
                message=f"Expected at least {self.min_items} items, got {len(value)}",
                expected=f"len >= {self.min_items}",
            )

        if self.max_items is not None and len(value) > self.max_items:
            return ValidationResult.fail(
                path=path,
                message=f"Expected at most {self.max_items} items, got {len(value)}",
                expected=f"len <= {self.max_items}",
            )

        result = ValidationResult.ok()
        for idx, item in enumerate(value):
            result.merge(self.item_req.validate(item, f"{path}[{idx}]"))
        return result

    def to_openapi_schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {
            "type": "array",
            "items": self.item_req.to_openapi_schema(),
        }
        if self.min_items is not None:
            schema["minItems"] = self.min_items
        if self.max_items is not None:
            schema["maxItems"] = self.max_items
        return schema


class Nested(Requirement):
    def __init__(self, schema: dict[str, Any], *, allow_extra: bool = False) -> None:
        self.fields: dict[str, Requirement] = {
            key: coerce_requirement(val) for key, val in schema.items()
        }
        self.allow_extra = allow_extra

    def validate(self, value: Any, path: str = "$") -> ValidationResult:
        if not isinstance(value, dict):
            return ValidationResult.fail(
                path=path,
                message=f"Expected dict, got {type(value).__name__}",
                expected="dict",
            )

        result = ValidationResult.ok()

        for key, req in self.fields.items():
            field_path = f"{path}.{key}"
            if key not in value:
                if isinstance(req, Optional):
                    continue
                result.merge(ValidationResult.fail(field_path, "Missing required field"))
                continue
            result.merge(req.validate(value[key], field_path))

        if not self.allow_extra:
            for extra_key in sorted(value.keys() - self.fields.keys()):
                result.merge(
                    ValidationResult.fail(f"{path}.{extra_key}", "Unexpected extra field")
                )

        return result

    def to_openapi_schema(self) -> dict[str, Any]:
        required = [k for k, req in self.fields.items() if not isinstance(req, Optional)]
        return {
            "type": "object",
            "properties": {k: req.to_openapi_schema() for k, req in self.fields.items()},
            "required": required,
            "additionalProperties": self.allow_extra,
        }