#!/usr/bin/env python3
# Copyright (c) 2026 Creative Artistic Technology Camp
# SPDX-License-Identifier: MIT
"""Run test/cases.json on BIRC and interp against the fixture data. Run build.py first (it exports Copper)."""
import glob, json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
here = os.path.dirname(os.path.abspath(__file__))
cases = json.load(open(f"{here}/test/cases.json"))
def cli(*a): subprocess.run(["binaric", *a], check=True, stdout=subprocess.DEVNULL)
def run(job):
    c, engine = job
    p = subprocess.run(["binaric", "run", bundle, "--root", c["root"], "--engine", engine, "--fuel", "unlimited",
                        *c["args"]], capture_output=True, text=True, timeout=300)
    m = re.search(r"results=\[(.*)\]\s*$", p.stderr, re.S)
    got = m.group(1) if m else p.stderr[-200:]
    if "expect_i64" in c: want = f"I64({c['expect_i64']})"
    elif "expect_bool" in c: want = f"Bool({str(c['expect_bool']).lower()})"
    else: want = f"Bytes({list(bytes.fromhex(c['expect_bytes']))})"
    return p.returncode == 0 and got.startswith(want), f"{c['name']} {engine}: want {want}, got {got[:80]}"
with tempfile.TemporaryDirectory() as tmp:
    src, store, bundle = f"{tmp}/src", f"{tmp}/store", f"{tmp}/t.bnr"
    os.mkdir(src)
    for f in glob.glob(f"{here}/app/*.sexpr") + glob.glob(f"{here}/test/*.sexpr"): shutil.copy(f, src)
    cli("store", "import", f"{here}/.build/copper.bnr", "--store", store)
    cli("project", "import-dir", src, "--store", store)
    cli("store", "export", *sorted({c["root"] for c in cases}), "--store", store, "-o", bundle)
    with ThreadPoolExecutor(6) as ex: res = list(ex.map(run, [(c, e) for c in cases for e in ("birc", "interp")]))
for ok, msg in res:
    if not ok: print("FAIL", msg)
print(f"{sum(ok for ok, _ in res)}/{len(res)} runs passed ({len(cases)} tests x 2 engines)")
sys.exit(not all(ok for ok, _ in res))
