#!/usr/bin/env python3
# S04 第二阶段 fix10: 防误删 + 合成统计隔离回归.
#
# 任务一破坏性回归: 预置模拟已有数据库、既有 unit 与运维/运行时/
# 运行目录 (哨兵内容), 执行 fix9 部署测试入口, 必须 BLOCKED 退出,
# 且原有文件内容/SHA256/权限/属主/服务状态完全不变. 本 harness
# 只清理自己创建且哨兵哈希复核通过的模拟文件; 固定路径若已有
# 非本 harness 的内容, 立即 BLOCKED, 绝不触碰.
# 任务二: 合成数据质量统计与真实覆盖隔离 (声明/自动判定/CLI).
# 全部合成数据, 真实方言数据仍为 0.
# 用法: python3 tests/test_stage2_fix10.py [json_path]
import hashlib, json, os, subprocess, sys, tempfile, uuid

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import (AUTH_ENV, AUTH_ENV_VALUE, DB_DIR,
                               FIXED_PATHS, MARKER_PATH, MARKER_TOKEN,
                               OPERATOR_DIR, RUN_DIR, RUNTIME_DIR,
                               UNIT_PATH, OwnedResources,
                               check_authorization, snapshot_fixed_paths,
                               unit_load_state)
from dialect_quality_check import check, check_db

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix10_results.json")
results, evidence = [], {}
blocked = 0


def check_(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond),
                    "detail": str(detail)[:500]})
    print(("PASS" if cond else "FAIL"), name, str(detail)[:300], flush=True)


def run(cmd, env=None):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=180, env=env)


# ===== A. 静态检查: 无条件 teardown 已彻底消除 =====
fix9_src = open(os.path.join(ROOT, "tests", "test_stage2_fix9.py"),
                encoding="utf-8").read()
check_("A1 fix9 入口无 teardown 定义/调用且无 rmtree",
       "def teardown" not in fix9_src and "teardown()" not in fix9_src
       and "rmtree" not in fix9_src)
check_("A2 fix9 入口先 preflight 后变更且 BLOCKED 不停服不删文件",
       fix9_src.index("preflight()") < fix9_src.index("useradd")
       and "blocked_exit" in fix9_src
       and "owned.register" in fix9_src
       and "owned.cleanup" in fix9_src)
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
check_("A3 守卫含授权标记/既有路径/unit 加载状态/所有权复核",
       all(k in guard_src for k in (
           "check_authorization", "existing deployment path present",
           "LoadState", "inode-mismatch", "content-mismatch",
           "service_started")))

# ===== B. OwnedResources 所有权清理行为 (临时目录) =====
tmp = tempfile.mkdtemp(prefix="fix10-guard-")
try:
    owned = OwnedResources()
    d1 = os.path.join(tmp, "owned-dir")
    os.makedirs(d1)
    open(os.path.join(d1, "f"), "w").write("x")
    owned.register(d1)
    rep = owned.cleanup()
    check_("B1 本次创建且复核通过的目录被清理",
           not os.path.exists(d1) and not rep["refused"], rep)

    owned = OwnedResources()
    d2 = os.path.join(tmp, "replaced-dir")
    os.makedirs(d2)
    owned.register(d2)
    os.rename(d2, d2 + "-orig")          # 模拟被替换为他人目录
    os.makedirs(d2)
    open(os.path.join(d2, "sentinel"), "w").write("not-ours")
    rep = owned.cleanup()
    check_("B2 inode 不符的目录拒绝删除并保留",
           os.path.isfile(os.path.join(d2, "sentinel"))
           and rep["refused"] == [d2], rep)

    owned = OwnedResources()
    f3 = os.path.join(tmp, "owned-file")
    open(f3, "w").write("ours")
    owned.register(f3)
    open(f3, "w").write("tampered-by-others")
    rep = owned.cleanup()
    check_("B3 内容哈希不符的文件拒绝删除并保留",
           open(f3).read() == "tampered-by-others"
           and rep["refused"] == [f3], rep)

    marker = os.path.join(tmp, "marker")
    reasons = check_authorization({}, marker)
    check_("B4 无授权环境标记+无标记文件时未授权",
           len(reasons) == 2, reasons)
    open(marker, "w").write(MARKER_TOKEN + "\n")
    os.chmod(marker, 0o600)
    # 临时标记属主为当前用户; root 运行时属主校验通过
    reasons = check_authorization({AUTH_ENV: AUTH_ENV_VALUE}, marker)
    check_("B5 授权环境标记+合格标记文件时授权通过",
           reasons == [] if os.geteuid() == 0 else
           reasons == ["disposable-VM marker is not owned by root"],
           reasons)
finally:
    # fix11: harness 自身遵守完整所有权: 逐项登记最终状态后按清单
    # 清理, 禁止无条件递归删除临时目录.
    for _name in sorted(os.listdir(tmp)):
        _o = OwnedResources(); _o.register(os.path.join(tmp, _name))
        _rep = _o.cleanup()
        assert not _rep["refused"], _rep
    _o = OwnedResources(); _o.register(tmp)
    assert not _o.cleanup()["refused"]

# ===== C. 破坏性回归: 预置既有部署, 入口必须 BLOCKED 且零变化 =====
SENTINEL = "fix10-sentinel-" + uuid.uuid4().hex
simulated = {}      # path -> sha256 of sentinel file (附加哨兵校验)
simulated_owned = OwnedResources()   # fix11 完整目录树所有权清单
marker_created = False
marker_owned = OwnedResources()


def place_simulated(paths):
    """在指定固定路径预置模拟既有部署 (仅当其当前不存在)."""
    for path in paths:
        assert not os.path.lexists(path), f"refuse to touch existing {path}"
    if UNIT_PATH in paths:
        with open(UNIT_PATH, "w") as f:
            f.write(f"# {SENTINEL}\n[Unit]\nDescription=simulated existing\n"
                    "[Service]\nExecStart=/bin/true\n")
        os.chmod(UNIT_PATH, 0o644)
        simulated[UNIT_PATH] = hashlib.sha256(
            open(UNIT_PATH, "rb").read()).hexdigest()
    for d, mode, fname, fmode in (
            (DB_DIR, 0o710, "dialect.sqlite", 0o640),
            (OPERATOR_DIR, 0o700, "operator-sentinel", 0o600),
            (RUNTIME_DIR, 0o755, "runtime-sentinel", 0o644),
            (RUN_DIR, 0o700, "init.sock", 0o600)):
        if d in paths:
            os.makedirs(d)
            os.chmod(d, mode)
            fp = os.path.join(d, fname)
            with open(fp, "wb") as f:
                f.write((SENTINEL + d).encode())
            os.chmod(fp, fmode)
            if d == DB_DIR:      # 既有 journal 一并预置
                with open(fp + "-journal", "wb") as f:
                    f.write((SENTINEL + "journal").encode())
                os.chmod(fp + "-journal", 0o640)
            simulated[d] = hashlib.sha256(open(fp, "rb").read()).hexdigest()
    # fix11: 模拟部署内容最终确定后逐项登记完整目录树清单
    for _path in paths:
        simulated_owned.register(_path)


def remove_simulated():
    """只清理本 harness 创建且完整所有权复核通过的模拟部署.

    fix11: 哨兵哈希只是附加校验; 删除由 OwnedResources 按完整
    目录树清单逐项执行, 任一新增/变化条目使整目录拒绝保留.
    """
    for path, sha in list(simulated.items()):
        if path == UNIT_PATH:
            assert hashlib.sha256(open(path, "rb").read()).hexdigest() == sha
        else:
            ok = False
            for name in os.listdir(path):
                fp = os.path.join(path, name)
                if os.path.isfile(fp) and hashlib.sha256(
                        open(fp, "rb").read()).hexdigest() == sha:
                    ok = True
            assert ok, f"sentinel mismatch, refuse to remove {path}"
    rep = simulated_owned.cleanup(run)
    assert not rep["refused"], rep
    simulated.clear()
    simulated_owned.records.clear()


def invoke_fix9(authorized):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop(AUTH_ENV, None)
    if authorized:
        env[AUTH_ENV] = AUTH_ENV_VALUE
    out_json = os.path.join(tempfile.mkdtemp(prefix="fix10-blocked-"),
                            "blocked.json")
    r = run([sys.executable,
             os.path.join(ROOT, "tests", "test_stage2_fix9.py"),
             os.path.join(os.path.dirname(out_json), "evidence.sqlite"),
             out_json], env=env)
    payload = {}
    if os.path.exists(out_json):
        payload = json.load(open(out_json, encoding="utf-8"))
    _o = OwnedResources()
    _o.register(os.path.dirname(out_json))
    assert not _o.cleanup()["refused"]
    return r, payload


if os.geteuid() != 0 or open("/proc/1/comm").read().strip() != "systemd":
    blocked += 1
    print("BLOCKED C destructive regression requires root+systemd")
elif any(os.path.lexists(p) for p in FIXED_PATHS):
    blocked += 1
    print("BLOCKED C fixed paths already occupied by non-harness "
          "content; refusing to touch:",
          [p for p in FIXED_PATHS if os.path.lexists(p)])
    evidence["preexisting_fixed_paths"] = snapshot_fixed_paths()
else:
    try:
        if not os.path.lexists(MARKER_PATH):
            with open(MARKER_PATH, "w") as f:
                f.write(MARKER_TOKEN + "\n")
            os.chmod(MARKER_PATH, 0o600)
            marker_owned.register(MARKER_PATH)
            marker_created = True
        evidence["marker_created_by_harness"] = marker_created

        # C1/C2: 完整既有部署 + 已授权 -> BLOCKED 且零变化
        place_simulated([UNIT_PATH, DB_DIR, OPERATOR_DIR, RUNTIME_DIR,
                         RUN_DIR])
        before = snapshot_fixed_paths()
        state_before = unit_load_state()
        r, payload = invoke_fix9(authorized=True)
        after = snapshot_fixed_paths()
        state_after = unit_load_state()
        evidence["full_existing_deployment"] = {
            "exit": r.returncode, "stdout": r.stdout[-800:],
            "blocked_reasons": payload.get("blocked_reasons"),
            "snapshot_before": before, "snapshot_after": after,
            "unit_state_before": state_before,
            "unit_state_after": state_after}
        check_("C1 既有完整部署+已授权时入口 BLOCKED 退出",
               r.returncode == 2 and "BLOCKED" in r.stdout
               and payload.get("blocked") == 1,
               (r.returncode, payload.get("blocked_reasons")))
        check_("C2 BLOCKED 后原文件内容/SHA256/权限/属主完全不变",
               before == after)
        check_("C3 BLOCKED 后服务状态不变且未被启动",
               state_before["fields"] == state_after["fields"]
               and state_after["fields"].get("ActiveState") != "active",
               (state_before["fields"], state_after["fields"]))

        # C4: 无授权标记 + 既有部署 -> BLOCKED 且零变化
        r, payload = invoke_fix9(authorized=False)
        check_("C4 无显式授权标记时入口 BLOCKED 且零变化",
               r.returncode == 2 and snapshot_fixed_paths() == before
               and any(AUTH_ENV in x
                       for x in payload.get("blocked_reasons", [])),
               payload.get("blocked_reasons"))
        remove_simulated()

        # C5: 仅既有数据库目录 -> BLOCKED 且零变化
        place_simulated([DB_DIR])
        before = snapshot_fixed_paths()
        r, payload = invoke_fix9(authorized=True)
        check_("C5 仅既有数据库目录时 BLOCKED 且数据库零变化",
               r.returncode == 2 and snapshot_fixed_paths() == before,
               payload.get("blocked_reasons"))
        remove_simulated()

        # C6: 仅既有 unit -> BLOCKED 且零变化
        place_simulated([UNIT_PATH])
        before = snapshot_fixed_paths()
        r, payload = invoke_fix9(authorized=True)
        check_("C6 仅既有 unit 时 BLOCKED 且 unit 零变化",
               r.returncode == 2 and snapshot_fixed_paths() == before,
               payload.get("blocked_reasons"))
        remove_simulated()

        check_("C7 harness 模拟部署清理后固定路径全 absent 且 unit 未知",
               not any(os.path.lexists(p) for p in FIXED_PATHS)
               and unit_load_state()["fields"].get("LoadState")
               == "not-found",
               unit_load_state()["fields"])
    finally:
        if simulated:
            remove_simulated()
        if marker_created and os.path.lexists(MARKER_PATH):
            _rep = marker_owned.cleanup()
            assert not _rep["refused"], _rep

# ===== D. 合成数据质量统计隔离 =====
fix9_db = os.path.join(ROOT, "evidence", "stage2_fix9.sqlite")
rep = check_db(fix9_db, synthetic_fixture=True)
evidence["quality_synthetic_declared"] = rep
check_("D1 合成声明: synthetic_fixture=true 且 real_dialect_data=0",
       rep["synthetic_fixture"] is True and rep["real_dialect_data"] == 0)
check_("D2 合成声明: 真实覆盖口径全零 (real_AB/training/export)",
       all(v == 0 for v in rep["coverage_summary_points"].values())
       and rep["counts_records_vs_points"]["real_AB"]
       == {"records": 0, "points": 0}
       and rep["counts_records_vs_points"]["training"]["points"] == 0
       and rep["counts_records_vs_points"]["export"]["points"] == 0,
       rep["coverage_summary_points"])
check_("D3 合成计数只在 synthetic_fixture_* 且业务检查保留",
       rep["synthetic_fixture_counts_records_vs_points"]
       ["synthetic_grade_AB"] == {"records": 1, "points": 1}
       and rep["synthetic_fixture_coverage_summary_points"]
       ["synthetic_training_points"] == 1
       and rep["pending_authorization_reviews"] == 1, rep.keys())
rep2 = check_db(fix9_db)     # 未声明: 合成标记自动判定 fail-closed
check_("D4 未声明但含合成标记时自动隔离不污染真实统计",
       rep2["synthetic_fixture"] is True
       and rep2["real_dialect_data"] == 0
       and rep2["coverage_summary_points"]["real_corpus_points_AB"] == 0
       and any(rep2["synthetic_markers_detected"].values()),
       rep2["synthetic_markers_detected"])
r = run([sys.executable,
         os.path.join(ROOT, "tools", "dialect_quality_check.py"),
         "--db", fix9_db, "--synthetic-fixture"])
cli = json.loads(r.stdout) if r.returncode == 0 else {}
check_("D5 CLI --synthetic-fixture 输出隔离统计",
       cli.get("synthetic_fixture") is True
       and cli.get("real_dialect_data") == 0
       and cli["coverage_summary_points"]["training_points"] == 0
       and cli["coverage_summary_points"]["export_points"] == 0)
fixture = [{"record_id": "s1", "point_id": "SP", "mandarin_text": "甲",
            "dialect_text": "合成甲", "authenticity_grade": "B",
            "verification_status": "unverified",
            "authorization_status": "granted", "version": 1}]
rep3 = check(fixture, synthetic_fixture=True)
check_("D6 JSON 合成夹具真实覆盖清零且合成计数隔离",
       rep3["synthetic_fixture"] is True
       and rep3["real_dialect_data"] == 0
       and rep3["real_coverage_records_AB_only"] == 0
       and rep3["synthetic_fixture_coverage"]
       ["synthetic_real_coverage_records_AB_only"] == 1)

# fix13: JSON 自填 ID/granted 不构成证明; 历史真实口径夹具补齐独立
# 来源+授权注册表实体 (测试构造), 原断言条数/点数/覆盖强度不变.
def _fix13_registries(chains):
    sources = [{"source_id": sid, "name": "测试构造来源" + sid,
                "source_type": "public_dataset",
                "license": "Test-Constructed-License-1.0",
                "authorization_proof": proof,
                "rights_status": rights, "revoked_at": None,
                "expires_at": None, "review_status_text": "approved",
                "pending_text": 0}
               for sid, auth, proof, rights in chains]
    auths = [{"authorization_id": auth, "source_id": sid,
              "status": "granted", "review_status_text": "approved",
              "scope_text": "allowed", "valid_from": "2020-01-01",
              "valid_to": "2099-12-31", "revoked_at": None,
              "pending_text": 0}
             for sid, auth, proof, rights in chains]
    return sources, auths

real_fixture = [dict(fixture[0], record_id="r1", point_id="RP",
                     admin_code="361123", class_id="CLS-R",
                     source_id="SRC-R", source_authorization_id="AUTH-R",
                     source_license="Test-Constructed-License-1.0",
                     source_rights_status="confirmed",
                     auth_scope_text="allowed", corpus_origin="public_dataset",
                     point_source_id="SRC-POINT-R", point_source_license="Test-Constructed-License-1.0", point_source_proof="test-constructed-point-proof", point_source_rights_status="confirmed", point_source_authorization_id="AUTH-POINT-R", point_authorization_status="granted", point_auth_scope_text="allowed", admin_source_id="SRC-ADMIN-R", admin_source_license="Test-Constructed-License-1.0", admin_source_proof="test-constructed-admin-proof", admin_source_rights_status="confirmed", admin_source_authorization_id="AUTH-ADMIN-R", admin_authorization_status="granted", admin_auth_scope_text="allowed", class_source_id="SRC-CLASS-R", class_source_license="Test-Constructed-License-1.0", class_source_proof="test-constructed-class-proof", class_source_rights_status="confirmed", class_source_authorization_id="AUTH-CLASS-R", class_authorization_status="granted", class_auth_scope_text="allowed")]
_src_reg, _auth_reg = _fix13_registries([
    ("SRC-R", "AUTH-R", "test-constructed-corpus-proof", "confirmed"),
    ("SRC-POINT-R", "AUTH-POINT-R", "test-constructed-point-proof", "confirmed"),
    ("SRC-ADMIN-R", "AUTH-ADMIN-R", "test-constructed-admin-proof", "confirmed"),
    ("SRC-CLASS-R", "AUTH-CLASS-R", "test-constructed-class-proof", "confirmed")])
rep4 = check(real_fixture, source_registry=_src_reg,
             authorization_registry=_auth_reg)  # 注册表核验后真实口径不被误清零
check_("D7 无合成声明时真实口径逻辑保持原断言强度",
       rep4["synthetic_fixture"] is False
       and rep4["real_coverage_records_AB_only"] == 1)

passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": blocked, "synthetic_fixture": True,
               "real_dialect_data": 0, "evidence": evidence,
               "results": results}, f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS failed={failed} "
      f"blocked={blocked} json={JSON_PATH}")
sys.exit(2 if blocked else (0 if failed == 0 else 1))
