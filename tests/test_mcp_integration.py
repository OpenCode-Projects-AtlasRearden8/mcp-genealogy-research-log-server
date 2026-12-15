from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from genealogy_log import constants
from tests.mcp_test_client import PROJECT_ROOT, MCPTestClient
from tests.schema_utils import validate_document


def test_initialize_and_protocol_version_negotiation(tmp_path: Path) -> None:
    with MCPTestClient(tmp_path / "data-a") as client:
        result = client.initialize("2025-06-18")
        assert result["protocolVersion"] == "2025-06-18"
        assert result["capabilities"] == {"tools": {"listChanged": False}}
        assert result["serverInfo"]["name"] == "genealogy-research-log"
        assert result["serverInfo"]["version"] == "1.0.0"
        assert result["serverInfo"]["title"] == "Genealogy Research Log"
        assert "add_person" in result["instructions"]
        assert "export_gedcom_lite" in result["instructions"]
    with MCPTestClient(tmp_path / "data-b") as client:
        result = client.initialize("2024-11-05")
        assert result["protocolVersion"] == "2024-11-05"
    with MCPTestClient(tmp_path / "data-c") as client:
        result = client.initialize("2099-01-01")
        assert result["protocolVersion"] == constants.DEFAULT_PROTOCOL_VERSION
        assert result["protocolVersion"] == "2025-06-18"


def test_notifications_get_no_response_and_ping_works(
    tmp_path: Path,
) -> None:
    with MCPTestClient(tmp_path / "data") as client:
        client.initialize()
        client.notify("notifications/initialized")
        client.notify("notifications/unknown")
        ping = client.request("ping")
        assert ping["result"] == {}
        client.send_raw("   ")
        second_ping = client.request("ping")
        assert second_ping["result"] == {}


def test_tools_list_contract(tmp_path: Path) -> None:
    with MCPTestClient(tmp_path / "data") as client:
        client.initialize()
        response = client.request("tools/list")
        tools = response["result"]["tools"]
        assert [tool["name"] for tool in tools] == [
            "add_person",
            "add_event",
            "add_source",
            "add_citation",
            "add_question",
            "update_question",
            "search_log",
            "list_gaps",
            "export_gedcom_lite",
        ]
        for tool in tools:
            assert tool["description"]
            assert tool["title"]
            annotations = tool["annotations"]
            assert set(annotations) == {
                "readOnlyHint",
                "destructiveHint",
                "idempotentHint",
                "openWorldHint",
            }
            assert annotations["openWorldHint"] is False
            assert isinstance(annotations["readOnlyHint"], bool)
            assert isinstance(annotations["destructiveHint"], bool)
            assert isinstance(annotations["idempotentHint"], bool)
            schema = tool["inputSchema"]
            assert schema["type"] == "object"
            assert schema["additionalProperties"] is False
            assert isinstance(schema["properties"], dict)
            for required in schema.get("required", []):
                assert required in schema["properties"]

        by_name = {tool["name"]: tool for tool in tools}
        person_schema = by_name["add_person"]["inputSchema"]
        assert person_schema["required"] == ["name"]
        assert person_schema["properties"]["sex"]["enum"] == list(
            constants.SEX_VALUES
        )
        event_schema = by_name["add_event"]["inputSchema"]
        assert event_schema["required"] == ["type", "date", "person_ids"]
        assert event_schema["properties"]["type"]["enum"] == list(
            constants.EVENT_TYPES
        )
        source_schema = by_name["add_source"]["inputSchema"]
        assert source_schema["required"] == ["title"]
        assert source_schema["properties"]["source_type"]["enum"] == list(
            constants.SOURCE_TYPES
        )
        citation_schema = by_name["add_citation"]["inputSchema"]
        assert citation_schema["required"] == [
            "source_id",
            "target_type",
            "target_id",
            "locator",
        ]
        assert citation_schema["properties"]["confidence"]["enum"] == list(
            constants.CONFIDENCE_VALUES
        )
        question_schema = by_name["add_question"]["inputSchema"]
        assert question_schema["required"] == ["question"]
        assert question_schema["properties"]["priority"]["enum"] == list(
            constants.PRIORITY_VALUES
        )
        update_schema = by_name["update_question"]["inputSchema"]
        assert update_schema["required"] == ["question_id"]
        assert update_schema["properties"]["status"]["enum"] == list(
            constants.QUESTION_STATUSES
        )
        search_schema = by_name["search_log"]["inputSchema"]
        assert "required" not in search_schema
        assert search_schema["properties"]["query"]["type"] == "string"
        assert search_schema["properties"]["record_type"]["enum"] == list(
            constants.RECORD_TYPE_FILTERS
        )
        assert by_name["list_gaps"]["inputSchema"]["properties"] == {}
        assert (
            by_name["export_gedcom_lite"]["inputSchema"]["properties"] == {}
        )

        assert by_name["search_log"]["annotations"]["readOnlyHint"] is True
        assert by_name["list_gaps"]["annotations"]["readOnlyHint"] is True
        assert by_name["export_gedcom_lite"]["annotations"]["destructiveHint"] is True
        assert by_name["update_question"]["annotations"]["idempotentHint"] is True
        for name in (
            "add_person",
            "add_event",
            "add_source",
            "add_citation",
            "add_question",
        ):
            assert by_name[name]["annotations"]["readOnlyHint"] is False
            assert by_name[name]["annotations"]["destructiveHint"] is False


def test_full_research_workflow_over_stdio(tmp_path: Path) -> None:
    data_dir = tmp_path / "family-research"
    with MCPTestClient(data_dir) as client:
        client.initialize()

        person_result = client.call_tool(
            "add_person",
            {
                "name": "Elenora Whitfield",
                "sex": "female",
                "aliases": ["Ellen Whitfield"],
                "notes": "Synthetic sample person.",
            },
        )
        assert person_result["isError"] is False
        assert person_result["content"][0]["type"] == "text"
        text_payload = json.loads(person_result["content"][0]["text"])
        assert text_payload == person_result["structuredContent"]
        person = text_payload["person"]
        assert person["id"] == "p-0001"
        assert person["aliases"] == ["Ellen Whitfield"]

        source = client.call_tool_data(
            "add_source",
            {
                "title": "1850 United States Federal Census, Ross County, Ohio",
                "source_type": "census",
                "repository": "FamilySearch",
                "url": "https://www.familysearch.org",
                "accessed": "2026-11-02",
            },
        )["source"]
        assert source["id"] == "s-0001"

        birth = client.call_tool_data(
            "add_event",
            {
                "type": "birth",
                "date": "abt 1842",
                "person_ids": [person["id"]],
                "place": "Ross County, Ohio",
                "description": "Birth year estimated from her age in 1850.",
            },
        )["event"]
        assert birth["id"] == "e-0001"
        census = client.call_tool_data(
            "add_event",
            {
                "type": "census",
                "date": "1850",
                "person_ids": [person["id"]],
                "place": "Ross County, Ohio",
                "description": "Listed as Ellen Whitfield, age 8, born Ohio.",
            },
        )["event"]
        assert census["id"] == "e-0002"

        citation = client.call_tool_data(
            "add_citation",
            {
                "source_id": source["id"],
                "target_type": "event",
                "target_id": census["id"],
                "locator": "p. 214, dwelling 118, family 121",
                "quote": "Ellen Whitfield, age 8, born Ohio",
                "confidence": "medium",
            },
        )["citation"]
        assert citation["id"] == "c-0001"

        question = client.call_tool_data(
            "add_question",
            {
                "question": "Who were the parents of Elenora Whitfield?",
                "person_id": person["id"],
                "priority": "high",
            },
        )["question"]
        assert question["id"] == "q-0001"

        updated = client.call_tool_data(
            "update_question",
            {
                "question_id": question["id"],
                "status": "in_progress",
                "notes": "Checked the 1850 household.",
            },
        )["question"]
        assert updated["status"] == "in_progress"
        assert updated["priority"] == "high"

        search = client.call_tool_data("search_log", {"query": "whitfield"})
        assert search["query"] == "whitfield"
        assert search["record_type"] == "all"
        assert search["total"] == 5
        assert search["counts"] == {
            "people": 1,
            "events": 2,
            "sources": 0,
            "citations": 1,
            "questions": 1,
        }
        assert [item["id"] for item in search["records"]["people"]] == [
            "p-0001"
        ]
        assert [item["id"] for item in search["records"]["events"]] == [
            "e-0001",
            "e-0002",
        ]
        assert [item["id"] for item in search["records"]["citations"]] == [
            "c-0001"
        ]
        assert [item["id"] for item in search["records"]["questions"]] == [
            "q-0001"
        ]
        source_search = client.call_tool_data(
            "search_log",
            {"query": "ross county", "record_type": "sources"},
        )
        assert source_search["counts"] == {"sources": 1}
        assert source_search["total"] == 1
        assert list(source_search["records"]) == ["sources"]
        assert source_search["records"]["sources"][0]["id"] == "s-0001"

        report = client.call_tool_data("list_gaps")
        assert report["summary"] == {
            "people": 1,
            "events": 2,
            "sources": 1,
            "citations": 1,
            "questions": 1,
            "open_questions": 1,
            "gap_count": 2,
        }
        assert [
            (gap["target_type"], gap["target_id"], gap["kind"])
            for gap in report["gaps"]
        ] == [
            ("person", "p-0001", "missing_death"),
            ("event", "e-0001", "unsourced_event"),
        ]
        assert [item["id"] for item in report["open_questions"]] == [
            "q-0001"
        ]

        answered = client.call_tool_data(
            "update_question",
            {
                "question_id": question["id"],
                "status": "answered",
                "notes": "Parents identified in the 1850 household.",
            },
        )["question"]
        assert answered["status"] == "answered"
        report_after = client.call_tool_data("list_gaps")
        assert report_after["open_questions"] == []
        assert report_after["summary"]["open_questions"] == 0

        export_result = client.call_tool("export_gedcom_lite")
        assert export_result["isError"] is False
        export_data = export_result["structuredContent"]
        assert json.loads(export_result["content"][0]["text"]) == export_data
        export_path = Path(export_data["path"])
        assert export_path == (data_dir / "gedcom-lite.json").resolve()
        assert export_path.is_file()
        on_disk = json.loads(export_path.read_text(encoding="utf-8"))
        assert on_disk == export_data["document"]
        assert export_data["counts"] == {
            "individuals": 1,
            "events": 2,
            "sources": 1,
            "citations": 1,
            "research_questions": 1,
        }
        validate_document(on_disk, "gedcom-lite.schema.json")
        research_log_path = data_dir / "research-log.json"
        validate_document(
            json.loads(research_log_path.read_text(encoding="utf-8")),
            "research-log.schema.json",
        )


def test_tool_errors_return_is_error_and_server_stays_alive(
    tmp_path: Path,
) -> None:
    with MCPTestClient(tmp_path / "data") as client:
        client.initialize()

        unknown_person = client.call_tool(
            "add_event",
            {"type": "birth", "date": "1842", "person_ids": ["p-9999"]},
        )
        assert unknown_person["isError"] is True
        assert "structuredContent" not in unknown_person
        assert "p-9999" in unknown_person["content"][0]["text"]
        assert "add_person" in unknown_person["content"][0]["text"]

        missing = client.call_tool("add_person", {})
        assert missing["isError"] is True
        assert "Missing required argument(s)" in missing["content"][0]["text"]

        explicit_null = client.call_tool("add_person", {"name": None})
        assert explicit_null["isError"] is True
        assert "Missing required argument(s)" in explicit_null["content"][0][
            "text"
        ]

        unknown_arg = client.call_tool(
            "add_person",
            {"name": "Elenora Whitfield", "birthday": "1842"},
        )
        assert unknown_arg["isError"] is True
        assert "Unknown argument(s)" in unknown_arg["content"][0]["text"]

        bad_type = client.call_tool(
            "add_person", {"name": "Elenora Whitfield", "aliases": "Ellen"}
        )
        assert bad_type["isError"] is True
        assert "aliases" in bad_type["content"][0]["text"]

        bad_arguments = client.request(
            "tools/call", {"name": "list_gaps", "arguments": []}
        )
        assert bad_arguments["result"]["isError"] is True
        assert "JSON object" in bad_arguments["result"]["content"][0]["text"]

        person = client.call_tool_data(
            "add_person", {"name": "Elenora Whitfield"}
        )["person"]
        assert person["id"] == "p-0001"

        question = client.call_tool_data(
            "add_question", {"question": "Who were her parents?"}
        )["question"]
        no_updates = client.call_tool(
            "update_question", {"question_id": question["id"]}
        )
        assert no_updates["isError"] is True
        assert "At least one" in no_updates["content"][0]["text"]

        missing_question = client.call_tool(
            "update_question", {"question_id": "q-9999", "status": "answered"}
        )
        assert missing_question["isError"] is True
        assert "q-9999" in missing_question["content"][0]["text"]

        bad_search = client.call_tool(
            "search_log", {"record_type": "families"}
        )
        assert bad_search["isError"] is True
        assert "record_type" in bad_search["content"][0]["text"]

        all_records = client.call_tool_data("search_log")
        assert all_records["record_type"] == "all"
        assert all_records["counts"]["people"] == 1
        assert all_records["counts"]["questions"] == 1

        ping = client.request("ping")
        assert ping["result"] == {}


def test_protocol_error_responses(tmp_path: Path) -> None:
    with MCPTestClient(tmp_path / "data") as client:
        client.send_raw("{this is not json")
        parse_error = client.read_response()
        assert parse_error["id"] is None
        assert parse_error["error"]["code"] == -32700
        assert "Parse error" in parse_error["error"]["message"]

        client.send_raw("[]")
        invalid_request = client.read_response()
        assert invalid_request["id"] is None
        assert invalid_request["error"]["code"] == -32600

        client.send_raw(
            json.dumps({"jsonrpc": "1.0", "id": "bad-1", "method": "ping"})
        )
        wrong_version = client.read_response()
        assert wrong_version["id"] == "bad-1"
        assert wrong_version["error"]["code"] == -32600

        client.send_raw(json.dumps({"jsonrpc": "2.0", "id": 900}))
        missing_method = client.read_response()
        assert missing_method["id"] == 900
        assert missing_method["error"]["code"] == -32600

        client.send_raw(
            json.dumps(
                {"jsonrpc": "2.0", "id": {"bad": "id"}, "method": "ping"}
            )
        )
        bad_id = client.read_response()
        assert bad_id["id"] is None
        assert bad_id["error"]["code"] == -32600

        unknown_method = client.request("does/not/exist")
        assert unknown_method["error"]["code"] == -32601
        assert "Method not found: does/not/exist" in unknown_method["error"][
            "message"
        ]

        unknown_tool = client.call_tool_raw("invent_person")
        assert unknown_tool["error"]["code"] == -32602
        assert "Unknown tool: invent_person" in unknown_tool["error"][
            "message"
        ]

        missing_name = client.request("tools/call", {"arguments": {}})
        assert missing_name["error"]["code"] == -32602
        assert "name" in missing_name["error"]["message"]

        bad_params = client.request("tools/call", ["not", "an", "object"])
        assert bad_params["error"]["code"] == -32602

        no_params = client.request("tools/call")
        assert no_params["error"]["code"] == -32602

        ping = client.request("ping")
        assert ping["result"] == {}


def test_data_persists_across_server_restarts(tmp_path: Path) -> None:
    data_dir = tmp_path / "family-research"
    with MCPTestClient(data_dir) as client:
        client.initialize()
        first = client.call_tool_data(
            "add_person", {"name": "Elenora Whitfield"}
        )["person"]
        assert first["id"] == "p-0001"
        client.call_tool_data(
            "add_question", {"question": "Who were her parents?", "person_id": "p-0001"}
        )
    with MCPTestClient(data_dir) as client:
        client.initialize()
        second = client.call_tool_data(
            "add_person", {"name": "Samuel Whitfield"}
        )["person"]
        assert second["id"] == "p-0002"
        report = client.call_tool_data("list_gaps")
        assert report["summary"]["people"] == 2
        assert report["summary"]["open_questions"] == 1
        exported = client.call_tool_data("export_gedcom_lite")
        assert exported["counts"]["individuals"] == 2
        assert Path(exported["path"]).is_file()


def test_genealogy_log_dir_environment_variable(
    tmp_path: Path,
) -> None:
    env_dir = tmp_path / "env-research"
    with MCPTestClient(
        None, env={"GENEALOGY_LOG_DIR": str(env_dir)}
    ) as client:
        client.initialize()
        person = client.call_tool_data(
            "add_person", {"name": "Elenora Whitfield"}
        )["person"]
        assert person["id"] == "p-0001"
        assert (env_dir / "research-log.json").is_file()


def test_cli_entry_points_report_version() -> None:
    commands = [
        [str(PROJECT_ROOT / "server.py"), "--version"],
        ["-m", "genealogy_log", "--version"],
    ]
    for command in commands:
        completed = subprocess.run(
            [sys.executable, *command],
            cwd=PROJECT_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr
        assert completed.stdout.strip() == "genealogy-research-log 1.0.0"
        assert completed.stderr == ""


def test_demo_script_runs_end_to_end() -> None:
    completed = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "examples" / "stdio_demo.py")],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stderr == ""
    output = completed.stdout
    for expected in (
        "Genealogy Research Log demo (synthetic data)",
        "Person: p-0001 Elenora Whitfield (female)",
        "Source: s-0001 1850 United States Federal Census, Ross County, Ohio",
        'Search "Whitfield": people=1, events=2, sources=0, citations=1, questions=1',
        "[missing_death] Elenora Whitfield",
        "[unsourced_event] birth event on abt 1842",
        "research_questions=1",
        "gedcom-lite.json",
        "cleaned up",
    ):
        assert expected in output, output
