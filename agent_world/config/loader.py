from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agent_world.runtime.scheduler import REPEAT_VALUES, TRIGGER_KEYS, WEATHER_VALUES
from agent_world.world.secrets import SECRET_VISIBILITY_CLASSES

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
    secrets: dict[str, Any]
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
    if name.startswith("secrets.ledger"):
        return "secrets_ledger.schema.json"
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
    secrets_path = paths.get("secrets")
    project = ProjectConfig(
        root=root,
        system=system,
        world=cfg("world"),
        npc_roster=cfg("npc_roster"),
        social_graph=cfg("social_graph"),
        events=cfg("events"),
        secrets=read_json(root / secrets_path) if isinstance(secrets_path, str) else {"secrets": []},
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
        elif path.name.startswith("secrets.ledger"):
            for secret in document.get("secrets", []):
                raise_if_issues(validate_json_schema(secret, schema))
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
    item_ids = {item["item_id"] for item in project.items["items"]}
    npc_ids = {npc["id"] for npc in project.npc_roster["npcs"]}

    _validate_secrets(project, npc_ids)
    _validate_event_triggers(project, place_ids, item_ids)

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


def _validate_iso_date(value: Any, path: str) -> None:
    if not isinstance(value, str):
        raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {path} must be an ISO date string")
    try:
        dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {path} is not an ISO date: {value}") from exc


def _validate_secrets(project: ProjectConfig, npc_ids: set[str]) -> None:
    secrets = project.secrets.get("secrets", [])
    validate_unique(secrets, "secret_id", "secrets.ledger")
    ledger_ids = {secret["secret_id"] for secret in secrets}
    for secret in secrets:
        secret_id = secret["secret_id"]
        holders = secret.get("holder_ids", [])
        if not holders:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {secret_id} has no holder_ids")
        for holder in holders:
            if holder not in npc_ids:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {secret_id} holder {holder} is not a roster NPC")
        if secret.get("visibility") not in SECRET_VISIBILITY_CLASSES:
            raise ConfigValidationError(
                f"CONFIG_SCHEMA_INVALID: {secret_id} visibility {secret.get('visibility')!r} not in "
                f"{sorted(SECRET_VISIBILITY_CLASSES)}"
            )
        disclosure = secret.get("disclosure", {})
        for key in ("trust_min", "familiarity_min"):
            value = disclosure.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 100:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {secret_id} disclosure.{key} must be 0..100")
        event_flag = disclosure.get("event_flag")
        if event_flag is not None and not isinstance(event_flag, str):
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {secret_id} disclosure.event_flag must be a string or null")
    for npc in project.npc_roster["npcs"]:
        for reference in npc.get("secrets") or []:
            if reference not in ledger_ids:
                raise ConfigValidationError(
                    f"CONFIG_SCHEMA_INVALID: {npc['id']} references secret {reference} missing from the secrets ledger"
                )


def _validate_event_triggers(project: ProjectConfig, place_ids: set[str], item_ids: set[str]) -> None:
    for template in project.events.get("event_templates", []):
        event_id = template["event_id"]
        trigger = template.get("trigger", {})
        unknown = sorted(set(trigger) - TRIGGER_KEYS)
        if unknown:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} trigger has unknown keys {unknown}")
        for key in ("date", "date_gte", "date_lte"):
            if key in trigger:
                _validate_iso_date(trigger[key], f"{event_id}.trigger.{key}")
        if trigger.get("weather") is not None and trigger["weather"] not in WEATHER_VALUES:
            raise ConfigValidationError(
                f"CONFIG_SCHEMA_INVALID: {event_id} trigger.weather {trigger['weather']!r} not in {sorted(WEATHER_VALUES)}"
            )
        if trigger.get("repeat") is not None and trigger["repeat"] not in REPEAT_VALUES:
            raise ConfigValidationError(
                f"CONFIG_SCHEMA_INVALID: {event_id} trigger.repeat {trigger['repeat']!r} not in {sorted(REPEAT_VALUES)}"
            )
        probability = trigger.get("probability_per_day")
        if probability is not None and (not isinstance(probability, (int, float)) or isinstance(probability, bool) or not 0 <= probability <= 1):
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} trigger.probability_per_day must be 0..1")
        if trigger.get("place_id") is not None and trigger["place_id"] not in place_ids:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} trigger.place_id points to unknown place")
        relationship_min = trigger.get("relationship_min")
        if relationship_min is not None:
            if not isinstance(relationship_min, dict) or not relationship_min:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} trigger.relationship_min must be a non-empty object")
            for key, value in relationship_min.items():
                if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 100:
                    raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} trigger.relationship_min.{key} must be 0..100")
        effects = template.get("effects", {})
        if effects.get("spawn_item") is not None and effects["spawn_item"] not in item_ids:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} effects.spawn_item {effects['spawn_item']!r} not in item catalog")
        for place in effects.get("reveal_place", []):
            if place not in place_ids:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} effects.reveal_place points to unknown place {place!r}")
        spawn_place = effects.get("spawn_place") or trigger.get("place_id")
        if effects.get("spawn_item") and spawn_place and spawn_place not in place_ids:
            raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} spawn place {spawn_place!r} points to unknown place")
        for name in effects.get("create_tasks", []):
            if not isinstance(name, str) or not name:
                raise ConfigValidationError(f"CONFIG_SCHEMA_INVALID: {event_id} effects.create_tasks entries must be non-empty strings")
