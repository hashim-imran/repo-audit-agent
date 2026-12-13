# repo-audit-agent

![CI](https://github.com/hashim-imran/repo-audit-agent/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic-v2-E92063)
![Pytest](https://img.shields.io/badge/Pytest-Tested-0A9EDC?logo=pytest&logoColor=white)
![Ruff](https://img.shields.io/badge/Lint-Ruff-D7FF64)

An autonomous **Python Agentic AI CLI** that audits any local software repository for **leaked secrets, `.gitignore` hygiene, dependency lockfiles, test suites, and CI workflows** — generating a scored **Markdown** or **JSON** report (`0–100`, Grade `A–F`) with a full tool-call execution trace.

---

## What Does It Do?

Before pushing code, opening a PR, or reviewing a new codebase, developers need to verify that no credentials are hardcoded and basic engineering safeguards are in place. `repo-audit-agent` automates that check through **4 read-only audit tools**:

1. **`scan_project_tree`** — Maps file counts and extensions, detects frameworks (`Next.js`, `TypeScript`, `Python`, `Prisma`, `Docker`, `GitHub Actions`), and checks for `README.md`.
2. **`scan_secrets`** — Scans tracked source/config files for exposed AWS keys, OpenAI keys, GitHub tokens, private keys, and hardcoded PostgreSQL credentials, automatically redacting matches (`AKIA...CDEF [REDACTED]`) so reports never leak raw secrets.
3. **`inspect_dependencies`** — Checks `package.json` / `pyproject.toml`, lockfiles (`package-lock.json`, `pnpm-lock.yaml`, `yarn.lock`), automated test setup, and `.github/workflows/*.yml` CI pipelines.
4. **`check_git_hygiene`** — Verifies `.gitignore` exists and protects `.env`, and checks whether `.env.example` is provided when a local `.env` exists.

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

## Step-by-Step Usage Guide (Start to End)

### Step 1: Prerequisites & Installation
Make sure **Python 3.10+** is installed (`python --version`), then clone and install:

**Windows (PowerShell):**
```powershell
git clone https://github.com/hashim-imran/repo-audit-agent.git
cd repo-audit-agent
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
```

**macOS / Linux:**
```bash
git clone https://github.com/hashim-imran/repo-audit-agent.git
cd repo-audit-agent
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

---

### Step 2: Run Your First Audit (100% Free Offline Mode — No API Key Needed)
Default mode runs all 4 audit tools deterministically on your machine with **zero API keys**:

**Windows (PowerShell / CMD):**
```powershell
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project"
```

**macOS / Linux:**
```bash
repo-audit-agent audit /path/to/your-project
```

---

### Step 3: Run in Autonomous AI Agent Mode (Optional — Gemini, OpenAI, or Claude)
In AI Agent Mode, an LLM autonomously decides which tools to invoke step-by-step and writes a tailored Executive Summary.

#### Option A — Google Gemini (`--mode gemini`)
Get a free API key from [Google AI Studio](https://aistudio.google.com/app/apikey):
```powershell
# Windows PowerShell
$env:GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project" --mode gemini
```
```bash
# macOS / Linux
export GEMINI_API_KEY="YOUR_GEMINI_API_KEY"
repo-audit-agent audit /path/to/your-project --mode gemini
```

#### Option B — OpenAI (`--mode openai`)
```powershell
$env:OPENAI_API_KEY="YOUR_OPENAI_API_KEY"
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project" --mode openai
```

#### Option C — Anthropic Claude (`--mode claude`)
```powershell
$env:ANTHROPIC_API_KEY="YOUR_ANTHROPIC_API_KEY"
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project" --mode claude
```

---

### Step 4: Save Reports (Markdown or JSON)
```powershell
# Save Markdown report to a file
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project" --output audit-report.md

# Export structured JSON (ideal for CI/CD pipelines)
.\.venv\Scripts\repo-audit-agent.exe audit "C:\path\to\your-project" --format json --output audit-report.json
```

### CLI Options Reference

| Flag | Values | Default | Description |
| :--- | :--- | :--- | :--- |
| `path` | Directory path | *(required)* | Local repository folder to audit. |
| `--mode` | `offline`, `gemini`, `openai`, `claude` | `offline` | Execution engine (`offline` requires no API key). |
| `--model` | Any provider model ID | Provider default | Overrides default model (`gemini-flash-latest`, `gpt-4o-mini`, `claude-sonnet-4-0`). |
| `--format` | `markdown`, `json` | `markdown` | Output report format. |
| `--output` | File path | stdout | Saves the report to disk instead of printing to terminal. |

---

## Sample Report Output

```markdown
# Repository Audit Report

- **Target:** `E:\projects\freelance-ledger`
- **Mode:** `offline`
- **Health Score:** **100/100 (Grade A)**
- **Detected Stack:** Docker, GitHub Actions, Next.js, Prisma, TypeScript
- **Files Scanned:** 43

## Executive Summary
Audited Docker, GitHub Actions, Next.js, Prisma, TypeScript repository with a perfect health score of 100/100 (Grade A). No hardcoded secrets, git hygiene gaps, or missing CI/testing signals were detected.

## Findings (0)
No security or hygiene issues detected. Great job!

## Agent Tool Trace
| Step | Tool | Duration | Summary |
| :--- | :--- | :--- | :--- |
| 1 | `scan_project_tree` | 16ms | Scanned 43 files; stacks: Docker, GitHub Actions, Next.js, Prisma, TypeScript |
| 2 | `scan_secrets` | 208ms | Scanned 38 text files; potential secrets: 0 |
| 3 | `inspect_dependencies` | 1ms | lockfile=True, tests=True, ci=True |
| 4 | `check_git_hygiene` | 0ms | .gitignore=True, ignores_env=True |
```

---

## Running Tests & Linter

```bash
ruff check src tests
pytest -v
```

---

## Author

Built by **Hashim Imran** — [github.com/hashim-imran](https://github.com/hashim-imran)
