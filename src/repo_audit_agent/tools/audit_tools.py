"""Core read-only repository inspection & security audit tools."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from repo_audit_agent.models import Finding

IGNORED_DIRS = {
    ".git",
    "node_modules",
    ".next",
    "dist",
    "build",
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    "coverage",
    ".turbo",
}

LOCKFILES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
}

TEXT_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".json",
    ".yml",
    ".yaml",
    ".toml",
    ".md",
    ".sql",
    ".sh",
    ".ps1",
    ".prisma",
    ".css",
    ".html",
    ".env",
    ".example",
}

SECRET_PATTERNS: list[tuple[str, str, re.Pattern[str]]] = [
    (
        "AWS Access Key ID",
        "CRITICAL",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "Private Key Material",
        "CRITICAL",
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"),
    ),
    (
        "GitHub Personal Access Token",
        "CRITICAL",
        re.compile(r"\b(?:ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{22,})\b"),
    ),
    (
        "OpenAI API Key",
        "CRITICAL",
        re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"),
    ),
    (
        "Hardcoded PostgreSQL Credentials",
        "HIGH",
        re.compile(r"postgres(?:ql)?://[^:\s'\"]+:[^@\s'\"$]{6,}@(?!(?:localhost|127\.0\.0\.1))"),
    ),
    (
        "Hardcoded Secret Assignment",
        "HIGH",
        re.compile(
            r"(?i)\b(?:api_key|secret_key|private_key|jwt_secret|auth_secret)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]"
        ),
    ),
]


def _iter_repo_files(root: Path, max_files: int = 1500) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS)
        for fname in sorted(filenames):
            files.append(Path(dirpath) / fname)
            if len(files) >= max_files:
                return files
    return files


def _redact_match(raw: str) -> str:
    if len(raw) <= 8:
        return "[REDACTED]"
    return f"{raw[:4]}...{raw[-4:]} [REDACTED]"


def scan_project_tree(root: Path) -> dict[str, Any]:
    """Discover repository layout, languages, frameworks, and core docs."""
    files = _iter_repo_files(root)
    ext_counts: Counter[str] = Counter()
    rel_names: set[str] = set()
    stacks: set[str] = set()

    for f in files:
        rel = f.relative_to(root).as_posix()
        rel_names.add(rel)
        ext = f.suffix.lower() or "(no-ext)"
        ext_counts[ext] += 1

        if f.name in ("next.config.ts", "next.config.mjs", "next.config.js"):
            stacks.add("Next.js")
        elif f.name == "tsconfig.json":
            stacks.add("TypeScript")
        elif f.name in ("pyproject.toml", "requirements.txt"):
            stacks.add("Python")
        elif f.name in ("Dockerfile", "docker-compose.yml", "docker-compose.yaml"):
            stacks.add("Docker")
        elif f.name == "schema.prisma":
            stacks.add("Prisma")
        elif rel.startswith(".github/workflows/") and f.suffix in (".yml", ".yaml"):
            stacks.add("GitHub Actions")

    findings: list[Finding] = []
    if not any(name.lower() == "readme.md" for name in rel_names):
        findings.append(
            Finding(
                severity="LOW",
                category="hygiene",
                title="Missing README.md",
                detail="Repository root does not contain a README.md file.",
                recommendation="Add a concise README.md describing setup, architecture, and usage.",
            )
        )

    return {
        "total_files": len(files),
        "top_extensions": dict(ext_counts.most_common(8)),
        "detected_stacks": sorted(stacks),
        "has_readme": any(name.lower() == "readme.md" for name in rel_names),
        "has_ci": any(name.startswith(".github/workflows/") for name in rel_names),
        "findings": [f.model_dump() for f in findings],
    }


def scan_secrets(root: Path, max_file_bytes: int = 250_000) -> dict[str, Any]:
    """Scan source/config files for hardcoded secrets while redacting matches."""
    files = _iter_repo_files(root)
    findings: list[Finding] = []
    scanned_files = 0

    for f in files:
        # Skip actual local .env files (checked separately in git hygiene) and lockfiles
        if f.name == ".env" or f.name.startswith(".env.local") or f.name in LOCKFILES:
            continue
        if f.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        try:
            if f.stat().st_size > max_file_bytes:
                continue
            content = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        scanned_files += 1
        rel = f.relative_to(root).as_posix()
        # Skip test fixtures explicitly testing secret detection
        if "test_" in f.name or ".test." in f.name or ".spec." in f.name:
            continue

        for line_no, line in enumerate(content.splitlines(), start=1):
            for label, severity, pattern in SECRET_PATTERNS:
                match = pattern.search(line)
                if match:
                    redacted = _redact_match(match.group(0))
                    findings.append(
                        Finding(
                            severity=severity,  # type: ignore[arg-type]
                            category="secrets",
                            title=f"Potential {label} detected",
                            detail=f"Matched pattern ({redacted}) in tracked file.",
                            file=rel,
                            line=line_no,
                            recommendation="Move credentials to environment variables and rotate any exposed keys immediately.",
                        )
                    )
                    break

    return {
        "scanned_files": scanned_files,
        "secret_findings_count": len(findings),
        "findings": [f.model_dump() for f in findings],
    }


def inspect_dependencies(root: Path) -> dict[str, Any]:
    """Inspect package manifests, lockfiles, test setup, and CI workflows."""
    findings: list[Finding] = []
    info: dict[str, Any] = {
        "node_project": False,
        "python_project": False,
        "has_lockfile": False,
        "has_tests": False,
        "has_ci": False,
    }

    pkg_path = root / "package.json"
    if pkg_path.exists():
        info["node_project"] = True
        has_lock = any((root / lf).exists() for lf in ("package-lock.json", "pnpm-lock.yaml", "yarn.lock"))
        info["has_lockfile"] = has_lock
        if not has_lock:
            findings.append(
                Finding(
                    severity="MEDIUM",
                    category="dependencies",
                    title="Missing Node.js lockfile",
                    detail="package.json exists without package-lock.json, pnpm-lock.yaml, or yarn.lock.",
                    file="package.json",
                    recommendation="Commit a lockfile for deterministic builds and supply-chain integrity.",
                )
            )
        try:
            pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
            scripts = pkg.get("scripts", {}) if isinstance(pkg, dict) else {}
            if "test" in scripts:
                info["has_tests"] = True
            else:
                findings.append(
                    Finding(
                        severity="MEDIUM",
                        category="testing",
                        title="No test script in package.json",
                        detail="package.json does not define a 'test' script.",
                        file="package.json",
                        recommendation="Add automated unit/integration tests (e.g. Vitest or Jest) and wire npm test.",
                    )
                )
        except (OSError, json.JSONDecodeError):
            pass

    if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists():
        info["python_project"] = True
        if (root / "tests").exists() or any(root.rglob("test_*.py")):
            info["has_tests"] = True
        else:
            findings.append(
                Finding(
                    severity="MEDIUM",
                    category="testing",
                    title="No Python test suite detected",
                    detail="No tests/ directory or test_*.py files found.",
                    recommendation="Add pytest tests to verify core logic and regressions.",
                )
            )

    workflows_dir = root / ".github" / "workflows"
    if workflows_dir.exists() and any(workflows_dir.glob("*.y*ml")):
        info["has_ci"] = True
    else:
        findings.append(
            Finding(
                severity="LOW",
                category="testing",
                title="No GitHub Actions CI workflow",
                detail="Missing .github/workflows/*.yml automated verification pipeline.",
                recommendation="Add a CI workflow running lint, typecheck, and tests on every push and PR.",
            )
        )

    info["findings"] = [f.model_dump() for f in findings]
    return info


def check_git_hygiene(root: Path) -> dict[str, Any]:
    """Verify .gitignore protections and .env template hygiene."""
    findings: list[Finding] = []
    gitignore_path = root / ".gitignore"
    has_gitignore = gitignore_path.exists()
    ignores_env = False

    if not has_gitignore:
        findings.append(
            Finding(
                severity="HIGH",
                category="hygiene",
                title="Missing .gitignore file",
                detail="Repository has no .gitignore, risking accidental commits of .env or build artifacts.",
                recommendation="Add a .gitignore excluding .env, node_modules/, .venv/, and build outputs.",
            )
        )
    else:
        text = gitignore_path.read_text(encoding="utf-8", errors="ignore")
        lines = {line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")}
        ignores_env = any(entry in lines for entry in (".env", ".env*", "*.env"))
        if not ignores_env:
            findings.append(
                Finding(
                    severity="HIGH",
                    category="security",
                    title=".env is not ignored in .gitignore",
                    detail=".gitignore does not appear to exclude .env files.",
                    file=".gitignore",
                    recommendation="Add '.env' and '.env*.local' to .gitignore immediately.",
                )
            )

    has_env = (root / ".env").exists()
    has_env_example = (root / ".env.example").exists()
    if has_env and not has_env_example:
        findings.append(
            Finding(
                severity="LOW",
                category="hygiene",
                title="Missing .env.example template",
                detail="A local .env file exists without a committed .env.example template.",
                recommendation="Commit a sanitized .env.example listing required variable names without real secrets.",
            )
        )

    return {
        "has_gitignore": has_gitignore,
        "ignores_env": ignores_env,
        "has_env_file": has_env,
        "has_env_example": has_env_example,
        "findings": [f.model_dump() for f in findings],
    }
