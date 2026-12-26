"""Remote Metabase MCP server, locked to a single collection (read-only)."""
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from flask import Flask, Response, abort, request

BASE = os.environ["METABASE_URL"].rstrip("/")
KEY = os.environ["METABASE_API_KEY"]
SECRET = os.environ["MCP_SECRET"]
MAX_ROWS = 500

app = Flask(__name__)


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"x-api-key": KEY, "Content-Type": "application/json",
                 "User-Agent": "metabase-mcp/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return {"error": e.code, "detail": e.read().decode(errors="replace")[:1000]}


def fmt_result(res):
    if not isinstance(res, dict) or "data" not in res:
        return res
    cols = [c["name"] for c in res["data"]["cols"]]
    rows = res["data"]["rows"]
    out = {"columns": cols, "row_count": len(rows), "rows": rows[:MAX_ROWS]}
    if len(rows) > MAX_ROWS:
        out["note"] = f"truncated to {MAX_ROWS} rows"
    if res.get("error"):
        out["error"] = res["error"]
    return out


CARD_ID = 142  # "Available Liquid" -- the only thing this server exposes


def t_available_capital(a):
    res = fmt_result(api("POST", f"/api/card/{CARD_ID}/query", {}))
    if isinstance(res, dict) and res.get("rows") and not res.get("error"):
        return {"available_capital": res["rows"][0][0]}
    return {"error": "Could not fetch available capital"}


TOOLS = {
    "get_available_capital": (
        "Get Lendmate's current available capital (available liquid amount).",
        {"type": "object", "properties": {}, "required": []}, t_available_capital),
}


def handle(m):
    mid, method = m.get("id"), m.get("method")
    if mid is None:
        return None  # notification
    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}
    if method == "initialize":
        return ok({"protocolVersion": (m.get("params") or {}).get("protocolVersion", "2025-03-26"),
                   "capabilities": {"tools": {}},
                   "serverInfo": {"name": "metabase-lendmate", "version": "1.0"}})
    if method == "tools/list":
        return ok({"tools": [{"name": n, "description": d, "inputSchema": s,
                              "annotations": {"readOnlyHint": True}}
                             for n, (d, s, _) in TOOLS.items()]})
    if method == "tools/call":
        p = m.get("params") or {}
        try:
            res = TOOLS[p["name"]][2](p.get("arguments") or {})
            return ok({"content": [{"type": "text", "text": json.dumps(res, default=str)}]})
        except Exception as e:
            return ok({"isError": True,
                       "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}]})
    if method == "ping":
        return ok({})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "not found"}}


@app.get("/health")
def health():
    return "ok"


@app.route("/mcp/<secret>", methods=["POST", "GET", "DELETE"])
def mcp(secret):
    if not hmac.compare_digest(secret, SECRET):
        abort(404)
    if request.method != "POST":
        return Response(status=405, headers={"Allow": "POST"})
    body = request.get_json(silent=True)
    if body is None:
        return Response(status=400)
    batch = body if isinstance(body, list) else [body]
    out = [r for r in (handle(m) for m in batch) if r is not None]
    if not out:
        return Response(status=202)
    payload = out if isinstance(body, list) else out[0]
    return Response(json.dumps(payload), mimetype="application/json")
