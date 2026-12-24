#!/usr/bin/env python3
# Copyright (c) 2026 Creative Artistic Technology Camp
# SPDX-License-Identifier: MIT
"""Build the store browser's data cells and its bundle.

usage: build.py [--copper <bundle or repo>] [store dir or project dir]...

Indexes each input store (a project directory with .binaric, or a store
directory) and writes the library tables as data cells under .build/data.
Then makes a fresh store in .build/store, imports Copper and the data, and
exports .build/store_browser.bnr when app/store_browser.sexpr exists.
Standard library only. Deletes nothing outside this script's .build/.
"""

import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
BUILD = os.path.join(HERE, ".build")
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
EFFECT_NAMES = ["io", "kv", "secret", "clock", "http", "fs", "net", "crypto",
                "hw", "raw", "sched", "proc", "env", "ui"]
MAX_CELLS = 65534          # u16 indexes; 0xFFFF is the unnamed marker
NONAME = 0xFFFF
HEADER = ["; Copyright (c) 2026 Creative Artistic Technology Camp",
          "; SPDX-License-Identifier: MIT"]


class Fail(Exception):
    pass


def binaric(args, what):
    """Run the binaric CLI and return stdout; raise Fail with context on error."""
    try:
        p = subprocess.run(["binaric"] + args, capture_output=True, text=True,
                           timeout=600)
    except FileNotFoundError:
        raise Fail("binaric not found on PATH")
    if p.returncode != 0:
        msg = (p.stderr or p.stdout).strip().splitlines()
        raise Fail(f"{what}: binaric {' '.join(args[:2])} exited {p.returncode}: "
                   f"{msg[-1] if msg else '(no output)'}")
    return p.stdout


def binaric_json(args, what):
    out = binaric(args, what)
    try:
        return json.loads(out)
    except ValueError as e:
        raise Fail(f"{what}: binaric {' '.join(args[:2])} did not print JSON: {e}")


# ---------------------------------------------------------------- sexpr reading

def tokenize(text):
    """Tokens: '(' ')' '[' ']', atoms (str), string literals (('"', raw))."""
    toks = []
    i, n = 0, len(text)
    delim = set("()[]; \t\r\n\"")
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == ";":
            while i < n and text[i] != "\n":
                i += 1
        elif c in "()[]":
            toks.append(c)
            i += 1
        elif c == '"' or (c == "#" and text.startswith('#x"', i)):
            start = i + (3 if c == "#" else 1)
            j = start
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            if j >= n:
                raise Fail("unterminated string literal in sexpr")
            raw = text[start:j]
            toks.append(("\"", raw) if c == '"' else "#x\"" + raw + "\"")
            i = j + 1
        else:
            j = i
            while j < n and text[j] not in delim:
                j += 1
            toks.append(text[i:j])
            i = j
    return toks


def parse(toks):
    """Return the list of top-level expressions."""
    stack = [[]]
    for t in toks:
        if t in ("(", "["):
            stack.append([])
        elif t in (")", "]"):
            if len(stack) == 1:
                raise Fail("unbalanced parentheses in sexpr")
            done = stack.pop()
            stack[-1].append(done)
        else:
            stack[-1].append(t)
    if len(stack) != 1:
        raise Fail("unbalanced parentheses in sexpr")
    return stack[0]


def type_str(x):
    if isinstance(x, list):
        return "(" + " ".join(type_str(y) for y in x) + ")"
    if isinstance(x, tuple):
        return '"' + x[1] + '"'
    return x


def count_bindings(x):
    """Count lists whose head is a %var: the (%x ...) bindings in a body."""
    n = 0
    todo = [x]
    while todo:
        cur = todo.pop()
        if isinstance(cur, list):
            if cur and isinstance(cur[0], str) and cur[0].startswith("%"):
                n += 1
            todo.extend(cur)
    return n


def signature(sexpr, name):
    """Return (args, results, nodes) from the program form of a cell."""
    try:
        top = parse(tokenize(sexpr))
    except Fail as e:
        raise Fail(f"cell {name}: {e}")
    if not top or not isinstance(top[0], list) or not top[0] or top[0][0] != "program":
        raise Fail(f"cell {name}: sexpr is not a (program ...) form")
    prog = top[0]
    if len(prog) < 5 or prog[3] != "->" or not isinstance(prog[2], list) \
            or not isinstance(prog[4], list):
        raise Fail(f"cell {name}: malformed program signature")
    args = []
    for p in prog[2]:
        if not (isinstance(p, list) and len(p) == 2 and isinstance(p[0], str)
                and p[0].startswith("%")):
            raise Fail(f"cell {name}: unexpected parameter {type_str(p)}")
        args.append(type_str(p[1]))
    results = [type_str(r) for r in prog[4]]
    return args, results, count_bindings(prog[5:])


def effect_names(bits):
    out = []
    for b in range(64):
        if bits >> b & 1:
            out.append(EFFECT_NAMES[b] if b < len(EFFECT_NAMES) else f"bit{b}")
    return out


# ---------------------------------------------------------------- inputs

def resolve_input(path):
    """Return (library name, store dir) for a project dir or a store dir."""
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise Fail(f"input is not a directory: {path}")
    base = os.path.basename(path.rstrip("/"))
    name = base[len("binaric-"):] if base.startswith("binaric-") else base
    if not name or "\n" in name or "\r" in name:
        raise Fail(f"unusable library name from {path}")
    if os.path.isdir(os.path.join(path, ".binaric")):
        store = os.path.join(path, ".binaric")
    elif os.path.isfile(os.path.join(path, "manifest.json")) or not os.listdir(path):
        store = path  # a store, or an empty directory (an empty store)
    else:
        raise Fail(f"{path} is neither a project (.binaric) nor a store directory")
    return name, store


def copper_bundle(arg):
    """Return the .bnr to import: a bundle as given, or a bundle exported from a repo."""
    arg = os.path.abspath(arg)
    if os.path.isfile(arg) and arg.endswith(".bnr"):
        return arg
    if not os.path.isdir(arg):
        raise Fail(f"--copper is neither a .bnr nor a directory: {arg}")
    store = os.path.join(arg, ".binaric")
    try:
        with open(os.path.join(arg, "binaric.json"), encoding="utf-8") as f:
            names = json.load(f)["targets"]["binaric-copper"]["roots"]
    except (OSError, ValueError, KeyError) as e:
        raise Fail(f"no binaric-copper target in {arg}/binaric.json: {e!r}")
    out = os.path.join(BUILD, "copper.bnr")
    binaric(["store", "export", *names, "--store", store, "-o", out],
            f"copper export from {store}")
    return out


# ---------------------------------------------------------------- reading libraries

def read_library(name, store):
    """Return the cells of one store: dicts with name, hash, args, results, effects, nodes, deps."""
    lst = binaric_json(["store", "list", "--store", store], f"store {store}")
    names = lst.get("names") if isinstance(lst, dict) else None
    if not isinstance(names, dict):
        raise Fail(f"store {store}: store list has no \"names\" object")
    for cell, h in names.items():
        if not isinstance(h, str) or not cell or "\n" in cell or "\r" in cell:
            raise Fail(f"store {store}: cell {cell!r} has an unusable name or hash")
    hashes = sorted(set(names.values()))

    def show(h):
        d = binaric_json(["store", "show", h, "--store", store],
                         f"store {store} hash {h[:12]}")
        for key in ("hash", "effects", "deps", "sexpr"):
            if key not in d:
                raise Fail(f"store {store}: store show {h[:12]} lacks field {key!r}")
        if d["hash"] != h:
            raise Fail(f"store {store}: store show returned hash {d['hash'][:12]} for {h[:12]}")
        return d

    with ThreadPoolExecutor(max_workers=8) as ex:
        shows = dict(zip(hashes, ex.map(show, hashes)))

    cells = []
    for cell in sorted(names, key=lambda s: s.encode("utf-8")):
        h = names[cell]
        d = shows[h]
        if not isinstance(d["effects"], int) or not isinstance(d["deps"], list):
            raise Fail(f"store {store}: cell {cell}: bad effects or deps field")
        args, results, nodes = signature(d["sexpr"], f"{store} cell {cell}")
        cells.append({"name": cell, "hash": h, "args": args, "results": results,
                      "effects": d["effects"], "nodes": nodes,
                      "deps": list(d["deps"])})
    return cells


# ---------------------------------------------------------------- encoding

def encode_library(lib, cells):
    n = len(cells)
    if n > MAX_CELLS:
        raise Fail(f"library {lib}: {n} cells exceeds {MAX_CELLS}")
    first_of_hash = {}
    for i, c in enumerate(cells):
        first_of_hash.setdefault(c["hash"], i)
    calls = []
    used = [[] for _ in range(n)]
    for i, c in enumerate(cells):
        cl = set()
        for dh in c["deps"]:
            j = first_of_hash.get(dh, NONAME)
            cl.add(j)
            if j != NONAME:
                used[j].append(i)
        calls.append(sorted(cl))
    names_b = "\n".join(c["name"] for c in cells).encode("utf-8")

    text = bytearray()
    edges = []
    recs = []
    for i, c in enumerate(cells):
        line = "\n".join([
            " ".join(c["args"]) or "none",
            " ".join(c["results"]) or "none",
            " ".join(effect_names(c["effects"])) or "pure",
            c["hash"][:12]])
        tb = line.encode("utf-8")
        t_off, t_len = len(text), len(tb)
        text += tb
        c_off = len(edges)
        edges.extend(calls[i])
        c_n = len(calls[i])
        u_list = sorted(set(used[i]))
        u_off = len(edges)
        edges.extend(u_list)
        u_n = len(u_list)
        recs.append((t_off, t_len, c_off, c_n, u_off, u_n, c["nodes"], c["effects"]))
    recs_b = b"".join(struct.pack("<8i", *r) for r in recs)
    edges_b = struct.pack(f"<{len(edges)}H", *edges)
    used_n = [r[5] for r in recs]
    nodes = [r[6] for r in recs]
    p1 = sorted(range(n), key=lambda i: (-used_n[i], i))
    p2 = sorted(range(n), key=lambda i: (-nodes[i], i))
    orders_b = struct.pack(f"<{2 * n}H", *(p1 + p2))
    return {"names": names_b, "recs": recs_b, "edges": edges_b,
            "text": bytes(text), "orders": orders_b, "n": n,
            "edge_count": len(edges)}


def hexlit(b):
    return f'(const bytes #x"{b.hex()}")'


def write_sexpr(path, comment, body_lines):
    lines = HEADER + [comment] + body_lines
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def sanitize(text):
    return "".join(ch if ch.isprintable() else "?" for ch in text)


class Gen:
    def __init__(self):
        self.count = 0

    def vars(self, k, prefix):
        out = []
        for _ in range(k):
            self.count += 1
            out.append(f"%{prefix}{self.count}")
        return out


def empties_region(g, ind):
    vs = g.vars(5, "e")
    lines = [f'{ind}(%{v[1:]} (const bytes #x""))' for v in vs]
    lines.append(f"{ind}(results {' '.join(vs)})")
    return lines


def dispatch_tree(g, lo, hi, ind):
    """Region lines that yield the five values of library k in [lo, hi)."""
    if hi - lo == 1:
        vs = g.vars(5, "c")
        return [f"{ind}(({' '.join(vs)}) (call @sb_lib_{lo}))",
                f"{ind}(results {' '.join(vs)})"]
    mid = (lo + hi) // 2
    vs = g.vars(5, "d")
    inner = ind + "    "
    lines = [f"{ind}(({' '.join(vs)})",
             f"{ind}  (if (prim lt %k {mid})",
             f"{inner}(then"]
    lines += dispatch_tree(g, lo, mid, inner + "  ")
    lines += [f"{inner})",
              f"{inner}(else"]
    lines += dispatch_tree(g, mid, hi, inner + "  ")
    lines += [f"{inner})))",
              f"{ind}(results {' '.join(vs)})"]
    return lines


def sb_lib_source(n):
    """sb_lib: pick library k with nested if; out of range gives five empty values."""
    g = Gen()
    body = ["(program [] ((%k i64)) -> (bytes bytes bytes bytes bytes)"]
    if n == 0:
        body += empties_region(g, "  ")
    else:
        top = g.vars(5, "r")
        body.append(f"  (({' '.join(top)}) (if (prim lt_u %k {n})")
        body.append("    (then")
        body += dispatch_tree(g, 0, n, "      ")
        body.append("    )")
        body.append("    (else")
        body += empties_region(g, "      ")
        body.append("    )))")
        body.append(f"  (results {' '.join(top)})")
    body[-1] += ")"
    # the program's closing paren goes on the final result line
    return body


def write_data(data_dir, libs, encoded):
    names = [lib for lib, _ in libs]
    lib_lines = [l.encode("utf-8") for l in names]
    libs_bytes = b"\n".join(lib_lines)
    write_sexpr(os.path.join(data_dir, "sb_libs.sexpr"),
                "; store browser: library names, one per line, sorted",
                ["(program [] () -> (bytes)",
                 f"  (%v {hexlit(libs_bytes)})",
                 "  (results %v))"])
    for k, (lib, _) in enumerate(libs):
        e = encoded[k]
        write_sexpr(os.path.join(data_dir, f"sb_lib_{k}.sexpr"),
                    f"; store browser: library {k} ({sanitize(lib)}) tables",
                    ["(program [] () -> (bytes bytes bytes bytes bytes)",
                     f"  (%names {hexlit(e['names'])})",
                     f"  (%recs {hexlit(e['recs'])})",
                     f"  (%edges {hexlit(e['edges'])})",
                     f"  (%text {hexlit(e['text'])})",
                     f"  (%orders {hexlit(e['orders'])})",
                     "  (results %names %recs %edges %text %orders))"])
    write_sexpr(os.path.join(data_dir, "sb_lib.sexpr"),
                f"; store browser: dispatch to library k ({len(libs)} libraries)",
                sb_lib_source(len(libs)))


# ---------------------------------------------------------------- main

def remove_build():
    real = os.path.realpath(BUILD)
    if os.path.dirname(real) != os.path.realpath(HERE) or os.path.basename(real) != ".build":
        raise Fail(f"refusing to remove {real}")
    if os.path.lexists(BUILD):
        shutil.rmtree(BUILD)


def main(argv):
    ap = argparse.ArgumentParser(description="Build the store browser data and bundle.")
    ap.add_argument("--copper", default=REPO,
                    help="Copper bundle (.bnr) or Copper repo (default: %(default)s)")
    ap.add_argument("inputs", nargs="*",
                    help="project directories or store directories (default: Copper's repo)")
    a = ap.parse_args(argv)
    t0 = time.monotonic()
    inputs = a.inputs or [REPO]

    seen = {}
    libs = []
    for p in inputs:
        name, store = resolve_input(p)
        if name in seen:
            raise Fail(f"two inputs named {name!r}: {seen[name]} and {p}")
        seen[name] = p
        libs.append((name, store))
    libs.sort(key=lambda x: x[0].encode("utf-8"))

    remove_build()
    data_dir = os.path.join(BUILD, "data")
    os.makedirs(data_dir)
    copper = copper_bundle(a.copper)

    t_read = time.monotonic()
    encoded = []
    for name, store in libs:
        cells = read_library(name, store)
        encoded.append(encode_library(name, cells))
    read_secs = time.monotonic() - t_read

    write_data(data_dir, libs, encoded)

    store_dir = os.path.join(BUILD, "store")
    os.makedirs(store_dir)
    binaric(["store", "import", copper, "--store", store_dir],
            "import copper bundle")
    binaric(["project", "import-dir", data_dir, "--store", store_dir],
            "import data cells")
    app_dir = os.path.join(HERE, "app")
    if os.path.isdir(app_dir):
        binaric(["project", "import-dir", app_dir, "--store", store_dir],
                "import app cells")
    bnr = None
    if os.path.isfile(os.path.join(app_dir, "store_browser.sexpr")):
        bnr = os.path.join(BUILD, "store_browser.bnr")
        binaric(["store", "export", "store_browser", "--store", store_dir, "-o", bnr],
                "export store_browser")

    total = 0
    for (name, _), e in zip(libs, encoded):
        size = sum(len(e[k]) for k in ("names", "recs", "edges", "text", "orders"))
        total += size
        print(f"{name}: {e['n']} cells, {e['edge_count']} edges, {size} bytes")
    print(f"total: {len(libs)} libraries, {total} data bytes, "
          f"read {read_secs:.1f}s, all {time.monotonic() - t0:.1f}s")
    if bnr:
        # Only the binaric-ui host grants a window; `binaric run` would refuse this bundle.
        print(f"run: binaric-ui run {bnr} --root store_browser --width 1280 --height 720")
    else:
        print("no app/store_browser.sexpr yet: nothing to run")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Fail as e:
        print(f"build.py: {e}", file=sys.stderr)
        sys.exit(1)
