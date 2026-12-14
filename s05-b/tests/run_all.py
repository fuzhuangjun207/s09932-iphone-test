#!/usr/bin/env python3
"""S05-B/B2/B2.1 runner with two-stage evidence binding.

Stage 1 (precommit_baseline_bound): run BEFORE committing, while
HEAD is still the baseline parent.  In-commit evidence therefore
binds commit_sha=baseline and, crucially, source_tree_hash of the
exact source being committed -- it must never be presented as
final-HEAD verification (a commit cannot contain its own SHA).
Stage 2 (fresh_clone_final_head): after push, a fresh clone at the
final SHA re-runs everything; every suite commit_sha/run_id/
head_before/head_after/head_final/source_tree_hash must match the
final SHA and the stage-1 source_tree_hash.  That evidence is
committed on a separate evidence branch (evidence SHA != tested
SHA, explicitly recorded).  Parent-commit results are never reused:
all suites execute in this process run.

Suites: s05b_search (12) + s05b2_dual_mode (12) +
s05b21_browser_handoff (20) + full S05-A/A.1/A.2 regression (100,
isolated copy; its inner run_id/commit are recorded separately and
transparently, outer binding is this HEAD)."""
import hashlib, json, os, pathlib, re, shutil, subprocess, sys
import tempfile, uuid
ROOT = pathlib.Path(__file__).resolve().parents[1]
REPO = ROOT.parent
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
STAGES = ("precommit_baseline_bound", "fresh_clone_final_head",
          "final_head")


def git(*args):
    out = subprocess.run(["git", *args], cwd=str(REPO),
                         capture_output=True, text=True, timeout=30)
    return out.stdout.strip() if out.returncode == 0 else None


def git_head():
    sha = git("rev-parse", "HEAD")
    return sha if sha and SHA_RE.fullmatch(sha) else None


def source_tree_hash():
    """Hash of s05-a + s05-b source, excluding ALL evidence dirs and
    bytecode, so stage-1 (pre-commit) and stage-2 (fresh clone,
    evidence branch) hashes are directly comparable."""
    h = hashlib.sha256()
    files = []
    for base in (REPO / "s05-a", ROOT):
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(REPO)
            if any(part.startswith("evidence") or
                   part == "__pycache__" for part in rel.parts):
                continue
            if path.suffix == ".pyc":
                continue
            files.append(rel)
    for rel in sorted(files):
        digest = hashlib.sha256((REPO / rel).read_bytes()).hexdigest()
        h.update(f"{rel}\0{digest}\n".encode())
    return h.hexdigest(), len(files)


def run_suite(name, script, result_env, td, env, raw, evidence,
              head_before, run_id, tree_hash):
    dest = td / f"{name}.json"
    suite_env = dict(env, **{result_env: str(dest)})
    p = subprocess.run([sys.executable, str(script)],
                       capture_output=True, text=True, env=suite_env,
                       timeout=300)
    raw.append(f"===== {name} exit={p.returncode} =====\n"
               + p.stdout + p.stderr)
    data = json.loads(dest.read_text(encoding="utf-8")) \
        if dest.exists() else {}
    ok = (p.returncode == 0 and data.get("run_id") == run_id
          and data.get("commit_sha") == head_before
          and data.get("source_tree_hash") == tree_hash
          and data.get("failed") == 0 and data.get("blocked") == 0
          and data.get("total", 0) > 0
          and data.get("passed") == data.get("total"))
    if dest.exists():
        shutil.copyfile(dest, evidence / f"test_results_{name}.json")
    return {"suite": name, "exit_code": p.returncode,
            "run_id": data.get("run_id"),
            "commit_sha": data.get("commit_sha"),
            "source_tree_hash": data.get("source_tree_hash"),
            "total": data.get("total", 0),
            "passed": data.get("passed", 0),
            "failed": data.get("failed", 0),
            "blocked": data.get("blocked", 0),
            "accepted": ok, "results": data.get("results", [])}


def main():
    stage = os.environ.get("S05B_EVIDENCE_STAGE", "final_head")
    if stage not in STAGES:
        print(json.dumps({"error": f"invalid_evidence_stage:{stage}"}))
        return 2
    run_id = os.environ.get("S05B_RUN_ID") or ("run-" + uuid.uuid4().hex)
    head_before = git_head()
    if not head_before:
        print(json.dumps({"error": "git_head_unreadable_fail_closed"}))
        return 2
    if os.environ.get("S05B_COMMIT_SHA") not in (None, head_before):
        print(json.dumps({"error": "S05B_COMMIT_SHA_env_mismatch_head",
                          "head": head_before}))
        return 2
    tree_hash, tree_files = source_tree_hash()
    dirty = [line for line in (git("status", "--porcelain") or "")
             .splitlines() if "__pycache__" not in line]
    evidence = pathlib.Path(os.environ.get("S05B_EVIDENCE_DIR")
                            or ROOT / "evidence")
    evidence.mkdir(parents=True, exist_ok=True)
    raw, suites = [], []
    with tempfile.TemporaryDirectory(prefix="s05b-run-") as td:
        td = pathlib.Path(td)
        env = dict(os.environ, S05B_RUN_ID=run_id,
                   S05B_COMMIT_SHA=head_before,
                   S05B_SOURCE_TREE_HASH=tree_hash,
                   PYTHONDONTWRITEBYTECODE="1")
        for name, script, result_env in (
                ("s05b_search", ROOT / "tests" / "test_s05b_search.py",
                 "S05B_RESULT_JSON"),
                ("s05b2_dual_mode",
                 ROOT / "tests" / "test_s05b2_dual_mode.py",
                 "S05B2_RESULT_JSON"),
                ("s05b21_browser_handoff",
                 ROOT / "tests" / "test_s05b21_browser_handoff.py",
                 "S05B21_RESULT_JSON")):
            suites.append(run_suite(name, script, result_env, td, env,
                                    raw, evidence, head_before, run_id,
                                    tree_hash))
        # Full S05-A regression in isolated copy (historical s05-a
        # evidence in this tree untouched).  Inner binding recorded
        # separately; it is NOT relabelled as this HEAD.
        copy = td / "repo"
        shutil.copytree(REPO / "s05-a", copy / "s05-a",
                        ignore=shutil.ignore_patterns("__pycache__"))
        if (REPO / "dialect-stage3-planning").exists():
            shutil.copytree(REPO / "dialect-stage3-planning",
                            copy / "dialect-stage3-planning",
                            ignore=shutil.ignore_patterns("__pycache__"))
        subprocess.run(["git", "init", "-q"], cwd=str(copy), check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c",
                        "user.name=t", "add", "-A"], cwd=str(copy),
                       check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c",
                        "user.name=t", "commit", "-qm",
                        "regression copy"], cwd=str(copy), check=True)
        ev = td / "s05a-evidence"; ev.mkdir()
        env2 = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                    S05A_EVIDENCE_DIR=str(ev))
        for var in ("S05A_COMMIT_SHA", "S05A_RUN_ID",
                    "S05B_COMMIT_SHA", "S05B_RUN_ID"):
            env2.pop(var, None)
        p2 = subprocess.run([sys.executable,
                             str(copy / "s05-a" / "tests" / "run_all.py")],
                            capture_output=True, text=True, env=env2,
                            timeout=900)
        raw.append(f"===== s05a_full_regression exit={p2.returncode} "
                   f"=====\n" + p2.stdout + p2.stderr)
        data2 = {}
        if (ev / "test_results.json").exists():
            data2 = json.loads((ev / "test_results.json").read_text(
                encoding="utf-8"))
            shutil.copyfile(ev / "test_results.json",
                            evidence /
                            "test_results_s05a_regression.json")
        ok2 = (p2.returncode == 0 and data2.get("failed") == 0
               and data2.get("blocked") == 0
               and data2.get("all_suites_accepted") is True
               and data2.get("total", 0) >= 100
               and data2.get("head_unchanged") is True)
        suites.append({
            "suite": "s05a_full_regression_isolated_copy",
            "exit_code": p2.returncode, "run_id": run_id,
            "commit_sha": head_before, "source_tree_hash": tree_hash,
            "inner_run_id": data2.get("run_id"),
            "inner_commit_sha": data2.get("commit_sha"),
            "inner_head_before": data2.get("head_before"),
            "inner_head_after": data2.get("head_after"),
            "inner_head_unchanged": data2.get("head_unchanged"),
            "total": data2.get("total", 0),
            "passed": data2.get("passed", 0),
            "failed": data2.get("failed", 0),
            "blocked": data2.get("blocked", 0), "accepted": ok2,
            "note": "S05-A sources copied from outer HEAD into an "
                    "isolated git repo; inner SHA is that copy's "
                    "commit, recorded separately, never relabelled",
            "results": []})
    head_after = git_head()
    tree_after, _ = source_tree_hash()
    sys.path.insert(0, str(ROOT))
    from discovery_search import combined_production_stats
    binding_ok = (head_before == head_after
                  and tree_hash == tree_after
                  and all(s["run_id"] == run_id
                          and s["commit_sha"] == head_before
                          and s["source_tree_hash"] == tree_hash
                          for s in suites))
    if stage == "fresh_clone_final_head" and dirty:
        binding_ok = False  # fresh-clone verification must be clean
    combined = {
        "run_id": run_id, "commit_sha": head_before,
        "head_before": head_before, "head_after": head_after,
        "head_final": head_after,
        "head_unchanged": head_before == head_after,
        "source_tree_hash": tree_hash,
        "source_tree_file_count": tree_files,
        "source_tree_hash_after": tree_after,
        "evidence_stage": stage,
        "evidence_binding": (
            "PRECOMMIT: commit_sha is the baseline parent; this is "
            "NOT final-HEAD verification. Authoritative evidence is "
            "the fresh-clone run bound to the final SHA with the "
            "same source_tree_hash, on the evidence branch."
            if stage == "precommit_baseline_bound" else
            "FINAL: all suites executed at commit_sha in this run; "
            "evidence commit SHA (if committed separately) is not "
            "the tested SHA."),
        "working_tree_dirty": bool(dirty),
        "working_tree_changes": dirty,
        "parent_sha": git("rev-parse", "HEAD^"),
        "suite_count": len(suites),
        "total": sum(s["total"] for s in suites),
        "passed": sum(s["passed"] for s in suites),
        "failed": sum(s["failed"] for s in suites),
        "blocked": sum(s["blocked"] for s in suites),
        "all_suites_accepted": all(s["accepted"] for s in suites)
            and binding_ok,
        "suites": suites,
        "production_stats": combined_production_stats(),
        "real_platform_verification":
            "BLOCKED_AWAITING_USER_LOGIN_AND_LIVE_BROWSER",
        "note": "22 candidate links gate A only; authorized/verified/"
                "trainable/real dialect points = 0; fixture browser "
                "tests are not real takeover success"}
    (evidence / "test_results.json").write_text(
        json.dumps(combined, ensure_ascii=False, indent=2),
        encoding="utf-8")
    raw_text = (f"run_id={run_id}\ncommit_sha={head_before}\n"
                f"head_before={head_before}\nhead_after={head_after}\n"
                f"head_final={head_after}\n"
                f"source_tree_hash={tree_hash}\n"
                f"evidence_stage={stage}\n" + "\n".join(raw))
    (evidence / "test_raw_log.txt").write_text(raw_text,
                                               encoding="utf-8")
    (evidence / "production_stats.json").write_text(json.dumps(
        combined["production_stats"], ensure_ascii=False, indent=2),
        encoding="utf-8")
    manifest = {
        "run_id": run_id, "commit_sha": head_before,
        "head_before": head_before, "head_after": head_after,
        "head_final": head_after, "source_tree_hash": tree_hash,
        "evidence_stage": stage,
        "total": combined["total"], "passed": combined["passed"],
        "failed": combined["failed"], "blocked": combined["blocked"],
        "all_suites_accepted": combined["all_suites_accepted"],
        "files": {}}
    for name in ("test_results.json", "test_raw_log.txt",
                 "production_stats.json",
                 "test_results_s05b_search.json",
                 "test_results_s05b2_dual_mode.json",
                 "test_results_s05b21_browser_handoff.json",
                 "test_results_s05a_regression.json"):
        path = evidence / name
        if path.exists():
            manifest["files"][name] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    (evidence / "evidence_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8")
    lines = []
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS.txt" \
                and "__pycache__" not in str(path) \
                and path.suffix != ".pyc":
            lines.append(
                f"{hashlib.sha256(path.read_bytes()).hexdigest()}  "
                f"s05-b/{path.relative_to(ROOT)}")
    # When evidence lives outside the tree (fresh-clone stage), also
    # list the evidence files themselves so their hashes are bound.
    try:
        evidence.resolve().relative_to(ROOT.resolve())
        evidence_inside = True
    except ValueError:
        evidence_inside = False
    if not evidence_inside:
        for path in sorted(evidence.rglob("*")):
            if path.is_file() and path.name != "SHA256SUMS.txt":
                lines.append(
                    f"{hashlib.sha256(path.read_bytes()).hexdigest()}"
                    f"  evidence/{path.relative_to(evidence)}")
    (evidence / "SHA256SUMS.txt").write_text(
        "\n".join(sorted(lines)) + "\n", encoding="utf-8")
    print(json.dumps({k: combined[k] for k in
                      ("run_id", "commit_sha", "source_tree_hash",
                       "evidence_stage", "total", "passed", "failed",
                       "blocked", "all_suites_accepted")},
                     ensure_ascii=False))
    return 0 if combined["all_suites_accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
