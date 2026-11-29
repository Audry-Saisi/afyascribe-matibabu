"""
Minimal MCP (Model Context Protocol) client - "Streamable HTTP" transport.

Add an MCP server URL in Settings (e.g. http://localhost:8000/mcp). AfyaScribe will:
  1. initialize a session,
  2. list the server's tools,
  3. let the AI Assistant call those tools.

The MCP server runs wherever you choose (ideally on the hospital network), and
AfyaScribe calls it directly - the server does not need to be on the internet.
"""
import json
import logging
import re

import requests

log = logging.getLogger(__name__)
PROTOCOL_VERSION = "2025-06-18"


class MCPError(RuntimeError):
    pass


class MCPSession:
    def __init__(self, url: str, auth_header: str | None = None, timeout: float = 20.0):
        self.url = url
        self.timeout = timeout
        self.session_id = None
        self._id = 0
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if auth_header:
            # Accept either "Bearer xyz" or a full "Header-Name: value"
            if ":" in auth_header and not auth_header.lower().startswith("bearer"):
                k, v = auth_header.split(":", 1)
                self.headers[k.strip()] = v.strip()
            else:
                self.headers["Authorization"] = auth_header.strip()

    def _post(self, payload: dict, expect_response: bool = True):
        headers = dict(self.headers)
        if self.session_id:
            headers["Mcp-Session-Id"] = self.session_id
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        try:
            r = requests.post(self.url, json=payload, headers=headers, timeout=self.timeout)
        except requests.RequestException as e:
            raise MCPError(f"Cannot reach MCP server at {self.url}: {e}") from e
        if r.headers.get("Mcp-Session-Id"):
            self.session_id = r.headers["Mcp-Session-Id"]
        if r.status_code >= 400:
            raise MCPError(f"MCP server returned HTTP {r.status_code}: {r.text[:200]}")
        if not expect_response or r.status_code == 202 or not r.content:
            return None
        ctype = r.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            # take the JSON-RPC response for our request id from the SSE stream
            for block in re.split(r"\r?\n\r?\n", r.text):
                data = "\n".join(l[5:].strip() for l in block.splitlines() if l.startswith("data:"))
                if data:
                    msg = json.loads(data)
                    if msg.get("id") == payload.get("id"):
                        return self._unwrap(msg)
            raise MCPError("No response found in MCP event stream.")
        return self._unwrap(r.json())

    @staticmethod
    def _unwrap(msg: dict):
        if "error" in msg:
            raise MCPError(f"MCP error: {msg['error'].get('message', msg['error'])}")
        return msg.get("result")

    def request(self, method: str, params: dict | None = None):
        self._id += 1
        return self._post({"jsonrpc": "2.0", "id": self._id, "method": method, "params": params or {}})

    def initialize(self):
        result = self.request("initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "afyascribe", "version": "1.0"},
        })
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, expect_response=False)
        return result

    def list_tools(self):
        return (self.request("tools/list") or {}).get("tools", [])

    def call_tool(self, name: str, arguments: dict):
        result = self.request("tools/call", {"name": name, "arguments": arguments}) or {}
        texts = []
        for c in result.get("content", []):
            if c.get("type") == "text":
                texts.append(c.get("text", ""))
            else:
                texts.append(f"[{c.get('type')} content]")
        out = "\n".join(texts) or json.dumps(result.get("structuredContent", {}))[:4000]
        return out, bool(result.get("isError"))


def connect(url: str, auth_header: str | None = None) -> MCPSession:
    s = MCPSession(url, auth_header)
    s.initialize()
    return s


def test_server(url: str, auth_header: str | None = None) -> dict:
    s = connect(url, auth_header)
    tools = s.list_tools()
    return {"ok": True, "tools": [{"name": t["name"], "description": t.get("description", "")} for t in tools]}
