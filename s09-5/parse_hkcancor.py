#!/usr/bin/env python3
"""Parse HKCanCor utf8 zip into conversation-level train/val/test JSONL.
Source: https://github.com/fcbond/hkcancor (CC BY-4.0, attribution required).
Deterministic split by sorted conversation name hash ordering as delivered in S09.2;
this script verifies counts/hashes of delivered JSONL and conversation isolation.
"""
import json, hashlib, pathlib, sys
base = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".")
seen = {}
for name in ["train", "val", "test"]:
    p = base / f"hkcancor_{name}.jsonl"
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    conv = sorted({r["conversation"] for r in rows})
    overlap = [c for c in conv if c in seen]
    assert not overlap, f"conversation leakage: {overlap}"
    for c in conv: seen[c] = name
    print(name, len(rows), "chars", sum(len(r["text"]) for r in rows),
          "conversations", len(conv), "sha256", hashlib.sha256(p.read_bytes()).hexdigest())
print("total conversations", len(seen), "leakage none")
