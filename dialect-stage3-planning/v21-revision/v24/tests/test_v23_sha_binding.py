#!/usr/bin/env python3
"""S04 V2.3 test-SHA binding tests (blocker 2).

commit_sha must come from actual git HEAD; S04_COMMIT_SHA env mismatch
is rejected without running suites; consistent env is allowed; a child
suite forging its SHA, HEAD moving during the run, or a final report
SHA mismatch each reject the whole run (non-zero)."""
import json, os, pathlib, subprocess, sys, tempfile, textwrap

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import run_all
from run_all import main, validate_final_report, git_head, ROOT

RESULTS = []
TD = pathlib.Path(tempfile.mkdtemp(prefix="s04v24-sha-"))
HEAD = "a" * 40
OTHER = "b" * 40
RUN = "run-sha-binding-test"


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
    import json, os, pathlib
    out = {"run_id": os.environ["S04_RUN_ID"],
           "commit_sha": os.environ["S04_COMMIT_SHA"],
           "total": 1, "passed": 1, "failed": 0, "blocked": 0,
           "results": [{"name": "x", "result": "PASS"}]}
    pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
    print("good suite bound to", out["commit_sha"])
'''

FORGED = '''
    import json, os, pathlib
    out = {"run_id": os.environ["S04_RUN_ID"], "commit_sha": "''' + OTHER + '''",
           "total": 1, "passed": 1, "failed": 0, "blocked": 0,
           "results": [{"name": "x", "result": "PASS"}]}
    pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
    print("forged suite claims", out["commit_sha"])
'''


def run_main(name, suites, env_extra=None, head_reader=None):
    evidence = TD / ("evidence-" + name)
    env = {"S04_RUN_ID": RUN, "S04_EVIDENCE_DIR": str(evidence)}
    env.update(env_extra or {})
    rc = main(env=env, suites=suites,
              head_reader=head_reader or (lambda: HEAD))
    combined = None
    report = evidence / "test_results.json"
    if report.exists():
        combined = json.loads(report.read_text(encoding="utf-8"))
    return rc, combined


def main_tests():
    def t01():
        marker = TD / "should-not-run.marker"
        suite = fake_suite("marker", f'''
            import pathlib
            pathlib.Path({str(marker)!r}).write_text("ran")
        ''' + GOOD)
        rc, combined = run_main("env-mismatch", [suite],
                                {"S04_COMMIT_SHA": OTHER})
        assert rc != 0, rc
        assert not marker.exists(), "suites ran despite env/HEAD mismatch"
        assert combined is None
        return f"env S04_COMMIT_SHA={OTHER[:8]}.. != HEAD -> rc={rc}, suites not run"
    check("01_env_commit_sha_mismatch_rejected_without_running", t01)

    def t02():
        rc, combined = run_main("env-consistent", [fake_suite("good2", GOOD)],
                                {"S04_COMMIT_SHA": HEAD})
        assert rc == 0, (rc, combined)
        assert combined["commit_sha"] == HEAD == combined["head_before"] == \
            combined["head_after"] == combined["head_final"]
        assert combined["run_id"] == RUN and combined["head_unchanged"]
        assert combined["suites"][0]["commit_sha"] == HEAD
        assert combined["suites"][0]["run_id"] == RUN
        assert combined["suites"][0]["exit_code"] == 0
        assert combined["failed"] == combined["blocked"] == 0
        return "env consistent with HEAD allowed; report/suite SHA+run_id bound"
    check("02_env_commit_sha_consistent_allowed", t02)

    def t03():
        rc, combined = run_main("env-absent", [fake_suite("good3", GOOD)])
        assert rc == 0 and combined["commit_sha"] == HEAD
        return "env absent -> commit_sha taken from actual HEAD"
    check("03_env_absent_commit_sha_from_head", t03)

    def t04():
        rc, combined = run_main("forged", [fake_suite("forged", FORGED)],
                                {"S04_COMMIT_SHA": HEAD})
        assert rc != 0, rc
        suite = combined["suites"][0]
        assert suite["commit_sha"] == OTHER and not suite["accepted"]
        assert any("commit_sha_mismatch" in e
                   for e in suite["validation_errors"]), suite
        assert not combined["all_suites_accepted"]
        return f"child forged SHA {OTHER[:8]}.. rejected rc={rc}, visible in report"
    check("04_child_suite_forged_sha_rejected", t04)

    def t05():
        seq = iter([HEAD, HEAD, OTHER, OTHER, OTHER, OTHER])
        rc, combined = run_main("head-moves", [fake_suite("good5", GOOD)],
                                {"S04_COMMIT_SHA": HEAD},
                                head_reader=lambda: next(seq, OTHER))
        assert rc != 0, rc
        assert combined["head_before"] == HEAD
        assert combined["head_after"] == OTHER
        assert not combined["head_unchanged"]
        assert any("head_changed_during_run" in e
                   for e in combined["run_validation_errors"]), combined
        assert not combined["all_suites_accepted"]
        return f"HEAD moved during run {HEAD[:8]}..->{OTHER[:8]}.. whole run rejected rc={rc}"
    check("05_head_changes_during_run_rejected", t05)

    def t06():
        rc, combined = run_main("final-ok", [fake_suite("good6", GOOD)],
                                {"S04_COMMIT_SHA": HEAD})
        assert rc == 0
        assert validate_final_report(combined, HEAD, RUN,
                                     expected_suite_count=1) == []
        for mutate, needle in [
                (lambda c: c.update(commit_sha=OTHER),
                 "final_report_commit_sha_mismatch"),
                (lambda c: c.update(head_final=OTHER),
                 "head_final_mismatch"),
                (lambda c: c.update(head_before=OTHER),
                 "head_before_mismatch"),
                (lambda c: c.update(head_after=OTHER),
                 "head_after_mismatch"),
                (lambda c: c["suites"][0].update(commit_sha=OTHER),
                 "suite_commit_sha_mismatch"),
                (lambda c: c.update(run_id="run-other"),
                 "final_report_run_id_mismatch"),
                (lambda c: c["suites"][0].update(exit_code=3),
                 "suite_exit_code_nonzero"),
                (lambda c: c.update(total=99), "merged_total_mismatch")]:
            tampered = json.loads(json.dumps(combined))
            mutate(tampered)
            errors = validate_final_report(tampered, HEAD, RUN,
                                           expected_suite_count=1)
            assert any(needle in e for e in errors), (needle, errors)
        errors = validate_final_report(combined, HEAD, RUN,
                                       expected_suite_count=2)
        assert any("suite_count_mismatch" in e for e in errors)
        return "final report commit/head_before/head_after/head_final/suite SHA/run_id/exit/count tampering all rejected"
    check("06_final_report_sha_mismatch_rejected", t06)

    def t07():
        real = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(ROOT),
                              capture_output=True, text=True, timeout=15)
        assert real.returncode == 0, real.stderr
        assert git_head() == real.stdout.strip()
        assert len(git_head()) == 40
        return f"git_head() == actual git rev-parse HEAD {git_head()}"
    check("07_git_head_reads_actual_checkout_head", t07)

    def t08():
        marker = TD / "no-head.marker"
        suite = fake_suite("marker8", f'''
            import pathlib
            pathlib.Path({str(marker)!r}).write_text("ran")
        ''' + GOOD)
        rc, combined = run_main("no-head", [suite], head_reader=lambda: None)
        assert rc != 0 and not marker.exists()
        return f"unreadable HEAD fails closed rc={rc}, suites not run"
    check("08_unreadable_head_fails_closed", t08)

    out = {"suite": "v23_sha_binding", "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS,
           "note": "simulated HEAD values only in binding tests; real run "
                   "binds actual git HEAD; real dialect data = 0"}
    print(json.dumps({k: out[k] for k in ("total", "passed", "failed", "blocked")},
                     ensure_ascii=False))
    return out


if __name__ == "__main__":
    result = main_tests()
    result["run_id"] = os.environ.get("S04_RUN_ID", "standalone")
    result["commit_sha"] = os.environ.get("S04_COMMIT_SHA", "standalone")
    out_path = os.environ.get("S04_RESULT_JSON")
    if out_path:
        pathlib.Path(out_path).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1 if result["failed"] or result["blocked"] else 0)
