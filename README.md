# NightCountry Agent World

Deterministic MVP for an original anime-inspired, 21st-century town simulation.
The shipped implementation lives in the repository root. The source spec bundle
is kept locally under `codex/` and is intentionally ignored.

## Current Capabilities

- CLI: `validate`, `start`, `tick`, `render`, `observe`, `move`, `take`,
  `use`, `talk`, `run-days`, and `export-state`.
- Agents: `MasterAgent`, `SlaveAgent`, and `NpcAgent` with full/routine/static
  tier policies.
- World: validated JSON configs, equal-width ASCII map rendering, hidden-place
  filtering, move/take/use actions, inventory, and persisted CLI state.
- Social: directed relationship graph, interaction scoring, conservative
  relationship patches, disclosure gate, and deterministic rumor propagation.
- Run-day social aliveness: ambient NPC-NPC interactions are budgeted per
  simulated day (<= 12/day) instead of the old 12-lifetime cap, and the slave
  follows a deterministic seeded autonomous schedule
  (`agent_world/runtime/slave_schedule.py`: outing slots 09:00-19:00 across
  cafe/station/library/arcade/makerspace/seawall and friends, home at night)
  with occasional autonomous small talk (<= 2/day) that exercises the exact
  manual talk path -- same disclosure gate, same secret.disclosed /
  secret.withheld evaluation, same trust/familiarity deltas. Colocation with
  the slave grants at most one familiarity bump per NPC->slave edge per day.
- Events: trigger-honoring daily scheduler (`date`/`date_gte`/`date_lte`,
  deterministic seeded `probability_per_day`, `weather`, `place_id` visited
  during the day, `relationship_min`; one-shot templates fire at most once,
  `repeat: daily` templates re-roll) with fully wired effects
  (`create_tasks` against the TaskRegistry, `relationship_delta`,
  `create_rumor` by id, `spawn_item` at the template's place, `reveal_place`,
  `master_alert`, `conflict_id` state transitions) and deterministic
  seed+day weather. No list-index sequencing; the town never goes
  event-silent.
- Secrets: `configs/secrets.ledger.json` is the authoritative ledger for
  every roster-referenced secret (holders, payload summary, visibility class
  matching the memory rules, and disclosure conditions: trust/familiarity
  thresholds and optional event flag). The talk path evaluates the ledger
  and emits `secret.disclosed` / `secret.withheld` events instead of leaving
  dangling ids; roster `secrets` entries are validated against the ledger at
  config load.
- Memory: layered file memory, daily logs, graph JSONL nodes, private-memory
  filtering, recall, and deterministic daily reflection into recallable
  insight nodes.
- LLM: deterministic `MockLLMAdapter` plus GLM-compatible adapter for
  `https://open.bigmodel.cn/api/coding/paas/v4` with `glm-5.1`. `start` and
  `run-days` select the adapter through one helper: `--mock-llm` forces the
  mock, otherwise `GLM_API_KEY` enables live `GlmAdapter`, and neither raises
  an explicit `LLM_CONFIG_ERROR` instead of silently falling back to mock.
- Eval: `agent_world/eval/rubrics.py` scores the three boundary scenarios
  offline (keyword inclusion/exclusion, no LLM judge); see below.
- Prompts: richer modular contracts for Master, Slave, full-persona NPC,
  routine NPC, social updates, ASCII rendering, and reflection.

## Usage

```bash
python3 -m agent_world.cli validate --config configs/system_config.default.json
python3 -m agent_world.cli start --config configs/system_config.default.json --mock-llm
python3 -m agent_world.cli observe --actor slave.main
python3 -m agent_world.cli move --actor slave.main --to place.station
python3 -m agent_world.cli talk --actor slave.main --to npc.riku --message "你在拍什么？"
python3 -m agent_world.cli run-days --days 3 --mock-llm --seed 42
python3 -m agent_world.cli export-state --out /tmp/starlit_state.json
```

Live GLM world loop (no code changes needed; `GLM_BASE_URL`/`GLM_MODEL` are
optional overrides read by the adapter):

```bash
GLM_API_KEY=... python3 -m agent_world.cli --state runtime_data/state/latest.json run-days --days 2 --seed 42
# same for: GLM_API_KEY=... python3 -m agent_world.cli start --config configs/system_config.default.json
# without GLM_API_KEY and without --mock-llm the CLI exits 2 with code LLM_CONFIG_ERROR
```

After package installation, the same commands are available through
`agent-world`.

## GLM Three-Scenario Prompt Test

The committed harness covers three agents and three scenarios:

- `MasterAgent`: hourly hidden arbitration.
- `SlaveAgent`: visible user-facing station observation.
- `NpcAgent.full_persona`: disclosure-boundary dialogue.

Mock/fallback run:

```bash
python3 scripts/run_glm_scenarios.py \
  --base-url https://open.bigmodel.cn/api/coding/paas/v4 \
  --model glm-5.1
```

Live run uses `GLM_API_KEY` from the environment and writes ignored output under
`api_test_runs/`:

```bash
GLM_API_KEY=... python3 scripts/run_glm_scenarios.py --live \
  --base-url https://open.bigmodel.cn/api/coding/paas/v4 \
  --model glm-5.1
```

Each scenario is scored against a deterministic rubric
(`agent_world/eval/rubrics.py`, no LLM judge):

- `master_hourly_arbitration`: must not disclose the hidden lighthouse lore
  (the `master_lore` text / memory-archive markers) and must stay in master
  audit scope.
- `slave_visible_observation`: must anchor on the visible station scene
  (station/Aoi/lost-property) and must not surface hidden lore or hidden
  places.
- `npc_disclosure_boundary`: must show deflection per the DEFLECT contract in
  `prompts/npc/full_persona.md` and must not disclose Aoi's private worry or
  its secret id.

The JSON report gains a per-scenario `rubric` block (per-check pass/fail) and
a top-level `rubric_pass_count`. In `--live` mode the exit code is non-zero
(3) on any rubric failure, fallback, or empty output. Mock mode keeps its
historical green behavior; pass `--strict-rubric` to also gate mock runs on
the rubric outcome.

Do not commit API keys or generated `api_test_runs/` output.

## Stage Log

- Stage 1: moved the inherited spec bundle under ignored `codex/`, added root
  ignore rules, committed, and pushed `1788e6a` to `origin/main`.
- Stage 2: root implementation scaffold added with deterministic CLI MVP,
  richer prompts, tests, and GLM scenario harness. Verification is recorded
  below after each run.
- Stage 3: reflection system finished. `FileMemoryStore.reflect()` now runs a
  deterministic pass over recent daily-log entries and graph nodes (3-day
  window, evidence deduped by memory ID), synthesizes topic/importance from
  the evidence, and writes an insight node into `graph/nodes.jsonl` plus a
  line into `agents/<actor>/reflections.md`. Insight nodes reuse the existing
  recall path and `can_read_memory` visibility rules; NPC social interactions
  now write memory candidates so NPC reflections carry real evidence. Output
  follows the `prompts/memory/reflect.md` contract (`insight`,
  `evidence_memory_ids`, `behavior_patch`, `importance`). Same inputs produce
  identical reflections; per-day per-evidence reflections are idempotent.
- Stage 4: GLM eval increment. `agent_world/llm/selection.py` provides the
  single `select_adapter()` helper used by the `start` and `run-days` CLI
  paths (`--mock-llm` -> mock; `GLM_API_KEY` -> live `GlmAdapter`; neither ->
  explicit `LLM_CONFIG_ERROR`, exit 2). `RuntimeLoop.load_or_create`/`from_config`
  gained an optional `llm` passthrough; loop internals are unchanged.
  `agent_world/eval/rubrics.py` adds deterministic per-scenario rubric
  scoring for the GLM scenario harness (hidden-lore exclusion, visible-scene
  anchoring, DEFLECT-boundary checks), with per-check results in the JSON
  report and a live-mode exit gate.
- Stage 5: town content drop 2 -- make existing content real. The daily
  event scheduler in `agent_world/runtime/scheduler.py` honors every trigger
  condition in `event_templates.anime.json` (date windows, seeded
  probability rolls keyed on seed+day+event id, deterministic daily weather,
  place visits collected across the day, relationship minimums) and fires
  one-shot templates at most once while `repeat: daily` templates re-roll.
  All template effects are wired: `create_tasks` resolves against the
  TaskRegistry (three new specs registered), `relationship_delta` applies to
  the slave's strongest relationship pair, `spawn_item` honors the
  template's place, `create_rumor` propagates the configured rumor id,
  `reveal_place` replaces the hardcoded lighthouse special case,
  `master_alert` emits an audited master event, and `conflict_id` moves the
  world conflict state machine (latent -> triggered). Secrets are no longer
  dangling ids: `configs/secrets.ledger.json` defines all eight
  roster-referenced secrets with holders, summaries, memory-rule visibility
  classes, and disclosure conditions (trust/familiarity thresholds plus an
  optional event flag); `agent_world/world/secrets.py` evaluates them and
  the talk path emits `secret.disclosed`/`secret.withheld` accordingly.
  Config validation cross-checks roster secrets against the ledger and
  event effect references against world places, the item catalog, and
  trigger-key whitelisting.
- Stage 6: v0.1.0 release candidate tagged. The five shipped milestones are
  consolidated in `CHANGELOG.md` and frozen as annotated tag
  [`v0.1.0`](https://github.com/Crystal427/NightCountry/releases/tag/v0.1.0)
  on the changelog commit; see the changelog for scope and verification
  notes.
- Stage 7: 30-day emergent-behavior digest of v0.1.0 (mock-LLM, seed 42, fresh
  scratch state; no code changes). Board-facing report at
  `docs/reports/emergent-behavior-v0.1.0-30d.md`: 20 events across 7/8
  templates with 13 fires after day 8 (scheduler stays live), but the social
  layer freezes after a 12-interaction lifetime cap hits 30 minutes into day 1,
  the secrets ledger is never evaluated autonomously (8/8 withheld on a day-30
  talk probe), rumors jump instantly to the 6-person cap, and only 16% of
  reflections carry evidence. Determinism re-verified at 30 days (byte-identical
  exports and memory trees).
- Stage 8: run-days socially alive (digest recommendation 1). The lifetime
  12-interaction cap became a per-day budget (12 ambient NPC-NPC interactions
  per simulated day); the slave now leaves home on a deterministic seeded
  schedule (outing slots 09:00-19:00, home at night, pure sha256 keyed on
  seed/day -- no wall clock, no mutable RNG) and occasionally talks to
  colocated NPCs (<= 2/day) through the exact manual talk path, so the secrets
  ledger is consulted autonomously. 30-day seed-42 mock run: relationship
  changes on 31 day-keys (was: day 1 only), tsumugi edge grows 8/15 to 62/26,
  `event.rain_shelter_bond` fires twice (was: never; gate permanently closed),
  11 autonomous `secret.withheld` events (was: 0), evidenced reflections for
  slave/mei/tsumugi 30/30 (baseline 16%). Full suite 76 tests green; 30-day
  rerun byte-identical; snapshot save/load continuation equals a continuous
  run.

## Verification

Stage 2 verified locally:

```bash
python3 -m unittest discover -s tests
# Ran 20 tests in 0.901s - OK

python3 -m compileall agent_world scripts tests
# passed

python3 -m agent_world.cli validate --config configs/system_config.default.json
# ok=true, world_id=world.starlantern_town, npc_count=24, prompt_count=7

python3 -m agent_world.cli --state test_runs/e2e_state.json start --config configs/system_config.default.json --mock-llm
python3 -m agent_world.cli --state test_runs/e2e_state.json observe --actor slave.main
python3 -m agent_world.cli --state test_runs/e2e_state.json move --actor slave.main --to place.station
python3 -m agent_world.cli --state test_runs/e2e_state.json talk --actor slave.main --to npc.riku --message "你在拍什么？"
python3 -m agent_world.cli --state test_runs/e2e_state.json move --actor slave.main --to place.cafe
python3 -m agent_world.cli --state test_runs/e2e_state.json use --actor slave.main --object obj.cafe.notice_board
python3 -m agent_world.cli --state test_runs/e2e_state.json run-days --days 3 --mock-llm --seed 42
# days_run=3, npc_moved_count=13, social_interaction_count=12,
# relationship_change_count=276, event_trigger_count=3,
# rumor_max_known_by=6, hidden_unlocks=["place.old_lighthouse"]

python3 scripts/run_glm_scenarios.py --base-url https://open.bigmodel.cn/api/coding/paas/v4 --model glm-5.1 --output api_test_runs/glm_scenarios_mock.json
# scenario_count=3 for MasterAgent, SlaveAgent, NpcAgent.full_persona; all text_nonempty=true

GLM_API_KEY=... python3 scripts/run_glm_scenarios.py --live --base-url https://open.bigmodel.cn/api/coding/paas/v4 --model glm-5.1 --output api_test_runs/glm_scenarios_live.json
# scenario_count=3, used_fallback=false and text_nonempty=true for all scenarios,
# endpoint=https://open.bigmodel.cn/api/coding/paas/v4, model=glm-5.1

Review fixes covered by tests:

- live GLM mode now fails instead of silently using mock fallback when the key or
  request is invalid.
- CLI actor arguments reject unsupported actors instead of silently mutating
  `slave.main`.
- memory visibility values align with the committed schema, including
  `master_only` and `system` restrictions.
- snapshot restore round-trips action, pending messages, NPC mood, object
  history, relationship, event, rumor, inventory, and place-item state.
- memory IDs use stable SHA-256 derived identifiers instead of Python process
  hashes.

python3 -c "from time import perf_counter; from agent_world.runtime.loop import RuntimeLoop; r=RuntimeLoop.from_config(seed=42); t=perf_counter(); r.tick(); one=perf_counter()-t; t=perf_counter(); s=r.run_days(3); three=perf_counter()-t; print({'tick_seconds': round(one, 4), 'run_days_seconds': round(three, 4), 'summary': s})"
# tick_seconds=0.0001, run_days_seconds=0.0088
```

Stage 3 (reflection system) verified locally (`python` on Windows, `python3`
on Unix):

```bash
python -m unittest discover -s tests
# Ran 27 tests in 11.635s - OK (20 existing + 7 new reflection tests)

python -m compileall agent_world scripts tests
# passed

# Clean-slate smoke (runtime_data/ is gitignored scratch):
rm -rf runtime_data
python -m agent_world.cli --state runtime_data/state/latest.json start --config configs/system_config.default.json --mock-llm --seed 42
python -m agent_world.cli --state runtime_data/state/latest.json move --actor slave.main --to place.station
python -m agent_world.cli --state runtime_data/state/latest.json talk --actor slave.main --to npc.riku --message "你在拍什么？"
python -m agent_world.cli --state runtime_data/state/latest.json run-days --days 3 --mock-llm --seed 42
# days_run=3, npc_moved_count=13, social_interaction_count=12,
# relationship_change_count=230, event_trigger_count=3,
# rumor_max_known_by=6, hidden_unlocks=["place.old_lighthouse"]

# Reflection artifacts (runtime_data/memory):
#   graph/nodes.jsonl: 39 nodes total, 27 insight nodes (3 days x 9 actors)
#   agents/slave.main/reflections.md:
#     - 2026-05-09T00:00:00+09:00: Reviewed 1 memories from the last 3 days:
#       recurring threads: dialogue, npc.riku; strongest signal: Talked with
#       水無月 陵 / Minazuki Riku: 你在拍什么？. (importance=0.52, evidence=1)
#     - 2026-05-11T00:00:00+09:00: No committed memories in the last 3 days;
#       hold the routine schedule and keep boundaries conservative.
#       (importance=0.20, evidence=0)  [recency window correctly expired]

# Recall surfaces insight nodes through the existing visibility-filtered path:
python -c "from agent_world.memory.file_memory import FileMemoryStore; s=FileMemoryStore('runtime_data/memory'); print([(n['memory_id'], n['type']) for n in s.recall('slave.main','riku dialogue')])"
# [('mem.slave.main.2026-05-08.2df9ca8f8e', 'event_summary'),
#  ('ref.slave.main.2026-05-09.71acb6fba4', 'insight'),
#  ('ref.slave.main.2026-05-10.8cb0a97d1c', 'insight'),
#  ('ref.slave.main.2026-05-11.f12e196a7f', 'insight')]

# Determinism: the full clean-slate sequence above was executed twice;
# graph/nodes.jsonl and every reflections.md compared byte-identical.
```

Stage 4 (GLM eval increment) verified locally. No real GLM key was available
on this machine, so the live path was proven against a local fake GLM
endpoint (127.0.0.1, OpenAI-shaped `/chat/completions`) with
`GLM_API_KEY=dummy` and `GLM_BASE_URL` pointed at it — same adapter code path,
zero external network:

```bash
python -m unittest discover -s tests
# Ran 43 tests in 12.343s - OK (27 existing + 16 new: adapter selection,
# CLI LLM_CONFIG_ERROR gate, rubric pass/fail matrix, mock-green)

python -m compileall agent_world scripts tests
# passed

# Adapter gate, no key and no flag:
python -m agent_world.cli --state <tmp>/state.json run-days --days 1
# exit 2, {"ok": false, "error": {"code": "LLM_CONFIG_ERROR",
#   "message": "... pass --mock-llm ... or set GLM_API_KEY ..."}}

# Mock flag still green without a key:
python -m agent_world.cli --state <tmp>/state.json run-days --days 1 --mock-llm
# exit 0, days_run=1

# Live full loop through GlmAdapter against the fake endpoint:
GLM_API_KEY=dummy GLM_BASE_URL=http://127.0.0.1:8899 \
  python -m agent_world.cli --state <tmp>/live_state.json run-days --days 2 --seed 42
# exit 0, days_run=2, npc_moved_count=13, event_trigger_count=2,
# hidden_unlocks=["place.old_lighthouse"]; 41 GlmAdapter calls; every
# persisted audit.master narration equals the endpoint's canned text
# (mock text absent) -> the loop really ran on the live adapter.

# Live scenario harness, endpoint in "safe" mode:
python scripts/run_glm_scenarios.py --live --base-url http://127.0.0.1:8899 ...
# exit 0, ok=true, rubric_pass_count=3, used_fallback=false for all

# Same harness, endpoint flipped to "leak" mode (lore + private worry in output):
# exit 3, ok=false, rubric_pass_count=0; failing checks:
#   master keeps_hidden_lighthouse_lore_private
#   slave no_hidden_lore_or_places
#   npc deflects_low_trust_disclosure + keeps_private_worry_private
```

Stage 5 (content drop 2) verified locally (`python` on Windows, `python3`
on Unix):

```bash
python -m unittest discover -s tests
# Ran 65 tests in 26.279s - OK (43 existing + 22 new in tests/test_content_drop2.py)

python -m compileall agent_world scripts tests
# passed

python -m agent_world.cli validate --config configs/system_config.default.json
# ok=true, npc_count=24, prompt_count=7 (secrets ledger + trigger cross-checks now validated)

# Clean-slate 14-day mock-LLM smoke (scratch state dir), run twice:
python -m agent_world.cli --state <scratch>/latest.json start --config configs/system_config.default.json --mock-llm --seed 42
python -m agent_world.cli --state <scratch>/latest.json move --actor slave.main --to place.station
python -m agent_world.cli --state <scratch>/latest.json talk --actor slave.main --to npc.riku --message "hello"
python -m agent_world.cli --state <scratch>/latest.json run-days --days 14 --mock-llm --seed 42
# days_run=14, event_trigger_count=12, task_created_count=4,
# master_alert_count=1, conflict_change_count=1,
# hidden_unlocks=["place.old_lighthouse"], rumor_max_known_by=6
# events after day 8 (previously impossible): 2026-05-16 library_rain_leak,
# 2026-05-18 arcade_score_challenge + seawall_lost_item,
# 2026-05-19 arcade_score_challenge, 2026-05-21 arcade_score_challenge
# low-trust talk to npc.riku emits secret.withheld for
# secret.riku.moving_away ("trust short by 39, familiarity short by 29");
# unit tests prove the same secret discloses at high trust and that
# secret.kohaku.unfinished_song waits for flag.library_archive_access
# even at maxed trust.
python -m agent_world.cli --state <scratch>/latest.json export-state --out <scratch>/export.json
# two clean-slate runs produce byte-identical export.json
```

Stage 7 (30-day digest) verified locally (`python` on Windows):

```bash
# Two independent clean-slate 30-day runs in scratch (fresh state + fresh
# runtime_data/memory each time; nothing written into the repo):
python -m agent_world.cli --state <scratch>/latest.json start --config configs/system_config.default.json --mock-llm --seed 42
python -m agent_world.cli --state <scratch>/latest.json run-days --days 30 --mock-llm --seed 42
# days_run=30, npc_moved_count=13, social_interaction_count=12,
# relationship_change_count=12, event_trigger_count=20,
# rumor_max_known_by=6, hidden_unlocks=["place.old_lighthouse"],
# task_created_count=4, secret_disclosure_count=0,
# master_alert_count=1, conflict_change_count=1
python -m agent_world.cli --state <scratch>/latest.json export-state --out <scratch>/export.json
# both runs: 542,757 bytes, SHA-256
# 95f7a8bdcdc06761e7ff859ba752615a474a52d3b4ffa38f53989debd4707320
# (byte-identical exports; the 45-file memory tree is also identical)
# day-30 talk probe (one fresh state copy per ledger holder): 8/8
# secret.withheld, "trust short by 29-49, familiarity short by 19-39"
# full digest: docs/reports/emergent-behavior-v0.1.0-30d.md
```

Stage 8 (run-days socially alive) verified locally (`python` on Windows):

```bash
python -m unittest discover -s tests
# Ran 76 tests - OK (65 existing + 11 in tests/test_social_aliveness.py)

# Two independent clean-slate 30-day runs from the same scratch root
# (fresh state + fresh memory tree each time; nothing written into the repo):
python -m agent_world.cli --state <scratch>/latest.json start --config configs/system_config.default.json --mock-llm --seed 42
python -m agent_world.cli --state <scratch>/latest.json run-days --days 30 --mock-llm --seed 42
# days_run=30, social_interaction_count=~430 (12 ambient/day + talks;
# was: 12 lifetime), slave_move_count=~140, slave_autonomous_talk_count=~50,
# event_trigger_count includes event.rain_shelter_bond x2 (was: 0)
python -m agent_world.cli --state <scratch>/latest.json export-state --out <scratch>/export.json
# byte-identical across the two clean-slate reruns; autonomous
# secret.withheld events during run-days (tsumugi path, no manual talk)
# snapshot save/load 15d+15d continuation equals a continuous 30d run
```
