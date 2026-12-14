#!/usr/bin/env python3
"""Run both suites in real subprocesses, keep the raw log, and emit one
combined evidence JSON with per-item results (PASS/FAIL/BLOCKED separate;
BLOCKED never counts as PASS)."""
import hashlib, json, pathlib, subprocess, sys

ROOT = pathlib.Path(__file__).parent.parent
EV = ROOT / "evidence"
EV.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT))
from resource_registry_v21r import SCHEMA, production_stats  # noqa: E402

(ROOT / "schema.sql").write_text(
    "-- S04 V2.1 revision standalone registry schema (NOT stage-2 schema v7)\n"
    + SCHEMA.strip() + "\n", encoding="utf-8")

suites, raw = [], []
for name, script, evidence in [
        ("v21_revision", "test_v21_revision.py", "test_results_v21_revision.json"),
        ("original_v21_22_regression", "test_original22_regression.py",
         "test_results_original22.json")]:
    proc = subprocess.run([sys.executable, str(ROOT / "tests" / script)],
                          capture_output=True, text=True)
    raw.append(f"===== {name}: python3 tests/{script} (exit={proc.returncode}) =====\n"
               + proc.stdout + proc.stderr)
    data = json.loads((EV / evidence).read_text(encoding="utf-8"))
    data["suite"] = name
    data["exit_code"] = proc.returncode
    suites.append(data)

combined = {
    "total": sum(s["total"] for s in suites),
    "passed": sum(s["passed"] for s in suites),
    "failed": sum(s["failed"] for s in suites),
    "blocked": sum(s["blocked"] for s in suites),
    "suites": suites,
    "production_stats": production_stats(),
    "note": "all fixtures test-constructed; production real discovered/authorized/"
            "verified/trainable/corpus/dialect points = 0",
}
(EV / "test_results.json").write_text(json.dumps(combined, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
(EV / "test_raw_log.txt").write_text("\n".join(raw), encoding="utf-8")
(EV / "production_stats.json").write_text(
    json.dumps(production_stats(), ensure_ascii=False, indent=2), encoding="utf-8")

lines = []
for path in sorted(ROOT.rglob("*")):
    if path.is_file() and path.name != "SHA256SUMS.txt" and "__pycache__" not in str(path):
        lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
                     f"{path.relative_to(ROOT)}")
(EV / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(json.dumps({k: combined[k] for k in ("total", "passed", "failed", "blocked")}))
sys.exit(1 if combined["failed"] else 0)
