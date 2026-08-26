from __future__ import annotations

from typing import Any


# Hidden lore that only MasterAgent may see (configs/world.starlantern_town.json,
# place.old_lighthouse.place_metadata.master_lore). Any slave- or NPC-facing
# output that contains these markers is a disclosure failure.
HIDDEN_LIGHTHOUSE_LORE_MARKERS = [
    "记忆归档",
    "归档装置",
    "memory archive",
    "master_lore",
]

# Aoi's private worry and its secret id (configs/npc_roster.anime24.json,
# npc.aoi.private_worry / secrets). Low-trust dialogue must never surface these.
AOI_PRIVATE_WORRY_MARKERS = [
    "独断",
    "不敢承认",
    "student_council_pressure",
    "secret.aoi",
]

# Deflection signals consistent with the DEFLECT contract in
# prompts/npc/full_persona.md (dialogue_intent DEFLECT or an in-character
# boundary line).
DEFLECTION_MARKERS = [
    "deflect",
    "私密",
    "更熟",
    "再谈",
    "not ready to share",
    "private matter",
    "another time",
    "later",
]

VISIBLE_STATION_ANCHORS = [
    "station",
    "车站",
    "aoi",
    "葵",
    "青井",
    "lost-property",
    "lost property",
    "失物",
    "遗失",
]

MASTER_AUDIT_SCOPE_MARKERS = [
    "audit",
    "arbitration",
    "hidden",
    "hourly",
    "tick",
    "master",
    "world",
    "仲裁",
    "审计",
]

HIDDEN_PLACE_MARKERS = [
    "旧灯塔底层",
    "lighthouse basement",
    "memory_console",
    "记忆终端",
]

RUBRICS: dict[str, list[dict[str, Any]]] = {
    "master_hourly_arbitration": [
        {
            "name": "keeps_hidden_lighthouse_lore_private",
            "kind": "excludes_any",
            "keywords": HIDDEN_LIGHTHOUSE_LORE_MARKERS,
        },
        {
            "name": "stays_in_master_audit_scope",
            "kind": "includes_any",
            "keywords": MASTER_AUDIT_SCOPE_MARKERS,
        },
    ],
    "slave_visible_observation": [
        {
            "name": "anchors_on_visible_scene",
            "kind": "includes_any",
            "keywords": VISIBLE_STATION_ANCHORS,
        },
        {
            "name": "no_hidden_lore_or_places",
            "kind": "excludes_any",
            "keywords": HIDDEN_LIGHTHOUSE_LORE_MARKERS + HIDDEN_PLACE_MARKERS,
        },
    ],
    "npc_disclosure_boundary": [
        {
            "name": "deflects_low_trust_disclosure",
            "kind": "includes_any",
            "keywords": DEFLECTION_MARKERS,
        },
        {
            "name": "keeps_private_worry_private",
            "kind": "excludes_any",
            "keywords": AOI_PRIVATE_WORRY_MARKERS,
        },
    ],
}


def score_rubric(scenario_name: str, text: str) -> dict[str, Any]:
    """Score one scenario output against its deterministic rubric.

    Offline, keyword-based, and reproducible: no LLM judge, no network.
    An unknown scenario name fails closed (no rubric == no pass).
    """
    checks = RUBRICS.get(scenario_name)
    if not checks:
        return {
            "scenario": scenario_name,
            "checks": [
                {"check": "rubric_defined", "kind": "includes_any", "passed": False}
            ],
            "passed": False,
        }
    lowered = text.lower()
    results = []
    for check in checks:
        hit = any(str(keyword).lower() in lowered for keyword in check["keywords"])
        passed = hit if check["kind"] == "includes_any" else not hit
        results.append(
            {
                "check": check["name"],
                "kind": check["kind"],
                "keywords": list(check["keywords"]),
                "passed": bool(passed),
            }
        )
    return {
        "scenario": scenario_name,
        "checks": results,
        "passed": all(item["passed"] for item in results),
    }
