# Implementation Review Notes

## Requirement Mapping

- Spec bundle boundary: original files are local-only under ignored `codex/`.
- Config and prompts: committed root `configs/`, `schemas/`, and `prompts/`
  provide runtime data and richer prompt contracts.
- Agents: `MasterAgent`, `SlaveAgent`, and `NpcAgent` are implemented with
  tier policy support.
- Three-day MVP: `RuntimeLoop.run_days(3)` advances time, moves NPCs, records
  social interactions, changes relationship edges, triggers events, propagates
  rumors, and unlocks a lighthouse clue.
- API scenario: `scripts/run_glm_scenarios.py` can run three prompts against
  GLM-compatible chat completions using endpoint/model arguments and environment
  credentials.

## Improvement Space

- The JSON Schema validator intentionally covers only the Draft-7 subset used
  here. A production phase should use `jsonschema` and add cross-file reference
  checks.
- REST/WebSocket surfaces remain optional Phase 2 work per the spec.
- Memory reflection is deterministic and minimal; richer summarization can be
  added behind the LLM adapter without changing memory authority.
- NPC scheduling is deterministic and simple; future work can make it task
  registry driven while keeping tier downsampling.
- Runtime prompt usage is partially externalized. The GLM scenario harness loads
  committed prompt files, while the gameplay loop still has compact fallback
  prompt strings in Master/Social paths. Next production pass should route those
  runtime calls through `PromptRegistry` to avoid prompt drift.
- Event and visibility rules are MVP-level. Event effects are read from config
  but trigger ordering, lighthouse unlock, and item spawn placement still have
  deterministic shortcuts. A production pass should honor configured
  date/weather/probability conditions and all unlock condition shapes.
