"""LLM client protocol and Gemini / OpenAI / Claude tool-calling adapters using httpx."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import httpx

from repo_audit_agent.tools.registry import ToolRegistry

ProviderName = Literal["gemini", "openai", "claude"]


@dataclass(frozen=True)
class AgentAction:
    kind: Literal["tool_call", "final"]
    tool_name: str | None = None
    arguments: dict[str, Any] | None = None
    summary: str | None = None


class LLMClient(Protocol):
    provider_name: ProviderName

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
        try:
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
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"OpenAI API request failed (HTTP {exc.response.status_code}) for model '{self.model}'. "
                "Check your OPENAI_API_KEY or run with --mode offline."
            ) from None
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
    """Calls Google Gemini generateContent with automatic AI Studio + Vertex Express fallback."""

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
        payload = {
            "contents": contents,
            "tools": registry.gemini_tool_definitions(),
            "generationConfig": {"temperature": 0.1},
        }
        attempts: list[tuple[str, dict[str, str], dict[str, str]]] = [
            (
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                {"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                {},
            ),
            (
                f"https://aiplatform.googleapis.com/v1/publishers/google/models/{self.model}:generateContent",
                {"Content-Type": "application/json"},
                {"key": self.api_key},
            ),
        ]

        last_status: int | None = None
        response: httpx.Response | None = None
        for url, headers, params in attempts:
            res = httpx.post(
                url,
                headers=headers,
                params=params,
                json=payload,
                timeout=30.0,
            )
            if res.is_success:
                response = res
                break
            last_status = res.status_code
            if res.status_code not in (401, 403, 404):
                break

        if response is None:
            raise RuntimeError(
                f"Gemini API request failed (HTTP {last_status}) for model '{self.model}'. "
                "Verify your GEMINI_API_KEY / model access or run with --mode offline."
            )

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


class ClaudeLLMClient:
    """Calls Anthropic Messages API with native tool calling."""

    provider_name: Literal["claude"] = "claude"

    def __init__(self, api_key: str | None = None, model: str = "claude-sonnet-4-20250514") -> None:
        self.api_key = api_key or os.getenv("ANTHROPIC_API_KEY", "").strip()
        if not self.api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when using --mode claude.")
        self.model = model

    def next_action(
        self,
        history: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> AgentAction:
        system_msgs = [str(m["content"]) for m in history if m["role"] == "system"]
        messages = [
            {
                "role": "user" if m["role"] in ("user", "tool") else "assistant",
                "content": str(m["content"]),
            }
            for m in history
            if m["role"] != "system"
        ]
        payload: dict[str, Any] = {
            "model": self.model,
            "max_tokens": 1024,
            "system": "\n".join(system_msgs),
            "messages": messages,
            "tools": registry.anthropic_tool_definitions(),
        }
        try:
            response = httpx.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=30.0,
            )
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Claude API request failed (HTTP {exc.response.status_code}) for model '{self.model}'. "
                "Check your ANTHROPIC_API_KEY or run with --mode offline."
            ) from None

        data = response.json()
        blocks = data.get("content", [])
        for block in blocks:
            if block.get("type") == "tool_use":
                return AgentAction(
                    kind="tool_call",
                    tool_name=block["name"],
                    arguments=block.get("input") or {},
                )
        text = "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
        return AgentAction(kind="final", summary=text or "Audit complete.")
