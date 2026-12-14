import json, os, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
RESULTS = []
TD = pathlib.Path(tempfile.mkdtemp(prefix="s05a-test-"))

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

def expect_raises(fn, needle=""):
    try:
        fn()
    except Exception as e:
        assert needle in str(e), f"expected {needle!r} in {e}"
        return str(e)
    raise AssertionError("expected exception, none raised")

def finish(suite):
    run_id = os.environ.get("S05A_RUN_ID", "standalone")
    commit = os.environ.get("S05A_COMMIT_SHA")
    if not commit:
        commit = subprocess.run(["git","rev-parse","HEAD"], cwd=str(ROOT),
                                capture_output=True, text=True).stdout.strip()
    out = {"suite": suite, "run_id": run_id, "commit_sha": commit,
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"]=="PASS"),
           "failed": sum(1 for r in RESULTS if r["result"]=="FAIL"),
           "blocked": 0, "results": RESULTS,
           "note": "fixtures synthetic/labelled; production real data = 0"}
    dest = os.environ.get("S05A_RESULT_JSON")
    if dest:
        pathlib.Path(dest).write_text(json.dumps(out, ensure_ascii=False,
                                                 indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in
                      ("suite","total","passed","failed")}, ensure_ascii=False))
    return 0 if out["failed"] == 0 else 1

def file_registry(name):
    from discovery import Registry
    return Registry(str(TD / f"{name}.db"))
