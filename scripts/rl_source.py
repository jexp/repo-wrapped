"""Optional source: Linear tickets from a Relate .rl graph (the SDLC/ticket mirror) instead of the Linear API.

Config (private/<name>.json):  "rl": {"path": "~/d/llm/tickets/tickets.rl", "max_age_minutes": 60, "teams": ["REL8"]}
The graph is cloned (relate clone: no writer lock on the live file) into a private temp dir outside the checkout and deleted again;
rows are mapped to the same shape as raw/linear-issues.jsonl, so build_csv.py is unchanged. Internal data: only the raw rows
under the gitignored out/ are written. Raises Stale when the graph is older than max_age_minutes (callers fall back to the API)."""
import datetime as dt, json, os, shutil, subprocess, tempfile, collections

class Stale(Exception): pass

def _q(clone, cypher):
    r = subprocess.run(["relate", "query", cypher, "-d", clone, "--mode", "jsonl", "--max-rows", "0"], capture_output=True, text=True)
    if r.returncode: raise RuntimeError("relate query failed: " + r.stderr.strip()[:300])
    return [o for o in (json.loads(l) for l in r.stdout.splitlines() if l.startswith("{")) if "rowCap" not in o]

def fetch_tickets(cfg):
    path = os.path.expanduser(cfg["path"]); teams = cfg.get("teams") or ["REL8"]; tl = json.dumps(teams); tmp = tempfile.mkdtemp(prefix="wrapped-rl-")
    try:
        clone = os.path.join(tmp, "g.rl"); r = subprocess.run(["relate", "clone", path, clone], capture_output=True, text=True)
        if r.returncode: raise RuntimeError("relate clone failed: " + r.stderr.strip()[:300])
        m = _q(clone, "MATCH (m:Meta {key:'tickets'}) RETURN m.builtAt AS b")
        built = m[0]["b"] if m else None
        if not built: raise Stale("graph has no builtAt")
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(built.replace("Z", "+00:00"))).total_seconds() / 60
        if age > cfg.get("max_age_minutes", 60): raise Stale(f"graph built {age:.0f} min ago")
        base = _q(clone, f"""MATCH (t:Ticket) WHERE t.team IN {tl}
 OPTIONAL MATCH (t)-[:ASSIGNED_TO]->(a:Person) OPTIONAL MATCH (t)-[:CREATED_BY]->(c:Person) OPTIONAL MATCH (t)-[:IN_PROJECT]->(p:Project) OPTIONAL MATCH (t)-[:CHILD_OF]->(pa:Ticket)
 RETURN t.identifier AS identifier, t.title AS title, t.createdAt AS createdAt, t.updatedAt AS updatedAt, t.startedAt AS startedAt, t.completedAt AS completedAt, t.canceledAt AS canceledAt,
 t.archivedAt AS archivedAt, t.estimate AS estimate, t.priority AS priority, t.state AS state, t.description AS description,
 a.name AS an, a.email AS ae, c.name AS cn, c.email AS ce, p.name AS pn, pa.identifier AS parent""")
        com = collections.defaultdict(list)
        for x in _q(clone, f"MATCH (c:Comment)-[:ON_TICKET]->(t:Ticket) WHERE t.team IN {tl} OPTIONAL MATCH (c)-[:WRITTEN_BY]->(p:Person) RETURN t.identifier AS id, c.createdAt AS at, c.body AS body, p.name AS who"):
            com[x["id"]].append({"createdAt": x["at"], "body": x["body"], "user": {"name": x["who"]} if x["who"] else None})
        lab = collections.defaultdict(list)
        for x in _q(clone, f"MATCH (t:Ticket)-[:HAS_LABEL]->(l:Label) WHERE t.team IN {tl} RETURN t.identifier AS id, l.name AS n"): lab[x["id"]].append({"name": x["n"]})
        att = collections.defaultdict(list)
        for x in _q(clone, f"MATCH (t:Ticket)-[:HAS_PR]->(p:PR) WHERE t.team IN {tl} RETURN t.identifier AS id, p.url AS u"): att[x["id"]].append({"url": x["u"], "sourceType": "github"})
        rows = []
        for b in base:
            i = b["identifier"]
            rows.append({"identifier": i, "title": b["title"] or "", "createdAt": b["createdAt"], "updatedAt": b["updatedAt"], "startedAt": b["startedAt"], "completedAt": b["completedAt"],
                         "canceledAt": b["canceledAt"], "archivedAt": b["archivedAt"], "estimate": b["estimate"], "priority": b["priority"], "state": {"name": b["state"] or "", "type": ""},
                         "assignee": {"name": b["an"], "email": b["ae"]} if b["an"] else None, "creator": {"name": b["cn"], "email": b["ce"]} if b["cn"] else None,
                         "project": {"name": b["pn"]} if b["pn"] else None, "parent": {"identifier": b["parent"]} if b["parent"] else None,
                         "labels": {"nodes": lab.get(i, [])}, "description": b["description"], "comments": {"nodes": sorted(com.get(i, []), key=lambda c: c["createdAt"] or "")},
                         "attachments": {"nodes": att.get(i, [])}, "source": "rl"})
        return rows, built
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
