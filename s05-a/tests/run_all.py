#!/usr/bin/env python3
"""S05-A / S05-A.1 / S05-A.2 test runner (V2.4 binding mechanism): strict git-HEAD SHA binding + consistent
final-report persistence.

V2.4 fixes (V2.3 mechanisms retained):
- validate_final_report() checks commit_sha/head_before/head_after/
  head_final ALL equal the actual HEAD, plus every suite SHA/run_id.
  head_final is written into the report object BEFORE final validation.
- If re-reading the persisted report from disk fails validation (e.g.
  HEAD moved between first write and re-read), the on-disk report is
  rewritten as a FAILURE report: all_suites_accepted=false, the reasons
  appended to run_validation_errors, head_final/head_unchanged updated
  to the latest actual HEAD/state, raw log records the failure, and the
  process exits non-zero. No passing-looking report is left on disk.

- commit_sha ALWAYS comes from actual `git rev-parse HEAD` read before
  the suites. S05A_COMMIT_SHA is never an override: if present it must
  equal HEAD exactly, otherwise exit non-zero WITHOUT running suites.
  Unreadable HEAD fails closed.
- Each suite subprocess is bound to run_id + HEAD; its JSON
  commit_sha/run_id must match exactly (forged child SHA rejected).
- Merged report cross-checks HEAD, run_id, every suite SHA, suite
  count, per-suite counts and exit codes (validate_final_report).
- HEAD is re-read after suites and at final-report validation; any
  movement rejects the whole run. The written report is re-read from
  disk and validated again.

Importable: run_suites()/main(env=, suites=, head_reader=) for tests;
head_reader injection only simulates HEAD movement in tests, the CLI
always uses real git.
"""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, uuid

ROOT = pathlib.Path(__file__).parent.parent
SUITES = [
    ("search_plan_channels", "test_search_plan_channels.py",
     "test_results_search_plan_channels.json"),
    ("registry_dedup_xval", "test_registry_dedup_xval.py",
     "test_results_registry_dedup_xval.json"),
    ("gates_licenses", "test_gates_licenses.py",
     "test_results_gates_licenses.json"),
    ("compliance_stats", "test_compliance_stats.py",
     "test_results_compliance_stats.json"),
    ("run_all_binding", "test_run_all_binding.py",
     "test_results_run_all_binding.json"),
    ("v24_regression", "test_v24_regression.py",
     "test_results_v24_regression.json"),
    ("s05a1_remediation", "test_s05a1_remediation.py",
     "test_results_s05a1_remediation.json"),
    ("s05a2_remediation", "test_s05a2_remediation.py",
     "test_results_s05a2_remediation.json"),
]
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def git_head(root=ROOT):
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(root),
                             capture_output=True, text=True, timeout=15)
        sha = out.stdout.strip()
        if out.returncode == 0 and SHA_RE.fullmatch(sha):
            return sha
    except Exception:
        pass
    return None


def validate_suite_result(data, run_id, commit_sha, exit_code):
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


def validate_final_report(combined, head, run_id, expected_suite_count=None):
    errors = []
    if not isinstance(combined, dict):
        return ["final_report_not_a_json_object"]
    if not head or not SHA_RE.fullmatch(str(head)):
        errors.append(f"head_unreadable:{head}")
    if combined.get("commit_sha") != head:
        errors.append(f"final_report_commit_sha_mismatch:"
                      f"{combined.get('commit_sha')}!={head}")
    if combined.get("run_id") != run_id:
        errors.append(f"final_report_run_id_mismatch:"
                      f"{combined.get('run_id')}!={run_id}")
    if combined.get("head_before") != head:
        errors.append(f"head_before_mismatch:{combined.get('head_before')}!={head}")
    if combined.get("head_after") != head:
        errors.append(f"head_changed_during_run:"
                      f"before={combined.get('head_before')} "
                      f"after={combined.get('head_after')} head={head}")
        errors.append(f"head_after_mismatch:{combined.get('head_after')}!={head}")
    if combined.get("head_final") != head:
        errors.append(f"head_final_mismatch:{combined.get('head_final')}!={head}")
    if combined.get("head_unchanged") is not True:
        errors.append(f"head_unchanged_not_true:{combined.get('head_unchanged')}")
    if combined.get("all_suites_accepted") is not True:
        errors.append(f"all_suites_not_accepted:"
                      f"{combined.get('all_suites_accepted')}")
    if combined.get("run_validation_errors"):
        errors.append(f"run_validation_errors_present:"
                      f"{len(combined.get('run_validation_errors'))}")
    suites = combined.get("suites")
    if not isinstance(suites, list) or not suites:
        return errors + ["final_report_suites_missing"]
    if expected_suite_count is not None and len(suites) != expected_suite_count:
        errors.append(f"suite_count_mismatch:{len(suites)}!={expected_suite_count}")
    if combined.get("suite_count") not in (None, len(suites)):
        errors.append(f"suite_count_field_mismatch:{combined.get('suite_count')}"
                      f"!={len(suites)}")
    for s in suites:
        if not isinstance(s, dict):
            errors.append("suite_entry_not_an_object")
            continue
        name = s.get("suite")
        if s.get("commit_sha") != head:
            errors.append(f"suite_commit_sha_mismatch:{name}:"
                          f"{s.get('commit_sha')}!={head}")
        if s.get("run_id") != run_id:
            errors.append(f"suite_run_id_mismatch:{name}:{s.get('run_id')}!={run_id}")
        if s.get("exit_code") != 0:
            errors.append(f"suite_exit_code_nonzero:{name}:{s.get('exit_code')}")
        if not s.get("accepted"):
            errors.append(f"suite_not_accepted:{name}:{s.get('validation_errors')}")
        if s.get("total") != len(s.get("results") or []):
            errors.append(f"suite_total_mismatch:{name}")
        if s.get("expected_commit_sha") not in (None, head):
            errors.append(f"suite_expected_commit_sha_mismatch:{name}:"
                          f"{s.get('expected_commit_sha')}!={head}")
        if s.get("expected_run_id") not in (None, run_id):
            errors.append(f"suite_expected_run_id_mismatch:{name}:"
                          f"{s.get('expected_run_id')}!={run_id}")
        if s.get("total") != (s.get("passed", 0) + s.get("failed", 0)
                               + s.get("blocked", 0)):
            errors.append(f"suite_counts_mismatch:{name}")
        if s.get("failed") or s.get("blocked"):
            errors.append(f"suite_has_fail_or_blocked:{name}:"
                          f"failed={s.get('failed')} blocked={s.get('blocked')}")
    for key in ("total", "passed", "failed", "blocked"):
        if combined.get(key) != sum(s.get(key, 0) for s in suites
                                     if isinstance(s, dict)):
            errors.append(f"merged_{key}_mismatch:{combined.get(key)}")
    if combined.get("failed") or combined.get("blocked"):
        errors.append(f"merged_has_fail_or_blocked:"
                      f"failed={combined.get('failed')} blocked={combined.get('blocked')}")
    if combined.get("total") != (combined.get("passed", 0)
                                  + combined.get("failed", 0)
                                  + combined.get("blocked", 0)):
        errors.append("merged_total_not_passed_plus_failed_plus_blocked")
    return errors


def run_suites(suites, staging_dir, run_id, commit_sha, timeout=180, python=None,
               head_reader=None):
    staging = pathlib.Path(staging_dir)
    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)
    python = python or sys.executable
    head_before = head_reader() if head_reader else commit_sha
    suite_results, raw, run_errors = [], [], []
    overall_ok = True
    if head_reader and head_before != commit_sha:
        run_errors.append(f"head_before_mismatch:{head_before}!={commit_sha}")
        overall_ok = False
    for name, script, evidence_name in suites:
        result_path = staging / evidence_name
        if result_path.exists():
            result_path.unlink()
        env = dict(os.environ, S05A_RUN_ID=run_id, S05A_COMMIT_SHA=commit_sha,
                   S05A_RESULT_JSON=str(result_path),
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
        except Exception as e:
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
                 "run_id": data.get("run_id") if isinstance(data, dict) else None,
                 "commit_sha": data.get("commit_sha") if isinstance(data, dict) else None,
                 "expected_run_id": run_id, "expected_commit_sha": commit_sha,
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
    head_after = head_reader() if head_reader else commit_sha
    if head_after != head_before or head_after != commit_sha:
        run_errors.append(f"head_changed_during_run:before={head_before} "
                          f"after={head_after} commit_sha={commit_sha}")
        overall_ok = False
    combined = {
        "run_id": run_id, "commit_sha": commit_sha,
        "head_before": head_before, "head_after": head_after,
        "head_final": head_after,
        "head_unchanged": head_before == head_after == commit_sha,
        "suite_count": len(suite_results),
        "expected_suite_count": len(suites),
        "total": sum(s["total"] for s in suite_results),
        "passed": sum(s["passed"] for s in suite_results),
        "failed": sum(s["failed"] for s in suite_results),
        "blocked": sum(s["blocked"] for s in suite_results),
        "all_suites_accepted": overall_ok,
        "run_validation_errors": run_errors,
        "suites": suite_results,
    }
    final_errors = validate_final_report(combined, commit_sha, run_id,
                                         expected_suite_count=len(suites))
    if final_errors:
        combined["run_validation_errors"] = run_errors + [
            e for e in final_errors if e not in run_errors]
        combined["all_suites_accepted"] = False
        overall_ok = False
    return combined, "\n".join(raw), overall_ok


def source_tree_sha256(root=ROOT):
    h = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file() and "evidence" not in path.parts \
                and "__pycache__" not in str(path):
            h.update(str(path.relative_to(root)).encode())
            h.update(path.read_bytes())
    return h.hexdigest()


def main(env=None, suites=None, head_reader=None, root=ROOT):
    env = dict(os.environ if env is None else env)
    head_reader = head_reader or (lambda: git_head(root))
    run_id = env.get("S05A_RUN_ID") or ("run-" + uuid.uuid4().hex)
    head_before = head_reader()
    if not head_before or not SHA_RE.fullmatch(str(head_before)):
        print(json.dumps({"run_id": run_id, "commit_sha": None,
                          "error": "git_head_unreadable_fail_closed",
                          "all_suites_accepted": False}, ensure_ascii=False))
        return 2
    commit_sha = head_before
    if "S05A_COMMIT_SHA" in env and env.get("S05A_COMMIT_SHA") != commit_sha:
        print(json.dumps(
            {"run_id": run_id, "commit_sha": commit_sha,
             "error": "S05A_COMMIT_SHA_env_mismatch_head:"
                      f"env={env.get('S05A_COMMIT_SHA')} head={commit_sha}",
             "all_suites_accepted": False}, ensure_ascii=False))
        return 2
    timeout = int(env.get("S05A_SUITE_TIMEOUT", "180"))
    evidence_dir = pathlib.Path(env.get("S05A_EVIDENCE_DIR") or (root / "evidence"))
    evidence_dir.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(root))
    from discovery.registry import SCHEMA, production_stats
    from discovery.search_plan import generate_search_plan, plan_summary
    (root / "schema.sql").write_text(
        "-- S05-A standalone discovery registry schema (NOT stage-2 schema v7)\n"
        + SCHEMA.strip() + "\n", encoding="utf-8")
    _tasks = generate_search_plan(levels=("province",),
                                  include_jiangxi_sample=True)
    (evidence_dir / "search_plan_summary.json").write_text(json.dumps(
        {"default_plan": "province nationwide + Jiangxi sample refinement",
         **plan_summary(_tasks), "sample_tasks": _tasks[:5]},
        ensure_ascii=False, indent=2), encoding="utf-8")
    suite_defs = suites if suites is not None else SUITES
    suite_list = [(name, script if pathlib.Path(script).is_absolute()
                   else root / "tests" / script, evidence)
                  for name, script, evidence in suite_defs]
    with tempfile.TemporaryDirectory(prefix="s05a-run-") as staging:
        combined, raw, ok = run_suites(
            suite_list, pathlib.Path(staging) / run_id, run_id, commit_sha,
            timeout=timeout, head_reader=head_reader)
        for name, script, evidence in suite_defs:
            src = pathlib.Path(staging) / run_id / evidence
            if src.exists():
                shutil.copyfile(src, evidence_dir / evidence)
    combined["production_stats"] = production_stats()
    combined["source_tree_sha256"] = source_tree_sha256(root)
    combined["note"] = ("all fixtures test-constructed and labelled; production "
                        "candidate/authorized/verified/trainable/real dialect "
                        "points = 0; generated search-plan task count is "
                        "reported separately and is not data; commit_sha is "
                        "actual git HEAD read before the run and re-read after "
                        "(head_final in report before final validation; "
                        "re-read failure rewrites disk report as failure); "
                        "S05A_COMMIT_SHA env, if present, must equal HEAD")
    # head_final enters the report object BEFORE final validation, so
    # validate_final_report() checks it like every other SHA field.
    head_final = head_reader()
    combined["head_final"] = head_final
    combined["head_unchanged"] = (
        combined["head_before"] == combined["head_after"]
        == head_final == commit_sha)
    final_errors = validate_final_report(combined, head_final, run_id,
                                         expected_suite_count=len(suite_list))
    if final_errors:
        combined["run_validation_errors"] = (
            combined.get("run_validation_errors", [])
            + [e for e in final_errors
               if e not in combined.get("run_validation_errors", [])])
        combined["all_suites_accepted"] = False
        ok = False

    def persist_report(log_suffix=""):
        (evidence_dir / "test_results.json").write_text(
            json.dumps(combined, ensure_ascii=False, indent=2),
            encoding="utf-8")
        (evidence_dir / "test_raw_log.txt").write_text(
            f"run_id={run_id}\ncommit_sha={commit_sha}\n"
            f"head_before={combined['head_before']}\n"
            f"head_after={combined['head_after']}\n"
            f"head_final={combined['head_final']}\n"
            f"all_suites_accepted={str(combined['all_suites_accepted']).lower()}\n"
            + raw + log_suffix, encoding="utf-8")
        (evidence_dir / "production_stats.json").write_text(
            json.dumps(production_stats(), ensure_ascii=False, indent=2),
            encoding="utf-8")

    persist_report()
    # Re-read the persisted report and validate it against a fresh HEAD.
    reread_head = None
    try:
        reread_head = head_reader()
        reread = json.loads((evidence_dir / "test_results.json").read_text(
            encoding="utf-8"))
        reread_errors = validate_final_report(
            reread, reread_head, run_id,
            expected_suite_count=len(suite_list))
    except Exception as e:
        reread_errors = [f"final_report_reread_failed:{type(e).__name__}: {e}"]
        if reread_head is None:
            try:
                reread_head = head_reader()
            except Exception:
                reread_head = None
    if reread_errors:
        # V2.4: never leave a passing-looking report on disk. Rewrite it
        # as a failure report recording the re-read failure, update
        # head_final/head_unchanged to the latest actual state, append
        # the reasons, log it, re-persist, and exit non-zero below.
        ok = False
        combined["all_suites_accepted"] = False
        combined["head_final"] = reread_head
        combined["head_unchanged"] = (
            combined["head_before"] == combined["head_after"]
            == reread_head == commit_sha)
        combined["final_report_reread_validation_failed"] = True
        reasons = (["final_report_reread_validation_failed:"
                    + ";".join(reread_errors)] + list(reread_errors))
        combined["run_validation_errors"] = (
            combined.get("run_validation_errors", [])
            + [e for e in reasons
               if e not in combined.get("run_validation_errors", [])])
        persist_report(
            "\n[final_report_reread_validation_failed]\n"
            + "".join(f"reread_error={e}\n" for e in reread_errors)
            + f"head_final_updated={reread_head}\n"
            + "all_suites_accepted=false\n"
            + "report_rewritten_as_failure=true\n")
    lines = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt" \
                and "__pycache__" not in str(path):
            lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
                         f"{path.relative_to(root)}")
    (evidence_dir / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n",
                                                 encoding="utf-8")
    print(json.dumps({"run_id": run_id, "commit_sha": commit_sha,
                      "head_before": combined["head_before"],
                      "head_after": combined["head_after"],
                      "head_final": combined["head_final"],
                      "run_validation_errors":
                          combined.get("run_validation_errors", []),
                      **{k: combined[k] for k in
                         ("total", "passed", "failed", "blocked",
                          "all_suites_accepted")}}, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
