from __future__ import annotations

import json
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
            "memory_id": payload.get("memory_id", f"mem.{actor_id}.{date}.{abs(hash(line)) % 100000}"),
            "owner_id": actor_id,
            "visibility": payload.get("visibility", "private" if actor_id.startswith("npc.") else "self"),
            "type": payload.get("type", "event_summary"),
            "summary": payload.get("summary", line.strip("- \n")),
            "importance": payload.get("importance", 0.4),
            "tags": payload.get("tags", []),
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
                if node.get("visibility") == "private" and requesting_actor not in {actor_id, "master.world"}:
                    continue
                haystack = " ".join([node.get("summary", ""), " ".join(node.get("tags", []))]).lower()
                score = sum(1 for term in terms if term in haystack) + float(node.get("importance", 0))
                if score > 0:
                    node["recall_score"] = score
                    results.append(node)
        return sorted(results, key=lambda item: item["recall_score"], reverse=True)[:limit]

    def reflect(self, actor_id: str, sim_time: str) -> dict[str, Any]:
        insight = {
            "reflection_id": f"ref.{actor_id}.{sim_time[:10]}",
            "owner_id": actor_id,
            "insight": "Recent interactions should be carried into the next schedule and boundary decisions.",
            "importance": 0.62,
        }
        path = self._agent_dir(actor_id) / "reflections.md"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"- {sim_time}: {insight['insight']}\n")
        return insight
