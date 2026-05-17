from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ConfigValidationError(ValueError):
    """Raised when a configuration document fails schema or semantic checks."""

    def __init__(self, message: str, code: str = "CONFIG_SCHEMA_INVALID") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ValidationIssue:
    path: str
    message: str
    code: str = "CONFIG_SCHEMA_INVALID"


def _type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def validate_json_schema(document: Any, schema: dict[str, Any], path: str = "$") -> list[ValidationIssue]:
    """Validate the Draft-7 subset used by this project without third-party deps."""

    issues: list[ValidationIssue] = []
    schema_types = schema.get("type")
    if isinstance(schema_types, str):
        schema_types = [schema_types]
    if schema_types and not any(_type_matches(document, item) for item in schema_types):
        issues.append(ValidationIssue(path, f"expected type {schema_types}, got {type(document).__name__}"))
        return issues

    if "enum" in schema and document not in schema["enum"]:
        issues.append(ValidationIssue(path, f"expected one of {schema['enum']!r}, got {document!r}"))

    if isinstance(document, dict):
        for key in schema.get("required", []):
            if key not in document:
                issues.append(ValidationIssue(f"{path}.{key}", "missing required field"))
        properties = schema.get("properties", {})
        for key, subschema in properties.items():
            if key in document:
                issues.extend(validate_json_schema(document[key], subschema, f"{path}.{key}"))

    if isinstance(document, list):
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(document):
                issues.extend(validate_json_schema(item, item_schema, f"{path}[{index}]"))

    if isinstance(document, (int, float)) and not isinstance(document, bool):
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        if minimum is not None and document < minimum:
            issues.append(ValidationIssue(path, f"value {document!r} is less than minimum {minimum!r}"))
        if maximum is not None and document > maximum:
            issues.append(ValidationIssue(path, f"value {document!r} is greater than maximum {maximum!r}"))

    if isinstance(document, str):
        max_length = schema.get("maxLength")
        min_length = schema.get("minLength")
        if max_length is not None and len(document) > max_length:
            issues.append(ValidationIssue(path, f"string length exceeds {max_length}"))
        if min_length is not None and len(document) < min_length:
            issues.append(ValidationIssue(path, f"string length below {min_length}"))

    return issues


def raise_if_issues(issues: list[ValidationIssue]) -> None:
    if issues:
        first = issues[0]
        raise ConfigValidationError(f"{first.code}: {first.path}: {first.message}", first.code)


def validate_ascii_rows(rows: list[str]) -> None:
    if not rows:
        raise ConfigValidationError("CONFIG_SCHEMA_INVALID: ascii_map.rows must not be empty")
    widths = {len(row) for row in rows}
    if len(widths) != 1:
        raise ConfigValidationError("CONFIG_SCHEMA_INVALID: ascii_map.rows must be equal width")


def validate_unique(items: list[dict[str, Any]], key: str, path: str) -> None:
    seen: set[str] = set()
    for item in items:
        value = item.get(key)
        if not isinstance(value, str):
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {path} item missing string {key}")
        if value in seen:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: duplicate {key} {value!r} in {path}")
        seen.add(value)
