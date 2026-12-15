# Status

## What was built

A local-first stdio MCP server in Python for family-history research notes, built for Asdale Dynamics, LLC.

- **Package**: `genealogy_log/` with `store.py` (validation, plain-file storage, read-only search, priority-ordered gap report, GEDCOM-lite export), `server.py` (newline-delimited JSON-RPC 2.0 over stdio, nine MCP tools with annotations), `constants.py`, and `errors.py`.
- **Entry points**: `server.py` at the project root, `python3 -m genealogy_log`, and `examples/stdio_demo.py`.
- **Tools**: `add_person`, `add_event`, `add_source`, `add_citation`, `add_question`, `update_question`, `search_log`, `list_gaps`, `export_gedcom_lite`. `search_log` is read-only case-insensitive lookup across record fields and linked names/titles/details, with optional collection filtering. Open questions in `list_gaps` are sorted by priority, then id.
- **Storage**: `research-log.json` in the chosen data folder (atomic writes, one plain JSON document) and `gedcom-lite.json` written by the export tool.
- **Schemas**: `schema/research-log.schema.json` and `schema/gedcom-lite.schema.json` (JSON Schema Draft 2020-12).
- **Tests**: 78 pytest tests across store rules, search behavior, schema validation, MCP stdio integration, and repository docs.
- **Docs**: `README.md` with Quick start, Usage, search lookup help, opencode and generic MCP client configs, backup/restore, troubleshooting, and limitations; `LICENSE` (MIT, exact `Copyright (c) 2026 Asdale Dynamics, LLC` line), `idea.md` quality-gate record, and this status file.
- **Runtime dependencies**: none beyond the Python standard library. Tests use `pytest` and `jsonschema`.

No network calls, API keys, secrets, or real personal data are included. Examples and tests use the synthetic Elenora Whitfield records.

## How to run it

From the project folder:

```bash
python3 -m pytest -q
python3 examples/stdio_demo.py
python3 server.py --data-dir ./my-family-research
python3 server.py --version
```

`python3 server.py --data-dir ./my-family-research` starts the stdio server and waits for JSON-RPC lines on stdin. See the README Usage section for a copy-paste `printf` request and an MCP client configuration example.

Data folder override: `--data-dir PATH` or `GENEALOGY_LOG_DIR=PATH`. Default is `./genealogy-data`.

## Verification results

Verified on 2026-12-15 in this workspace (Linux, Python 3.13.5):

- `python3 -m pytest -q` -> **78 passed**; the suite is offline and launches the real server over stdio for integration tests.
- `ruff check genealogy_log examples tests server.py` -> **All checks passed!**
- `mypy genealogy_log` -> **Success: no issues found in 6 source files**.
- `python3 examples/stdio_demo.py` -> completed end to end: created a person, source, two events, citation, and question; searched the log; reported two gaps; exported `gedcom-lite.json`; cleaned up its temporary folder.
- README `printf` request command -> returned three JSON-RPC responses and wrote `research-log.json`.
- Official MCP Python SDK **2.3.0** `ClientSession` smoke test -> initialized over stdio with protocol `2025-06-18`, listed 9 tools with annotations, ran add-person/source/event/citation, search, list-gaps, and export calls with no errors.
- README MCP client examples -> generic `mcpServers` config and opencode config parsed as valid JSON by the docs tests.
- Absolute-path launch from a different working directory -> initialized and wrote the log in the configured data folder.
- Both JSON Schema files validated real stored files and exports through `jsonschema`.

## Known gaps

- No MCP tools for editing or deleting people, events, sources, or citations; only research questions can be updated through a tool. Hand-edit `research-log.json` for other corrections.
- No parent, spouse, or family modeling, no media attachments, and no GEDCOM 5.5.1 `.ged` text export. The export is the documented GEDCOM-lite JSON format only.
- One writer process per data folder; there is no cross-process file lock.
- `search_log` returns complete matching records with no pagination; narrow it with `query` and `record_type` for large logs.
- Dates are free-form strings. The missing-death heuristic only reads the first standalone four-digit year from a birth event date and presumes death at 110 years before the current year.
- The gap report checks whether evidence is attached, not whether a source meets a genealogy proof standard.
- Person merging/deduplication and bulk import are not implemented.
- MCP resources and prompts are not implemented; the server exposes tools only.
- Tested on Linux with Python 3.13.5; no CI workflow is included, by design.
