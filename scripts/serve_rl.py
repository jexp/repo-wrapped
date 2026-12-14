#!/usr/bin/env python3
"""Experimental live server for index-rl.html: reads the Relate SDLC/ticket graph (an .rl file) and serves it as JSON.

  python3 serve_rl.py --config ../private/relate.json [--rl ~/d/llm/tickets/tickets.rl] [--port 8766]
  open http://127.0.0.1:8766/index-rl.html

The graph is internal data: it is cloned (relate clone, so the sync's writer lock is never taken) into a private temp dir
outside the checkout, queried with Cypher, and only aggregated rows are sent to 127.0.0.1. Nothing is written into the repo.
The clone is refreshed whenever the source file changes (checked at most every 20 s), so the page is live as the graph syncs.
Only relatedb/relate is in the graph, so this view is relate-only."""
import argparse, json, os, shutil, subprocess, sys, tempfile, threading, time, collections
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
ap = argparse.ArgumentParser()
ap.add_argument("--config", default=os.environ.get("WRAPPED_CONFIG") or "../private/relate.json")
ap.add_argument("--rl", default="~/d/llm/tickets/tickets.rl"); ap.add_argument("--port", type=int, default=8766)
ARGS = ap.parse_args(); RL = os.path.expanduser(ARGS.rl)
os.environ["WRAPPED_CONFIG"] = os.path.abspath(ARGS.config); sys.path.insert(0, HERE)
from common import CFG
from areas import area_of, layout, EDGES
TMP = tempfile.mkdtemp(prefix="wrapped-rl-"); LOCK = threading.Lock(); CACHE = {"sig": None, "checked": 0, "clone": None, "data": None, "n": 0}
import atexit; atexit.register(lambda: shutil.rmtree(TMP, ignore_errors=True))

from loc import compute_loc
def _loc():
    try: return compute_loc(CFG)
    except Exception: return None

def q(clone, cypher):
    r = subprocess.run(["relate", "query", cypher, "-d", clone, "--mode", "jsonl", "--max-rows", "0"], capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stderr.strip()[:300])
    out = []
    for ln in r.stdout.splitlines():
        if ln.startswith("{"):
            o = json.loads(ln)
            if "rowCap" not in o: out.append(o)
    return out

def build(clone):
    meta = {}
    for m in q(clone, "MATCH (m:Meta) RETURN m.key AS k, m.builtAt AS built, m.codeHead AS head, m.lastLinearSync AS sync"):
        meta[m["k"]] = {k: v for k, v in m.items() if k != "k" and v}
    prs = q(clone, "MATCH (p:PR) OPTIONAL MATCH (p)-[:AUTHORED_BY]->(a:Person) RETURN p.number AS n, p.title AS title, p.state AS state, p.isDraft AS draft, p.createdAt AS created, p.mergedAt AS merged, p.additions AS adds, p.deletions AS dels, p.changedFiles AS files, p.reviewDecision AS review, a.login AS login, a.name AS name")
    tickets = q(clone, "MATCH (t:Ticket) OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(a:Person) RETURN t.identifier AS id, t.title AS title, t.state AS state, t.kind AS kind, t.area AS area, t.theme AS theme, t.createdAt AS created, t.completedAt AS completed, a.name AS assignee")
    authors = True
    try: cm = q(clone, "MATCH (c:Commit) RETURN c.sha AS sha, c.ts AS ts, c.authorName AS who, toString(c.authorDate) AS adate, c.isAgent AS agent, c.onMain AS onMain, c.fileCount AS files")
    except RuntimeError: cm = q(clone, "MATCH (c:Commit) RETURN c.sha AS sha, c.ts AS ts"); authors = False
    commits = {c["sha"]: {"sha": c["sha"][:10], "ts": c["ts"], "who": c.get("who"), "adate": c.get("adate"), "agent": c.get("agent"), "onMain": c.get("onMain"), "files": c.get("files"), "areas": collections.Counter()} for c in cm}
    for t in q(clone, "MATCH (c:Commit)-[r:TOUCHES]->(f:File) RETURN c.sha AS sha, f.path AS path, r.added AS a, r.removed AS d"):
        c = commits.get(t["sha"])
        if c: c["areas"][area_of(t["path"])] += (t["a"] or 0) + (t["d"] or 0)
    for c in commits.values(): c["areas"] = dict(c["areas"])
    authors = authors and any(c["who"] for c in commits.values())
    try:
        disc = {d["id"]: dict(d, topics=[], links=[]) for d in q(clone, "MATCH (d:Discussion) RETURN d.id AS id, d.title AS title, d.date AS date, d.depth AS depth, d.summary AS summary, d.tool AS tool")}
        for x in q(clone, "MATCH (d:Discussion)-[:ABOUT]->(t:Topic) RETURN d.id AS id, t.slug AS slug, t.title AS title"):
            if x["id"] in disc: disc[x["id"]]["topics"].append({"slug": x["slug"], "title": x["title"]})
        for x in q(clone, "MATCH (d:Discussion)-[r:DISCUSSES_PR|DISCUSSES_ADR|DISCUSSES_TICKET|DISCUSSES_ISSUE]->(x) RETURN d.id AS id, type(r) AS t, coalesce(x.identifier, toString(x.number)) AS ref"):
            if x["id"] in disc: disc[x["id"]]["links"].append({"t": x["t"].replace("DISCUSSES_", "").lower(), "ref": x["ref"]})
        discussions = list(disc.values())
    except RuntimeError: discussions = []
    seen = {a for c in commits.values() for a in c["areas"]}
    return {"meta": meta, "prs": prs, "tickets": tickets, "commits": list(commits.values()), "discussions": discussions, "commitAuthors": authors,
            "layout": layout(seen), "loc": _loc(), "edges": EDGES, "title": CFG.get("title") or CFG.get("name") or "Relate", "generatedAt": time.time()}

def current():
    with LOCK:
        now = time.time()
        if CACHE["data"] and now - CACHE["checked"] < 20: return CACHE
        CACHE["checked"] = now
        st = os.stat(RL); sig = (st.st_mtime_ns, st.st_size)
        if sig != CACHE["sig"] or not CACHE["data"]:
            dst = os.path.join(TMP, f"g{CACHE['n']+1}.rl"); r = subprocess.run(["relate", "clone", RL, dst], capture_output=True, text=True)
            if r.returncode: raise RuntimeError("relate clone failed: " + r.stderr.strip()[:300])
            data = build(dst); old = CACHE["clone"]; CACHE.update(sig=sig, clone=dst, data=data, n=CACHE["n"] + 1)
            if old:
                for x in (old, old + "-wal", old + ".lock"):
                    try: shutil.rmtree(x) if os.path.isdir(x) else os.remove(x)
                    except OSError: pass
            print(f"loaded graph #{CACHE['n']}: {len(data['prs'])} PRs, {len(data['tickets'])} tickets, {len(data['commits'])} commits, builtAt {data['meta'].get('tickets', {}).get('built')}", file=sys.stderr, flush=True)
        return CACHE

STATIC = {"/": "index-rl.html", "/index-rl.html": "index-rl.html", "/arch.js": "arch.js"}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def send(self, code, body, ctype):
        b = body if isinstance(body, bytes) else body.encode(); self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        path, _, qs = self.path.partition("?")
        if path in STATIC:
            f = STATIC[path]; return self.send(200, open(os.path.join(ROOT, f), "rb").read(), "text/html; charset=utf-8" if f.endswith(".html") else "text/javascript")
        if path == "/api/data":
            try:
                c = current(); etag = str(c["n"])
                if f"etag={etag}" in qs: return self.send(200, json.dumps({"unchanged": True, "etag": etag}), "application/json")
                return self.send(200, json.dumps(dict(c["data"], etag=etag)), "application/json")
            except Exception as e: return self.send(500, json.dumps({"error": str(e)}), "application/json")
        self.send(404, "not found", "text/plain")
if __name__ == "__main__":
    current(); srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), H)
    print(f"serving http://127.0.0.1:{ARGS.port}/index-rl.html  (graph {RL})", file=sys.stderr, flush=True); srv.serve_forever()
