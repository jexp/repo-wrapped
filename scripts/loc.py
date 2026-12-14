"""Lines of code at the current tip, per area and crate, split prod/test (is_test from areas.py).
Uses `git grep -c ''` on the ref, so no checkout is touched. Repo: config "loc_repo" (default: the last repo listed)."""
import os, subprocess, collections
from areas import area_of, crate_of, is_code, is_test

def compute_loc(cfg):
    repos = cfg["repos"]
    name = cfg.get("loc_repo") or repos[-1]["name"]
    r = next(x for x in repos if x["name"] == name)
    clone = os.path.expanduser(r["clone"])
    ref = next((x for x in r.get("refs", []) if x != "--all"), "HEAD")
    try:
        out = subprocess.run(["git", "-C", clone, "grep", "-c", "", ref, "--"], capture_output=True, text=True, check=True).stdout
    except Exception:
        return None
    areas = collections.defaultdict(lambda: {"prod": 0, "test": 0, "crates": collections.defaultdict(lambda: [0, 0])})
    tot = {"prod": 0, "test": 0}
    for ln in out.splitlines():
        p, _, n = ln.rpartition(":")
        if p.startswith(ref + ":"): p = p[len(ref) + 1:]
        if not is_code(p): continue
        n = int(n); k = "test" if is_test(p) else "prod"
        a = areas[area_of(p)]; a[k] += n; tot[k] += n
        c = crate_of(p)
        if c: a["crates"][c][k == "test"] += n
    return {"repo": name, "ref": ref, "total": tot, "areas": {a: {"prod": v["prod"], "test": v["test"], "crates": dict(v["crates"])} for a, v in areas.items()}}
