#!/usr/bin/env python3
"""Run every test in test/cases_*.json on BIRC and interp, in parallel, from one exported bundle.

Run from the repo root after tools/manifest.py and `binaric project import-dir`. Same expectations as
`binaric project test`, with unlimited fuel. Store-backed runs reload each callee on every call and
are about 100 times slower, so the bundle is what makes this quick.
"""
import json, os, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
start = time.time()
tests = json.load(open(".scratch/tests.json"))
bundle = ".scratch/tests.bnr"
subprocess.run(["binaric", "store", "export", *sorted({t["root"] for t in tests}), "-o", bundle],
               check=True, stdout=subprocess.DEVNULL)
text = lambda v: str(v).lower() if isinstance(v, bool) else str(v)
def want(t):
    for k in ("expect_bool", "expect_i64"):
        if k in t: return text(t[k])
    if "expect_bytes" in t:
        return '#x"%s"' % re.sub(r'^(0x|#x")|"$', "", t["expect_bytes"]).lower()
    raise SystemExit(f"{t['name']}: no supported expectation")
def run(job):
    t, engine = job
    try:
        r = subprocess.run(["binaric", "run", bundle, "--root", t["root"], "--engine", engine, "--fuel",
                            "unlimited", *map(text, t["args"])], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return t["name"], engine, False, "timed out"
    got = (r.stdout.splitlines() or [""])[0]
    return t["name"], engine, r.returncode == 0 and got == want(t), f"want {want(t)[:80]}, got {got[:80] or r.stderr[-200:]}"
with ThreadPoolExecutor(max(2, min(12, (os.cpu_count() or 4) // 2))) as pool:
    res = list(pool.map(run, [(t, e) for t in tests for e in ("birc", "interp")]))
for name, engine, ok, why in res:
    if not ok: print("FAIL", name, engine, why)
print(f"{sum(r[2] for r in res)}/{len(res)} runs passed ({len(tests)} tests x 2 engines), {time.time()-start:.0f}s")
sys.exit(not all(r[2] for r in res))
