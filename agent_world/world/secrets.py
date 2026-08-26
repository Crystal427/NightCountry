from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# Visibility classes mirror the memory visibility rules enforced by
# agent_world.memory.file_memory.can_read_memory.
SECRET_VISIBILITY_CLASSES = {"public", "shared", "private", "master_only", "system"}


@dataclass(frozen=True)
class Secret:
    secret_id: str
    holder_ids: tuple[str, ...]
    summary: str
    visibility: str
    trust_min: int
    familiarity_min: int
    event_flag: str | None

    def disclosure_conditions(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "trust_min": self.trust_min,
            "familiarity_min": self.familiarity_min,
        }
        if self.event_flag:
            payload["event_flag"] = self.event_flag
        return payload


class SecretLedger:
    """Authoritative ledger for every roster-referenced secret.

    A secret becomes disclosable only when the holder's directed
    relationship edge toward the requester clears the trust/familiarity
    thresholds and the optional event flag is set. Matching verdicts are
    used by the runtime talk path to emit secret.disclosed / secret.withheld
    events instead of leaving secrets as dangling ids.
    """

    def __init__(self, secrets: dict[str, Secret]) -> None:
        self.secrets = secrets

    @classmethod
    def from_config(cls, data: dict[str, Any]) -> "SecretLedger":
        secrets: dict[str, Secret] = {}
        for entry in data.get("secrets", []):
            disclosure = entry.get("disclosure", {})
            secrets[entry["secret_id"]] = Secret(
                secret_id=entry["secret_id"],
                holder_ids=tuple(entry.get("holder_ids", [])),
                summary=entry.get("summary", ""),
                visibility=entry.get("visibility", "private"),
                trust_min=int(disclosure.get("trust_min", 0)),
                familiarity_min=int(disclosure.get("familiarity_min", 0)),
                event_flag=disclosure.get("event_flag"),
            )
        return cls(secrets)

    def for_holder(self, holder_id: str) -> list[Secret]:
        return [secret for secret in self.secrets.values() if holder_id in secret.holder_ids]

    def evaluate(self, secret: Secret, edge: dict[str, Any], flags: dict[str, Any]) -> dict[str, Any]:
        if secret.event_flag and not flags.get(secret.event_flag):
            return {
                "allow": False,
                "mode": "withheld",
                "reason": f"waiting for event flag {secret.event_flag}",
            }
        trust_gap = max(0, secret.trust_min - int(edge.get("trust", 0)))
        familiarity_gap = max(0, secret.familiarity_min - int(edge.get("familiarity", 0)))
        if trust_gap or familiarity_gap:
            return {
                "allow": False,
                "mode": "withheld",
                "reason": f"trust short by {trust_gap}, familiarity short by {familiarity_gap}",
            }
        return {
            "allow": True,
            "mode": "full",
            "reason": "disclosure conditions met",
        }
