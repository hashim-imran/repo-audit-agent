"""Pydantic v2 data models for repo-audit-agent findings, traces, and reports."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field

Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW", "INFO"]

SEVERITY_PENALTIES: dict[Severity, int] = {
    "CRITICAL": 25,
    "HIGH": 15,
    "MEDIUM": 8,
    "LOW": 3,
    "INFO": 0,
}


class Finding(BaseModel):
    """A single security, dependency, or engineering-hygiene finding."""

    severity: Severity
    category: Literal["security", "secrets", "dependencies", "hygiene", "testing"]
    title: str
    detail: str
    file: str | None = None
    line: int | None = None
    recommendation: str


class ToolCallTrace(BaseModel):
    """Execution trace of a single tool invocation inside the agent loop."""

    step: int
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    summary: str
    duration_ms: int


class AuditReport(BaseModel):
    """Structured final output of an autonomous repository audit."""

    target_path: str
    mode: Literal["offline", "gemini", "openai", "claude"]
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    score: int = Field(ge=0, le=100)
    grade: Literal["A", "B", "C", "D", "F"]
    detected_stacks: list[str] = Field(default_factory=list)
    total_files_scanned: int = 0
    findings: list[Finding] = Field(default_factory=list)
    tool_trace: list[ToolCallTrace] = Field(default_factory=list)
    executive_summary: str

    @staticmethod
    def compute_score_and_grade(findings: list[Finding]) -> tuple[int, Literal["A", "B", "C", "D", "F"]]:
        penalty = sum(SEVERITY_PENALTIES[f.severity] for f in findings)
        score = max(0, 100 - penalty)
        if score >= 90:
            grade: Literal["A", "B", "C", "D", "F"] = "A"
        elif score >= 80:
            grade = "B"
        elif score >= 65:
            grade = "C"
        elif score >= 50:
            grade = "D"
        else:
            grade = "F"
        return score, grade

    def to_markdown(self) -> str:
        lines: list[str] = [
            "# Repository Audit Report",
            "",
            f"- **Target:** `{self.target_path}`",
            f"- **Mode:** `{self.mode}`",
            f"- **Generated:** `{self.generated_at}`",
            f"- **Health Score:** **{self.score}/100 (Grade {self.grade})**",
            f"- **Detected Stack:** {', '.join(self.detected_stacks) if self.detected_stacks else 'Unknown'}",
            f"- **Files Scanned:** {self.total_files_scanned}",
            "",
            "## Executive Summary",
            "",
            self.executive_summary,
            "",
            f"## Findings ({len(self.findings)})",
            "",
        ]

        if not self.findings:
            lines.append("No security or hygiene issues detected. Great job!")
        else:
            for idx, item in enumerate(self.findings, start=1):
                loc = (
                    f" (`{item.file}:{item.line}`)"
                    if item.file and item.line
                    else (f" (`{item.file}`)" if item.file else "")
                )
                lines.append(f"### {idx}. [{item.severity}] {item.title}{loc}")
                lines.append(f"- **Category:** {item.category}")
                lines.append(f"- **Detail:** {item.detail}")
                lines.append(f"- **Recommendation:** {item.recommendation}")
                lines.append("")

        lines.append("## Agent Tool Trace")
        lines.append("")
        lines.append("| Step | Tool | Duration | Summary |")
        lines.append("| :--- | :--- | :--- | :--- |")
        for t in self.tool_trace:
            lines.append(f"| {t.step} | `{t.tool_name}` | {t.duration_ms}ms | {t.summary} |")

        return "\n".join(lines) + "\n"
