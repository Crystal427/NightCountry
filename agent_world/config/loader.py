from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .validator import (
    ConfigValidationError,
    raise_if_issues,
    validate_ascii_rows,
    validate_json_schema,
    validate_unique,
)


DEFAULT_CONFIG_PATH = Path("configs/system_config.default.json")


@dataclass(frozen=True)
class ProjectConfig:
    root: Path
    system: dict[str, Any]
    world: dict[str, Any]
    npc_roster: dict[str, Any]
    social_graph: dict[str, Any]
    events: dict[str, Any]
    items: dict[str, Any]
    prompt_registry: dict[str, Any]
    schemas: dict[str, dict[str, Any]]

    @property
    def config_dir(self) -> Path:
        return self.root / "configs"

    @property
    def prompt_dir(self) -> Path:
        return self.root / "prompts"


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise ConfigValidationError(f"CONFIG_NOT_FOUND: {path}", "CONFIG_NOT_FOUND") from exc
    except json.JSONDecodeError as exc:
        raise ConfigValidationError(f"CONFIG_JSON_INVALID: {path}: {exc}", "CONFIG_JSON_INVALID") from exc
    if not isinstance(data, dict):
        raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {path} root must be object")
    return data


def _schema_name_for_config(name: str) -> str | None:
    if name.startswith("world."):
        return "world_config.schema.json"
    if name.startswith("npc_roster."):
        return "npc_roster.schema.json"
    if name.startswith("social_graph."):
        return "relationship_edge.schema.json"
    if name.startswith("event_templates."):
        return "event.schema.json"
    if name.startswith("item_catalog."):
        return "item.schema.json"
    return None


def load_schemas(root: Path) -> dict[str, dict[str, Any]]:
    schemas_dir = root / "schemas"
    if not schemas_dir.exists():
        raise ConfigValidationError(f"CONFIG_NOT_FOUND: {schemas_dir}", "CONFIG_NOT_FOUND")
    return {path.name: read_json(path) for path in sorted(schemas_dir.glob("*.schema.json"))}


def load_project(config_path: str | Path = DEFAULT_CONFIG_PATH, validate: bool = True) -> ProjectConfig:
    config_path = Path(config_path)
    root = config_path.resolve().parents[1] if config_path.parent.name == "configs" else Path.cwd()
    system = read_json(config_path)
    paths = system.get("paths", {})
    if not isinstance(paths, dict):
        raise ConfigValidationError("CONFIG_SCHEMA_INVALID: system.paths must be object")

    def cfg(name: str) -> dict[str, Any]:
        raw = paths.get(name)
        if not isinstance(raw, str):
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: system.paths.{name} missing")
        return read_json(root / raw)

    schemas = load_schemas(root)
    project = ProjectConfig(
        root=root,
        system=system,
        world=cfg("world"),
        npc_roster=cfg("npc_roster"),
        social_graph=cfg("social_graph"),
        events=cfg("events"),
        items=cfg("items"),
        prompt_registry=cfg("prompt_registry"),
        schemas=schemas,
    )
    if validate:
        validate_project(project)
    return project


def validate_config_file(path: str | Path, root: str | Path | None = None) -> list[str]:
    path = Path(path)
    base = Path(root) if root else (path.resolve().parents[1] if path.parent.name == "configs" else Path.cwd())
    document = read_json(path)
    schemas = load_schemas(base)
    schema_name = _schema_name_for_config(path.name)
    if schema_name and schema_name in schemas:
        schema = schemas[schema_name]
        if path.name.startswith("social_graph."):
            for edge in document.get("edges", []):
                raise_if_issues(validate_json_schema(edge, schema))
        elif path.name.startswith("event_templates."):
            for event in document.get("event_templates", []):
                raise_if_issues(validate_json_schema(event, schema))
        elif path.name.startswith("item_catalog."):
            for item in document.get("items", []):
                raise_if_issues(validate_json_schema(item, schema))
        else:
            raise_if_issues(validate_json_schema(document, schema))
    return []


def validate_project(project: ProjectConfig) -> None:
    for file_name in sorted(project.config_dir.glob("*.json")):
        validate_config_file(file_name, project.root)

    validate_ascii_rows(project.world.get("ascii_map", {}).get("rows", []))
    validate_unique(project.world.get("places", []), "place_id", "world.places")
    validate_unique(project.npc_roster.get("npcs", []), "id", "npc_roster.npcs")
    validate_unique(project.events.get("event_templates", []), "event_id", "events.event_templates")
    validate_unique(project.items.get("items", []), "item_id", "items.items")

    place_ids = {place["place_id"] for place in project.world["places"]}
    for npc in project.npc_roster["npcs"]:
        for key in ("home_place_id", "work_place_id"):
            if npc.get(key) not in place_ids:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {npc['id']}.{key} points to unknown place")

    tier_counts: dict[str, int] = {}
    for npc in project.npc_roster["npcs"]:
        tier_counts[npc["sim_tier"]] = tier_counts.get(npc["sim_tier"], 0) + 1
    expected = project.npc_roster.get("npc_generation_policy", {}).get("tier_quota_default", {})
    for tier, count in expected.items():
        if tier_counts.get(tier) != count:
            raise ConfigValidationError(
                f"CONFIG_SCHEMA_INVALID: expected {count} {tier} NPCs, got {tier_counts.get(tier, 0)}"
            )
