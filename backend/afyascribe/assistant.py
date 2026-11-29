"""
AI Assistant (agent) with access to the local knowledge base and MCP tool servers.

The agent loop runs here on the hospital machine: Claude decides which tool to
call, AfyaScribe runs the tool locally (knowledge-base search, or the MCP server
on your network), sends back the result, and repeats until Claude answers.
"""
import logging
import re

from . import knowledge, llm, mcp_client, prompts

log = logging.getLogger(__name__)
MAX_TURNS = 8

KB_TOOL = {
    "name": "search_knowledge_base",
    "description": "Search the hospital's local knowledge base (clinical guidelines, protocols, drug "
                   "information, uploaded literature). Returns the most relevant passages with titles.",
    "input_schema": {
        "type": "object",
        "properties": {"query": {"type": "string", "description": "Keywords to search for, e.g. 'malaria dosing children'"}},
        "required": ["query"],
        "additionalProperties": False,
    },
}


def _safe_name(server_id: int, tool: str) -> str:
    return (f"mcp{server_id}__" + re.sub(r"[^a-zA-Z0-9_-]", "_", tool))[:64]


def _load_mcp_tools(conn, user_id: int):
    """Connect to each enabled MCP server and collect its tools. Failures are reported, not fatal."""
    tools, routes, notes = [], {}, []
    for srv in conn.execute("SELECT * FROM mcp_servers WHERE user_id = ? AND enabled = 1", (user_id,)).fetchall():
        try:
            sess = mcp_client.connect(srv["url"], srv["auth_header"])
            for t in sess.list_tools():
                name = _safe_name(srv["id"], t["name"])
                schema = t.get("inputSchema") or {"type": "object", "properties": {}}
                schema.setdefault("type", "object")
                tools.append({"name": name,
                              "description": f"[{srv['name']}] " + (t.get("description") or t["name"])[:900],
                              "input_schema": schema})
                routes[name] = (sess, t["name"])
        except Exception as e:  # noqa: BLE001
            notes.append(f"MCP server '{srv['name']}' unavailable: {e}")
    return tools, routes, notes


def _kb_result(conn, user_id, query):
    hits = knowledge.search(conn, user_id, query, k=5)
    if not hits:
        return "No matching passages in the local knowledge base."
    return "\n\n".join(f"### {h['title']}\n{h['text']}" for h in hits)


def ask(conn, user, history: list) -> dict:
    """history: [{"role": "user"|"assistant", "content": "text"}, ...] ending with the user's question."""
    question = history[-1]["content"] if history else ""
    if not llm.available():
        hits = knowledge.search(conn, user["id"], question, k=3)
        if not hits:
            return {"answer": "Offline mode: no matching passages found in the local knowledge base. "
                              "Add documents in backend/knowledge_base/ or upload them on this page.",
                    "sources": [], "tools_used": []}
        body = "\n\n".join(f"**{h['title']}**\n{h['text']}" for h in hits)
        return {"answer": "Offline mode (no AI): here are the most relevant passages from your knowledge base:\n\n" + body,
                "sources": [h["title"] for h in hits], "tools_used": ["search_knowledge_base"]}

    mcp_tools, routes, notes = _load_mcp_tools(conn, user["id"])
    tools = [KB_TOOL] + mcp_tools
    system = prompts.ASSISTANT.format(doctor_name=user["full_name"])
    if notes:
        system += "\n\nNote: " + " ".join(notes)
    messages = [{"role": m["role"], "content": m["content"]} for m in history if m.get("content")]
    used, sources = [], []

    for _ in range(MAX_TURNS):
        resp = llm.chat(system, messages, tools=tools)
        messages.append({"role": "assistant", "content": resp.content})
        if resp.stop_reason == "pause_turn":
            continue
        calls = [b for b in resp.content if getattr(b, "type", "") == "tool_use"]
        if resp.stop_reason != "tool_use" or not calls:
            return {"answer": llm.text_of(resp), "sources": sorted(set(sources)), "tools_used": used, "notes": notes}
        results = []
        for call in calls:
            used.append(call.name)
            try:
                if call.name == "search_knowledge_base":
                    query = (call.input or {}).get("query", "")
                    out, is_err = _kb_result(conn, user["id"], query), False
                    sources += [h["title"] for h in knowledge.search(conn, user["id"], query, k=5)]
                elif call.name in routes:
                    sess, real_name = routes[call.name]
                    out, is_err = sess.call_tool(real_name, call.input or {})
                else:
                    out, is_err = f"Unknown tool {call.name}", True
            except Exception as e:  # noqa: BLE001
                out, is_err = f"Tool failed: {e}", True
            results.append({"type": "tool_result", "tool_use_id": call.id, "content": str(out)[:20000],
                            "is_error": is_err})
        messages.append({"role": "user", "content": results})
    return {"answer": "I could not finish within the tool-call limit. Please ask a more specific question.",
            "sources": sorted(set(sources)), "tools_used": used, "notes": notes}


def summarize_tools(conn, user_id):
    tools, _routes, notes = _load_mcp_tools(conn, user_id)
    return {"tools": [{"name": t["name"], "description": t["description"]} for t in tools], "notes": notes}

