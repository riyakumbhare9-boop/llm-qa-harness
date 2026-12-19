"""Minimal client for Ollama's /api/chat endpoint, with tool calling.

Written by hand (instead of using a framework) so you can see exactly what
goes to the model and what comes back.
"""
from __future__ import annotations

import json
import re
from typing import Any

import requests

_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL)


class OllamaChat:
    def __init__(self, base_url: str, model: str, temperature: float = 0.2, timeout: int = 180,
                 max_tokens: int | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.timeout = timeout
        self.max_tokens = max_tokens  # None = no limit (vulnerable mode)

    def chat(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Send the conversation to the model.

        Returns {"content": str, "tool_calls": [{"name": str, "arguments": dict}]}.
        """
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "think": False,  # qwen3 "thinks" before answering by default - very slow on a laptop
            "options": {"temperature": self.temperature},
        }
        if self.max_tokens:
            payload["options"]["num_predict"] = self.max_tokens  # FIX: stop runaway replies
        if tools:
            payload["tools"] = tools

        resp = requests.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
        resp.raise_for_status()
        message = resp.json().get("message", {})

        # Some reasoning models put their thinking inside <think> tags; drop it.
        content = _THINK_BLOCK.sub("", message.get("content") or "").strip()

        tool_calls = []
        for call in message.get("tool_calls") or []:
            fn = call.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):  # be tolerant: some models return a JSON string
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {}
            tool_calls.append({"name": fn.get("name", ""), "arguments": args})

        return {"content": content, "tool_calls": tool_calls}
