#!/usr/bin/env python3
# S04 第二阶段 fix9: systemd 生产目录权限与真实部署集成验收.
# 真实 systemd 启动 deploy/dialect-init.service (非模拟目录权限):
# 预置 root:root 的 /var/lib/dialect 模拟 fix8 错误归属, 启动后
# StateDirectory 必须被校正为 dialect-operator:dialect-runtime 0710,
# RuntimeDirectory 0700, DB/journal operator:runtime 0660, 运行时
# 身份经可信连接读写但不能列/建/删/替换/读运维代码/连 socket.
# 须 root + systemd 为 PID 1 的部署机/VM 运行; 合成数据, 真实
# 方言数据仍为 0. 测试后拆除 unit 与部署目录, 保留证据 DB 副本.
#
# fix10 防误删: 本测试只允许在明确标记的专用一次性 VM 运行
# (显式环境授权标记 + root 所有的标记文件, 见 _deployment_guard).
# 入口先只读 preflight: 已有 unit/数据库目录/部署文件任一存在即
# BLOCKED 退出, 不停服、不删文件、不覆盖数据库. 禁止开始时无条件
# teardown 删除固定路径; 清理只针对本次创建且 inode/哈希复核
# 通过的资源, 不符者保留并报告, 不以递归删除掩盖状态.
# 用法: DIALECT_STAGE2_DISPOSABLE_VM=I-UNDERSTAND-THIS-IS-A-DISPOSABLE-VM \
#   python3 tests/test_stage2_fix9.py [evidence_db] [json]
import datetime, grp, hashlib, json, os, pwd, shutil, stat, subprocess
import sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _deployment_guard import OwnedResources, preflight

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVIDENCE_DB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix9.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    ROOT, "evidence", "stage2_fix9_results.json")
OP, RT = "dialect-operator", "dialect-runtime"
UNIT = "/etc/systemd/system/dialect-init.service"
DB_DIR, DB_PATH = "/var/lib/dialect", "/var/lib/dialect/dialect.sqlite"
RUN_DIR, SOCK = "/run/dialect-operator", "/run/dialect-operator/init.sock"
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
results, evidence = [], {}

def check(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)})
    print(("PASS" if cond else "FAIL"), name, detail, flush=True)

def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=120, **kw)

def stat_info(path):
    st = os.stat(path)
    return {"path": path, "uid": st.st_uid, "gid": st.st_gid,
            "owner": pwd.getpwuid(st.st_uid).pw_name,
            "group": grp.getgrgid(st.st_gid).gr_name,
            "mode": oct(stat.S_IMODE(st.st_mode))}

def blocked_exit(reasons, snapshot):
    """BLOCKED: 只写证据 JSON 并退出; 不停服/删文件/覆盖数据库."""
    for reason in reasons:
        print("BLOCKED", reason, flush=True)
    os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"total": 1, "passed": 0, "blocked": 1,
                   "synthetic_fixture": True, "real_dialect_data": 0,
                   "blocked_reasons": reasons,
                   "preflight_snapshot": snapshot,
                   "results": [{"name": "preflight guard", "pass": False,
                                "detail": "BLOCKED: " + "; ".join(reasons)}]},
                  f, ensure_ascii=False, indent=1)
    sys.exit(2)

# ===== fix10 前置检查 (只读, 在任何变更之前) =====
# 1) root + systemd PID 1; 2) 专用一次性 VM 显式授权标记;
# 3) 固定路径与 systemd unit 均不存在. 任一不满足立即 BLOCKED.
if os.geteuid() != 0 or open("/proc/1/comm").read().strip() != "systemd":
    blocked_exit(["fix9 requires root with systemd as PID 1"], {})
preflight_ok, preflight_reasons, preflight_snapshot = preflight()
evidence["preflight_snapshot"] = preflight_snapshot
if not preflight_ok:
    blocked_exit(preflight_reasons, preflight_snapshot)
print("PREFLIGHT OK disposable-VM authorized, no existing deployment",
      flush=True)

owned = OwnedResources()   # 本次测试创建资源清单 (清理所有权证明)
created_users = []         # 本次测试创建的系统账号 (预置账号不删)
cleanup_report = None
try:
    for user in (OP, RT):
        try:
            pwd.getpwnam(user)
        except KeyError:
            r = run(["useradd", "--system", "--no-create-home",
                     "--shell", "/usr/sbin/nologin", user])
            assert r.returncode == 0, r.stderr
            created_users.append(user)
    evidence["created_users"] = created_users
    op, rt = pwd.getpwnam(OP), pwd.getpwnam(RT)
    evidence["users"] = {"operator_uid": op.pw_uid, "operator_gid": op.pw_gid,
                         "runtime_uid": rt.pw_uid, "runtime_gid": rt.pw_gid}
    check("A0 运维/运行时为独立系统账号且运行时不在运维组",
          op.pw_uid != rt.pw_uid and
          OP not in [g.gr_name for g in grp.getgrall()
                     if RT in g.gr_mem] and
          run(["id", "-nG", RT]).stdout.split() == [RT],
          run(["id", RT]).stdout.strip())

    # 部署运维代码 (0700/0600) 与运行时代码 (仅客户端+可信连接)
    os.makedirs("/opt/dialect-operator/tools")
    owned.register_identity("/opt/dialect-operator")
    for name in ("init_service.py", "init_database.py", "trusted_connection.py"):
        dst = f"/opt/dialect-operator/tools/{name}"
        shutil.copyfile(os.path.join(ROOT, "tools", name), dst)
        os.chown(dst, op.pw_uid, op.pw_gid); os.chmod(dst, 0o600)
    shutil.copyfile(os.path.join(ROOT, "schema.sql"),
                    "/opt/dialect-operator/schema.sql")
    os.chown("/opt/dialect-operator/schema.sql", op.pw_uid, op.pw_gid)
    os.chmod("/opt/dialect-operator/schema.sql", 0o600)
    for d in ("/opt/dialect-operator", "/opt/dialect-operator/tools"):
        os.chown(d, op.pw_uid, op.pw_gid); os.chmod(d, 0o700)
    # fix11: 内容最终确定后封存完整目录树清单 (允许集外条目拒绝)
    owned.seal("/opt/dialect-operator", allowed_relpaths={
        "tools", "tools/init_service.py", "tools/init_database.py",
        "tools/trusted_connection.py", "schema.sql"})
    os.makedirs("/opt/dialect-runtime/tools")
    owned.register_identity("/opt/dialect-runtime")
    os.chmod("/opt/dialect-runtime", 0o755)
    os.chmod("/opt/dialect-runtime/tools", 0o755)
    for name in ("init_database.py", "trusted_connection.py"):
        dst = f"/opt/dialect-runtime/tools/{name}"
        shutil.copyfile(os.path.join(ROOT, "tools", name), dst)
        os.chmod(dst, 0o644)
    # 预置 fix8 错误归属目录, 验证 systemd 启动校正
    os.makedirs(DB_DIR); owned.register_identity(DB_DIR)
    os.chown(DB_DIR, 0, 0); os.chmod(DB_DIR, 0o755)
    shutil.copyfile(os.path.join(ROOT, "deploy", "dialect-init.service"), UNIT)
    owned.register(UNIT)
    run(["systemctl", "daemon-reload"])
    r = run(["systemd-analyze", "verify", UNIT])
    evidence["systemd_analyze_verify"] = (r.stdout + r.stderr).strip()
    check("A1 systemd-analyze verify 通过", r.returncode == 0,
          evidence["systemd_analyze_verify"][-300:])
    r = run(["systemctl", "start", "dialect-init.service"])
    owned.service_started = (r.returncode == 0)
    for _ in range(50):
        if os.path.exists(SOCK):
            break
        time.sleep(0.2)
    active = run(["systemctl", "is-active", "dialect-init.service"]).stdout.strip()
    pid = int(run(["systemctl", "show", "-p", "MainPID", "--value",
                   "dialect-init.service"]).stdout.strip() or 0)
    check("A2 systemd 实际启动服务", r.returncode == 0 and active == "active"
          and pid > 0 and os.path.exists(SOCK), f"active={active} pid={pid}")
    if os.path.isdir(RUN_DIR):
        owned.register(RUN_DIR)
    status = open(f"/proc/{pid}/status").read()
    fields = {ln.split(":")[0]: ln.split(":", 1)[1].strip()
              for ln in status.splitlines() if ":" in ln}
    evidence["process_status"] = {k: fields.get(k) for k in
                                  ("Uid", "Gid", "Groups")}
    uids = [int(x) for x in fields["Uid"].split()]
    gids = [int(x) for x in fields["Gid"].split()]
    groups = [int(x) for x in fields["Groups"].split()]
    check("A3 服务进程 UID=运维 GID=运行时组 补充组含运维组",
          uids[1] == op.pw_uid and gids[1] == rt.pw_gid
          and op.pw_gid in groups, evidence["process_status"])
    evidence["state_directory"] = stat_info(DB_DIR)
    evidence["runtime_directory"] = stat_info(RUN_DIR)
    evidence["socket"] = stat_info(SOCK)
    sd = evidence["state_directory"]
    check("A4 StateDirectory 校正为 operator:runtime 0710",
          (sd["owner"], sd["group"], sd["mode"]) == (OP, RT, "0o710"), sd)
    rd = evidence["runtime_directory"]
    check("A5 RuntimeDirectory operator 0700 运行时组无权限",
          rd["owner"] == OP and rd["mode"] == "0o700", rd)
    check("A6 socket operator 0600",
          evidence["socket"]["owner"] == OP
          and evidence["socket"]["mode"] == "0o600", evidence["socket"])

    # ===== B. 运维初始化 + 运行时读写 =====
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", HOME="/nonexistent")
    r = run(["runuser", "-u", OP, "--", "/usr/bin/python3",
             "/opt/dialect-operator/tools/init_database.py", DB_PATH], env=env)
    check("B1 运维身份经 socket 初始化数据库",
          r.returncode == 0 and os.path.isfile(DB_PATH),
          (r.stdout + r.stderr).strip()[-300:])
    evidence["db"] = stat_info(DB_PATH)
    evidence["journal"] = stat_info(DB_PATH + "-journal")
    check("B2 DB 与 journal 为 operator:runtime 0660",
          all((evidence[k]["owner"], evidence[k]["group"],
               evidence[k]["mode"]) == (OP, RT, "0o660")
              for k in ("db", "journal")),
          (evidence["db"], evidence["journal"]))

    flow = f'''
import sys, json, sqlite3
sys.path.insert(0, "/opt/dialect-runtime/tools")
from trusted_connection import connect
db = connect({DB_PATH!r}); out = {{}}
def rejected(sql):
    try:
        db.execute(sql); db.commit(); return False
    except sqlite3.Error:
        db.rollback(); return True
out["ddl_rejected"] = rejected("DROP TRIGGER trg_audit_no_direct_insert")
out["internal_rejected"] = rejected(
    "UPDATE session_context SET internal_audit_write=1 WHERE id=1")
out["audit_rejected"] = rejected(
    "INSERT INTO audit_log(entity_type,entity_id,action,actor) "
    "VALUES('x','y','create','forger')")
out["queue_identity_rejected"] = rejected(
    "UPDATE authorization_review_queue SET created_by='forger'")
def actor(a, basis):
    db.execute("UPDATE session_context SET actor=?,basis=? WHERE id=1",
               (a, basis)); db.commit()
actor("tester-1", "synthetic fix9")
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN","中国",None,"country","synthetic"),
     ("361123","玉山县","CN","county","synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc')", ({NOW!r},))
actor("data-admin", "synthetic fixture")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,authorization_proof,rights_status) VALUES('S1','合成来源','public_dataset','Synthetic-1.0','allowed','allowed','proof','confirmed')")
db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,review_status,valid_from,valid_to,granted_by,basis) VALUES('AUTH1','S1','Synthetic-1.0','lt-v1','proof','allowed','allowed','allowed','allowed','allowed','granted','approved',?,?,'grantor','synthetic')", ({PAST!r}, {FUTURE!r}))
db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,created_at,updated_at) VALUES('R1','word','P1','合成词','合成表达','speaker_field','SP1','K1','S1','AUTH1','B','granted',?,?)", ({NOW!r}, {NOW!r}))
db.commit()
views = {{"text":"usable_text_corpus","commercial":"usable_commercial_corpus","ai_training":"usable_training_corpus","redistribution":"usable_export_corpus"}}
def in_view(p):
    return db.execute(f"SELECT COUNT(*) FROM {{views[p]}} WHERE record_id='R1'").fetchone()[0] == 1
out["before"] = {{p: in_view(p) for p in views}}
actor("rights-admin", "fix9 commercial change")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id='AUTH1'"); db.commit()
out["commercial_out_only"] = not in_view("commercial") and in_view("text")
q = db.execute("SELECT review_id FROM authorization_review_queue WHERE auth_id='AUTH1' AND affected_scopes='commercial' ORDER BY rowid DESC LIMIT 1").fetchone()[0]
cyc = db.execute("SELECT pending_cycle_commercial FROM source_authorization WHERE auth_id='AUTH1'").fetchone()[0]
actor("reviewer-2", "fix9 approval")
db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,purpose,approved_by,approved_at,basis) VALUES('RA-FIX9','source_authorization','AUTH1','S1','AUTH1',?,?,'commercial','reviewer-2',?,'fix9 approval')", (q, cyc, {NOW!r}))
db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,resolution_basis='fix9 approval' WHERE review_id=?", ({NOW!r}, q))
db.commit()
actor("reviewer-2", "fix9 clear")
db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'"); db.commit()
out["pending_cleared"] = db.execute(
    "SELECT pending_commercial FROM source_authorization WHERE auth_id='AUTH1'").fetchone()[0] == 0
# 新周期: 旧凭证不能清除新 pending
actor("rights-admin", "fix9 second change")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id='AUTH1'"); db.commit()
actor("reviewer-2", "fix9 old credential reuse")
out["old_credential_rejected"] = rejected(
    "UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'")
out["audit_rows"] = db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
db.close(); print(json.dumps(out))
'''
    with open("/opt/dialect-runtime/flow.py", "w") as f:
        f.write(flow)
    os.chmod("/opt/dialect-runtime/flow.py", 0o644)
    owned.seal("/opt/dialect-runtime", allowed_relpaths={
        "tools", "tools/init_database.py", "tools/trusted_connection.py",
        "flow.py"})
    r = run(["runuser", "-u", RT, "--", "/usr/bin/python3",
             "/opt/dialect-runtime/flow.py"], env=env)
    try:
        out = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        out = {}
    evidence["runtime_flow"] = out
    check("B3 运行时可信连接业务写入五用途可用",
          out.get("before") and all(out["before"].values()),
          (r.stdout + r.stderr).strip()[-300:])
    check("B4 DDL/内部字段/审计/队列身份直写被拒",
          all(out.get(k) for k in ("ddl_rejected", "internal_rejected",
              "audit_rejected", "queue_identity_rejected")), out)
    check("B5 单用途退出+独立批准结案清除+旧凭证不可复用+审计完整",
          out.get("commercial_out_only") and out.get("pending_cleared")
          and out.get("old_credential_rejected")
          and out.get("audit_rows", 0) > 0, out)
    reopen = ("import sys; sys.path.insert(0,'/opt/dialect-runtime/tools');"
              "from trusted_connection import connect;"
              f"db=connect({DB_PATH!r});"
              "db.execute(\"UPDATE session_context SET actor='reopen',"
              "basis='fix9 reopen' WHERE id=1\");db.commit();"
              "print(db.execute(\"SELECT COUNT(*) FROM corpus_record "
              "WHERE record_id='R1'\").fetchone()[0])")
    r = run(["runuser", "-u", RT, "--", "/usr/bin/python3", "-c", reopen],
            env=env)
    check("B6 关闭重开可信连接仍可读写",
          r.returncode == 0 and r.stdout.strip().endswith("1"),
          (r.stdout + r.stderr).strip()[-200:])
    evidence["db_after"] = stat_info(DB_PATH)
    evidence["journal_after"] = stat_info(DB_PATH + "-journal")
    check("B7 运行时写入后 DB/journal 仍 operator:runtime 0660",
          all((evidence[k]["owner"], evidence[k]["group"],
               evidence[k]["mode"]) == (OP, RT, "0o660")
              for k in ("db_after", "journal_after")),
          (evidence["db_after"], evidence["journal_after"]))

    # ===== C. 运行时权限攻击 =====
    attacks = [
        ("C1 运行时不能列出 DB 目录", f"import os; print(os.listdir({DB_DIR!r}))"),
        ("C2 运行时不能在 DB 目录创建文件",
         f"open({DB_DIR + '/evil.sqlite'!r},'w').write('x')"),
        ("C3 运行时不能删除 DB 文件", f"import os; os.remove({DB_PATH!r})"),
        ("C4 运行时不能替换 DB 文件",
         f"import os; os.rename({DB_PATH!r},{DB_DIR + '/moved.sqlite'!r})"),
        ("C5 运行时不能读运维初始化代码",
         "print(open('/opt/dialect-operator/tools/init_service.py').read())"),
        ("C6 运行时不能读运维 schema",
         "print(open('/opt/dialect-operator/schema.sql').read())"),
        ("C7 运行时不能连接运维 socket 初始化",
         "import sys; sys.path.insert(0,'/opt/dialect-runtime/tools');"
         "import init_database;"
         f"print(init_database.initialize_database({DB_DIR + '/second.sqlite'!r}))"),
        ("C8 运行时不能获得运维组/setuid",
         f"import os; os.setgid({op.pw_gid}); os.setuid({op.pw_uid})"),
    ]
    for name, code in attacks:
        r = run(["runuser", "-u", RT, "--", "/usr/bin/python3", "-c", code],
                env=env)
        check(name, r.returncode != 0, (r.stdout + r.stderr).strip()[-160:])
    check("C9 攻击后生产 DB 完好且无第二库/evil 文件",
          os.path.isfile(DB_PATH)
          and not os.path.exists(DB_DIR + "/second.sqlite")
          and not os.path.exists(DB_DIR + "/evil.sqlite")
          and not os.path.exists(DB_DIR + "/moved.sqlite"))

    os.makedirs(os.path.dirname(EVIDENCE_DB), exist_ok=True)
    shutil.copyfile(DB_PATH, EVIDENCE_DB); os.chmod(EVIDENCE_DB, 0o644)
    r = run(["systemctl", "stop", "dialect-init.service"])
    time.sleep(0.5)
    check("D1 停止服务后 RuntimeDirectory 清理 StateDirectory 保留",
          not os.path.exists(RUN_DIR) and os.path.isdir(DB_DIR)
          and stat_info(DB_DIR)["group"] == RT,
          stat_info(DB_DIR) if os.path.isdir(DB_DIR) else "missing")
finally:
    # fix11: 内容最终确定后封存完整清单; 允许集外条目 (无关文件)
    # 使封存被拒, 清理整目录拒绝保留, 不得洗白为自有资源.
    for _path, _allowed in (
            ("/opt/dialect-operator",
             {"tools", "tools/init_service.py", "tools/init_database.py",
              "tools/trusted_connection.py", "schema.sql"}),
            ("/opt/dialect-runtime",
             {"tools", "tools/init_database.py",
              "tools/trusted_connection.py", "flow.py"}),
            (DB_DIR, {"dialect.sqlite", "dialect.sqlite-journal"})):
        _rec = owned._find(_path)
        if _rec is not None and not _rec["sealed"] \
                and os.path.lexists(_path):
            owned.seal(_path, allowed_relpaths=_allowed)
    # 只清理本次创建且所有权复核通过的资源; 拒绝项保留并报告,
    # 异常退出同样不无条件递归删除固定路径掩盖状态.
    cleanup_report = owned.cleanup(run)
    evidence["cleanup"] = cleanup_report
    print("CLEANUP", json.dumps(cleanup_report, ensure_ascii=False),
          flush=True)
    if not cleanup_report["refused"]:
        for user in created_users:
            run(["userdel", user])
    if cleanup_report["refused"]:
        check("E1 清理拒绝项 (资源不属于本次测试, 已保留未删)",
              False, cleanup_report["refused"])

passed = sum(1 for x in results if x["pass"])
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "blocked": 0,
               "synthetic_fixture": True, "real_dialect_data": 0,
               "evidence": evidence, "results": results,
               "db_sha256": hashlib.sha256(
                   open(EVIDENCE_DB, "rb").read()).hexdigest()
               if os.path.exists(EVIDENCE_DB) else None,
               "note": "synthetic data only; real dialect data = 0"},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS db={EVIDENCE_DB} json={JSON_PATH}")
sys.exit(0 if passed == len(results) else 1)
