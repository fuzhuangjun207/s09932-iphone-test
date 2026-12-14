#!/usr/bin/env python3
"""S09.6 independent validation: reads repo-relative ../s09-5/data/*.jsonl"""
import json, hashlib, pathlib, collections, sys
ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT.parent / "s09-5" / "data"
EXPECTED = {
 "train": dict(lines=8394, bytes=1705511, chars=165881, convs=46, sha256="9c8640af80dfcc22c1f75f45b6668c799d0cd93ab0df79930e1d3cb3fc81c364"),
 "val":   dict(lines=1117, bytes=220291,  chars=19868,  convs=6,  sha256="43dd05812395c31f8b99f1e48aac67556d07ef879e2e5b3a0edd2f193d859ca9"),
 "test":  dict(lines=1290, bytes=259700,  chars=25143,  convs=6,  sha256="72c04ec6f93edbb34ad7f33353d40e4626392355d45bf746f83fa22609e618ce"),
}
FIELDS = ["text","source","license","region","dialect","conversation"]
result = {"data_dir": "s09-5/data (repo-relative)", "splits": {}, "checks": {}}
texts, convs = {}, {}
ok = True
for split, exp in EXPECTED.items():
    p = DATA / f"hkcancor_{split}.jsonl"
    raw = p.read_bytes()
    sha = hashlib.sha256(raw).hexdigest()
    rows, errors = [], []
    for i, line in enumerate(raw.decode("utf-8").splitlines(), 1):
        try: r = json.loads(line)
        except Exception as e: errors.append(f"line{i}: json {e}"); continue
        for f in FIELDS:
            if f not in r or r[f] in ("", None): errors.append(f"line{i}: missing/empty {f}")
        if r.get("source")!="HKCanCor": errors.append(f"line{i}: source={r.get('source')}")
        if r.get("license")!="CC BY-4.0": errors.append(f"line{i}: license={r.get('license')}")
        if r.get("region")!="Hong Kong": errors.append(f"line{i}: region={r.get('region')}")
        if "Cantonese" not in str(r.get("dialect","")): errors.append(f"line{i}: dialect={r.get('dialect')}")
        rows.append(r)
    chars = sum(len(r["text"]) for r in rows)
    cs = sorted(set(r["conversation"] for r in rows))
    texts[split] = [r["text"] for r in rows]; convs[split] = set(cs)
    got = dict(lines=len(rows), bytes=len(raw), chars=chars, convs=len(cs), sha256=sha)
    match = all(got[k]==exp[k] for k in exp)
    ok &= match and not errors
    result["splits"][split] = dict(**got, conversations=cs, errors=errors[:20], error_count=len(errors),
        unique_texts=len(set(texts[split])), matches_s09_5_report=match)
    print(split, got, "errors", len(errors), "match_report", match)
for a,b in [("train","val"),("train","test"),("val","test")]:
    inter = sorted(convs[a] & convs[b])
    dup = sorted(set(texts[a]) & set(texts[b]))
    result["checks"][f"{a}_{b}"] = dict(conversation_overlap=inter, shared_unique_texts=len(dup),
        shared_examples=dup[:10], shared_max_len=max((len(x) for x in dup), default=0))
    print(a,b,"conv_overlap",inter,"shared_unique_texts",len(dup))
train_chars = set("".join(texts["train"]))
for s in ("val","test"):
    unk = collections.Counter(c for t in texts[s] for c in t if c not in train_chars)
    result["checks"][f"{s}_unknown_chars"] = dict(distinct=len(unk), occurrences=sum(unk.values()),
        top=unk.most_common(10), handling="mapped to id 0 (<unk>/pad) in train script")
    print(s,"unknown distinct",len(unk),"occurrences",sum(unk.values()))
result["all_match_s09_5_report"] = bool(ok)
out = ROOT / "validation_result.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
print("WROTE", out.name, "ALL_MATCH", ok)
sys.exit(0 if ok else 1)
