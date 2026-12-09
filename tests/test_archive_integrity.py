"""Guardrail tests ensuring non-archive modules never import from `archive/` and `archive/README.md` stays complete."""

from __future__ import annotations

import ast
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

EXPECTED_PENDING_ARCHIVE = [
    "studio/agents/extensions.py",
    "studio/ui/extensions_tabs.py",
    "studio/packs/__init__.py",
    "studio/packs/registry.py",
    "studio/packs/profiles.py",
    "studio/tools/exporter.py",
    "studio/tools/web_search.py",
    "studio/agents/core.py",
    "studio/schemas.py",
    "studio/llm/demo_responses.py",
    "studio/graph/workflow.py",
    "tests/test_extensions_and_metrics.py",
    "tests/test_edge_cases_and_exporter.py",
    "tests/test_observability.py",
]


def test_no_non_archive_file_imports_from_archive() -> None:
    skip_dirs = {".git", ".venv", "__pycache__", ".pytest_cache", "archive", "data", "logs"}
    py_files = [
        p
        for p in BASE_DIR.rglob("*.py")
        if not any(part in skip_dirs for part in p.parts)
    ]
    assert py_files

    violations: list[str] = []
    for path in py_files:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "archive" or alias.name.startswith("archive."):
                        violations.append(f"{path.relative_to(BASE_DIR)} imports {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "archive" or node.module.startswith("archive."):
                    violations.append(f"{path.relative_to(BASE_DIR)} imports from {node.module}")

    assert violations == [], f"Forbidden archive imports detected: {violations}"


def test_archive_readme_exists_and_lists_all_pending_archive_files() -> None:
    readme_path = BASE_DIR / "archive" / "README.md"
    assert readme_path.exists(), "archive/README.md must exist."
    text = readme_path.read_text(encoding="utf-8")

    assert "content-studio-v1" in text
    assert "main" in text
    assert "Pending Archive" in text

    for rel_path in EXPECTED_PENDING_ARCHIVE:
        assert rel_path in text, f"Missing pending-archive entry '{rel_path}' in archive/README.md"
        assert (BASE_DIR / rel_path).exists(), f"Pending-archive file missing on disk: {rel_path}"
