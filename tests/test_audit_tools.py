"""Unit tests for the 4 core repository audit tools."""

from __future__ import annotations

import json
from pathlib import Path

from repo_audit_agent.tools.audit_tools import (
    check_git_hygiene,
    inspect_dependencies,
    scan_project_tree,
    scan_secrets,
)


def test_scan_project_tree_detects_stacks_and_missing_readme(tmp_path: Path) -> None:
    (tmp_path / "next.config.ts").write_text("export default {};", encoding="utf-8")
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    (tmp_path / "docker-compose.yml").write_text("services: {}", encoding="utf-8")

    result = scan_project_tree(tmp_path)
    assert "Next.js" in result["detected_stacks"]
    assert "TypeScript" in result["detected_stacks"]
    assert "Docker" in result["detected_stacks"]
    assert result["has_readme"] is False
    assert any("README" in f["title"] for f in result["findings"])


def test_scan_secrets_detects_and_redacts_exposed_keys(tmp_path: Path) -> None:
    fake_aws = "AKIA" + "1234567890ABCDEF"
    fake_openai = "sk-proj-" + "AbCdEfGhIjKlMnOpQrStUvWx"
    (tmp_path / "config.py").write_text(
        f'AWS = "{fake_aws}"\nOPENAI = "{fake_openai}"\n',
        encoding="utf-8",
    )

    result = scan_secrets(tmp_path)
    assert result["secret_findings_count"] == 2
    details = " ".join(f["detail"] for f in result["findings"])
    assert "[REDACTED]" in details
    # Raw secrets must never appear unredacted in the audit output
    assert fake_aws not in details
    assert fake_openai not in details


def test_scan_secrets_ignores_local_env_and_test_files(tmp_path: Path) -> None:
    fake_aws = "AKIA" + "9999999999ABCDEF"
    (tmp_path / ".env").write_text(f"AWS_KEY={fake_aws}\n", encoding="utf-8")
    (tmp_path / "test_example.py").write_text(f'K = "{fake_aws}"\n', encoding="utf-8")

    result = scan_secrets(tmp_path)
    assert result["secret_findings_count"] == 0


def test_inspect_dependencies_flags_missing_lockfile_tests_and_ci(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "demo", "scripts": {"dev": "next dev"}}),
        encoding="utf-8",
    )

    result = inspect_dependencies(tmp_path)
    assert result["node_project"] is True
    assert result["has_lockfile"] is False
    assert result["has_tests"] is False
    assert result["has_ci"] is False
    titles = [f["title"] for f in result["findings"]]
    assert any("lockfile" in t.lower() for t in titles)
    assert any("test script" in t.lower() for t in titles)
    assert any("ci workflow" in t.lower() for t in titles)


def test_inspect_dependencies_passes_clean_node_repo(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        json.dumps({"name": "demo", "scripts": {"test": "vitest run"}}),
        encoding="utf-8",
    )
    (tmp_path / "package-lock.json").write_text("{}", encoding="utf-8")
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "ci.yml").write_text("name: CI", encoding="utf-8")

    result = inspect_dependencies(tmp_path)
    assert result["findings"] == []


def test_check_git_hygiene_flags_missing_env_ignore_and_template(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("node_modules/\ndist/\n", encoding="utf-8")
    (tmp_path / ".env").write_text("DATABASE_URL=secret\n", encoding="utf-8")

    result = check_git_hygiene(tmp_path)
    assert result["has_gitignore"] is True
    assert result["ignores_env"] is False
    titles = [f["title"] for f in result["findings"]]
    assert any(".env is not ignored" in t for t in titles)
    assert any(".env.example" in t for t in titles)


def test_check_git_hygiene_passes_when_properly_configured(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text(".env\n.venv/\n", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("SECRET=\n", encoding="utf-8")

    result = check_git_hygiene(tmp_path)
    assert result["ignores_env"] is True
    assert result["findings"] == []
