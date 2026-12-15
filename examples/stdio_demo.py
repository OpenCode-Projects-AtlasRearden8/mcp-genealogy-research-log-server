#!/usr/bin/env python3
"""Talk to the Genealogy Research Log MCP server over stdio with synthetic data."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class DemoClient:
    def __init__(self, data_dir: Path):
        self._process = subprocess.Popen(
            [
                sys.executable,
                str(PROJECT_ROOT / "server.py"),
                "--data-dir",
                str(data_dir),
            ],
            cwd=PROJECT_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        self._next_id = 0

    def _read(self) -> dict[str, Any]:
        assert self._process.stdout is not None
        line = self._process.stdout.readline()
        if not line:
            stderr = (
                self._process.stderr.read() if self._process.stderr else ""
            )
            raise RuntimeError(
                f"Server stopped before replying. {stderr.strip()}"
            )
        return json.loads(line)

    def request(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self._next_id += 1
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": self._next_id,
            "method": method,
        }
        if params is not None:
            message["params"] = params
        assert self._process.stdin is not None
        self._process.stdin.write(json.dumps(message) + "\n")
        self._process.stdin.flush()
        response = self._read()
        if response.get("id") != self._next_id:
            raise RuntimeError(
                f"Unexpected response id: {response.get('id')!r}"
            )
        if "error" in response:
            raise RuntimeError(
                f"{method} failed: {response['error']['message']}"
            )
        return response["result"]

    def notify(self, method: str) -> None:
        assert self._process.stdin is not None
        self._process.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": method}) + "\n"
        )
        self._process.stdin.flush()

    def call(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        result = self.request(
            "tools/call", {"name": name, "arguments": arguments or {}}
        )
        if result.get("isError"):
            text = result["content"][0]["text"]
            raise RuntimeError(f"{name} failed: {text}")
        return result["structuredContent"]

    def close(self) -> None:
        if self._process.stdin is not None:
            self._process.stdin.close()
        try:
            self._process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=5)
        if self._process.stdout is not None:
            self._process.stdout.close()
        if self._process.stderr is not None:
            self._process.stderr.close()

    def __enter__(self) -> DemoClient:  # noqa: PYI034
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


def run_demo(data_dir: Path) -> list[str]:
    with DemoClient(data_dir) as client:
        init = client.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "stdio-demo", "version": "1.0"},
            },
        )
        client.notify("notifications/initialized")
        lines = [
            "Genealogy Research Log demo (synthetic data)",
            f"Server: {init['serverInfo']['name']} {init['serverInfo']['version']} (protocol {init['protocolVersion']})",
            f"Data folder: {data_dir}",
        ]

        person = client.call(
            "add_person",
            {
                "name": "Elenora Whitfield",
                "sex": "female",
                "aliases": ["Ellen Whitfield"],
                "notes": "Synthetic sample person for the demo.",
            },
        )["person"]
        lines.append(
            f"Person: {person['id']} {person['name']} ({person['sex']})"
        )

        source = client.call(
            "add_source",
            {
                "title": "1850 United States Federal Census, Ross County, Ohio",
                "source_type": "census",
                "repository": "FamilySearch",
                "url": "https://www.familysearch.org",
                "accessed": "2026-11-02",
            },
        )["source"]
        lines.append(f"Source: {source['id']} {source['title']}")

        birth = client.call(
            "add_event",
            {
                "type": "birth",
                "date": "abt 1842",
                "person_ids": [person["id"]],
                "place": "Ross County, Ohio",
                "description": "Birth year estimated from her age in the 1850 census.",
            },
        )["event"]
        census = client.call(
            "add_event",
            {
                "type": "census",
                "date": "1850",
                "person_ids": [person["id"]],
                "place": "Ross County, Ohio",
                "description": "Listed as Ellen Whitfield, age 8, born Ohio.",
            },
        )["event"]
        lines.append(
            f"Events: {birth['id']} {birth['type']} {birth['date']}; {census['id']} {census['type']} {census['date']}"
        )

        citation = client.call(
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
        lines.append(
            f"Citation: {citation['id']} -> {citation['target_id']} ({citation['locator']}, confidence {citation['confidence']})"
        )

        question = client.call(
            "add_question",
            {
                "question": "Who were the parents of Elenora Whitfield?",
                "person_id": person["id"],
                "priority": "high",
                "notes": "Check the 1850 household for adults with the Whitfield surname.",
            },
        )["question"]
        question = client.call(
            "update_question",
            {
                "question_id": question["id"],
                "status": "in_progress",
                "notes": "1850 census household printed; order the marriage register film next.",
            },
        )["question"]
        lines.append(
            f"Question: {question['id']} [{question['status']}/{question['priority']}] {question['question']}"
        )

        matches = client.call("search_log", {"query": "Whitfield"})
        match_counts = matches["counts"]
        lines.append(
            'Search "Whitfield": '
            f"people={match_counts['people']}, "
            f"events={match_counts['events']}, "
            f"sources={match_counts['sources']}, "
            f"citations={match_counts['citations']}, "
            f"questions={match_counts['questions']}"
        )

        report = client.call("list_gaps")
        summary = report["summary"]
        lines.append(
            f"Gaps ({summary['gap_count']}): people={summary['people']}, events={summary['events']}, sources={summary['sources']}, citations={summary['citations']}, open questions={summary['open_questions']}"
        )
        for gap in report["gaps"]:
            lines.append(
                f"  - [{gap['kind']}] {gap['label']}: {gap['message']}"
            )

        exported = client.call("export_gedcom_lite")
        export_file = Path(exported["path"])
        if not export_file.is_file():
            raise RuntimeError("Export file was not written to disk.")
        written = json.loads(export_file.read_text(encoding="utf-8"))
        if written != exported["document"]:
            raise RuntimeError("Export file does not match the returned document.")
        counts = exported["counts"]
        lines.append(
            "Export: "
            + str(export_file)
            + f" (individuals={counts['individuals']}, events={counts['events']}, sources={counts['sources']}, citations={counts['citations']}, research_questions={counts['research_questions']})"
        )
        return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Run a synthetic genealogy research workflow against the local "
            "stdio MCP server and print the results."
        )
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        help=(
            "Folder for the demo files. When omitted, a temporary folder is "
            "used and removed at the end."
        ),
    )
    args = parser.parse_args(argv)
    if args.data_dir is not None:
        data_dir = args.data_dir.expanduser().resolve()
        lines = run_demo(data_dir)
        print("\n".join(lines))
        print(f"Demo files kept in {data_dir}")
        return 0
    with tempfile.TemporaryDirectory(prefix="genealogy-demo-") as temp_dir:
        lines = run_demo(Path(temp_dir))
    print("\n".join(lines))
    print("Demo data used a temporary folder and was cleaned up.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
