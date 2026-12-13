"""Command-line interface for repo-audit-agent."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from repo_audit_agent.agent.llm_client import ClaudeLLMClient, GeminiLLMClient, OpenAILLMClient
from repo_audit_agent.agent.loop import AuditAgent


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="repo-audit-agent",
        description="Autonomous Python Agentic AI CLI for repository security and hygiene auditing.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    audit_cmd = sub.add_parser("audit", help="Run a repository security & engineering audit.")
    audit_cmd.add_argument("path", help="Path to the local repository folder to audit.")
    audit_cmd.add_argument(
        "--mode",
        choices=["offline", "gemini", "openai", "claude"],
        default="offline",
        help="Execution mode: 'offline' (free deterministic) or LLM agent ('gemini'/'openai'/'claude').",
    )
    audit_cmd.add_argument(
        "--model",
        type=str,
        default=None,
        help="Optional LLM model override (e.g. gemini-flash-latest, gpt-4o-mini, claude-sonnet-4-0).",
    )
    audit_cmd.add_argument(
        "--format",
        choices=["markdown", "json"],
        default="markdown",
        help="Output report format (default: markdown).",
    )
    audit_cmd.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Optional file path to save the generated report.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "audit":
        try:
            agent = AuditAgent(Path(args.path))
            if args.mode == "offline":
                report = agent.run_offline()
            elif args.mode == "gemini":
                client = GeminiLLMClient(model=args.model) if args.model else GeminiLLMClient()
                report = agent.run_with_llm(client)
            elif args.mode == "claude":
                client = ClaudeLLMClient(model=args.model) if args.model else ClaudeLLMClient()
                report = agent.run_with_llm(client)
            else:
                client = OpenAILLMClient(model=args.model) if args.model else OpenAILLMClient()
                report = agent.run_with_llm(client)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        rendered = report.model_dump_json(indent=2) if args.format == "json" else report.to_markdown()
        if args.output:
            args.output.write_text(rendered, encoding="utf-8")
            print(f"Report saved to {args.output} (Score: {report.score}/100, Grade {report.grade})")
        else:
            print(rendered)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
