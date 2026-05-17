from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any


@dataclass(frozen=True)
class PromptTemplate:
    prompt_id: str
    path: Path
    text: str

    def render(self, **values: Any) -> str:
        safe_values = {key: str(value) for key, value in values.items()}
        return Template(self.text).safe_substitute(safe_values)


class PromptRegistry:
    def __init__(self, root: str | Path, registry_config: dict[str, Any]) -> None:
        self.root = Path(root)
        self.prompts: dict[str, PromptTemplate] = {}
        entries = registry_config.get("prompts", registry_config)
        if isinstance(entries, dict):
            iterator = entries.items()
        else:
            iterator = ((entry["prompt_id"], entry["path"]) for entry in entries)
        for prompt_id, value in iterator:
            path = value["path"] if isinstance(value, dict) else value
            full_path = self.root / path
            self.prompts[prompt_id] = PromptTemplate(prompt_id=prompt_id, path=full_path, text=full_path.read_text(encoding="utf-8"))

    def get(self, prompt_id: str) -> PromptTemplate:
        return self.prompts[prompt_id]
