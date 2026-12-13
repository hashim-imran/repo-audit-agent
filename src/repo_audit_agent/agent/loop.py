"""Autonomous Plan -> Tool Call -> Observe -> Synthesize audit agent loop."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from repo_audit_agent.agent.llm_client import LLMClient
from repo_audit_agent.models import AuditReport, Finding, ToolCallTrace
from repo_audit_agent.tools.registry import ToolRegistry

SYSTEM_PROMPT = (
    "You are a senior application security and software engineering auditor. "
    "Use the available read-only repository tools to inspect the project tree, "
    "scan for secrets, inspect dependencies/tests/CI, and verify git hygiene. "
    "Call tools step-by-step until you have inspected all relevant areas, then "
    "return a concise 3-4 sentence executive summary of the repository's health."
)


def _summarize_tool_output(tool_name: str, output: dict[str, Any]) -> str:
    if tool_name == "scan_project_tree":
        stacks = ", ".join(output.get("detected_stacks", [])) or "None"
        return f"Scanned {output.get('total_files', 0)} files; stacks: {stacks}"
    if tool_name == "scan_secrets":
        return (
            f"Scanned {output.get('scanned_files', 0)} text files; "
            f"potential secrets: {output.get('secret_findings_count', 0)}"
        )
    if tool_name == "inspect_dependencies":
        return f"lockfile={output.get('has_lockfile')}, tests={output.get('has_tests')}, ci={output.get('has_ci')}"
    if tool_name == "check_git_hygiene":
        return f".gitignore={output.get('has_gitignore')}, ignores_env={output.get('ignores_env')}"
    return "Completed"


def _build_offline_summary(
    score: int,
    grade: str,
    stacks: list[str],
    findings: list[Finding],
) -> str:
    stack_str = ", ".join(stacks) if stacks else "general source files"
    crit_high = sum(1 for f in findings if f.severity in ("CRITICAL", "HIGH"))
    if not findings:
        return (
            f"Audited {stack_str} repository with a perfect health score of {score}/100 (Grade {grade}). "
            "No hardcoded secrets, git hygiene gaps, or missing CI/testing signals were detected."
        )
    return (
        f"Audited {stack_str} repository — health score {score}/100 (Grade {grade}) with "
        f"{len(findings)} finding(s) ({crit_high} Critical/High). "
        "Address high-severity secret or .gitignore findings first before publishing."
    )


class AuditAgent:
    """Coordinates read-only repository audit tools in offline or LLM-driven agent mode."""

    def __init__(self, repo_path: Path) -> None:
        self.registry = ToolRegistry(repo_path)

    def _run_tool_step(
        self,
        step: int,
        tool_name: str,
        arguments: dict[str, Any],
        findings: list[Finding],
        traces: list[ToolCallTrace],
        state: dict[str, Any],
    ) -> dict[str, Any]:
        output, duration_ms = self.registry.execute(tool_name, arguments)
        for raw_finding in output.get("findings", []):
            findings.append(Finding.model_validate(raw_finding))

        if tool_name == "scan_project_tree":
            state["detected_stacks"] = output.get("detected_stacks", [])
            state["total_files"] = output.get("total_files", 0)

        traces.append(
            ToolCallTrace(
                step=step,
                tool_name=tool_name,
                arguments=arguments,
                summary=_summarize_tool_output(tool_name, output),
                duration_ms=duration_ms,
            )
        )
        return output

    def run_offline(self) -> AuditReport:
        """Execute the full deterministic 4-tool audit without external API calls."""
        findings: list[Finding] = []
        traces: list[ToolCallTrace] = []
        state: dict[str, Any] = {"detected_stacks": [], "total_files": 0}

        for idx, tool_name in enumerate(self.registry.list_tool_names(), start=1):
            self._run_tool_step(idx, tool_name, {}, findings, traces, state)

        score, grade = AuditReport.compute_score_and_grade(findings)
        summary = _build_offline_summary(score, grade, state["detected_stacks"], findings)

        return AuditReport(
            target_path=str(self.registry.repo_root),
            mode="offline",
            score=score,
            grade=grade,
            detected_stacks=state["detected_stacks"],
            total_files_scanned=state["total_files"],
            findings=findings,
            tool_trace=traces,
            executive_summary=summary,
        )

    def run_with_llm(self, client: LLMClient, max_steps: int = 8) -> AuditReport:
        """Run an autonomous LLM-guided multi-step tool-calling audit loop."""
        findings: list[Finding] = []
        traces: list[ToolCallTrace] = []
        state: dict[str, Any] = {"detected_stacks": [], "total_files": 0}
        called_tools: set[str] = set()

        history: list[dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": f"Audit the repository at {self.registry.repo_root.name}.",
            },
        ]

        final_summary: str | None = None
        for step in range(1, max_steps + 1):
            action = client.next_action(history, self.registry)
            if action.kind == "final":
                final_summary = action.summary
                break

            tool_name = action.tool_name or ""
            if tool_name not in self.registry.list_tool_names():
                history.append(
                    {
                        "role": "user",
                        "content": f"Tool '{tool_name}' does not exist. Choose from: {self.registry.list_tool_names()}",
                    }
                )
                continue

            if tool_name in called_tools:
                history.append(
                    {
                        "role": "user",
                        "content": f"You already ran '{tool_name}'. Run another remaining tool or return your final summary.",
                    }
                )
                continue

            called_tools.add(tool_name)
            output = self._run_tool_step(
                len(traces) + 1,
                tool_name,
                action.arguments or {},
                findings,
                traces,
                state,
            )
            history.append(
                {
                    "role": "tool",
                    "content": f"Result of {tool_name}: {json.dumps(output)}",
                }
            )

        score, grade = AuditReport.compute_score_and_grade(findings)
        summary = final_summary or _build_offline_summary(score, grade, state["detected_stacks"], findings)
        mode: Literal["gemini", "openai", "claude"] = client.provider_name

        return AuditReport(
            target_path=str(self.registry.repo_root),
            mode=mode,
            score=score,
            grade=grade,
            detected_stacks=state["detected_stacks"],
            total_files_scanned=state["total_files"],
            findings=findings,
            tool_trace=traces,
            executive_summary=summary,
        )
