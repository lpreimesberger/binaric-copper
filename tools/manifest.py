#!/usr/bin/env python3
"""Regenerate binaric.json from lib/ and test/cases_*.json. Run from the repo root."""
import glob, json, os, re

def params(root):
    """Parameter types of a cell, so i64 and bool arguments become JSON numbers and booleans."""
    for d in ("test", "lib", "demo"):
        if os.path.exists(f"{d}/{root}.sexpr"):
            src = re.sub(r";[^\n]*", "", open(f"{d}/{root}.sexpr").read())
            head = src[src.index("(program"):src.index("->")]
            return re.findall(r"\(%[\w-]+ (\w+)\)", head)
    raise SystemExit(f"no source for test root {root}")

def fix(t):
    conv = {"i64": int, "bool": lambda v: v in (True, "true")}
    t["args"] = [conv.get(k, str)(v) for k, v in zip(params(t["root"]), t.get("args", []), strict=True)]
    for k, f in (("expect_i64", int), ("expect_bool", conv["bool"])):
        if k in t: t[k] = f(t[k])
    return t

# `binaric project test` has a fixed fuel budget. Tests whose name or root is here need more; tools/test.py runs all tests.
HEAVY = set(json.load(open("test/heavy.json")))
libs = sorted(os.path.basename(p)[:-6] for p in glob.glob("lib/*.sexpr"))
# The published API: lib cells documented in the spec. Helpers travel in the bundle without a name.
documented = set(re.findall(r"cu_[a-z0-9_]+", open("COPPER_SPEC.md").read()))
public = [n for n in libs if n in documented and not re.search(r"^cu_(wg|sd|sel|px)_|_slow$", n)]
tests, seen = [], set()
for p in sorted(glob.glob("test/cases_*.json")):
    for t in json.load(open(p)):
        assert t["name"] not in seen, f"duplicate test name {t['name']} in {p}"
        seen.add(t["name"]); tests.append(fix(t))
m = {"schema_version": 1, "name": "binaric-copper", "license": "MIT",
     "copyright": ["Copyright (c) 2026 Creative Artistic Technology Camp"],
     "store": ".binaric",
     "roots": {n: n for n in libs + sorted({t["root"] for t in tests} - set(libs))},
     "targets": {"binaric-copper": {"kind": "bundle", "roots": public, "out": "dist/binaric-copper.bnr"}},
     "tests": [t for t in tests if not {t["name"], t["root"]} & HEAVY]}
json.dump(m, open("binaric.json", "w"), indent=2, ensure_ascii=False); 
os.makedirs(".scratch", exist_ok=True)
json.dump(tests, open(".scratch/tests.json", "w"))
print(len(libs), "cells,", len(public), "public,", len(tests), "tests,", len(tests) - len(m["tests"]), "too heavy for project test")
