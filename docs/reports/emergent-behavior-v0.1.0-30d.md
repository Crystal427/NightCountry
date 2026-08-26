# Emergent-Behavior Digest: v0.1.0, 30-Day Mock Run

- **Build**: v0.1.0 @ `f908245` (five shipped increments, no new code for this digest)
- **Run**: `start` → `run-days --days 30` → `export-state`, mock-LLM, seed 42,
  `configs/system_config.default.json`, fresh state in scratch (nothing written to the repo)
- **Window**: 2026-05-08 → 2026-06-07 (30 sim days), runtime well under one second
- **Headline**: the deterministic core is rock solid (byte-identical reruns) and the
  event calendar stays alive past day 8, but the social layer freezes 30 minutes into
  day 1, the secret ledger is never even evaluated autonomously, and the long-horizon
  calendar collapses into a single repeating arcade event.

## TL;DR scoreboard

| Dimension | Result | Verdict |
| --- | --- | --- |
| Events fired | 20 fires, 7/8 templates, 13 fires after day 8 | Alive but arcade-heavy |
| Secrets | 0 disclosed, 0 withheld, 8/8 gated on day-30 probe | Structurally unreachable autonomously |
| Relationships | +9 new edges (all day 1), 0 changed after, 0 negative | Frozen after 30 sim-minutes |
| Rumors | 2/2 rumors, each to the 6-person cap in one day | Instant, capped, order-fixed |
| Reflections | 270 insights, only 44 (16%) with evidence | Runs daily, starved of input |
| Determinism | export SHA-256 identical across reruns | Pass |

## 1. Events fired vs withheld

- 20 event fires across 17 of 30 days; 12 rain days / 18 clear (deterministic weather).
- **Post-day-8 scheduler behavior: healthy.** 13 fires on 12 distinct days after
  2026-05-15 (e.g. library_rain_leak 05-17, seawall_lost_item 05-19, arcade on 05-27,
  06-02, 06-04, 06-06). The old "town goes event-silent after day 8" failure mode
  stays fixed at 30-day scale.
- All 6 probabilistic one-shots eventually fired (festival 05-10, microgrid 05-11,
  lighthouse_meeting 05-11, town_app 05-12, library_rain_leak 05-17, seawall 05-19).
  The 30-day horizon completes the one-shot set; the 14-day smoke run had only seen a
  subset.
- **Calendar decay**: `arcade_score_challenge` (repeat: daily, p=0.3) accounts for
  14/20 fires (70%), and the final 10 days of the run are arcade-only — every one-shot
  is spent by 05-19 and nothing new enters.
- **Never fired**: `rain_shelter_bond` (0/30). Its `relationship_min` gate
  (familiarity ≥ 25, trust ≥ 20 on a slave edge) cannot open autonomously because
  slave-involving edges sit at seed values (fam 8 / trust 15) all month (see §3).
- Probability withholding is real and measurable: ~123 per-day roll failures across
  templates (e.g. 24 for festival, 23 for microgrid and seawall, 16 for arcade).
- Side effects all landed: 4 tasks created (full TaskRegistry coverage; arcade re-fires
  dedup correctly against the todo list), 1 master alert, conflict
  `lighthouse_demolition` latent→triggered (05-11), flags
  `archive_gate_hint`/`library_archive_access`/`old_lighthouse_rumor`/`old_lighthouse_visible`
  set, and `place.old_lighthouse` revealed. Tasks are created but never completed —
  no autonomous completion path exists.

## 2. Secrets disclosed vs gated by trust

- **Autonomous run: zero `secret.disclosed` and zero `secret.withheld` events.** The
  ledger is only evaluated on the manual `talk` path; `run-days` never talks, so the
  gate is not "hard to pass" — it is never consulted.
- **Day-30 probe** (analysis-only, scratch): from the final 30-day state, one friendly
  talk to each of the 8 holders → **8/8 withheld**, exact gaps:

| Holder | Secret (short) | trust_min | fam_min | Verdict reason |
| --- | --- | --- | --- | --- |
| npc.natsuki | failed_test | 45 | 30 | trust short by 29, familiarity short by 19 |
| npc.mei | deleted_post | 50 | 35 | trust short by 34, familiarity short by 24 |
| npc.tsumugi | cafe_debt | 50 | 35 | trust short by 34, familiarity short by 24 |
| npc.riku | moving_away | 55 | 40 | trust short by 39, familiarity short by 29 |
| npc.yuna | found_letter | 55 | 40 | trust short by 39, familiarity short by 29 |
| npc.aoi | student_council_pressure | 60 | 45 | trust short by 44, familiarity short by 34 |
| npc.kohaku | unfinished_song | 60 | 45 | trust short by 44, familiarity short by 34 |
| npc.shizune | unposted_letters | 65 | 50 | trust short by 49, familiarity short by 39 |

- Notable: kohaku's event flag (`flag.library_archive_access`) **was** set on 05-17, so
  the event-flag layer works — only trust/familiarity block it now.
- Math: a manual talk grants holder→slave trust +1 / familiarity +3. Even the easiest
  secret (natsuki) needs ~30 manual talks from seed; autonomously it needs infinitely
  many, because no run-days mechanism grows slave trust at all.

## 3. Relationship delta distribution

- Seed graph 34 edges → 43 final. All 9 additions are **new acquaintance edges created
  by 12 colocated interactions at 07:15–07:30 on day 1** — then nothing. Zero edges
  changed on days 2–30.
- Who bonded (day 1 only): riku↔aoi and mei↔natsuki (2 interactions each direction),
  plus single links aoi→station_kiosk, yuna→mei, kohaku→mei, shizune→mei,
  tsumugi→cafe_regular. Every new edge is aff 1–2 / trust 15 / fam 1–2.
- Who soured: **nobody, and nobody ever can in v0.1.0** — all autonomous patches are
  +1/+2; no decay, no rivalry growth, no negative pathway exists. Rivalry and
  obligation are untouched everywhere.
- Root cause: `_maybe_socialize` stops when the world has 12 lifetime interactions,
  and the slave never leaves `place.player_home.room`, so NPC↔slave edges (all 16,
  both directions, frozen at aff 5 / trust 15 / fam 8) never move. This also keeps
  §1's `rain_shelter_bond` gate permanently closed.

## 4. Rumor spread reach

- Both configured rumors spread, each reaching the **6-known cap on the day it was
  created**: `lighthouse_meeting_arguments` 1→6 on 05-11, `lighthouse_shadow` 1→6 on
  05-12. 10 `rumor.spread` events total, no spread after 05-12.
- Reach ceiling: 6 of 24 residents (25%), and always the same roster head
  (aoi, riku, mei, natsuki, yuna, kohaku minus the seed holder) because propagation
  iterates `npcs[:6]`. No per-day diffusion, no decay; `credibility`/`novelty` fields
  ride along unused.

## 5. Reflection insights

- 301 graph nodes, 270 insight nodes — exactly 30 days × 9 reflecting actors
  (slave.main + first 8 NPCs). Idempotent per day/evidence as designed.
- **Only 44/270 insights (16%) carry evidence**; 226 are the identical
  "no committed memories in the last 3 days" placeholder (importance 0.20).
- Slave: 28/30 days evidenced — reflections correctly track the event pulse, e.g. the
  05-12 insight pivots to `festival_volunteer_call` / `lighthouse_meeting` /
  `town_app_lighthouse_shadow` threads (importance 0.60, 3 evidence), and 05-31/06-01
  correctly fall back to placeholders in a quiet window.
- NPCs: evidenced only on 05-09/05-10 (day-1 interactions inside the 3-day window);
  from 05-11 through 06-07 all 8 NPCs emit the same empty placeholder daily. NPC
  reflections run but are starved — events only write slave memories, and social
  memory candidates stopped when the interaction cap hit.

## Surprises

- The town's entire autonomous social life fits into 30 sim-minutes; the remaining
  29.7 days of relationship state are a photograph of day 1.
- The secrets ledger produces *no events at all* in an autonomous run — the withheld
  verdicts we do have came only from the manual probe.
- Weeks 3–4 of the calendar are arcade-only; "the town never goes event-silent" is
  true, but it does go event-*monotonous*.
- The world stays visibly tidy: the seawall event spawned `item.old_station_ticket` on
  05-19 and it is still lying there on 06-07 (slave never moves, never takes);
  inventory_count stays 1 all month.

## Recommendations for the next increment

1. **Make `run-days` socially alive.** Replace the lifetime 12-interaction cap with a
   per-day budget (e.g. ≤12/day) and give the slave a simple autonomous schedule
   (leave home, visit places, occasional `talk`). One change unfreezes three dead
   systems: relationship growth, `rain_shelter_bond`'s relationship gate, and the
   secret ledger (real disclosed/withheld events during runs).
2. **Diversify the long-horizon calendar.** Add second-stage one-shots date-gated
   after 2026-05-20 (or let arcade challenges escalate/chain), and let colocated NPC
   interactions also nudge rumors so spread becomes multi-day diffusion instead of an
   instant, order-fixed jump to the 6-cap.
3. **Close the trust and evidence loops.** Wire small trust/familiarity gains into
   autonomous interactions and event-task completion (e.g. returning the seawall item),
   and let visible events write NPC memory candidates so NPC reflections carry
   evidence past day 2 instead of 28 placeholder days.

## Determinism evidence

- Two independent clean-slate runs (fresh scratch state + fresh memory tree each):
  `export-state` output byte-identical, 542,757 bytes,
  SHA-256 `95f7a8bdcdc06761e7ff859ba752615a474a52d3b4ffa38f53989debd4707320` for both.
- The full 45-file memory tree (`graph/nodes.jsonl`, all daily logs, all
  `reflections.md`) is also byte-identical across the two runs.
- Run summaries identical on every metric (20 events, 12 interactions, rumor cap 6,
  1 unlock, 4 tasks, 1 alert, 1 conflict change).

*Analysis scratch (state JSONs, exports, memory trees, probe states) lives outside the
repo and is not committed.*
