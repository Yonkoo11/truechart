"""Orders on a free hosted SQLite database (Turso, HTTP pipeline API) so a host with a wiped disk can still take paid orders.
Looks like the small slice of sqlite3 that orders.py uses: execute(sql, params) -> rows, rowcount; `with` block; IntegrityError.
Each statement is its own request and commits at once; orders.py's writes are single statements guarded by UNIQUE keys."""
import json
import sqlite3
import http.client
import urllib.parse

TIMEOUT = 10


class Row(dict):
    pass


class Cursor:
    def __init__(self, rows, rowcount):
        self._rows, self.rowcount = rows, rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows


def _arg(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, bool):
        return {"type": "integer", "value": str(int(v))}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def _val(c):
    t = c.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(c["value"])
    if t == "float":
        return float(c["value"])
    return c.get("value")


class Conn:
    def __init__(self, url, token):
        self.url = urllib.parse.urlsplit(url.replace("libsql://", "https://").rstrip("/"))
        self.token = token

    def execute(self, sql, params=()):
        body = {"requests": [{"type": "execute", "stmt": {"sql": sql, "args": [_arg(p) for p in params]}}, {"type": "close"}]}
        cls = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
        h = cls(self.url.netloc, timeout=TIMEOUT)
        try:
            h.request("POST", self.url.path + "/v2/pipeline", json.dumps(body), {"Authorization": "Bearer " + self.token, "Content-Type": "application/json"})
            r = h.getresponse()
            data = r.read()
        finally:
            h.close()
        if r.status != 200:
            raise sqlite3.OperationalError(f"database answered {r.status}")
        res = json.loads(data)["results"][0]
        if res.get("type") == "error":
            msg = res.get("error", {}).get("message", "database error")
            raise (sqlite3.IntegrityError if "constraint" in msg.lower() else sqlite3.OperationalError)(msg)
        out = res["response"]["result"]
        names = [c["name"] for c in out.get("cols", [])]
        return Cursor([Row(zip(names, map(_val, row))) for row in out.get("rows", [])], out.get("affected_row_count", 0))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False
