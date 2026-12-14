#!/usr/bin/env python3
"""Download three CC-BY-4.0 CLDF lexical sources and build clean JSONL.

Repo-relative: run from repo root:
    python3 s09-9-1/scripts/download_and_clean.py

S09.9.2 strong validation: a local raw file is reused ONLY if its SHA256
matches the pinned expectation in expected.py. On mismatch (corrupt or
stale local copy) the file is re-downloaded and re-checked; if the fresh
download still does not match the pinned hash, this script fails hard
(non-zero exit) instead of silently reusing bad data.
"""
import csv
import hashlib
import json
import pathlib
import sys
import urllib.request
import collections

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from expected import SOURCES, FILES, EXPECTED, EXPECTED_TOTAL

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "s09-9-1"


def sha(b):
    return hashlib.sha256(b).hexdigest()


def fetch_verified(name, repo, br, f, out):
    """Return bytes whose SHA256 equals the pinned expectation, or raise."""
    want = EXPECTED[name]["files"][out.name]["sha256"]
    if out.exists():
        data = out.read_bytes()
        if sha(data) == want:
            print(f"reuse verified {name}/{out.name} sha256 ok")
            return data
        print(f"MISMATCH local {name}/{out.name}: sha256={sha(data)} != pinned {want}; re-downloading")
    url = f"https://raw.githubusercontent.com/{repo}/{br}/{f}"
    data = urllib.request.urlopen(url, timeout=60).read()
    assert sha(data) == want, (
        f"downloaded {name}/{out.name} from {url} sha256={sha(data)} "
        f"!= pinned {want}; upstream may have changed, refusing to proceed"
    )
    out.write_bytes(data)
    print(f"downloaded verified {name}/{out.name} sha256 ok")
    return data


def main():
    manifest = {}
    for name, (repo, br) in SOURCES.items():
        d = BASE / "raw" / name
        d.mkdir(parents=True, exist_ok=True)
        entry = {"repo": repo, "branch": br, "license": "CC-BY-4.0",
                 "download_date": "2026-12-14", "files": {}}
        for f in FILES:
            out = d / pathlib.Path(f).name
            url = f"https://raw.githubusercontent.com/{repo}/{br}/{f}"
            data = fetch_verified(name, repo, br, f, out)
            assert len(data) == EXPECTED[name]["files"][out.name]["bytes"], (name, out.name, len(data))
            entry["files"][out.name] = {"url": url, "bytes": len(data), "sha256": sha(data)}
        langs = {r["ID"]: r for r in csv.DictReader(open(d / "languages.csv", encoding="utf-8-sig", newline=""))}
        params = {r["ID"]: r for r in csv.DictReader(open(d / "parameters.csv", encoding="utf-8-sig", newline=""))}
        rows = list(csv.DictReader(open(d / "forms.csv", encoding="utf-8-sig", newline="")))
        assert len(rows) == EXPECTED[name]["rows"], (name, len(rows))
        cnt = collections.Counter(r["Language_ID"] for r in rows)
        entry["forms_rows"] = len(rows)
        entry["languages"] = {k: {"name": langs.get(k, {}).get("Name", k), "count": v}
                              for k, v in sorted(cnt.items())}
        clean = BASE / "clean" / f"{name}.jsonl"
        clean.parent.mkdir(parents=True, exist_ok=True)
        with open(clean, "w", encoding="utf-8") as fh:
            for r in rows:
                rec = {"source": name, "repo": repo, "license": "CC-BY-4.0",
                       "record_type": "lexical_word_level",
                       "language_id": r.get("Language_ID"),
                       "language_name": langs.get(r.get("Language_ID"), {}).get("Name"),
                       "parameter_id": r.get("Parameter_ID"),
                       "concept": params.get(r.get("Parameter_ID"), {}).get("Name"),
                       "form": r.get("Form"), "value": r.get("Value"),
                       "segments": r.get("Segments"), "comment": r.get("Comment"),
                       "source_ref": r.get("Source"), "original_id": r.get("ID")}
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        data = clean.read_bytes()
        assert sha(data) == EXPECTED[name]["clean_sha256"], (name, "clean sha256", sha(data))
        assert len(data) == EXPECTED[name]["clean_bytes"], (name, "clean bytes", len(data))
        entry["clean_file"] = {"path": f"s09-9-1/clean/{name}.jsonl", "rows": len(rows),
                               "bytes": len(data), "sha256": sha(data)}
        manifest[name] = entry
        print(name, len(rows), len(cnt), entry["clean_file"]["sha256"])
    (BASE / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    total = sum(e["forms_rows"] for e in manifest.values())
    assert total == EXPECTED_TOTAL, total
    print("OK total", total)


if __name__ == "__main__":
    main()
