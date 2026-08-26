from __future__ import annotations

import datetime as dt
import json
import hashlib
from pathlib import Path
from typing import Any


class FileMemoryStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _agent_dir(self, actor_id: str) -> Path:
        path = self.root / "agents" / actor_id
        path.mkdir(parents=True, exist_ok=True)
        (path / "daily").mkdir(exist_ok=True)
        return path

    def write_candidate(self, actor_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        agent_dir = self._agent_dir(actor_id)
        date = str(payload.get("sim_time", "unknown"))[:10]
        daily = agent_dir / "daily" / f"{date}.md"
        line = f"- {payload.get('sim_time')}: {payload.get('summary', payload.get('message', 'memory candidate'))}\n"
        with daily.open("a", encoding="utf-8") as handle:
            handle.write(line)
        graph_dir = self.root / "graph"
        graph_dir.mkdir(exist_ok=True)
        node = {
            "memory_id": payload.get("memory_id", f"mem.{actor_id}.{date}.{hashlib.sha256(line.encode('utf-8')).hexdigest()[:10]}"),
            "owner_id": actor_id,
            "visibility": payload.get("visibility", "private"),
            "type": payload.get("type", "event_summary"),
            "summary": payload.get("summary", line.strip("- \n")),
            "importance": payload.get("importance", 0.4),
            "tags": payload.get("tags", []),
            "sim_time": payload.get("sim_time", ""),
        }
        with (graph_dir / "nodes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(node, ensure_ascii=False) + "\n")
        memory_md = agent_dir / "MEMORY.md"
        if not memory_md.exists():
            memory_md.write_text(f"# MEMORY.md - {actor_id}\n\n## Stable Identity\n\n## Important Relationships\n\n", encoding="utf-8")
        return node

    def recall(self, actor_id: str, query: str, requesting_actor: str | None = None, limit: int = 8) -> list[dict[str, Any]]:
        requesting_actor = requesting_actor or actor_id
        graph_file = self.root / "graph" / "nodes.jsonl"
        if not graph_file.exists():
            return []
        terms = {part.lower() for part in query.split() if part}
        results: list[dict[str, Any]] = []
        with graph_file.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                node = json.loads(line)
                if node["owner_id"] != actor_id:
                    continue
                if not can_read_memory(node.get("visibility", "private"), owner_id=actor_id, requester_id=requesting_actor):
                    continue
                haystack = " ".join([node.get("summary", ""), " ".join(node.get("tags", []))]).lower()
                score = sum(1 for term in terms if term in haystack) + float(node.get("importance", 0))
                if score > 0:
                    node["recall_score"] = score
                    results.append(node)
        return sorted(results, key=lambda item: item["recall_score"], reverse=True)[:limit]

    def _graph_nodes(self) -> list[dict[str, Any]]:
        graph_file = self.root / "graph" / "nodes.jsonl"
        if not graph_file.exists():
            return []
        nodes: list[dict[str, Any]] = []
        with graph_file.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    nodes.append(json.loads(line))
        return nodes

    def _window_dates(self, sim_time: str, window_days: int) -> set[str]:
        try:
            end = dt.date.fromisoformat(sim_time[:10])
        except ValueError:
            return {sim_time[:10]}
        return {(end - dt.timedelta(days=offset)).isoformat() for offset in range(window_days)}

    def _recent_evidence(self, actor_id: str, sim_time: str, window_days: int, max_evidence: int) -> list[dict[str, Any]]:
        window = self._window_dates(sim_time, window_days)
        agent_dir = self.root / "agents" / actor_id
        evidence: list[dict[str, Any]] = []
        covered_texts: list[str] = []
        seen_ids: set[str] = set()
        for node in self._graph_nodes():
            if node.get("owner_id") != actor_id or node.get("type", "event_summary") == "insight":
                continue
            if str(node.get("sim_time", ""))[:10] not in window:
                continue
            memory_id = str(node.get("memory_id", ""))
            if memory_id and memory_id in seen_ids:
                continue
            if memory_id:
                seen_ids.add(memory_id)
            evidence.append(
                {
                    "memory_id": node.get("memory_id", ""),
                    "summary": str(node.get("summary", "")),
                    "importance": float(node.get("importance", 0.4)),
                    "tags": [str(tag) for tag in node.get("tags", [])],
                    "sim_time": str(node.get("sim_time", "")),
                }
            )
            covered_texts.append(str(node.get("summary", "")))
        daily_dir = agent_dir / "daily"
        if daily_dir.exists():
            for daily_file in sorted(daily_dir.glob("*.md")):
                if daily_file.stem not in window:
                    continue
                for raw in daily_file.read_text(encoding="utf-8").splitlines():
                    line = raw[2:] if raw.startswith("- ") else raw
                    if not line.strip():
                        continue
                    _stamp, _, text = line.partition(": ")
                    if not text.strip() or any(covered and covered in text for covered in covered_texts):
                        continue
                    evidence.append(
                        {
                            "memory_id": "",
                            "summary": text,
                            "importance": 0.4,
                            "tags": [],
                            "sim_time": f"{daily_file.stem}T00:00:00",
                        }
                    )
        evidence.sort(key=lambda item: item["sim_time"])
        return evidence[-max_evidence:]

    def reflect(self, actor_id: str, sim_time: str, window_days: int = 3, max_evidence: int = 12, visibility: str = "private") -> dict[str, Any]:
        evidence = self._recent_evidence(actor_id, sim_time, window_days, max_evidence)
        counts: dict[str, int] = {}
        for item in evidence:
            for tag in item["tags"]:
                key = tag.strip().lower()
                if key:
                    counts[key] = counts.get(key, 0) + 1
        topics = [tag for tag, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]
        topic_text = ", ".join(topics) if topics else "none flagged"
        if evidence:
            strongest = max(evidence, key=lambda item: item["importance"])
            insight = (
                f"Reviewed {len(evidence)} memories from the last {window_days} days: "
                f"recurring threads: {topic_text}; strongest signal: {strongest['summary']}."
            )
            mean_importance = sum(item["importance"] for item in evidence) / len(evidence)
            importance = max(0.05, min(0.95, round(mean_importance + min(0.2, 0.05 * (len(evidence) - 1)), 4)))
            behavior_patch = {
                "future_dialogue_hint": f"Reference recent threads ({topic_text}) before opening new topics.",
                "schedule_bias": f"Weight follow-ups on {topics[0]}." if topics else "Keep the routine schedule unchanged.",
            }
        else:
            insight = f"No committed memories in the last {window_days} days; hold the routine schedule and keep boundaries conservative."
            importance = 0.2
            behavior_patch = {
                "future_dialogue_hint": "No new threads; keep current disclosure boundaries.",
                "schedule_bias": "Keep the routine schedule unchanged.",
            }
        date = sim_time[:10]
        canonical = json.dumps(
            {
                "actor": actor_id,
                "date": date,
                "window_days": window_days,
                "evidence": [item["memory_id"] or item["sim_time"] + "|" + item["summary"] for item in evidence],
                "insight": insight,
                "importance": importance,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        reflection_id = f"ref.{actor_id}.{date}.{hashlib.sha256(canonical.encode('utf-8')).hexdigest()[:10]}"
        for node in self._graph_nodes():
            if node.get("memory_id") == reflection_id:
                return {
                    "reflection_id": reflection_id,
                    "owner_id": actor_id,
                    "insight": node.get("summary", insight),
                    "evidence_memory_ids": node.get("evidence_memory_ids", []),
                    "behavior_patch": node.get("behavior_patch", behavior_patch),
                    "importance": node.get("importance", importance),
                    "topics": [tag for tag in node.get("tags", []) if tag != "reflection"],
                    "source_count": node.get("source_count", len(evidence)),
                }
        insight_node = {
            "memory_id": reflection_id,
            "owner_id": actor_id,
            "visibility": visibility,
            "type": "insight",
            "summary": insight,
            "importance": importance,
            "tags": topics + ["reflection"],
            "sim_time": sim_time,
            "evidence_memory_ids": [item["memory_id"] for item in evidence if item["memory_id"]],
            "source_count": len(evidence),
            "behavior_patch": behavior_patch,
        }
        graph_dir = self.root / "graph"
        graph_dir.mkdir(exist_ok=True)
        with (graph_dir / "nodes.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(insight_node, ensure_ascii=False) + "\n")
        path = self._agent_dir(actor_id) / "reflections.md"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"- {sim_time}: {insight} (importance={importance:.2f}, evidence={len(evidence)})\n")
        return {
            "reflection_id": reflection_id,
            "owner_id": actor_id,
            "insight": insight,
            "evidence_memory_ids": insight_node["evidence_memory_ids"],
            "behavior_patch": behavior_patch,
            "importance": importance,
            "topics": topics,
            "source_count": len(evidence),
        }


def can_read_memory(visibility: str, owner_id: str, requester_id: str) -> bool:
    if requester_id == "master.world":
        return True
    if visibility == "public":
        return True
    if visibility in {"private", "shared"}:
        return requester_id == owner_id
    if visibility in {"master_only", "system"}:
        return False
    return False
