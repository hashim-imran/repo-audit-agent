"""LLM client protocol and Gemini / OpenAI tool-calling adapters using httpx."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from repo_audit_agent.tools.registry import ToolRegistry


@dataclass(frozen=True)
class AgentAction:
    kind: Literal["tool_call", "final"]
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    summary: str | None = None


class LLMClient(Protocol):
    provider_name: Literal["gemini", "openai"]

    def next_action(
        self,
        history: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> AgentAction: ...


class OpenAILLMClient:
    """Calls OpenAI Chat Completions with native function calling."""

    provider_name: Literal["openai"] = "openai"

    def __init__(self, api_key: str | None = None, model: str = "gpt-4o-mini") -> None:
        self.api_key = api_key or os.getenv("OPENAI_API_KEY", "").strip()
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required when using --mode openai.")
        self.model = model

    def next_action(
        self,
        history: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> AgentAction:
        payload = {
            "model": self.model,
            "messages": history,
            "tools": registry.openai_tool_definitions(),
            "tool_choice": "auto",
            "temperature": 0.1,
        }
        response = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()
        message = data["choices"][0]["message"]
        tool_calls = message.get("tool_calls") or []
        if tool_calls:
            call = tool_calls[0]["function"]
            raw_args = call.get("arguments") or "{}"
            args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
            return AgentAction(kind="tool_call", tool_name=call["name"], arguments=args)
        return AgentAction(
            kind="final",
            summary=(message.get("content") or "Audit complete.").strip(),
        )


class GeminiLLMClient:
    """Calls Google Gemini generateContent with native function calling."""

    provider_name: Literal["gemini"] = "gemini"

    def __init__(self, api_key: str | None = None, model: str = "gemini-2.5-flash") -> None:
        self.api_key = api_key or os.getenv("GEMINI_API_KEY", "").strip()
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required when using --mode gemini.")
        self.model = model

    def next_action(
        self,
        history: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> AgentAction:
        contents = [
            {
                "role": "user" if m["role"] in ("system", "user", "tool") else "model",
                "parts": [{"text": str(m["content"])}],
            }
            for m in history
        ]
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "contents": contents,
            "tools": registry.gemini_tool_definitions(),
            "generationConfig": {"temperature": 0.1},
        }
        try:
            response = httpx.post(
                url,
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=30.0,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise RuntimeError(
                f"Gemini API request failed (HTTP {status}) for model '{self.model}'. "
                "Verify your Google AI Studio GEMINI_API_KEY (starts with 'AIza...') or run with --mode offline."
            ) from None
        data = response.json()
        parts = data["candidates"][0]["content"].get("parts", [])
        for part in parts:
            if "functionCall" in part:
                fn = part["functionCall"]
                return AgentAction(
                    kind="tool_call",
                    tool_name=fn["name"],
                    arguments=fn.get("args") or {},
                )
        text = "\n".join(p.get("text", "") for p in parts if "text" in p).strip()
        return AgentAction(kind="final", summary=text or "Audit complete.")
