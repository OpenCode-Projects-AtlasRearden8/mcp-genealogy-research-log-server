"""Small stdio JSON-RPC client used by the MCP integration tests."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class MCPTestClient:
    def __init__(
        self,
        data_dir: str | Path | None,
        env: dict[str, str] | None = None,
    ):
        command = [sys.executable, str(PROJECT_ROOT / "server.py")]
        if data_dir is not None:
            command.extend(["--data-dir", str(data_dir)])
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        self.process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
            env=run_env,
        )
        self._next_id = 0

    def send_raw(self, line: str) -> None:
        assert self.process.stdin is not None
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def read_response(self) -> dict[str, Any]:
        assert self.process.stdout is not None
        line = self.process.stdout.readline()
        if not line:
            stderr = (
                self.process.stderr.read() if self.process.stderr else ""
            )
            raise AssertionError(
                f"Server exited without a response. stderr: {stderr}"
            )
        return json.loads(line)

    def request(
        self, method: str, params: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        message: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": request_id,
            "method": method,
        }
        if params is not None:
            message["params"] = params
        self.send_raw(json.dumps(message))
        response = self.read_response()
        assert response.get("id") == request_id, response
        return response

    def notify(
        self, method: str, params: dict[str, Any] | None = None
    ) -> None:
        message: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            message["params"] = params
        self.send_raw(json.dumps(message))

    def initialize(
        self, protocol_version: str = "2025-06-18"
    ) -> dict[str, Any]:
        response = self.request(
            "initialize",
            {
                "protocolVersion": protocol_version,
                "capabilities": {},
                "clientInfo": {"name": "pytest-client", "version": "1.0"},
            },
        )
        assert "result" in response, response
        self.notify("notifications/initialized")
        return response["result"]

    def call_tool_raw(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name}
        if arguments is not None:
            params["arguments"] = arguments
        return self.request("tools/call", params)

    def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        response = self.call_tool_raw(name, arguments)
        assert "result" in response, response
        return response["result"]

    def call_tool_data(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        result = self.call_tool(name, arguments)
        assert result.get("isError") is False, result
        return result["structuredContent"]

    def close(self) -> None:
        if self.process.stdin is not None:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)
        if self.process.stdout is not None:
            self.process.stdout.close()
        if self.process.stderr is not None:
            self.process.stderr.close()

    def __enter__(self) -> MCPTestClient:  # noqa: PYI034
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()
