"""Tests for the autonomous agent loop, mocked LLM tool-calling, scoring, and CLI."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from repo_audit_agent.agent.llm_client import AgentAction
from repo_audit_agent.agent.loop import AuditAgent
from repo_audit_agent.cli import main
from repo_audit_agent.models import AuditReport, Finding
from repo_audit_agent.tools.registry import ToolRegistry


class FakeLLMClient:
    """Deterministic stub LLM that exercises multi-step tool calls and duplicate guards."""

    provider_name: Literal["gemini", "openai"] = "gemini"

    def __init__(self, actions: list[AgentAction]) -> None:
        self._actions = list(actions)
        self.calls = 0

    def next_action(
        self,
        history: list[dict[str, Any]],
        registry: ToolRegistry,
    ) -> AgentAction:
        self.calls += 1
        if self._actions:
            return self._actions.pop(0)
        return AgentAction(kind="final", summary="Fallback summary.")


def _create_clean_repo(root: Path) -> None:
    (root / "README.md").write_text("# Clean Repo\n", encoding="utf-8")
    (root / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    (root / ".env.example").write_text("API_KEY=\n", encoding="utf-8")
    (root / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (root / "tests").mkdir()
    (root / "tests" / "test_ok.py").write_text("def test_ok(): assert True\n", encoding="utf-8")
    wf = root / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("name: CI\n", encoding="utf-8")


def test_offline_audit_scores_clean_repo_100(tmp_path: Path) -> None:
    _create_clean_repo(tmp_path)
    report = AuditAgent(tmp_path).run_offline()

    assert report.score == 100
    assert report.grade == "A"
    assert report.findings == []
    assert len(report.tool_trace) == 4
    assert "Python" in report.detected_stacks
    md = report.to_markdown()
    assert "# Repository Audit Report" in md
    assert "100/100 (Grade A)" in md


def test_llm_agent_loop_executes_multi_step_tool_calls_and_handles_invalid_tool(
    tmp_path: Path,
) -> None:
    _create_clean_repo(tmp_path)
    fake_llm = FakeLLMClient(
        [
            AgentAction(kind="tool_call", tool_name="scan_project_tree", arguments={}),
            AgentAction(kind="tool_call", tool_name="nonexistent_tool", arguments={}),
            AgentAction(kind="tool_call", tool_name="scan_project_tree", arguments={}),  # duplicate
            AgentAction(kind="tool_call", tool_name="scan_secrets", arguments={}),
            AgentAction(kind="final", summary="Custom LLM executive audit summary."),
        ]
    )

    report = AuditAgent(tmp_path).run_with_llm(fake_llm)
    assert report.mode == "gemini"
    assert report.executive_summary == "Custom LLM executive audit summary."
    assert [t.tool_name for t in report.tool_trace] == ["scan_project_tree", "scan_secrets"]
    assert fake_llm.calls == 5


def test_score_and_grade_penalties() -> None:
    findings = [
        Finding(
            severity="CRITICAL",
            category="secrets",
            title="Key leaked",
            detail="...",
            recommendation="Rotate key",
        ),
        Finding(
            severity="HIGH",
            category="security",
            title="No gitignore",
            detail="...",
            recommendation="Add gitignore",
        ),
    ]
    score, grade = AuditReport.compute_score_and_grade(findings)
    assert score == 60
    assert grade == "D"


def test_cli_json_and_output_file(tmp_path: Path) -> None:
    _create_clean_repo(tmp_path)
    out_file = tmp_path / "audit.json"
    exit_code = main(["audit", str(tmp_path), "--mode", "offline", "--format", "json", "--output", str(out_file)])

    assert exit_code == 0
    assert out_file.exists()
    parsed = json.loads(out_file.read_text(encoding="utf-8"))
    assert parsed["score"] == 100
    assert parsed["grade"] == "A"
