#!/usr/bin/env python3
"""Full S04 V2.4 regression: copy the v24 tree into a temp dir INSIDE
this repo (so git HEAD binding reads the real HEAD), run its run_all
there, and assert its full suite passes. Historical files untouched."""
import json, os, pathlib, shutil, subprocess, sys, uuid
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, finish, ROOT

def main():
    state = {}
    def t01():
        repo = ROOT.parent
        planning = repo/"dialect-stage3-planning"
        assert planning.is_dir(), planning
        tmp_root = ROOT/(".v24-regression-"+uuid.uuid4().hex[:8])
        tmp = tmp_root/"dialect-stage3-planning/v21-revision/v24"
        try:
            shutil.copytree(planning, tmp_root/"dialect-stage3-planning",
                            ignore=shutil.ignore_patterns("__pycache__"))
            env = dict(os.environ)
            for k in list(env):
                if k.startswith("S05A_"):
                    del env[k]
            env["PYTHONDONTWRITEBYTECODE"] = "1"
            proc = subprocess.run(
                [sys.executable, str(tmp/"tests/run_all.py")],
                capture_output=True, text=True, timeout=600, env=env)
            state["stdout_tail"] = proc.stdout.strip()[-500:]
            state["stderr_tail"] = proc.stderr.strip()[-500:]
            assert proc.returncode == 0, (proc.stdout[-1000:],
                                          proc.stderr[-1000:])
            report = json.loads((tmp/"evidence/test_results.json")
                                .read_text(encoding="utf-8"))
            state["report"] = {k: report[k] for k in
                ("total","passed","failed","blocked","suite_count",
                 "all_suites_accepted","commit_sha")}
            assert report["all_suites_accepted"] is True
            assert report["failed"] == 0 and report["blocked"] == 0
            assert report["total"] == report["passed"] >= 112, report["total"]
            return (f"v24 suites={report['suite_count']} "
                    f"total={report['total']} passed={report['passed']}")
        finally:
            shutil.rmtree(tmp_root, ignore_errors=True)
    check("01_v24_full_regression_in_copy", t01)

    def t02():
        repo = ROOT.parent
        out = subprocess.run(["git","status","--porcelain","--",
                              "dialect-stage3-planning"],
                             cwd=str(repo), capture_output=True, text=True)
        assert out.stdout.strip() == "", out.stdout
        return "historical v21-v24 tree untouched"
    check("02_historical_tree_untouched", t02)
    return finish("v24_regression")

if __name__ == "__main__":
    sys.exit(main())
