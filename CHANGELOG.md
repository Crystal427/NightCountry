# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-08-26

First tagged release candidate of the deterministic town sim: the five shipped
milestones consolidated as a known-good baseline. Mock-LLM boundary only; no
new features in this release.

### Added

- Deterministic CLI MVP: `validate`, `start`, `tick`, `render`, `observe`,
  `move`, `take`, `use`, `talk`, `run-days`, and `export-state` commands over
  validated JSON world configs, with persisted CLI state and equal-width
  ASCII map rendering (hidden-place filtering).
- Agent tiers: `MasterAgent`, `SlaveAgent`, and `NpcAgent` with
  full/routine/static persona policies.
- Social layer: directed relationship graph, interaction scoring,
  conservative relationship patches, disclosure gate, and deterministic
  seeded rumor propagation.
- Deterministic reflection system: daily logs and graph nodes are distilled
  (3-day evidence window, idempotent per day/evidence) into recallable
  insight nodes and `agents/<actor>/reflections.md`, surfaced through the
  existing visibility-filtered recall path.
- LLM boundary: `MockLLMAdapter` plus a GLM adapter for
  `https://open.bigmodel.cn/api/coding/paas/v4` (`glm-5.1`). `start` and
  `run-days` select the adapter through one helper: `--mock-llm` forces the
  mock, `GLM_API_KEY` enables live mode, neither raises an explicit
  `LLM_CONFIG_ERROR` (exit 2) instead of silently falling back.
- Rubric-scored eval: `scripts/run_glm_scenarios.py` covers the three
  boundary scenarios (master hidden arbitration, slave visible observation,
  NPC disclosure boundary); `agent_world/eval/rubrics.py` scores them
  deterministically (no LLM judge) and gates `--live` runs on rubric
  outcome (exit 3 on failure).
- Trigger-honoring daily event scheduler: date windows, seeded
  `probability_per_day`, deterministic daily weather, place visits, and
  relationship minimums; one-shot templates fire at most once, `repeat:
  daily` templates re-roll. The town never goes event-silent.
- Fully wired event effects: `create_tasks` (TaskRegistry), 
  `relationship_delta`, `create_rumor`, `spawn_item`, `reveal_place`,
  `master_alert`, and `conflict_id` state transitions.
- Secrets ledger: `configs/secrets.ledger.json` is authoritative for all
  roster-referenced secrets (holders, payload summary, visibility class,
  disclosure conditions); the talk path evaluates it and emits
  `secret.disclosed` / `secret.withheld` events. Config validation
  cross-checks roster secrets, event effect references, and trigger keys.
- Layered file memory: daily logs, JSONL graph nodes, private-memory
  filtering, and recall.

### Verification

- `python -m unittest discover -s tests`: 65 tests, OK (20 MVP + 7
  reflection + 16 LLM selection/eval + 22 content drop 2).
- Determinism: clean-slate 14-day mock-LLM runs (`run-days --days 14
  --seed 42`) executed twice produce byte-identical `export-state` output.
- Live-GLM path proven against a local OpenAI-shaped fake endpoint with
  `GLM_BASE_URL` override (same adapter code path, zero external network),
  including rubric pass and leak-mode failure modes.

[0.1.0]: https://github.com/Crystal427/NightCountry/releases/tag/v0.1.0
