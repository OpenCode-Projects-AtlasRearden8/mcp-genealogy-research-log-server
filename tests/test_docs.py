from __future__ import annotations

import json

from tests.schema_utils import PROJECT_ROOT, validate_document


def _json_block_after(markdown: str, marker: str) -> str:
    section = markdown.split(marker, 1)[1]
    return section.split("```json", 1)[1].split("```", 1)[0]


def test_idea_file_records_required_quality_gate_lines() -> None:
    lines = (PROJECT_ROOT / "idea.md").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 6
    labels = [
        "Problem: ",
        "Who: ",
        "Today: ",
        "Alternatives: ",
        "Why this wins: ",
    ]
    for line, label in zip(lines, labels):
        assert line.startswith(label), line
        assert len(line) - len(label) >= 40, line
    assert lines[-1] == "VERDICT: BUILD"


def test_readme_has_usage_section_and_copy_paste_commands() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Quick start" in readme
    assert "## Usage" in readme
    assert "## Troubleshooting" in readme
    assert "search_log" in readme
    for command in (
        "python3 -m pytest -q",
        "python3 examples/stdio_demo.py",
        "python3 server.py --data-dir ./my-family-research",
        "python3 server.py --version",
    ):
        assert command in readme
    assert "Asdale Dynamics, LLC" in readme
    assert "Copyright (c) 2026 Asdale Dynamics, LLC" in readme
    for target in (
        "LICENSE",
        "schema/research-log.schema.json",
        "schema/gedcom-lite.schema.json",
        "examples/stdio_demo.py",
        "tests/test_store.py",
        "tests/test_schema.py",
        "tests/test_mcp_integration.py",
    ):
        assert f"({target})" in readme, target
        assert (PROJECT_ROOT / target).exists(), target


def test_readme_research_log_example_matches_schema() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    block = _json_block_after(
        readme, "A small complete example of `research-log.json`"
    )
    document = json.loads(block)
    validate_document(document, "research-log.schema.json")


def test_readme_client_config_is_valid_json() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    block = _json_block_after(
        readme, "This generic `mcpServers` configuration"
    )
    config = json.loads(block)
    server = config["mcpServers"]["genealogy-research-log"]
    assert server["command"] == "python3"
    assert server["args"][0].endswith("server.py")
    assert "--data-dir" in server["args"]


def test_readme_opencode_config_is_valid_json() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    block = _json_block_after(readme, "For **opencode**")
    config = json.loads(block)
    server = config["mcp"]["genealogy-research-log"]
    assert server["type"] == "local"
    command = server["command"]
    assert command[0] == "python3"
    assert command[1].endswith("server.py")
    assert "--data-dir" in command


def test_license_is_mit_with_exact_copyright_line() -> None:
    license_text = (PROJECT_ROOT / "LICENSE").read_text(encoding="utf-8")
    lines = license_text.splitlines()
    assert lines[0] == "MIT License"
    assert "Copyright (c) 2026 Asdale Dynamics, LLC" in lines
    assert "Permission is hereby granted, free of charge" in license_text
    assert "THE SOFTWARE IS PROVIDED \"AS IS\"" in license_text
