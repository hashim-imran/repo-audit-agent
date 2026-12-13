# repo-audit-agent

![CI](https://github.com/hashim-imran/repo-audit-agent/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)
![Pytest](https://img.shields.io/badge/Pytest-Tested-0A9EDC?logo=pytest&logoColor=white)
![Ruff](https://img.shields.io/badge/Lint-Ruff-D7FF64)

An autonomous **Python Agentic AI CLI** that audits local software repositories for hardcoded secrets, `.gitignore` hygiene, dependency lockfiles, test suites, and CI workflows — producing scored **Markdown** or **JSON** reports with full tool-call execution traces.

---

## Agentic Architecture

```text
User CLI: repo-audit-agent audit ./my-project [--mode offline | gemini | openai | claude]
                         │
                         ▼
         ┌───────────────────────────────┐
         │    Autonomous Agent Loop      │
         │  Plan -> Call Tool -> Observe │
         └───────────────┬───────────────┘
                         │  (Bounded Read-Only Tool Registry)
        ┌────────────────┼────────────────┬────────────────┐
        ▼                ▼                ▼                ▼
scan_project_tree   scan_secrets   inspect_dependencies  check_git_hygiene
(Stacks & Docs)    (Redacted Keys) (Lockfile/Tests/CI)   (.gitignore/.env)
                         │
                         ▼
      Scored AuditReport (0-100, Grade A-F, Markdown / JSON)
```

---

## Key Features

- **Autonomous Multi-Step Tool-Calling Loop:** Supports native function calling via **Google Gemini** (`--mode gemini`, AI Studio + Vertex Express), **OpenAI** (`--mode openai`), and **Anthropic Claude** (`--mode claude`), with duplicate-call guards and a hard step limit.
- **Zero-Cost Offline Mode (`--mode offline`):** Runs the complete deterministic 4-tool audit locally with no API keys required.
- **Safe Secret Leak Detection:** Detects AWS keys, OpenAI keys, GitHub tokens, private keys, and hardcoded PostgreSQL credentials — automatically masking matches (`AKIA...CDEF [REDACTED]`) so reports never expose raw secrets.
- **Strict Pydantic v2 Schemas:** Every finding, tool trace, health score (`0–100`), and letter grade (`A–F`) is strongly typed and exportable to Markdown or JSON.
- **Tested & CI-Verified:** Automated `pytest` suite covering tools, secret redaction, mocked multi-step LLM loops, scoring, and CLI output, plus GitHub Actions CI across Python 3.11 & 3.12.

---

## Quick Start

```bash
git clone https://github.com/hashim-imran/repo-audit-agent.git
cd repo-audit-agent
python -m venv .venv
# Windows: .venv\Scripts\activate  |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
```

### Run an Offline Audit (No API Key Needed)
```bash
repo-audit-agent audit . --mode offline
```

### Run in Autonomous AI Agent Mode (Gemini or OpenAI)
```bash
# Set GEMINI_API_KEY or OPENAI_API_KEY in your shell
repo-audit-agent audit ./path/to/repo --mode gemini --output audit-report.md
```

### Run Tests & Linter
```bash
ruff check src tests
pytest -v
```

---

## Author

Built by **Hashim Imran** — [github.com/hashim-imran](https://github.com/hashim-imran)
