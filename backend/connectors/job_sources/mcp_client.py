"""Minimal MCP client (Streamable HTTP): initialize, list tools, call a tool.

Server replies are untrusted data. Nothing a server says changes which tools are called.
"""

from __future__ import annotations

import json
from typing import Any

from connectors.http import HttpClientError, SafeHttpClient

PROTOCOL_VERSION = "2025-06-18"


class McpError(Exception):
    def __init__(self, code: str, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def parse_messages(body: str, content_type: str) -> list[dict[str, Any]]:
    """JSON-RPC messages from a plain JSON body or a server-sent event stream."""
    chunks: list[str] = []
    if "text/event-stream" in content_type:
        data: list[str] = []
        for line in [*body.splitlines(), ""]:
            if line.startswith("data:"):
                data.append(line[5:].lstrip())
            elif not line.strip() and data:
                chunks.append("\n".join(data))
                data = []
    else:
        chunks = [body]
    messages: list[dict[str, Any]] = []
    for chunk in chunks:
        try:
            value = json.loads(chunk)
        except ValueError:
            continue
        messages.extend(m for m in (value if isinstance(value, list) else [value]) if isinstance(m, dict))
    return messages


class McpSession:
    def __init__(self, client: SafeHttpClient, url: str, *, token: str = "") -> None:
        self._client, self._url, self._token = client, url, token
        self._session_id: str | None = None
        self._next_id = 0

    def _send(self, method: str, params: dict[str, Any] | None, *, notification: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        if not notification:
            self._next_id += 1
            payload["id"] = self._next_id
        headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
        headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        response = self._client.post(self._url, json.dumps(payload).encode(), headers)
        if response.status in (401, 403):
            raise McpError("sign_in_required", "The server asks for sign-in or a token.", status=response.status)
        if response.status == 429:
            raise McpError("rate_limited", "The server asked us to slow down.", status=429)
        if response.status >= 300:
            raise McpError("http_error", f"The server answered with HTTP {response.status}.", status=response.status)
        self._session_id = response.header("mcp-session-id") or self._session_id
        if notification:
            return {}
        for message in parse_messages(response.text(), response.header("content-type") or ""):
            if message.get("id") == payload["id"]:
                if "error" in message:
                    detail = str((message["error"] or {}).get("message", ""))[:200]
                    raise McpError("tool_error", f"The server reported an error: {detail}")
                result = message.get("result")
                return result if isinstance(result, dict) else {}
        raise McpError("invalid_response", "The server sent no readable reply.")

    def open(self) -> None:
        info = {"name": "careerpilot", "version": "0.1"}
        self._send("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {}, "clientInfo": info})
        self._send("notifications/initialized", None, notification=True)

    def list_tools(self) -> list[dict[str, Any]]:
        tools = self._send("tools/list", {}).get("tools")
        return [t for t in tools if isinstance(t, dict) and t.get("name")] if isinstance(tools, list) else []

    def call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = self._send("tools/call", {"name": name, "arguments": arguments})
        if result.get("isError"):
            text = " ".join(str(c.get("text", "")) for c in result.get("content", []) if isinstance(c, dict))
            raise McpError("tool_error", f"The search tool failed: {text[:200]}")
        return result


__all__ = ["HttpClientError", "McpError", "McpSession", "parse_messages"]
