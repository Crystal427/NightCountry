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
- Memory: layered file memory, daily logs, graph JSONL nodes, private-memory
  filtering, recall, and deterministic daily reflection into recallable
  insight nodes.
- LLM: deterministic `MockLLMAdapter` plus GLM-compatible adapter for
  `https://open.bigmodel.cn/api/coding/paas/v4` with `glm-5.1`.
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
