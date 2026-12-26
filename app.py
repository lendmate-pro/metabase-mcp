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
COLLECTION_ID = int(os.environ.get("METABASE_COLLECTION_ID", "15"))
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


def in_collection(cid):
    if cid is None:
        return False
    if int(cid) == COLLECTION_ID:
        return True
    c = api("GET", f"/api/collection/{int(cid)}")
    return isinstance(c, dict) and f"/{COLLECTION_ID}/" in (c.get("location") or "")


def t_list_items(a):
    r = api("GET", f"/api/collection/{COLLECTION_ID}/items")
    items = r.get("data", r) if isinstance(r, dict) else r
    if not isinstance(items, list):
        return r
    return [{"id": i["id"], "model": i["model"], "name": i["name"]} for i in items]


def t_run_card(a):
    cid = int(a["card_id"])
    c = api("GET", f"/api/card/{cid}")
    if not isinstance(c, dict) or not in_collection(c.get("collection_id")):
        raise PermissionError("Card is outside the allowed collection")
    return fmt_result(api("POST", f"/api/card/{cid}/query", {}))


def t_get_dashboard(a):
    d = api("GET", f"/api/dashboard/{int(a['dashboard_id'])}")
    if not isinstance(d, dict) or not in_collection(d.get("collection_id")):
        raise PermissionError("Dashboard is outside the allowed collection")
    return {"id": d["id"], "name": d["name"],
            "cards": [{"card_id": dc.get("card_id"), "name": (dc.get("card") or {}).get("name")}
                      for dc in d.get("dashcards", []) if dc.get("card_id")]}


def obj(props, req):
    return {"type": "object", "properties": props, "required": req}


TOOLS = {
    "list_items": ("List saved questions and dashboards in the Lendmate 2.0 collection.",
                   obj({}, []), t_list_items),
    "run_card": ("Run a saved question from Lendmate 2.0 by id.",
                 obj({"card_id": {"type": "integer"}}, ["card_id"]), t_run_card),
    "get_dashboard": ("Show which questions a Lendmate 2.0 dashboard contains.",
                      obj({"dashboard_id": {"type": "integer"}}, ["dashboard_id"]),
                      t_get_dashboard),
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
