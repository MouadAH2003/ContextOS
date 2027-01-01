from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.mcp_server import (
    SUPPORTED_PROTOCOL_VERSIONS,
    ContextOSMCPServer,
    MCPAPIError,
    make_http_request_fn,
    validate_api_base_url,
)


def _testclient_request_fn(client: TestClient):
    def request(
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any] | list[Any]:
        response = client.request(method, f"/api/v1{path}", json=body)
        if response.status_code >= 400:
            raise MCPAPIError(f"HTTP {response.status_code}: {response.text}")
        return response.json()

    return request


def _parse_tool_json(response: dict[str, Any]) -> Any:
    assert "result" in response
    result = response["result"]
    assert result["isError"] is False
    return json.loads(result["content"][0]["text"])


def test_mcp_protocol_handshake_ping_and_tools_list(client: TestClient) -> None:
    server = ContextOSMCPServer(request_fn=_testclient_request_fn(client))

    init = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "pytest"}},
        }
    )
    assert init is not None
    assert init["id"] == 1
    assert init["result"]["protocolVersion"] == "2024-11-05"
    assert init["result"]["serverInfo"]["name"] == "contextos"
    assert "tools" in init["result"]["capabilities"]

    # Notifications must not produce a response
    assert server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    ping = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ping == {"jsonrpc": "2.0", "id": 2, "result": {}}

    tools_resp = server.handle_message({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert tools_resp is not None
    tool_names = {tool["name"] for tool in tools_resp["result"]["tools"]}
    assert tool_names == {
        "list_projects",
        "list_context_packages",
        "assemble_context_package",
        "inspect_context_package",
        "validate_context_package",
        "replay_context_package",
        "compare_context_packages",
    }


def test_mcp_error_handling_for_invalid_requests(client: TestClient) -> None:
    server = ContextOSMCPServer(request_fn=_testclient_request_fn(client))

    bad_json = server.handle_raw_line("{not json")
    assert bad_json is not None
    assert bad_json["error"]["code"] == -32700

    unknown_method = server.handle_message({"jsonrpc": "2.0", "id": 10, "method": "nope/method"})
    assert unknown_method is not None
    assert unknown_method["error"]["code"] == -32601

    unknown_tool = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 11,
            "method": "tools/call",
            "params": {"name": "does_not_exist", "arguments": {}},
        }
    )
    assert unknown_tool is not None
    assert unknown_tool["error"]["code"] == -32602

    missing_arg = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {"name": "assemble_context_package", "arguments": {"project_id": "p-1"}},
        }
    )
    assert missing_arg is not None
    assert missing_arg["result"]["isError"] is True
    assert "query" in missing_arg["result"]["content"][0]["text"]


def test_mcp_end_to_end_assemble_validate_replay_compare(client: TestClient) -> None:
    project = client.post("/api/v1/projects", json={"name": "MCP Demo Project"}).json()
    other_project = client.post("/api/v1/projects", json={"name": "MCP Other Project"}).json()
    source = client.post(
        "/api/v1/sources",
        json={
            "project_id": project["id"],
            "name": "mcp-policies",
            "source_type": "text",
            "location": "./mcp-policies.txt",
        },
    ).json()
    doc = client.post(
        "/api/v1/documents",
        json={
            "project_id": project["id"],
            "source_id": source["id"],
            "title": "Refund Guide",
            "content_type": "text",
            "content": "Refund policy allows returns within thirty days.",
            "source_timestamp": "2026-10-15T10:00:00Z",
        },
    ).json()
    client.post(f"/api/v1/documents/{doc['id']}/chunks", json={"chunk_size": 300, "overlap": 0})
    client.post(f"/api/v1/documents/{doc['id']}/embeddings")

    server = ContextOSMCPServer(request_fn=_testclient_request_fn(client))

    projects = _parse_tool_json(
        server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}}
        )
    )
    assert project["id"] in [p["id"] for p in projects]

    assembled = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "assemble_context_package",
                    "arguments": {"project_id": project["id"], "query": "refund policy", "limit": 5},
                },
            }
        )
    )
    pkg_id = assembled["id"]
    assert len(assembled["items"]) == 1

    listed = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "list_context_packages", "arguments": {"project_id": project["id"]}},
            }
        )
    )
    assert pkg_id in [entry["id"] for entry in listed]

    inspected = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "inspect_context_package",
                    "arguments": {"package_id": pkg_id, "project_id": project["id"]},
                },
            }
        )
    )
    assert inspected["id"] == pkg_id

    # Cross-project inspect must fail cleanly as a tool error
    cross_inspect = server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "inspect_context_package",
                "arguments": {"package_id": pkg_id, "project_id": other_project["id"]},
            },
        }
    )
    assert cross_inspect is not None
    assert cross_inspect["result"]["isError"] is True
    assert "404" in cross_inspect["result"]["content"][0]["text"]

    validation_run = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "validate_context_package",
                    "arguments": {
                        "package_id": pkg_id,
                        "project_id": project["id"],
                        "as_of": "2026-10-16T10:00:00Z",
                        "max_age_hours": 48,
                    },
                },
            }
        )
    )
    assert validation_run["status"] == "passed"

    replayed = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {
                    "name": "replay_context_package",
                    "arguments": {"package_id": pkg_id, "project_id": project["id"]},
                },
            }
        )
    )
    assert replayed["metadata"]["replayed_from_package_id"] == pkg_id

    comparison = _parse_tool_json(
        server.handle_message(
            {
                "jsonrpc": "2.0",
                "id": 8,
                "method": "tools/call",
                "params": {
                    "name": "compare_context_packages",
                    "arguments": {
                        "left_id": pkg_id,
                        "right_id": replayed["id"],
                        "project_id": project["id"],
                    },
                },
            }
        )
    )
    assert comparison["summary"]["unchanged_count"] == 1
    assert comparison["summary"]["added_count"] == 0


def test_mcp_rejects_non_http_base_url() -> None:
    with pytest.raises(ValueError, match="http"):
        validate_api_base_url("file:///etc/passwd")
    assert validate_api_base_url("http://127.0.0.1:8000/api/v1/") == "http://127.0.0.1:8000/api/v1"


def test_mcp_stdio_subprocess_round_trip() -> None:
    backend_dir = Path(__file__).parents[1]
    messages = "\n".join(
        [
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        ]
    ) + "\n"

    completed = subprocess.run(
        [sys.executable, "-m", "app.mcp_server"],
        input=messages,
        text=True,
        capture_output=True,
        cwd=str(backend_dir),
        timeout=10,
        check=True,
    )
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    assert len(lines) == 2
    first, second = json.loads(lines[0]), json.loads(lines[1])
    assert first["id"] == 1
    assert first["result"]["serverInfo"]["name"] == "contextos"
    assert second["id"] == 2
    assert len(second["result"]["tools"]) == 7


@contextmanager
def _stand_in_api(*, delay: float = 0.0, drop: bool = False):
    """A local HTTP server that answers slowly, or closes the connection without answering."""

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if drop:
                self.connection.close()
                return
            time.sleep(delay)
            body = b"[]"
            try:
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/api/v1"
    finally:
        server.shutdown()
        server.server_close()


def _call_list_projects(server: ContextOSMCPServer, msg_id: int) -> dict[str, Any]:
    response = server.handle_message(
        {"jsonrpc": "2.0", "id": msg_id, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}}
    )
    assert response is not None
    return response


def test_mcp_slow_api_returns_tool_error_and_server_keeps_answering() -> None:
    with _stand_in_api(delay=1.5) as url:
        server = ContextOSMCPServer(make_http_request_fn(url, timeout=0.3))
        response = _call_list_projects(server, 1)
        assert response["result"]["isError"] is True
        assert "did not answer within 0.3 seconds" in response["result"]["content"][0]["text"]

        follow_up = server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        assert follow_up is not None and len(follow_up["result"]["tools"]) == 7


def test_mcp_dropped_connection_returns_tool_error() -> None:
    with _stand_in_api(drop=True) as url:
        server = ContextOSMCPServer(make_http_request_fn(url, timeout=2))
        response = _call_list_projects(server, 1)
        assert response["result"]["isError"] is True
        assert "Connection to ContextOS API" in response["result"]["content"][0]["text"]


def test_mcp_unexpected_tool_error_does_not_raise() -> None:
    def broken_request(method: str, path: str, body: dict[str, Any] | None = None):
        raise RuntimeError("boom")

    server = ContextOSMCPServer(request_fn=broken_request)
    response = _call_list_projects(server, 1)
    assert response["result"]["isError"] is True
    assert "RuntimeError: boom" in response["result"]["content"][0]["text"]


def test_mcp_initialize_negotiates_supported_protocol_version() -> None:
    server = ContextOSMCPServer(request_fn=lambda *args: [])

    def negotiated(version: Any) -> str:
        response = server.handle_message(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": version}}
        )
        assert response is not None
        return response["result"]["protocolVersion"]

    for supported in SUPPORTED_PROTOCOL_VERSIONS:
        assert negotiated(supported) == supported
    assert negotiated("1999-01-01") == SUPPORTED_PROTOCOL_VERSIONS[0]
    assert negotiated(None) == SUPPORTED_PROTOCOL_VERSIONS[0]


def test_mcp_stdio_by_file_path_survives_slow_api(tmp_path: Path) -> None:
    """Run the server the way the README configures it: by file path, from another folder."""
    server_path = Path(__file__).parents[1] / "app" / "mcp_server.py"
    messages = "\n".join(
        json.dumps(message)
        for message in (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        )
    ) + "\n"
    with _stand_in_api(delay=1.5) as url:
        completed = subprocess.run(
            [sys.executable, str(server_path)],
            input=messages,
            text=True,
            capture_output=True,
            cwd=str(tmp_path),
            env={"CONTEXTOS_API_URL": url, "CONTEXTOS_API_TIMEOUT": "0.3"},
            timeout=20,
            check=True,
        )
    replies = [json.loads(line) for line in completed.stdout.splitlines() if line.strip()]
    assert [reply["id"] for reply in replies] == [1, 2, 3]
    assert replies[1]["result"]["isError"] is True
    assert len(replies[2]["result"]["tools"]) == 7
