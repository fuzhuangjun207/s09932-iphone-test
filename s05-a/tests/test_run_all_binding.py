#!/usr/bin/env python3
"""S05-A run_all SHA-binding / final-report persistence tests."""
import json, pathlib, sys, tempfile, textwrap
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, finish
from run_all import main, validate_final_report, source_tree_sha256

TD = pathlib.Path(tempfile.mkdtemp(prefix="s05a-binding-"))
HEAD, OTHER, RUN = "a"*40, "b"*40, "run-s05a-binding-test"
GOOD = '''
    import json, os, pathlib
    out = {"run_id": os.environ["S05A_RUN_ID"],
           "commit_sha": os.environ["S05A_COMMIT_SHA"],
           "total": 1, "passed": 1, "failed": 0, "blocked": 0,
           "results": [{"name": "x", "result": "PASS"}]}
    pathlib.Path(os.environ["S05A_RESULT_JSON"]).write_text(json.dumps(out))
    print("good suite bound to", out["commit_sha"])
'''
def fake_suite(name):
    path = TD/(name+".py"); path.write_text(textwrap.dedent(GOOD))
    return (name, path, name+".json")
def run_main(name, head_reader, env_extra=None):
    evidence = TD/("evidence-"+name)
    env = {"S05A_RUN_ID": RUN, "S05A_EVIDENCE_DIR": str(evidence),
           "S05A_COMMIT_SHA": HEAD, **(env_extra or {})}
    rc = main(env=env, suites=[fake_suite("good-"+name)],
              head_reader=head_reader)
    combined = json.loads((evidence/"test_results.json").read_text())
    raw = (evidence/"test_raw_log.txt").read_text()
    return rc, combined, raw
def seq(values):
    it = iter(values); return lambda: next(it, values[-1])

def main_tests():
    def t01():
        rc, combined, raw = run_main("reread-head-changes",
                                     seq([HEAD,HEAD,HEAD,HEAD,OTHER]))
        assert rc != 0
        assert combined["all_suites_accepted"] is False
        assert combined["head_final"] == OTHER
        assert combined["run_validation_errors"]
        assert "all_suites_accepted=false" in raw
        return "re-read HEAD change rewrites report as failure"
    check("01_reread_head_change_failure_persisted", t01)

    def t02():
        rc, combined, raw = run_main("stable", seq([HEAD]*10))
        assert rc == 0 and combined["all_suites_accepted"] is True
        assert combined["head_final"] == HEAD
        tampered = dict(combined, head_final=OTHER)
        assert validate_final_report(tampered, HEAD, RUN, 1)
        return "stable HEAD passes; tampered head_final rejected"
    check("02_stable_head_and_tamper_rejected", t02)

    def t03():
        evidence = TD/"evidence-env-mismatch"
        rc = main(env={"S05A_RUN_ID": RUN, "S05A_EVIDENCE_DIR": str(evidence),
                       "S05A_COMMIT_SHA": OTHER},
                  suites=[fake_suite("good-env")], head_reader=lambda: HEAD)
        assert rc == 2
        assert not (evidence/"test_results.json").exists()
        return "env SHA mismatch refuses without running suites"
    check("03_env_sha_mismatch_refused", t03)

    def t04():
        rc = main(env={"S05A_RUN_ID": RUN}, suites=[],
                  head_reader=lambda: None)
        assert rc == 2
        return "unreadable HEAD fails closed"
    check("04_unreadable_head_fail_closed", t04)

    def t05():
        h1 = source_tree_sha256()
        assert len(h1) == 64 and h1 == source_tree_sha256()
        return f"source_tree_sha256={h1[:16]}..."
    check("05_source_tree_sha256_stable", t05)
    return finish("run_all_binding")

if __name__ == "__main__":
    sys.exit(main_tests())
