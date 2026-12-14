#!/usr/bin/env python3
"""S04 V2.4 final-report persistence tests (this round's two issues).

Issue 1: if re-reading the persisted final report fails validation
(e.g. HEAD changed between first write and re-read), the on-disk
report must be rewritten as a failure report -- all_suites_accepted
=false, reasons in run_validation_errors, head_final updated, raw log
records it, non-zero exit, no passing-looking report left behind.

Issue 2: validate_final_report() checks commit_sha/head_before/
head_after/head_final all equal the actual HEAD and every suite
SHA/run_id matches; head_final is in the report object before final
validation; tampering head_final is rejected.

Simulated HEAD values only; real dialect data = 0."""
import json, os, pathlib, sys, tempfile, textwrap

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from run_all import main, validate_final_report

RESULTS = []
TD = pathlib.Path(tempfile.mkdtemp(prefix="s04v24-final-"))
HEAD = "a" * 40
OTHER = "b" * 40
RUN = "run-v24-final-report-test"

GOOD = '''
    import json, os, pathlib
    out = {"run_id": os.environ["S04_RUN_ID"],
           "commit_sha": os.environ["S04_COMMIT_SHA"],
           "total": 1, "passed": 1, "failed": 0, "blocked": 0,
           "results": [{"name": "x", "result": "PASS"}]}
    pathlib.Path(os.environ["S04_RESULT_JSON"]).write_text(json.dumps(out))
    print("good suite bound to", out["commit_sha"])
'''


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append({"name": name, "result": "PASS",
                        "detail": str(detail or "")})
        print(f"PASS {name} {detail or ''}")
    except Exception as e:
        RESULTS.append({"name": name, "result": "FAIL",
                        "failure_reason": f"{type(e).__name__}: {e}"})
        print(f"FAIL {name}: {type(e).__name__}: {e}")


def fake_suite(name):
    path = TD / (name + ".py")
    path.write_text(textwrap.dedent(GOOD), encoding="utf-8")
    return (name, path, name + ".json")


def run_main(name, head_reader):
    evidence = TD / ("evidence-" + name)
    env = {"S04_RUN_ID": RUN, "S04_EVIDENCE_DIR": str(evidence),
           "S04_COMMIT_SHA": HEAD}
    rc = main(env=env, suites=[fake_suite("good-" + name)],
              head_reader=head_reader)
    combined = json.loads((evidence / "test_results.json").read_text(
        encoding="utf-8"))
    raw_log = (evidence / "test_raw_log.txt").read_text(encoding="utf-8")
    return rc, combined, raw_log


def seq_reader(values):
    it = iter(values)
    return lambda: next(it, values[-1])


def main_tests():
    def t01():
        # HEAD reads: main-before, suites-before, suites-after,
        # main head_final -- all HEAD, first write succeeds -- then the
        # re-read HEAD has changed to OTHER.
        rc, combined, raw_log = run_main(
            "reread-head-changes",
            seq_reader([HEAD, HEAD, HEAD, HEAD, OTHER]))
        assert rc != 0, rc
        assert combined["all_suites_accepted"] is False, combined
        assert combined["commit_sha"] == HEAD
        assert combined["head_before"] == HEAD
        assert combined["head_after"] == HEAD
        assert combined["head_final"] == OTHER, combined["head_final"]
        assert combined["head_unchanged"] is False
        errors = combined["run_validation_errors"]
        assert errors, "failure reasons not recorded on disk"
        assert any("head_final_mismatch" in e or "commit_sha_mismatch" in e
                   or "head" in e and "mismatch" in e for e in errors), errors
        assert any("final_report_reread_validation_failed" in e
                   for e in errors), errors
        assert combined.get("final_report_reread_validation_failed") is True
        # No passing-looking report remains on disk.
        assert not (combined["all_suites_accepted"]
                    and not combined["run_validation_errors"])
        assert "final_report_reread_validation_failed" in raw_log
        assert "all_suites_accepted=false" in raw_log
        assert f"head_final_updated={OTHER}" in raw_log
        return (f"first write ok, re-read HEAD {HEAD[:8]}..->{OTHER[:8]}..: "
                f"rc={rc}, disk report rewritten as failure, errors+log recorded")
    check("01_reread_head_change_rewrites_disk_report_as_failure", t01)

    def t02():
        rc, combined, _ = run_main("tamper-base", lambda: HEAD)
        assert rc == 0 and combined["all_suites_accepted"] is True
        assert validate_final_report(combined, HEAD, RUN,
                                     expected_suite_count=1) == []
        for field, needle in [
                ("commit_sha", "final_report_commit_sha_mismatch"),
                ("head_before", "head_before_mismatch"),
                ("head_after", "head_after_mismatch"),
                ("head_final", "head_final_mismatch")]:
            tampered = json.loads(json.dumps(combined))
            tampered[field] = OTHER
            errors = validate_final_report(tampered, HEAD, RUN,
                                           expected_suite_count=1)
            assert any(needle in e for e in errors), (field, errors)
        tampered = json.loads(json.dumps(combined))
        del tampered["head_final"]
        errors = validate_final_report(tampered, HEAD, RUN,
                                       expected_suite_count=1)
        assert any("head_final_mismatch" in e for e in errors), errors
        return ("tampering any of commit_sha/head_before/head_after/"
                "head_final (or deleting head_final) rejected")
    check("02_validate_final_report_all_four_sha_fields", t02)

    def t03():
        rc, combined, _ = run_main("tamper-suite", lambda: HEAD)
        assert rc == 0
        for mutate, needle in [
                (lambda c: c["suites"][0].update(commit_sha=OTHER),
                 "suite_commit_sha_mismatch"),
                (lambda c: c["suites"][0].update(run_id="run-other"),
                 "suite_run_id_mismatch"),
                (lambda c: c.update(all_suites_accepted=False),
                 "all_suites_not_accepted"),
                (lambda c: c.update(run_validation_errors=["x"]),
                 "run_validation_errors_present"),
                (lambda c: c.update(head_unchanged=False),
                 "head_unchanged_not_true")]:
            tampered = json.loads(json.dumps(combined))
            mutate(tampered)
            errors = validate_final_report(tampered, HEAD, RUN,
                                           expected_suite_count=1)
            assert any(needle in e for e in errors), (needle, errors)
        return "suite SHA/run_id and acceptance-state tampering rejected"
    check("03_validate_final_report_suite_sha_run_id_and_state", t03)

    def t04():
        # head_final read (4th) already differs: it must be in the report
        # object before final validation, so the first persisted report
        # is already a failure report naming head_final.
        rc, combined, raw_log = run_main(
            "head-final-moves",
            seq_reader([HEAD, HEAD, HEAD, OTHER, OTHER]))
        assert rc != 0, rc
        assert combined["head_final"] == OTHER
        assert combined["all_suites_accepted"] is False
        # validate_final_report checks all four fields against the actual
        # HEAD (=OTHER here): commit/head_before/head_after mismatch it,
        # head_final is the recorded actual value.
        assert any("final_report_commit_sha_mismatch" in e
                   for e in combined["run_validation_errors"]), combined
        assert any("head_before_mismatch" in e
                   for e in combined["run_validation_errors"]), combined
        assert "all_suites_accepted=false" in raw_log
        return f"head_final={OTHER[:8]}.. validated before persist, rc={rc}"
    check("04_head_final_written_before_final_validation", t04)

    def t05():
        # Tamper the persisted JSON between first write and re-read
        # (side effect on the re-read HEAD call): re-read validation
        # must fail and the disk report be rewritten as failure.
        evidence = TD / "evidence-reread-tamper"
        calls = {"n": 0}

        def reader():
            calls["n"] += 1
            if calls["n"] == 5:
                report = evidence / "test_results.json"
                data = json.loads(report.read_text(encoding="utf-8"))
                assert data["all_suites_accepted"] is True  # first write ok
                data["head_final"] = OTHER
                report.write_text(json.dumps(data), encoding="utf-8")
            return HEAD

        env = {"S04_RUN_ID": RUN, "S04_EVIDENCE_DIR": str(evidence),
               "S04_COMMIT_SHA": HEAD}
        rc = main(env=env, suites=[fake_suite("good-reread-tamper")],
                  head_reader=reader)
        combined = json.loads((evidence / "test_results.json").read_text(
            encoding="utf-8"))
        raw_log = (evidence / "test_raw_log.txt").read_text(encoding="utf-8")
        assert rc != 0, rc
        assert combined["all_suites_accepted"] is False
        assert combined["head_final"] == HEAD  # restored to actual HEAD
        assert any("head_final_mismatch" in e
                   for e in combined["run_validation_errors"]), combined
        assert "final_report_reread_validation_failed" in raw_log
        return f"disk head_final tamper caught on re-read, rc={rc}, failure persisted"
    check("05_reread_disk_tamper_rewrites_failure_report", t05)

    def t06():
        rc, combined, raw_log = run_main("good", lambda: HEAD)
        assert rc == 0, (rc, combined)
        assert combined["commit_sha"] == combined["head_before"] == \
            combined["head_after"] == combined["head_final"] == HEAD
        assert combined["all_suites_accepted"] is True
        assert combined["run_validation_errors"] == []
        assert combined["suites"][0]["commit_sha"] == HEAD
        assert combined["suites"][0]["run_id"] == RUN
        assert "final_report_reread_validation_failed" not in raw_log
        assert validate_final_report(combined, HEAD, RUN,
                                     expected_suite_count=1) == []
        return "unchanged HEAD: passing report persists and re-validates"
    check("06_good_run_report_consistent_and_accepted", t06)

    out = {"suite": "v24_final_report", "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS,
           "note": "simulated HEAD values only in persistence tests; real "
                   "run binds actual git HEAD; real dialect data = 0"}
    print(json.dumps({k: out[k] for k in ("total", "passed", "failed",
                                          "blocked")}, ensure_ascii=False))
    return out


if __name__ == "__main__":
    result = main_tests()
    result["run_id"] = os.environ.get("S04_RUN_ID", "standalone")
    result["commit_sha"] = os.environ.get("S04_COMMIT_SHA", "standalone")
    out_path = os.environ.get("S04_RESULT_JSON")
    if out_path:
        pathlib.Path(out_path).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8")
    sys.exit(1 if result["failed"] or result["blocked"] else 0)
