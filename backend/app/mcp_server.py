"""Minimal stdio Model Context Protocol (MCP) server for ContextOS.

Run with:
    python -m app.mcp_server

Uses only the Python standard library and calls a running ContextOS API over HTTP.
Set CONTEXTOS_API_URL (default: http://127.0.0.1:8000/api/v1) to target another instance.
"""

from __future__ import annotations

import http.client
import json
import os
import sys
from collections.abc import Callable
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import Request, urlopen

PROTOCOL_VERSION = "2024-11-05"
# Protocol versions this server can speak. The tools-only feature set used here is the same in each.
SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", PROTOCOL_VERSION)
SERVER_NAME = "contextos"
SERVER_VERSION = "0.1.0"
DEFAULT_API_BASE_URL = "http://127.0.0.1:8000/api/v1"
DEFAULT_TIMEOUT_SECONDS = 15.0


class MCPAPIError(RuntimeError):
    """Raised when a ContextOS API call fails."""


RequestFn = Callable[[str, str, dict[str, Any] | None], dict[str, Any] | list[Any]]

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "list_projects",
        "description": "List all ContextOS projects so you can choose a project_id.",
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "list_context_packages",
        "description": "List persisted context-package snapshots for a project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project ID to filter packages."},
            },
            "required": ["project_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "assemble_context_package",
        "description": "Retrieve ranked chunks and persist an immutable context-package snapshot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_id": {"type": "string", "description": "Project ID to search."},
                "query": {"type": "string", "description": "User query or task description."},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "description": "Maximum number of context items to include (default 5).",
                },
            },
            "required": ["project_id", "query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "inspect_context_package",
        "description": "Inspect a saved context package snapshot, its items, scores, and provenance.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "package_id": {"type": "string", "description": "Context package ID."},
                "project_id": {
                    "type": "string",
                    "description": "Optional project ID to enforce project isolation.",
                },
            },
            "required": ["package_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "validate_context_package",
        "description": (
            "Run deterministic validation checks (provenance, freshness, duplicates, relevance, "
            "structured contradictions, and evidence coverage) on a saved context package."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "package_id": {"type": "string", "description": "Context package ID to validate."},
                "project_id": {"type": "string", "description": "Optional project ID scope."},
                "as_of": {
                    "type": "string",
                    "description": "Optional UTC ISO-8601 reference timestamp for reproducible freshness checks.",
                },
                "max_age_hours": {"type": "integer", "minimum": 1, "maximum": 43800},
                "min_relevance_score": {"type": "number", "minimum": 0, "maximum": 1},
                "near_duplicate_threshold": {"type": "number", "exclusiveMinimum": 0, "maximum": 1},
                "min_query_coverage": {"type": "number", "minimum": 0, "maximum": 1},
            },
            "required": ["package_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "replay_context_package",
        "description": (
            "Re-run retrieval for an existing context package and save a new linked snapshot "
            "recording replayed_from_package_id."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "package_id": {"type": "string", "description": "Original context package ID."},
                "project_id": {"type": "string", "description": "Optional project ID scope."},
                "query": {"type": "string", "description": "Optional override query."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50},
            },
            "required": ["package_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "compare_context_packages",
        "description": (
            "Diff two saved context packages to see added, removed, changed, and unchanged items, "
            "score/rank deltas, provider changes, and validation issue deltas."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "left_id": {"type": "string", "description": "Baseline context package ID."},
                "right_id": {"type": "string", "description": "Target/replayed context package ID."},
                "project_id": {"type": "string", "description": "Optional project ID scope."},
            },
            "required": ["left_id", "right_id"],
            "additionalProperties": False,
        },
    },
]

_TOOL_NAMES = {tool["name"] for tool in TOOL_DEFINITIONS}


def validate_api_base_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"CONTEXTOS_API_URL must be an http or https URL, got: {url!r}")
    return cleaned


def make_http_request_fn(
    base_url: str = DEFAULT_API_BASE_URL,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> RequestFn:
    normalized_base = validate_api_base_url(base_url)

    def request(
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
    ) -> dict[str, Any] | list[Any]:
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        req = Request(f"{normalized_base}{path}", data=data, headers=headers, method=method)
        try:
            with urlopen(req, timeout=timeout) as response:  # noqa: S310 - scheme validated above
                return json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise MCPAPIError(f"HTTP {error.code}: {detail}") from error
        except URLError as error:
            raise MCPAPIError(f"Could not reach ContextOS API at {normalized_base}: {error.reason}") from error
        except TimeoutError as error:
            # A read timeout after the connection is open is raised as TimeoutError, not URLError.
            raise MCPAPIError(
                f"ContextOS API at {normalized_base} did not answer within {timeout:g} seconds."
            ) from error
        except (OSError, http.client.HTTPException) as error:
            # For example the API restarting mid-request (RemoteDisconnected) or a cut-off response.
            raise MCPAPIError(f"Connection to ContextOS API at {normalized_base} failed: {error}") from error
        except json.JSONDecodeError as error:
            raise MCPAPIError(f"Invalid JSON response from ContextOS API: {error}") from error

    return request


def _require_str(arguments: dict[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing or invalid required string argument: '{key}'.")
    return value.strip()


def _optional_str(arguments: dict[str, Any], key: str) -> str | None:
    if key not in arguments or arguments[key] is None:
        return None
    value = arguments[key]
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Argument '{key}' must be a non-empty string.")
    return value.strip()


def _copy_optional_fields(arguments: dict[str, Any], keys: tuple[str, ...]) -> dict[str, Any]:
    return {key: arguments[key] for key in keys if key in arguments and arguments[key] is not None}


def _jsonrpc_result(msg_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _jsonrpc_error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _tool_text_result(payload: Any, *, is_error: bool = False) -> dict[str, Any]:
    text = payload if isinstance(payload, str) else json.dumps(payload, indent=2)
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


class ContextOSMCPServer:
    """JSON-RPC 2.0 MCP server exposing ContextOS tools over stdio."""

    def __init__(self, request_fn: RequestFn) -> None:
        self._request = request_fn

    def _call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        if name == "list_projects":
            return self._request("GET", "/projects", None)

        if name == "list_context_packages":
            project_id = _require_str(arguments, "project_id")
            qs = urlencode({"project_id": project_id})
            return self._request("GET", f"/context-packages?{qs}", None)

        if name == "assemble_context_package":
            body: dict[str, Any] = {
                "project_id": _require_str(arguments, "project_id"),
                "query": _require_str(arguments, "query"),
            }
            if "limit" in arguments and arguments["limit"] is not None:
                body["limit"] = arguments["limit"]
            return self._request("POST", "/context-packages", body)

        if name == "inspect_context_package":
            package_id = quote(_require_str(arguments, "package_id"), safe="")
            project_id = _optional_str(arguments, "project_id")
            path = f"/context-packages/{package_id}"
            if project_id is not None:
                path += f"?{urlencode({'project_id': project_id})}"
            return self._request("GET", path, None)

        if name == "validate_context_package":
            package_id = quote(_require_str(arguments, "package_id"), safe="")
            body = _copy_optional_fields(
                arguments,
                (
                    "project_id",
                    "as_of",
                    "max_age_hours",
                    "min_relevance_score",
                    "near_duplicate_threshold",
                    "min_query_coverage",
                ),
            )
            return self._request("POST", f"/context-packages/{package_id}/validate", body)

        if name == "replay_context_package":
            package_id = quote(_require_str(arguments, "package_id"), safe="")
            body = _copy_optional_fields(arguments, ("project_id", "query", "limit"))
            return self._request("POST", f"/context-packages/{package_id}/replay", body)

        if name == "compare_context_packages":
            params: dict[str, str] = {
                "left_id": _require_str(arguments, "left_id"),
                "right_id": _require_str(arguments, "right_id"),
            }
            project_id = _optional_str(arguments, "project_id")
            if project_id is not None:
                params["project_id"] = project_id
            return self._request("GET", f"/context-packages/compare?{urlencode(params)}", None)

        raise KeyError(name)

    def handle_message(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return _jsonrpc_error(None, -32600, "Invalid Request: expected a JSON object.")

        method = message.get("method")
        has_id = "id" in message
        msg_id = message.get("id")
        params = message.get("params")

        if not isinstance(method, str):
            return _jsonrpc_error(msg_id, -32600, "Invalid Request: missing string 'method'.")

        # Notifications have no id and receive no response.
        if not has_id:
            return None

        if method == "initialize":
            client_version = params.get("protocolVersion") if isinstance(params, dict) else None
            # Agree to the client's version only if this server supports it; otherwise offer the newest
            # version it does support, and the client decides whether to continue.
            negotiated = (
                client_version
                if client_version in SUPPORTED_PROTOCOL_VERSIONS
                else SUPPORTED_PROTOCOL_VERSIONS[0]
            )
            return _jsonrpc_result(
                msg_id,
                {
                    "protocolVersion": negotiated,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            )

        if method == "ping":
            return _jsonrpc_result(msg_id, {})

        if method == "tools/list":
            return _jsonrpc_result(msg_id, {"tools": TOOL_DEFINITIONS})

        if method == "tools/call":
            if not isinstance(params, dict):
                return _jsonrpc_error(msg_id, -32602, "Invalid params: expected object.")
            tool_name = params.get("name")
            arguments = params.get("arguments", {})
            if not isinstance(tool_name, str) or tool_name not in _TOOL_NAMES:
                return _jsonrpc_error(msg_id, -32602, f"Unknown tool: {tool_name!r}")
            if not isinstance(arguments, dict):
                return _jsonrpc_error(msg_id, -32602, "Invalid params: 'arguments' must be an object.")
            try:
                result = self._call_tool(tool_name, arguments)
            except (MCPAPIError, ValueError) as error:
                return _jsonrpc_result(msg_id, _tool_text_result(str(error), is_error=True))
            except Exception as error:  # noqa: BLE001 - one failed tool call must not stop the server
                return _jsonrpc_result(
                    msg_id,
                    _tool_text_result(
                        f"Unexpected error in {tool_name}: {type(error).__name__}: {error}",
                        is_error=True,
                    ),
                )
            return _jsonrpc_result(msg_id, _tool_text_result(result, is_error=False))

        return _jsonrpc_error(msg_id, -32601, f"Method not found: {method}")

    def handle_raw_line(self, line: str) -> dict[str, Any] | None:
        try:
            message = json.loads(line)
        except json.JSONDecodeError as error:
            return _jsonrpc_error(None, -32700, f"Parse error: {error}")
        return self.handle_message(message)

    def run_stdio(self) -> int:
        for line in sys.stdin:
            stripped = line.strip()
            if not stripped:
                continue
            response = self.handle_raw_line(stripped)
            if response is not None:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        return 0


def main() -> int:
    base_url = os.environ.get("CONTEXTOS_API_URL", DEFAULT_API_BASE_URL)
    timeout_raw = os.environ.get("CONTEXTOS_API_TIMEOUT", str(DEFAULT_TIMEOUT_SECONDS))
    try:
        timeout = float(timeout_raw)
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        request_fn = make_http_request_fn(base_url=base_url, timeout=timeout)
    except ValueError as error:
        sys.stderr.write(f"contextos-mcp configuration error: {error}\n")
        return 2
    return ContextOSMCPServer(request_fn=request_fn).run_stdio()


if __name__ == "__main__":
    sys.exit(main())
