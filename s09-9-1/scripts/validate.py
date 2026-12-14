#!/usr/bin/env python3
"""S09.9.2 strong validation for the three CLDF lexical sources.

Hard assertions only: any missing file, hash mismatch, count mismatch,
empty required field, duplicate-key drift or variant-reading loss exits
non-zero. Run from repo root: python3 s09-9-1/scripts/validate.py
"""
import collections
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from expected import (SOURCES, EXPECTED, EXPECTED_TOTAL, EXPECTED_EXACT_DUP_KEYS,
                      EXPECTED_VARIANT_KEYS, EXPECTED_LANGUAGES)

ROOT = pathlib.Path(__file__).resolve().parents[2]
BASE = ROOT / "s09-9-1"
REQUIRED = ["source", "repo", "license", "record_type", "language_id",
            "language_name", "parameter_id", "concept", "form", "original_id"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    assert set(manifest) == set(SOURCES), sorted(manifest)
    attribution = (BASE / "ATTRIBUTION.md").read_text(encoding="utf-8")
    total = 0
    all_keys = []
    for name, (repo, br) in SOURCES.items():
        exp = EXPECTED[name]
        man = manifest[name]
        # manifest <-> pinned expectations <-> attribution correspondence
        assert man["repo"] == repo and man["branch"] == br, (name, man["repo"], man["branch"])
        assert man["license"] == "CC-BY-4.0", (name, man["license"])
        assert man["forms_rows"] == exp["rows"], (name, man["forms_rows"])
        assert repo in attribution and "CC BY 4.0" in attribution, (name, "ATTRIBUTION.md")
        assert set(man["files"]) == set(exp["files"]), (name, sorted(man["files"]))
        for fname, fexp in exp["files"].items():
            p = BASE / "raw" / name / fname
            assert p.exists(), p
            assert p.stat().st_size == fexp["bytes"], (name, fname, p.stat().st_size)
            assert sha(p) == fexp["sha256"], (name, fname, sha(p))
            mf = man["files"][fname]
            assert mf["bytes"] == fexp["bytes"] and mf["sha256"] == fexp["sha256"], (name, fname, "manifest")
            assert mf["url"].endswith("/" + fname) and repo in mf["url"], (name, fname, mf["url"])
        # LICENSE / README / metadata content correspondence
        lic = (BASE / "raw" / name / "LICENSE").read_text(encoding="utf-8", errors="replace")
        assert "Creative Commons" in lic and "Attribution 4.0" in lic, (name, "LICENSE content")
        readme = (BASE / "raw" / name / "README.md").read_text(encoding="utf-8", errors="replace")
        assert "CC-BY-4.0" in readme or "CC BY 4.0" in readme, (name, "README license")
        meta = json.loads((BASE / "raw" / name / "metadata.json").read_text(encoding="utf-8"))
        assert meta.get("license") == "CC-BY-4.0", (name, "metadata license", meta.get("license"))
        # clean JSONL: pinned hash/bytes/rows are hard assertions (S09.9.2)
        clean = BASE / "clean" / f"{name}.jsonl"
        assert clean.exists(), clean
        assert clean.stat().st_size == exp["clean_bytes"], (name, "clean bytes", clean.stat().st_size)
        assert sha(clean) == exp["clean_sha256"], (name, "clean sha256", sha(clean))
        assert man["clean_file"]["sha256"] == exp["clean_sha256"], (name, "manifest clean sha")
        assert man["clean_file"]["bytes"] == exp["clean_bytes"], (name, "manifest clean bytes")
        assert man["clean_file"]["rows"] == exp["rows"], (name, "manifest clean rows")
        lines = clean.read_text(encoding="utf-8").splitlines()
        assert len(lines) == exp["rows"], (name, len(lines))
        per_lang = collections.Counter()
        variants = collections.defaultdict(set)
        for i, line in enumerate(lines, 1):
            r = json.loads(line)
            for field in REQUIRED:
                assert r.get(field) not in (None, ""), (name, i, field)
            assert r["source"] == name and r["repo"] == repo, (name, i)
            assert r["license"] == "CC-BY-4.0", (name, i)
            assert r["record_type"] == "lexical_word_level", (name, i)
            per_lang[r["language_id"]] += 1
            variants[(r["language_id"], r["parameter_id"])].add((r["form"], r["segments"]))
            all_keys.append((r["language_id"], r["parameter_id"], r["form"], r["segments"]))
        assert len(per_lang) == EXPECTED_LANGUAGES[name], (name, len(per_lang))
        assert set(man["languages"]) == set(per_lang), (name, "manifest languages")
        for lang, count in per_lang.items():
            assert man["languages"][lang]["count"] == count, (name, lang, count)
        multi = sum(1 for v in variants.values() if len(v) > 1)
        assert multi == EXPECTED_VARIANT_KEYS[name], (name, "variant keys", multi)
        total += exp["rows"]
        print(name, "PASS", exp["rows"], "languages", len(per_lang), "variant_keys", multi,
              "clean_sha256", exp["clean_sha256"])
    assert total == EXPECTED_TOTAL, total
    dup = len(all_keys) - len(set(all_keys))
    assert dup == EXPECTED_EXACT_DUP_KEYS, ("exact duplicate keys", dup)
    print("total", total, "exact_cross_source_duplicate_keys", dup)
    print("VALIDATION PASS")


if __name__ == "__main__":
    main()
