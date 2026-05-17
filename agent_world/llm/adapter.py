from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class LLMResponse:
    text: str
    raw: dict[str, Any] | None = None
    used_fallback: bool = False


class LLMAdapter(Protocol):
    def complete(self, system_prompt: str, user_prompt: str, metadata: dict[str, Any] | None = None) -> LLMResponse:
        ...


class GlmAdapter:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: int = 60,
        fallback: LLMAdapter | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("GLM_API_KEY")
        self.base_url = (base_url or os.getenv("GLM_BASE_URL") or "https://open.bigmodel.cn/api/coding/paas/v4").rstrip("/")
        self.model = model or os.getenv("GLM_MODEL") or "glm-5.1"
        self.timeout_seconds = timeout_seconds
        self.fallback = fallback

    @property
    def chat_url(self) -> str:
        if self.base_url.endswith("/chat/completions"):
            return self.base_url
        return f"{self.base_url}/chat/completions"

    def complete(self, system_prompt: str, user_prompt: str, metadata: dict[str, Any] | None = None) -> LLMResponse:
        if not self.api_key:
            if self.fallback:
                reply = self.fallback.complete(system_prompt, user_prompt, metadata)
                reply.used_fallback = True
                return reply
            raise RuntimeError("GLM_API_KEY is required for GlmAdapter")
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "top_p": 0.8,
            "max_tokens": 600,
        }
        request = urllib.request.Request(
            self.chat_url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            if self.fallback:
                fallback = self.fallback.complete(system_prompt, user_prompt, metadata)
                fallback.used_fallback = True
                fallback.raw = {"error": str(exc), "url": self.chat_url, "model": self.model}
                return fallback
            raise
        text = _extract_text(raw)
        return LLMResponse(text=text, raw=raw)


def _extract_text(raw: dict[str, Any]) -> str:
    choices = raw.get("choices")
    if isinstance(choices, list) and choices:
        message = choices[0].get("message", {})
        content = message.get("content")
        if isinstance(content, str) and content.strip():
            return content
        reasoning = message.get("reasoning_content")
        if isinstance(reasoning, str) and reasoning.strip():
            return reasoning
        if isinstance(content, list):
            return "\n".join(str(item.get("text", item)) for item in content)
    if isinstance(raw.get("output"), str):
        return raw["output"]
    return json.dumps(raw, ensure_ascii=False)
