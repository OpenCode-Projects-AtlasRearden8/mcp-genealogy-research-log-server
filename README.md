# Genealogy Research Log MCP Server

A local-first Model Context Protocol (MCP) server for family-history research notes. It keeps people, events, sources, citations, and research questions in one plain JSON file, points out missing evidence, and exports a portable GEDCOM-lite JSON document. No account, no network calls, no API keys.

Built by **Asdale Dynamics, LLC** for beginner-friendly, local-first AI work.

## Quick start

From the project folder:

```bash
python3 -m pytest -q
python3 examples/stdio_demo.py
```

`pytest` checks the whole project offline. The demo starts the server, uses synthetic data in a temporary folder, prints the result, and cleans up after itself. When you are ready to connect your own assistant, see [Usage](#usage) below.

## Why this exists

Family-history research often lives in three places at once: a notebook, a folder of downloaded records, and a row of open browser tabs. It is easy to forget which census already has a citation, which ancestor still needs a birth record, and which question you meant to answer on the next archive visit.

This server gives an AI assistant a small, well-defined research log to update while you talk through what you found. Every person, event, source, citation, and question is validated and stored on your own disk. The assistant never needs the internet, an account, or an API key to use it.

## What you get

- **Nine MCP tools** for adding people, events, sources, citations, and research questions, updating questions, searching existing records, listing gaps, and exporting GEDCOM-lite JSON.
- **Plain local files**: one human-readable `research-log.json` in the data folder you choose, plus `gedcom-lite.json` when you export.
- **Read-only lookup for returning sessions**: `search_log` finds existing ids by name, place, source title, notes, or linked records and never creates or changes files.
- **Referential validation**: citations must point to a real source and a real person or event; events must point to real people; bad enums, empty required fields, and unsafe URLs are rejected with clear messages.
- **A concrete gap report**: unsourced people, unsourced events, people with no events or no birth event, presumed-deceased people with no death event, unused sources, and unanswered research questions.
- **A self-contained GEDCOM-lite JSON export** for backup or handoff.
- **Two JSON Schema files** and a test suite that checks stored data and exports against them.
- **Zero runtime dependencies**: the server uses only the Python standard library and speaks newline-delimited JSON-RPC 2.0 over stdio.

## Requirements

- Python **3.10 or newer** (tested on Python 3.13).
- Nothing to install for normal use. The server is pure standard-library Python.
- To run the automated tests you need `pytest` and `jsonschema`. They may already be installed. If not:

```bash
python3 -m pip install -r requirements-dev.txt
```

The runtime makes no network requests. The tests make no network requests and can run offline once `pytest` and `jsonschema` are available.

## Usage

All commands below are meant to be run from the project folder.

### 1. Run the automated tests

```bash
python3 -m pytest -q
```

### 2. Run the end-to-end demo

```bash
python3 examples/stdio_demo.py
```

This runs [examples/stdio_demo.py](examples/stdio_demo.py), which starts the real MCP server as a subprocess, speaks JSON-RPC to it over stdio, adds a synthetic sample person, census source, two events, a citation, and a research question, searches the log, asks for gaps, and exports GEDCOM-lite JSON. The temporary demo folder is removed at the end. To keep the demo files for inspection:

```bash
python3 examples/stdio_demo.py --data-dir ./my-family-research
```

Sample output (the folder path and reference year depend on where and when you run it):

```text
Genealogy Research Log demo (synthetic data)
Server: genealogy-research-log 1.0.0 (protocol 2025-06-18)
Data folder: /tmp/genealogy-demo-example
Person: p-0001 Elenora Whitfield (female)
Source: s-0001 1850 United States Federal Census, Ross County, Ohio
Events: e-0001 birth abt 1842; e-0002 census 1850
Citation: c-0001 -> e-0002 (p. 214, dwelling 118, family 121, confidence medium)
Question: q-0001 [in_progress/high] Who were the parents of Elenora Whitfield?
Search "Whitfield": people=1, events=2, sources=0, citations=1, questions=1
Gaps (2): people=1, events=2, sources=1, citations=1, open questions=1
  - [missing_death] Elenora Whitfield: Birth year 1842 is at least 110 years before 2026, so this person is presumed deceased, but no death event is recorded.
  - [unsourced_event] birth event on abt 1842: This event has no citation.
Export: /tmp/genealogy-demo-example/gedcom-lite.json (individuals=1, events=2, sources=1, citations=1, research_questions=1)
Demo data used a temporary folder and was cleaned up.
```

### 3. Send requests directly from a shell

The server reads one JSON-RPC message per line from stdin and writes one JSON response per line to stdout. This command exercises the handshake, adds a person, and lists gaps:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"readme-demo","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"add_person","arguments":{"name":"Elenora Whitfield","sex":"female"}}}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"list_gaps","arguments":{}}}' \
  | python3 server.py --data-dir ./my-family-research
```

The data folder now contains `research-log.json`. You can also use the module form:

```bash
python3 -m genealogy_log --data-dir ./my-family-research
```

Both of those commands start an interactive stdio session and wait for JSON-RPC input. Nothing is printed until a request arrives; press Ctrl+D (Ctrl+Z then Enter on Windows) to end the session.

Check the version:

```bash
python3 server.py --version
```

### 4. Connect an MCP client

Point your MCP client at `server.py` with an absolute path and choose a data folder outside any public repository. This generic `mcpServers` configuration works for clients that use that key:

```json
{
  "mcpServers": {
    "genealogy-research-log": {
      "command": "python3",
      "args": [
        "/home/you/tools/mcp-genealogy-research-log-server/server.py",
        "--data-dir",
        "/home/you/family-research"
      ]
    }
  }
}
```

Replace `/home/you/tools/mcp-genealogy-research-log-server/server.py` with the full path to this project's `server.py`, and `/home/you/family-research` with the folder where you want your research log stored. If your client expects a different top-level key, such as `mcp` instead of `mcpServers`, keep the same `command` and `args` inside that key.

For **opencode**, add this to `opencode.json` (the local MCP format uses an `mcp` object and a `command` array):

```json
{
  "mcp": {
    "genealogy-research-log": {
      "type": "local",
      "command": [
        "python3",
        "/home/you/tools/mcp-genealogy-research-log-server/server.py",
        "--data-dir",
        "/home/you/family-research"
      ]
    }
  }
}
```

On Windows, use the full path to `python.exe` or `py` as the command if `python3` is not on your PATH.

You can also set `GENEALOGY_LOG_DIR` instead of passing `--data-dir`:

```bash
GENEALOGY_LOG_DIR=./my-family-research python3 server.py
```

When run without `--data-dir` or `GENEALOGY_LOG_DIR`, the server uses `./genealogy-data`.

### 5. Typical assistant workflow

Once connected, ask your assistant to work in small steps. For example:

1. "Search my log for Whitfield." (Useful when returning to a log from an earlier session.)
2. "Add Elenora Whitfield, female, aliases Ellen Whitfield."
3. "Add the 1850 United States Federal Census for Ross County, Ohio as a source; I viewed it at FamilySearch on 2026-11-02."
4. "Add a birth event for Elenora: about 1842, Ross County, Ohio."
5. "Add a census event for Elenora: 1850, Ross County, Ohio, listed as Ellen, age 8."
6. "Cite the census source on the census event at page 214, dwelling 118, family 121."
7. "Add a research question: who were the parents of Elenora Whitfield?"
8. "List my gaps."
9. "Export GEDCOM-lite JSON."

The tools return ids such as `p-0001`, `e-0001`, `s-0001`, `c-0001`, and `q-0001` so later calls can refer to existing records without guessing.

## Data files

Everything lives in the data folder you choose:

```text
my-family-research/
├── research-log.json   # source of truth; edited through the tools
└── gedcom-lite.json    # written by export_gedcom_lite
```

`research-log.json` is created on the first write. It is ordinary UTF-8 JSON with two-space indentation, so you can read it, back it up, diff it in git, or edit it by hand if needed. Writes go to a temporary file in the same folder and are moved into place atomically.

A small complete example of `research-log.json` (all names and records are synthetic):

```json
{
  "schema_version": 1,
  "people": [
    {"id": "p-0001", "name": "Elenora Whitfield", "sex": "female", "aliases": ["Ellen Whitfield"], "notes": ""}
  ],
  "events": [
    {"id": "e-0001", "type": "birth", "date": "abt 1842", "place": "Ross County, Ohio", "description": "", "person_ids": ["p-0001"]}
  ],
  "sources": [
    {"id": "s-0001", "title": "1850 United States Federal Census, Ross County, Ohio", "source_type": "census", "repository": "FamilySearch", "url": "https://www.familysearch.org", "accessed": "2026-11-02", "notes": ""}
  ],
  "citations": [
    {"id": "c-0001", "source_id": "s-0001", "target_type": "event", "target_id": "e-0001", "locator": "p. 214, dwelling 118, family 121", "quote": "Ellen Whitfield, age 8, born Ohio", "confidence": "medium", "notes": ""}
  ],
  "questions": [
    {"id": "q-0001", "question": "Who were the parents of Elenora Whitfield?", "person_id": "p-0001", "status": "open", "priority": "high", "notes": ""}
  ]
}
```

The full format is defined in [schema/research-log.schema.json](schema/research-log.schema.json).

Birth and death information is stored as events of type `birth` and `death`, not as fields on the person. That keeps the event list as the single place where dated facts live. The person record holds identity details: name, sex, aliases, and notes.

### Backing up and restoring

To back up your research, copy the data folder somewhere private. To restore, put `research-log.json` back into a folder and start the server with `--data-dir` pointing at that folder. Because the file is plain JSON, you can also keep the folder in a private git repository for history; do not publish it. `gedcom-lite.json` is regenerated whenever you call `export_gedcom_lite`.

## Tools

| Tool | What it does | Returns |
| --- | --- | --- |
| `add_person` | Adds a person | `{"person": {...}}` |
| `add_event` | Adds a dated event linked to one or more existing people | `{"event": {...}}` |
| `add_source` | Adds a source record | `{"source": {...}}` |
| `add_citation` | Links an existing source to an existing person or event | `{"citation": {...}}` |
| `add_question` | Adds a research question or to-do | `{"question": {...}}` |
| `update_question` | Changes a question's status, priority, or notes | `{"question": {...}}` |
| `search_log` | Read-only search for existing records and ids | `{"query", "record_type", "total", "counts", "records"}` |
| `list_gaps` | Reports evidence gaps and unanswered questions | gap report object |
| `export_gedcom_lite` | Writes and returns a GEDCOM-lite JSON export | `{"path", "counts", "document"}` |

Every successful tool call returns both a readable JSON text block and MCP `structuredContent` with the same data. Domain errors, such as an unknown person id or an invalid enum, come back as a normal tool result with `isError: true` and an explanation in the text block, so the conversation can continue. Protocol errors, such as an unknown tool name or unknown method, use standard JSON-RPC error codes.

Each tool also includes MCP annotations. `search_log` and `list_gaps` are marked read-only. Add tools and `update_question` are marked non-destructive. `update_question`, `search_log`, `list_gaps`, and `export_gedcom_lite` are marked idempotent. `export_gedcom_lite` is marked destructive because it replaces an existing `gedcom-lite.json` if one is present. All tools declare `openWorldHint: false` because nothing leaves your machine.

### Tool arguments

- **`add_person`**: `name` (required), `sex` (`female`, `male`, `other`, `unknown`; default `unknown`), `aliases` (list of strings), `notes`.
- **`add_event`**: `type` (required; `birth`, `death`, `marriage`, `census`, `residence`, `occupation`, `immigration`, `military`, `burial`, or `other`), `date` (required; free-form string such as `abt 1842` or `before 1850-06-01`), `person_ids` (required; non-empty list of existing person ids), `place`, `description`.
- **`add_source`**: `title` (required), `source_type` (`census`, `vital_record`, `church_record`, `newspaper`, `cemetery`, `oral_history`, `book`, `website`, or `other`), `repository`, `url` (optional; must be `http://` or `https://`), `accessed`, `notes`.
- **`add_citation`**: `source_id` (required), `target_type` (required; `person` or `event`), `target_id` (required), `locator` (required; page, entry, film, household, or certificate number), `quote`, `confidence` (`high`, `medium`, `low`; default `medium`), `notes`.
- **`add_question`**: `question` (required), `person_id` (optional), `priority` (`high`, `medium`, `low`; default `medium`), `status` (`open`, `in_progress`, `answered`, `blocked`; default `open`), `notes`.
- **`update_question`**: `question_id` (required), plus at least one of `status`, `priority`, or `notes`. An empty string clears `notes`.
- **`search_log`**: `query` (optional; default empty; case-insensitive text, maximum 200 characters), `record_type` (`all`, `people`, `events`, `sources`, `citations`, or `questions`; default `all`).
- **`list_gaps`**: no arguments.
- **`export_gedcom_lite`**: no arguments.

Unknown argument names are rejected instead of silently ignored, which catches typos such as `birthday` or `personId`.

### Looking up existing records

`search_log` is the safe first call in a new session because it is read-only and does not create `research-log.json` if the folder is empty. With no arguments it returns every record. Matching is case-insensitive and checks each record's own fields plus directly linked information:

- A **person** matches on id, name, sex, aliases, and notes.
- An **event** matches on its own fields plus the names and aliases of its linked people.
- A **source** matches on id, title, type, repository, URL, access note, and notes.
- A **citation** matches on its own fields plus the source title and the linked person or event details.
- A **question** matches on id, question text, status, priority, notes, and its linked person's name and aliases.

The response has `query`, `record_type`, `total`, `counts` (per searched collection), and `records` (one array per searched collection). When `record_type` is a single collection, `counts` and `records` contain only that collection. Use `record_type: "people"` before adding an event, `record_type: "sources"` before adding a citation, or `record_type: "questions"` to review to-dos.

## How gaps are calculated

`list_gaps` returns a report with `summary`, `reference_year`, `presumed_deceased_after_years`, `gaps`, and `open_questions`.

Evidence gaps appear in `gaps`, sorted by target type and id:

- **`unsourced_person`**: the person has no direct citation and no event involving them has a citation. A citation on a census or birth event counts as support for the person.
- **`no_events`**: the person has no events at all.
- **`missing_birth`**: the person has no event of type `birth`.
- **`missing_death`**: the person has no death event, has a birth event whose date contains a four-digit year at least 110 years before `reference_year`, and therefore is presumed deceased. This is a heuristic, not a statement about a real person; it exists to surface likely-deceased ancestors whose death evidence is missing. A `burial` event alone does not clear it.
- **`unsourced_event`**: the event has no citation. This includes birth and census events.
- **`uncited_source`**: the source is not used by any citation.

Each gap object has `kind`, `target_type`, `target_id`, `label`, `message`, and `suggested_action`.

Open questions are listed separately in `open_questions`: every question whose status is not `answered` (so `open`, `in_progress`, and `blocked` all appear). They are sorted by priority (`high`, then `medium`, then `low`), then by id, so the next thing to work on appears first. `summary.gap_count` counts evidence gaps only; `summary.open_questions` counts unanswered questions.

`reference_year` is the current calendar year. If you call the Python store directly, `ResearchStore.list_gaps(current_year=...)` accepts an explicit year, which is how the tests keep the 110-year threshold deterministic.

## GEDCOM-lite JSON export

`export_gedcom_lite` writes `<data-dir>/gedcom-lite.json` and returns:

```json
{
  "path": "/home/you/family-research/gedcom-lite.json",
  "counts": {
    "individuals": 1,
    "events": 2,
    "sources": 1,
    "citations": 1,
    "research_questions": 1
  },
  "document": {}
}
```

The `document` value in the real response is the full export, matching the file on disk. Its structure is:

- `format`: `"gedcom-lite"`
- `version`: `"1.0"`
- `generated_by`: `{"name": "genealogy-research-log", "version": "1.0.0"}`
- `counts`: the same five counts returned alongside the path
- `individuals`: one record per person, with `id`, `name`, `sex`, `aliases`, `birth` (first birth event's `date` and `place`, or `null`), `death` (first death event's `date` and `place`, or `null`), `event_ids`, direct `citation_ids`, and `notes`
- `events`: every event with `id`, `type`, `date`, `place`, `description`, `person_ids`, and its `citation_ids`
- `sources`, `citations`, `research_questions`: full copies of the stored records

The export is intentionally smaller than GEDCOM 5.5.1. It is a flat JSON handoff format, not a `.ged` file, and it does not model families, parent-child links, or spouses. It is fully described by [schema/gedcom-lite.schema.json](schema/gedcom-lite.schema.json).

## Schemas

Two Draft 2020-12 JSON Schema files are included:

- [schema/research-log.schema.json](schema/research-log.schema.json) defines `research-log.json`.
- [schema/gedcom-lite.schema.json](schema/gedcom-lite.schema.json) defines the export written by `export_gedcom_lite`.

The tests check that both schemas are valid, that their enums match the Python constants, that stored files validate, and that exports validate. To run only the schema tests:

```bash
python3 -m pytest tests/test_schema.py -q
```

## Testing

```bash
python3 -m pytest -q
```

The suite is offline and covers three layers:

- [tests/test_store.py](tests/test_store.py): storage, normalization, id generation, validation failures, search matching and filtering, gap rules, the 110-year threshold, priority ordering, export structure, corrupt-file handling, atomic writes, and hand-edit round trips.
- [tests/test_schema.py](tests/test_schema.py): schema validity, enum synchronization with constants, valid and invalid document shapes, and validation of real store output.
- [tests/test_mcp_integration.py](tests/test_mcp_integration.py): launches the real server as a subprocess and exercises initialize, version negotiation, notifications, `tools/list` and annotations, the full research workflow including `search_log`, tool errors, protocol errors, persistence across restarts, the environment variable, CLI entry points, and the demo script.
- [tests/test_docs.py](tests/test_docs.py): checks the quality-gate record, README commands and links, README JSON examples, MCP client configs, and the exact MIT copyright line.

The tests use only synthetic names and records and make no network calls.

## Design and safety notes

- **Local only**: no HTTP client, no telemetry, no accounts, no keys. URLs on sources are stored as text for your own reference and are never fetched.
- **Standard library runtime**: no third-party packages are imported by the server.
- **Validated references**: `add_event` checks every person id; `add_citation` checks the source and the target; `add_question` checks the linked person when one is supplied.
- **Read-only lookup**: `search_log` returns copies of matching records and never writes to disk or creates the data file.
- **Atomic writes**: each save writes a temporary file in the data folder and replaces the target, so an interrupted write should not leave a half-written log.
- **Plain text you own**: back up or version the data folder with whatever tools you already use.
- **Privacy**: research logs can contain details about living people. Keep the data folder private and do not commit it to a public repository. The included `.gitignore` ignores the example data folder names.
- **Synthetic examples only**: every person, event, source, citation, and question used in this repository's examples and tests is synthetic.

## Troubleshooting

- **The client says the server disconnected or failed to start.** Check that the path to `server.py` is absolute and that `python3` works in a terminal. Run `python3 /full/path/to/server.py --version`; it should print `genealogy-research-log 1.0.0`. On Windows, use `python` or `py` if `python3` is not available.
- **I ran `python3 server.py --data-dir ./my-family-research` and nothing happened.** That is expected: the server waits for newline-delimited JSON-RPC on stdin. Use the demo, the `printf` pipeline, or an MCP client. Press Ctrl+D to exit.
- **Where is my data?** Look in the folder passed to `--data-dir`, in `$GENEALOGY_LOG_DIR`, or in `./genealogy-data` if neither was set. `research-log.json` appears after the first successful write.
- **A tool returned `isError: true`.** The text block explains the problem, such as an unknown id or invalid enum. Ask the assistant to call `search_log` to find valid ids and try again. The server stays running.
- **I edited `research-log.json` by hand and now a call fails.** Restore your backup or check the JSON syntax and required fields against [schema/research-log.schema.json](schema/research-log.schema.json). The error message names the field that failed.

## Limitations and scope

- There are no tools for editing or deleting people, events, sources, or citations. Only research questions can be updated through a tool. Hand-edit `research-log.json` for other corrections, or copy it first and edit carefully; ids must stay unique and references must stay valid.
- One folder holds one log, and one server process should write to a folder at a time. There is no cross-process file locking.
- Dates are free-form genealogy strings. Only the gap heuristic reads them, by taking the first standalone four-digit year in a birth event's date.
- `search_log` returns complete matching records with no pagination. For a very large log, narrow the search with `query` and `record_type`.
- There are no parent, spouse, or family records, no media attachments, and no GEDCOM 5.5.1 text output.
- The gap report is structural. It checks whether evidence is attached, not whether a source is authoritative or whether a conclusion meets a proof standard; use the citation `confidence` field and your own judgment for that.
- Person deduplication and merging are not implemented.

## License

MIT License. See [LICENSE](LICENSE).

Copyright (c) 2026 Asdale Dynamics, LLC.

Built and maintained by **Asdale Dynamics, LLC**, which creates beginner-friendly AI education, books, guides, and practical local-first tools. Learn more at [dylanasdale.github.io](https://dylanasdale.github.io).
