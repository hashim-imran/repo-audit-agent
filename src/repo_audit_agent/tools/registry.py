"""Tool registry providing schemas and sandboxed execution for the agent loop."""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from repo_audit_agent.tools.audit_tools import (
    check_git_hygiene,
    inspect_dependencies,
    scan_project_tree,
    scan_secrets,
)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[[Path, dict[str, Any]], dict[str, Any]]


class ToolRegistry:
    """Registers and invokes read-only repository audit tools safely."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()
        if not self.repo_root.exists() or not self.repo_root.is_dir():
            raise FileNotFoundError(f"Repository path does not exist: {self.repo_root}")

        self._tools: dict[str, ToolSpec] = {
            "scan_project_tree": ToolSpec(
                name="scan_project_tree",
                description="Scan directory layout, file counts, detected frameworks, README, and CI presence.",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=lambda root, _args: scan_project_tree(root),
            ),
            "scan_secrets": ToolSpec(
                name="scan_secrets",
                description="Scan tracked text files for hardcoded API keys, private keys, or database credentials (redacted).",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=lambda root, _args: scan_secrets(root),
            ),
            "inspect_dependencies": ToolSpec(
                name="inspect_dependencies",
                description="Inspect package.json/pyproject.toml, lockfiles, test scripts, and CI workflows.",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=lambda root, _args: inspect_dependencies(root),
            ),
            "check_git_hygiene": ToolSpec(
                name="check_git_hygiene",
                description="Check .gitignore rules for .env protection and .env.example template hygiene.",
                parameters={"type": "object", "properties": {}, "required": []},
                handler=lambda root, _args: check_git_hygiene(root),
            ),
        }

    def list_tool_names(self) -> list[str]:
        return list(self._tools.keys())

    def openai_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.parameters,
                },
            }
            for spec in self._tools.values()
        ]

    def gemini_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "functionDeclarations": [
                    {
                        "name": spec.name,
                        "description": spec.description,
                        "parameters": spec.parameters,
                    }
                    for spec in self._tools.values()
                ]
            }
        ]

    def anthropic_tool_definitions(self) -> list[dict[str, Any]]:
        return [
            {
                "name": spec.name,
                "description": spec.description,
                "input_schema": spec.parameters,
            }
            for spec in self._tools.values()
        ]

    def execute(self, tool_name: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], int]:
        spec = self._tools.get(tool_name)
        if spec is None:
            raise KeyError(f"Unknown tool: {tool_name}")
        started = time.perf_counter()
        result = spec.handler(self.repo_root, arguments or {})
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        return result, elapsed_ms
