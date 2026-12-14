#!/usr/bin/env python3
"""Robustness tests for tests/run_all.py (V2.2 item 6, retained in V2.3): simulated subprocess
failure / timeout / missing / corrupt / stale JSON must make the runner
fail; only exit-0 + fresh, run-bound, count-consistent JSON is accepted."""
import json, os, pathlib, sys, tempfile, textwrap

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from run_all import run_suites, validate_suite_result

RESULTS = []
TD = pathlib.Path(tempfile.mkdtemp(prefix="s04v23-runall-"))
RUN_ID, SHA = "run-robustness-test", "a" * 40


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append({"name": name, "result": "PASS", "detail": str(detail or "")})
        print(f"PASS {name} {detail or ''}")
    except Exception as e:
        RESULTS.append({"name": name, "result": "FAIL",
                        "failure_reason": f"{type(e).__name__}: {e}"})
        print(f"FAIL {name}: {type(e).__name__}: {e}")


def fake_suite(name, body):
    path = TD / (name + ".py")
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return (name, path, name + ".json")


GOOD = '''
    import json, os, pathlib, sys
    out = {"run_id": os.environ["S04_RUN_ID"], "commit_sha": os.environ["S04_COMMIT_SHA"],
           "total": 1, "passed": 1, "failed": 0, "blocked": 0,
           "results": [{"name": "x", "result": "PASS"}]}
    pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
    print("good suite")
'''


def run_one(suite, timeout=30, staging_name=None):
    staging = TD / (staging_name or ("staging-" + suite[0]))
    return run_suites([suite], staging, RUN_ID, SHA, timeout=timeout)


def main():
    def t_good():
        combined, raw, ok = run_one(fake_suite("good", GOOD))
        assert ok and combined["total"] == 1 and combined["passed"] == 1
        assert combined["suites"][0]["exit_code"] == 0
        assert combined["run_id"] == RUN_ID and combined["commit_sha"] == SHA
        return "exit0 + fresh bound JSON accepted"
    check("01_good_suite_accepted", t_good)

    def t_exit_nonzero():
        body = GOOD + "\n    sys.exit(3)\n"
        combined, raw, ok = run_one(fake_suite("exit3", body))
        assert not ok
        assert any("exit_code_nonzero" in e
                   for e in combined["suites"][0]["validation_errors"])
        return "JSON claims PASS but exit=3 -> runner fails, no PASS accepted"
    check("02_subprocess_failure_runner_fails_despite_pass_json", t_exit_nonzero)

    def t_timeout():
        combined, raw, ok = run_one(
            fake_suite("slow", "import time; time.sleep(30)\n"), timeout=1)
        assert not ok
        assert combined["suites"][0]["exit_code"] == "timeout"
        return "timeout -> runner fails"
    check("03_subprocess_timeout_runner_fails", t_timeout)

    def t_missing():
        combined, raw, ok = run_one(fake_suite("nojson", "print('no result')\n"))
        assert not ok
        assert "result_json_missing" in combined["suites"][0]["validation_errors"]
        return "exit0 but JSON missing -> runner fails"
    check("04_missing_result_json_runner_fails", t_missing)

    def t_corrupt():
        body = '''
            import os, pathlib
            pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text("{not json")
        '''
        combined, raw, ok = run_one(fake_suite("corrupt", body))
        assert not ok
        assert any("corrupt" in e for e in combined["suites"][0]["validation_errors"])
        return "corrupt JSON -> runner fails"
    check("05_corrupt_result_json_runner_fails", t_corrupt)

    def t_stale():
        # Plant a perfect stale result in the staging dir before the run;
        # the suite itself writes nothing. Runner must wipe staging and
        # therefore fail on missing JSON instead of reading the stale file.
        staging = TD / "staging-stale"
        staging.mkdir(parents=True, exist_ok=True)
        stale = {"run_id": RUN_ID, "commit_sha": SHA, "total": 1, "passed": 1,
                 "failed": 0, "blocked": 0,
                 "results": [{"name": "stale", "result": "PASS"}]}
        (staging / "stale.json").write_text(json.dumps(stale))
        suite = fake_suite("stale", "print('writes nothing')\n")
        combined, raw, ok = run_suites([suite], staging, RUN_ID, SHA, timeout=30)
        assert not ok, combined
        assert "result_json_missing" in combined["suites"][0]["validation_errors"]
        return "stale JSON in staging wiped, not misread"
    check("06_stale_json_not_misread", t_stale)

    def t_mismatch():
        body = '''
            import json, os, pathlib
            out = {"run_id": "old-run", "commit_sha": "b" * 40, "total": 1,
                   "passed": 1, "failed": 0, "blocked": 0,
                   "results": [{"name": "x", "result": "PASS"}]}
            pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
        '''
        combined, raw, ok = run_one(fake_suite("mismatch", body))
        assert not ok
        errs = combined["suites"][0]["validation_errors"]
        assert any("run_id_mismatch" in e for e in errs)
        assert any("commit_sha_mismatch" in e for e in errs)
        return f"run/commit mismatch rejected: {errs}"
    check("07_run_id_and_commit_sha_mismatch_rejected", t_mismatch)

    def t_counts():
        body = '''
            import json, os, pathlib
            out = {"run_id": os.environ["S04_RUN_ID"],
                   "commit_sha": os.environ["S04_COMMIT_SHA"], "total": 5,
                   "passed": 5, "failed": 0, "blocked": 0,
                   "results": [{"name": "x", "result": "FAIL"}]}
            pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
        '''
        combined, raw, ok = run_one(fake_suite("counts", body))
        assert not ok
        errs = combined["suites"][0]["validation_errors"]
        assert any("total_mismatch" in e for e in errs)
        assert any("failed_items" in e for e in errs)
        # direct validator: BLOCKED never counts as pass
        errs2 = validate_suite_result(
            {"run_id": RUN_ID, "commit_sha": SHA, "total": 1, "passed": 0,
             "failed": 0, "blocked": 1,
             "results": [{"name": "x", "result": "BLOCKED"}]}, RUN_ID, SHA, 0)
        assert any("blocked" in e for e in errs2)
        return "count mismatch + FAIL/BLOCKED items rejected"
    check("08_count_mismatch_fail_blocked_rejected", t_counts)

    def t_spawn():
        suite = ("ghost", TD / "does-not-exist.py", "ghost.json")
        combined, raw, ok = run_one(suite)
        assert not ok and combined["suites"][0]["exit_code"] != 0
        return "missing script / spawn failure -> runner fails"
    check("09_spawn_failure_runner_fails", t_spawn)

    out = {"suite": "run_all_robustness", "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS,
           "note": "simulated subprocess failures only; no real data"}
    print(json.dumps({k: out[k] for k in ("total", "passed", "failed", "blocked")}))
    return out


if __name__ == "__main__":
    result = main()
    result["run_id"] = os.environ.get("S04_RUN_ID", "standalone")
    result["commit_sha"] = os.environ.get("S04_COMMIT_SHA", "standalone")
    out_path = os.environ.get("S04_RESULT_JSON")
    if out_path:
        pathlib.Path(out_path).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1 if result["failed"] or result["blocked"] else 0)
