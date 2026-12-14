#!/usr/bin/env python3
"""S04 V2.2 test runner (item 6 hardening).

Guarantees:
- Every run gets a fresh run_id; each suite runs in a real subprocess with
  S04_RUN_ID / S04_COMMIT_SHA / S04_RESULT_JSON pointing at an isolated
  per-run staging directory that is cleaned before the run. Results from a
  previous run (stale JSON in evidence/ or staging) are never read.
- A suite result is accepted only if: subprocess exit code == 0, the
  result file exists in this run's staging dir, it is valid JSON, its
  run_id and commit_sha match this run, total == len(results) ==
  passed+failed+blocked, per-item PASS/FAIL/BLOCKED counts match the
  summary, and failed == blocked == 0.
- Any failure / timeout / exception / missing or corrupt JSON / mismatch
  makes the overall runner exit non-zero. A suite with exit_code != 0 can
  never contribute a PASS, even if its JSON claims all passed.
- Merged evidence binds run_id, commit_sha (git HEAD at run time, or
  S04_COMMIT_SHA override), per-suite exit codes and counts.

Importable for robustness tests: run_suites() has no side effects beyond
the staging directory it is given.
"""
import hashlib, json, os, pathlib, shutil, subprocess, sys, tempfile, time, uuid

ROOT = pathlib.Path(__file__).parent.parent
SUITES = [
    ("v22_revision", "test_v22_revision.py", "test_results_v22_revision.json"),
    ("run_all_robustness", "test_run_all_robustness.py",
     "test_results_run_all_robustness.json"),
    ("v21_revision_regression", "test_v21_revision_regression.py",
     "test_results_v21_revision.json"),
    ("original_v21_22_regression", "test_original22_regression.py",
     "test_results_original22.json"),
]


def git_head():
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=15)
        sha = out.stdout.strip()
        if out.returncode == 0 and len(sha) == 40:
            return sha
    except Exception:
        pass
    return "unknown"


def validate_suite_result(data, run_id, commit_sha, exit_code):
    """Return list of validation errors (empty = accepted)."""
    errors = []
    if exit_code != 0:
        errors.append(f"subprocess_exit_code_nonzero:{exit_code}")
    if not isinstance(data, dict):
        return errors + ["result_not_a_json_object"]
    if data.get("run_id") != run_id:
        errors.append(f"run_id_mismatch:{data.get('run_id')}!={run_id}")
    if data.get("commit_sha") != commit_sha:
        errors.append(f"commit_sha_mismatch:{data.get('commit_sha')}!={commit_sha}")
    results = data.get("results")
    if not isinstance(results, list):
        return errors + ["results_missing_or_not_a_list"]
    counts = {"PASS": 0, "FAIL": 0, "BLOCKED": 0}
    for item in results:
        r = item.get("result") if isinstance(item, dict) else None
        if r not in counts:
            errors.append(f"invalid_result_value:{r}")
        else:
            counts[r] += 1
    if data.get("total") != len(results):
        errors.append(f"total_mismatch:{data.get('total')}!={len(results)}")
    if data.get("passed") != counts["PASS"]:
        errors.append(f"passed_mismatch:{data.get('passed')}!={counts['PASS']}")
    if data.get("failed") != counts["FAIL"]:
        errors.append(f"failed_mismatch:{data.get('failed')}!={counts['FAIL']}")
    if data.get("blocked") != counts["BLOCKED"]:
        errors.append(f"blocked_mismatch:{data.get('blocked')}!={counts['BLOCKED']}")
    if counts["FAIL"]:
        errors.append(f"suite_has_failed_items:{counts['FAIL']}")
    if counts["BLOCKED"]:
        errors.append(f"suite_has_blocked_items:{counts['BLOCKED']}")
    return errors


def run_suites(suites, staging_dir, run_id, commit_sha, timeout=180, python=None):
    """Run suites [(name, script_path, evidence_name)] in subprocesses.

    staging_dir is wiped/created first: stale result JSON can never be
    mistaken for this run's output. Returns (combined_dict, raw_log, ok).
    """
    staging = pathlib.Path(staging_dir)
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    python = python or sys.executable
    suite_results, raw = [], []
    overall_ok = True
    for name, script, evidence_name in suites:
        result_path = staging / evidence_name
        if result_path.exists():  # belt-and-braces: never read stale JSON
            result_path.unlink()
        env = dict(os.environ, S04_RUN_ID=run_id, S04_COMMIT_SHA=commit_sha,
                   S04_RESULT_JSON=str(result_path),
                   PYTHONDONTWRITEBYTECODE="1")
        started = time.time()
        exit_code, stdout, stderr, error = None, "", "", None
        try:
            proc = subprocess.run([python, str(script)], capture_output=True,
                                  text=True, timeout=timeout, env=env)
            exit_code, stdout, stderr = proc.returncode, proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as e:
            exit_code = "timeout"
            stdout = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
            stderr = (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
            error = f"timeout_after_{timeout}s"
        except Exception as e:  # spawn failure etc.
            exit_code = "exception"
            error = f"{type(e).__name__}: {e}"
        raw.append(f"===== {name}: {python} {script} (exit={exit_code}) =====\n"
                   + stdout + stderr
                   + (f"\n[runner error: {error}]\n" if error else ""))
        data, errors = None, []
        if error:
            errors.append(error)
        if not result_path.exists():
            errors.append("result_json_missing")
        else:
            try:
                data = json.loads(result_path.read_text(encoding="utf-8"))
            except Exception as e:
                errors.append(f"result_json_corrupt:{type(e).__name__}: {e}")
        if data is not None:
            errors += validate_suite_result(
                data, run_id, commit_sha,
                exit_code if isinstance(exit_code, int) else -1)
        elif exit_code != 0:
            errors.append(f"subprocess_exit_code_nonzero:{exit_code}")
        ok = not errors
        overall_ok = overall_ok and ok
        entry = {"suite": name, "script": str(script), "exit_code": exit_code,
                 "run_id": run_id, "commit_sha": commit_sha,
                 "duration_s": round(time.time() - started, 3),
                 "accepted": ok, "validation_errors": errors}
        if isinstance(data, dict):
            entry.update({k: data.get(k) for k in
                          ("total", "passed", "failed", "blocked", "results",
                           "production_stats", "note") if k in data})
        else:
            entry.update({"total": 0, "passed": 0, "failed": 0, "blocked": 0,
                          "results": []})
        suite_results.append(entry)
    combined = {
        "run_id": run_id, "commit_sha": commit_sha,
        "total": sum(s["total"] for s in suite_results),
        "passed": sum(s["passed"] for s in suite_results),
        "failed": sum(s["failed"] for s in suite_results),
        "blocked": sum(s["blocked"] for s in suite_results),
        "all_suites_accepted": overall_ok,
        "suites": suite_results,
    }
    # Cross-check merged counts against per-suite results.
    if combined["total"] != sum(len(s["results"]) for s in suite_results):
        combined["all_suites_accepted"] = False
        overall_ok = False
    return combined, "\n".join(raw), overall_ok


def source_tree_sha256(root=ROOT):
    """Hash of code/docs/tests (excluding evidence), so a pre-commit run and
    a post-commit verification run can be shown to test identical sources."""
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and "evidence" not in path.parts \
                and "__pycache__" not in str(path):
            h.update(str(path.relative_to(root)).encode())
            h.update(path.read_bytes())
    return h.hexdigest()


def main():
    run_id = os.environ.get("S04_RUN_ID") or ("run-" + uuid.uuid4().hex)
    commit_sha = os.environ.get("S04_COMMIT_SHA") or git_head()
    timeout = int(os.environ.get("S04_SUITE_TIMEOUT", "180"))
    evidence_dir = pathlib.Path(os.environ.get("S04_EVIDENCE_DIR") or (ROOT / "evidence"))
    evidence_dir.mkdir(parents=True, exist_ok=True)

    sys.path.insert(0, str(ROOT))
    from resource_registry_v22 import SCHEMA, production_stats
    (ROOT / "schema.sql").write_text(
        "-- S04 V2.2 standalone registry schema (NOT stage-2 schema v7)\n"
        + SCHEMA.strip() + "\n", encoding="utf-8")

    suites = [(name, ROOT / "tests" / script, evidence)
              for name, script, evidence in SUITES]
    with tempfile.TemporaryDirectory(prefix="s04v22-run-") as staging:
        # Plant-proofing: staging starts empty by construction in run_suites.
        combined, raw, ok = run_suites(suites, pathlib.Path(staging) / run_id,
                                       run_id, commit_sha, timeout=timeout)
        # Copy this run's per-suite JSON out of staging (never stale files).
        for name, script, evidence in SUITES:
            src = pathlib.Path(staging) / run_id / evidence
            if src.exists():
                shutil.copyfile(src, evidence_dir / evidence)
    combined["production_stats"] = production_stats()
    combined["source_tree_sha256"] = source_tree_sha256()
    combined["note"] = ("all fixtures test-constructed and labelled; production "
                        "real discovered/authorized/verified/trainable/corpus/"
                        "dialect points = 0; commit_sha is git HEAD at run time")
    (evidence_dir / "test_results.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8")
    (evidence_dir / "test_raw_log.txt").write_text(
        f"run_id={run_id}\ncommit_sha={commit_sha}\n" + raw, encoding="utf-8")
    (evidence_dir / "production_stats.json").write_text(
        json.dumps(production_stats(), ensure_ascii=False, indent=2),
        encoding="utf-8")
    lines = []
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt" \
                and "__pycache__" not in str(path):
            lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
                         f"{path.relative_to(ROOT)}")
    (evidence_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n",
                                                 encoding="utf-8")
    print(json.dumps({"run_id": run_id, "commit_sha": commit_sha,
                      **{k: combined[k] for k in
                         ("total", "passed", "failed", "blocked",
                          "all_suites_accepted")}}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
