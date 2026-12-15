"""Stdio MCP server exposing the genealogy research log tools."""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from typing import Any, TextIO

from .constants import (
    CONFIDENCE_VALUES,
    DEFAULT_DATA_DIR,
    DEFAULT_PROTOCOL_VERSION,
    EVENT_TYPES,
    PRIORITY_VALUES,
    QUESTION_STATUSES,
    RECORD_TYPE_FILTERS,
    SERVER_NAME,
    SERVER_TITLE,
    SERVER_VERSION,
    SEX_VALUES,
    SOURCE_TYPES,
    SUPPORTED_PROTOCOL_VERSIONS,
    TARGET_TYPES,
)
from .errors import GenealogyLogError, ValidationError
from .store import ResearchStore

_PARSE_ERROR = -32700
_INVALID_REQUEST = -32600
_METHOD_NOT_FOUND = -32601
_INVALID_PARAMS = -32602
_INTERNAL_ERROR = -32603


class JSONRPCError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _annotations(
    *,
    read_only: bool,
    destructive: bool = False,
    idempotent: bool = False,
) -> dict[str, bool]:
    return {
        "readOnlyHint": read_only,
        "destructiveHint": destructive,
        "idempotentHint": idempotent,
        "openWorldHint": False,
    }


def _build_tools() -> list[dict[str, Any]]:
    notes_schema = {
        "type": "string",
        "default": "",
        "maxLength": 20000,
        "description": "Optional free-form notes. May contain multiple lines.",
    }
    return [
        {
            "name": "add_person",
            "title": "Add person",
            "annotations": _annotations(read_only=False),
            "description": (
                "Add a person to the research log. Returns the new person with "
                "an id such as 'p-0001'. Use that id when adding events, "
                "citations, or research questions. Birth and death dates are "
                "stored as events, not on the person record."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 200,
                        "description": "Name as it should appear in reports, for example 'Elenora Whitfield'.",
                    },
                    "sex": {
                        "type": "string",
                        "enum": list(SEX_VALUES),
                        "default": "unknown",
                        "description": "Recorded sex: female, male, other, or unknown.",
                    },
                    "aliases": {
                        "type": "array",
                        "maxItems": 20,
                        "uniqueItems": True,
                        "default": [],
                        "items": {
                            "type": "string",
                            "minLength": 1,
                            "maxLength": 200,
                        },
                        "description": "Alternate names or spellings, such as a maiden name or census spelling.",
                    },
                    "notes": notes_schema,
                },
                "required": ["name"],
                "additionalProperties": False,
            },
        },
        {
            "name": "add_event",
            "title": "Add event",
            "annotations": _annotations(read_only=False),
            "description": (
                "Add a dated event for one or more existing people. Event types "
                "include birth, death, marriage, census, residence, occupation, "
                "immigration, military, burial, and other. Dates are free-form "
                "genealogy strings such as 'abt 1842' or 'before 1850-06-01'."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "type": {
                        "type": "string",
                        "enum": list(EVENT_TYPES),
                        "description": "Kind of event, for example 'birth', 'census', or 'death'.",
                    },
                    "date": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 120,
                        "description": "Date or date phrase as written in the source, for example 'abt 1842' or '1850'.",
                    },
                    "person_ids": {
                        "type": "array",
                        "minItems": 1,
                        "uniqueItems": True,
                        "items": {
                            "type": "string",
                            "pattern": "^p-[0-9]{4,}$",
                        },
                        "description": "One or more person ids returned by add_person.",
                    },
                    "place": {
                        "type": "string",
                        "default": "",
                        "maxLength": 300,
                        "description": "Place as written in the source, for example 'Ross County, Ohio'.",
                    },
                    "description": {
                        "type": "string",
                        "default": "",
                        "maxLength": 20000,
                        "description": "What the record says or why the event is inferred.",
                    },
                },
                "required": ["type", "date", "person_ids"],
                "additionalProperties": False,
            },
        },
        {
            "name": "add_source",
            "title": "Add source",
            "annotations": _annotations(read_only=False),
            "description": (
                "Add a source such as a census, vital record, church register, "
                "newspaper, cemetery listing, oral history, book, or website. "
                "URLs are stored as text only and are never fetched."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 300,
                        "description": "Full source title, for example '1850 United States Federal Census, Ross County, Ohio'.",
                    },
                    "source_type": {
                        "type": "string",
                        "enum": list(SOURCE_TYPES),
                        "default": "other",
                        "description": "Kind of source.",
                    },
                    "repository": {
                        "type": "string",
                        "default": "",
                        "maxLength": 300,
                        "description": "Archive, website, courthouse, or collection holding the source.",
                    },
                    "url": {
                        "type": "string",
                        "default": "",
                        "maxLength": 2000,
                        "description": "Optional http:// or https:// link. Stored as metadata only; never fetched.",
                    },
                    "accessed": {
                        "type": "string",
                        "default": "",
                        "maxLength": 100,
                        "description": "Date or note about when the source was viewed, for example '2026-11-02'.",
                    },
                    "notes": notes_schema,
                },
                "required": ["title"],
                "additionalProperties": False,
            },
        },
        {
            "name": "add_citation",
            "title": "Add citation",
            "annotations": _annotations(read_only=False),
            "description": (
                "Attach an existing source to an existing person or event. Both "
                "the source and the target must already exist. Include a locator "
                "such as a page, entry, film, or household number."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "source_id": {
                        "type": "string",
                        "pattern": "^s-[0-9]{4,}$",
                        "description": "Source id returned by add_source, for example 's-0001'.",
                    },
                    "target_type": {
                        "type": "string",
                        "enum": list(TARGET_TYPES),
                        "description": "Whether the citation supports a 'person' or an 'event'.",
                    },
                    "target_id": {
                        "type": "string",
                        "pattern": "^[pe]-[0-9]{4,}$",
                        "description": "Person id ('p-####') or event id ('e-####') being supported.",
                    },
                    "locator": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 500,
                        "description": "Where the fact appears, for example 'p. 214, dwelling 118, family 121'.",
                    },
                    "quote": {
                        "type": "string",
                        "default": "",
                        "maxLength": 5000,
                        "description": "Short transcription or excerpt supporting the fact.",
                    },
                    "confidence": {
                        "type": "string",
                        "enum": list(CONFIDENCE_VALUES),
                        "default": "medium",
                        "description": "How strongly the evidence supports the claim.",
                    },
                    "notes": notes_schema,
                },
                "required": ["source_id", "target_type", "target_id", "locator"],
                "additionalProperties": False,
            },
        },
        {
            "name": "add_question",
            "title": "Add research question",
            "annotations": _annotations(read_only=False),
            "description": (
                "Add a research to-do or open question. Optionally link it to an "
                "existing person. Track it later with update_question."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "minLength": 1,
                        "maxLength": 500,
                        "description": "Specific question to investigate, for example 'Who were the parents of Elenora Whitfield?'",
                    },
                    "person_id": {
                        "anyOf": [
                            {
                                "type": "string",
                                "pattern": "^p-[0-9]{4,}$",
                            },
                            {"type": "null"},
                        ],
                        "default": None,
                        "description": "Optional person id this question concerns.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": list(PRIORITY_VALUES),
                        "default": "medium",
                        "description": "How soon to work on this question.",
                    },
                    "status": {
                        "type": "string",
                        "enum": list(QUESTION_STATUSES),
                        "default": "open",
                        "description": "Current status of the question.",
                    },
                    "notes": notes_schema,
                },
                "required": ["question"],
                "additionalProperties": False,
            },
        },
        {
            "name": "update_question",
            "title": "Update research question",
            "annotations": _annotations(read_only=False, idempotent=True),
            "description": (
                "Update the status, priority, or notes of an existing research "
                "question. Provide at least one of status, priority, or notes."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "question_id": {
                        "type": "string",
                        "pattern": "^q-[0-9]{4,}$",
                        "description": "Question id returned by add_question, for example 'q-0001'.",
                    },
                    "status": {
                        "type": "string",
                        "enum": list(QUESTION_STATUSES),
                        "description": "New status: open, in_progress, answered, or blocked.",
                    },
                    "priority": {
                        "type": "string",
                        "enum": list(PRIORITY_VALUES),
                        "description": "New priority: high, medium, or low.",
                    },
                    "notes": {
                        "type": "string",
                        "maxLength": 20000,
                        "description": "Replacement notes. Send an empty string to clear notes.",
                    },
                },
                "required": ["question_id"],
                "additionalProperties": False,
            },
        },
        {
            "name": "search_log",
            "title": "Search research log",
            "description": (
                "Read-only search across the current log. Use it at the start "
                "of a session or before adding citations to find existing ids. "
                "Matching is case-insensitive over each record's own fields, "
                "plus linked person names and aliases, linked source titles, "
                "and linked event details. An empty query returns every record "
                "in the selected record type. Does not create the data file."
            ),
            "annotations": _annotations(read_only=True, idempotent=True),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "default": "",
                        "maxLength": 200,
                        "description": "Text to find, for example 'Whitfield' or 'Ross County'. Leave empty to list everything.",
                    },
                    "record_type": {
                        "type": "string",
                        "enum": list(RECORD_TYPE_FILTERS),
                        "default": "all",
                        "description": "Collection to search: all, people, events, sources, citations, or questions.",
                    },
                },
                "additionalProperties": False,
            },
        },
        {
            "name": "list_gaps",
            "title": "List evidence gaps",
            "annotations": _annotations(read_only=True, idempotent=True),
            "description": (
                "Report missing evidence and unanswered research questions. "
                "Checks for people without citations, people without events, "
                "missing birth events, missing death events for people born at "
                "least 110 years before the current year, uncited events, "
                "uncited sources, and questions not marked answered."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
        {
            "name": "export_gedcom_lite",
            "title": "Export GEDCOM-lite JSON",
            "annotations": _annotations(
                read_only=False, destructive=True, idempotent=True
            ),
            "description": (
                "Write a self-contained gedcom-lite.json export into the data "
                "folder and return the document. GEDCOM-lite JSON is a small, "
                "portable JSON format with individuals, events, sources, "
                "citations, and research questions. It does not model families."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
        },
    ]


TOOLS = _build_tools()
_TOOL_MAP = {tool["name"]: tool for tool in TOOLS}


def _validate_argument_keys(
    tool: dict[str, Any], arguments: dict[str, Any]
) -> None:
    schema = tool["inputSchema"]
    properties = schema.get("properties", {})
    unknown = sorted(set(arguments) - set(properties))
    if unknown:
        raise ValidationError(
            f"Unknown argument(s) for {tool['name']}: {', '.join(unknown)}."
        )
    missing = [
        key
        for key in schema.get("required", [])
        if key not in arguments or arguments[key] is None
    ]
    if missing:
        raise ValidationError(
            f"Missing required argument(s) for {tool['name']}: {', '.join(missing)}."
        )


def _error_response(
    request_id: Any, code: int, message: str
) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def _write_message(stream: TextIO, payload: dict[str, Any]) -> None:
    stream.write(
        json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        )
        + "\n"
    )
    stream.flush()


class GenealogyMCPServer:
    """Handles MCP JSON-RPC messages without owning the transport."""

    def __init__(self, store: ResearchStore):
        self.store = store

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return _error_response(
                None, _INVALID_REQUEST, "Invalid Request: expected a JSON object."
            )
        request_id = message.get("id")
        if message.get("jsonrpc") != "2.0":
            return _error_response(
                request_id if isinstance(request_id, (str, int, float)) else None,
                _INVALID_REQUEST,
                "Invalid Request: 'jsonrpc' must be '2.0'.",
            )
        if "id" in message and not (
            request_id is None
            or isinstance(request_id, (str, int, float))
        ):
            return _error_response(
                None,
                _INVALID_REQUEST,
                "Invalid Request: 'id' must be a string, number, or null.",
            )
        method = message.get("method")
        if not isinstance(method, str) or not method:
            return _error_response(
                request_id if "id" in message else None,
                _INVALID_REQUEST,
                "Invalid Request: 'method' must be a non-empty string.",
            )
        if "id" not in message:
            return None
        try:
            result = self._dispatch(method, message.get("params"))
        except JSONRPCError as exc:
            return _error_response(request_id, exc.code, exc.message)
        except Exception:  # noqa: BLE001 - keep the stdio loop alive on unexpected errors
            traceback.print_exc(file=sys.stderr)
            return _error_response(
                request_id, _INTERNAL_ERROR, "Internal server error."
            )
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    def _dispatch(self, method: str, params: Any) -> Any:
        if method == "initialize":
            return self._initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return self._call_tool(params)
        if method in ("notifications/initialized", "notifications/cancelled"):
            return {}
        raise JSONRPCError(_METHOD_NOT_FOUND, f"Method not found: {method}")

    def _initialize(self, params: Any) -> dict[str, Any]:
        requested: Any = None
        if isinstance(params, dict):
            requested = params.get("protocolVersion")
        if requested in SUPPORTED_PROTOCOL_VERSIONS:
            protocol_version = requested
        else:
            protocol_version = DEFAULT_PROTOCOL_VERSION
        return {
            "protocolVersion": protocol_version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {
                "name": SERVER_NAME,
                "title": SERVER_TITLE,
                "version": SERVER_VERSION,
            },
            "instructions": (
                "Local-first genealogy research log. Data stays in plain JSON "
                "files under the configured --data-dir and nothing is fetched "
                "from the network. Typical flow: add_person, add_source, "
                "add_event, add_citation, add_question, update_question, "
                "search_log, list_gaps, export_gedcom_lite. Use search_log "
                "to find existing records and ids before adding citations or "
                "updating questions. Dates are free-form strings, for example "
                "'abt 1842'."
            ),
        }

    def _call_tool(self, params: Any) -> dict[str, Any]:
        if not isinstance(params, dict):
            raise JSONRPCError(
                _INVALID_PARAMS,
                "Invalid params: expected an object with 'name' and optional 'arguments'.",
            )
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            raise JSONRPCError(
                _INVALID_PARAMS,
                "Invalid params: 'name' must be a non-empty string.",
            )
        tool = _TOOL_MAP.get(tool_name)
        if tool is None:
            raise JSONRPCError(
                _INVALID_PARAMS, f"Unknown tool: {tool_name}"
            )
        arguments = params.get("arguments", {})
        if arguments is None:
            arguments = {}
        try:
            if not isinstance(arguments, dict):
                raise ValidationError("Tool arguments must be a JSON object.")
            _validate_argument_keys(tool, arguments)
            data = self._execute_tool(tool_name, arguments)
        except GenealogyLogError as exc:
            return {
                "content": [{"type": "text", "text": f"Error: {exc}"}],
                "isError": True,
            }
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(data, indent=2, ensure_ascii=False),
                }
            ],
            "structuredContent": data,
            "isError": False,
        }

    def _execute_tool(
        self, tool_name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        if tool_name == "add_person":
            return {
                "person": self.store.add_person(
                    name=arguments["name"],
                    sex=arguments.get("sex", "unknown"),
                    aliases=arguments.get("aliases", []),
                    notes=arguments.get("notes", ""),
                )
            }
        if tool_name == "add_event":
            return {
                "event": self.store.add_event(
                    event_type=arguments["type"],
                    date_text=arguments["date"],
                    person_ids=arguments["person_ids"],
                    place=arguments.get("place", ""),
                    description=arguments.get("description", ""),
                )
            }
        if tool_name == "add_source":
            return {
                "source": self.store.add_source(
                    title=arguments["title"],
                    source_type=arguments.get("source_type", "other"),
                    repository=arguments.get("repository", ""),
                    url=arguments.get("url", ""),
                    accessed=arguments.get("accessed", ""),
                    notes=arguments.get("notes", ""),
                )
            }
        if tool_name == "add_citation":
            return {
                "citation": self.store.add_citation(
                    source_id=arguments["source_id"],
                    target_type=arguments["target_type"],
                    target_id=arguments["target_id"],
                    locator=arguments["locator"],
                    quote=arguments.get("quote", ""),
                    confidence=arguments.get("confidence", "medium"),
                    notes=arguments.get("notes", ""),
                )
            }
        if tool_name == "add_question":
            return {
                "question": self.store.add_question(
                    question=arguments["question"],
                    person_id=arguments.get("person_id"),
                    priority=arguments.get("priority", "medium"),
                    status=arguments.get("status", "open"),
                    notes=arguments.get("notes", ""),
                )
            }
        if tool_name == "update_question":
            return {
                "question": self.store.update_question(
                    question_id=arguments["question_id"],
                    status=arguments.get("status"),
                    priority=arguments.get("priority"),
                    notes=arguments.get("notes"),
                )
            }
        if tool_name == "search_log":
            return self.store.search_log(
                query=arguments.get("query", ""),
                record_type=arguments.get("record_type", "all"),
            )
        if tool_name == "list_gaps":
            return self.store.list_gaps()
        if tool_name == "export_gedcom_lite":
            return self.store.export_gedcom_lite()
        raise JSONRPCError(_INVALID_PARAMS, f"Unknown tool: {tool_name}")


def serve_stdio(
    server: GenealogyMCPServer,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> None:
    input_stream = stdin if stdin is not None else sys.stdin
    output_stream = stdout if stdout is not None else sys.stdout
    for raw_line in input_stream:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            _write_message(
                output_stream,
                _error_response(
                    None, _PARSE_ERROR, f"Parse error: {exc.msg}"
                ),
            )
            continue
        response = server.handle_message(message)
        if response is not None:
            _write_message(output_stream, response)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=SERVER_NAME,
        description=(
            "Local-first stdio MCP server for genealogy notes, sources, "
            "citations, research questions, gap reports, and GEDCOM-lite JSON."
        ),
    )
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("GENEALOGY_LOG_DIR", DEFAULT_DATA_DIR),
        help=(
            "Folder that holds research-log.json and gedcom-lite.json. "
            "Defaults to $GENEALOGY_LOG_DIR or ./genealogy-data."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {SERVER_VERSION}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8")
            except (OSError, ValueError):
                pass
    try:
        store = ResearchStore(args.data_dir)
    except ValidationError as exc:
        parser.error(str(exc))
    server = GenealogyMCPServer(store)
    try:
        serve_stdio(server)
    except KeyboardInterrupt:
        return 0
    except BrokenPipeError:
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
