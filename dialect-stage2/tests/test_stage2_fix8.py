#!/usr/bin/env python3
# S04 第二阶段 fix8: 运维初始化真实 OS 身份认证攻击测试.
# 真实进程 + 真实 UID 隔离 (root harness 降权): 运维 www-data(33),
# 运行时 nobody(65534). 运维代码/schema 0700/0600 独占, socket
# 目录 0700/socket 0600, DB 目录 0710, DB 0660. SO_PEERCRED 校验
# peer UID == 运维 UID. 环境变量伪造/import/CLI/直连 socket 均须
# 被实际权限拒绝. 合成数据, 真实方言数据仍为 0.
# 用法: python3 tests/test_stage2_fix8.py [evidence_db] [json]
# 须以 root 运行 harness (生产 daemon 由 systemd 以运维账号启动).
import datetime, hashlib, json, os, shutil, socket, sqlite3, subprocess
import sys, tempfile, time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
EVIDENCE_DB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix8.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(
    ROOT, "evidence", "stage2_fix8_results.json")
OP_UID, OP_GID = 33, 33          # www-data = 运维身份 (测试)
RT_UID, RT_GID = 65534, 65534    # nobody = 运行时身份 (测试)
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
results = []

def check(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)})
    print(("PASS" if cond else "FAIL"), name, detail, flush=True)

if os.geteuid() != 0:
    print("BLOCKED fix8 identity test harness requires root to drop "
          "privileges to operator/runtime UIDs")
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump({"total": 1, "passed": 0, "blocked": 1, "results": [
            {"name": "harness root", "pass": False,
             "detail": "BLOCKED: not root"}]}, f, ensure_ascii=False)
    sys.exit(2)

BASE = tempfile.mkdtemp(prefix="fix8-identity-")
os.chmod(BASE, 0o711)
OP_DIR = os.path.join(BASE, "operator")       # 运维独占部署
RT_DIR = os.path.join(BASE, "runtime")        # 运行时部署 (仅客户端)
SOCK_DIR = os.path.join(BASE, "sock")
DB_DIR = os.path.join(BASE, "db")
RT_HOME = os.path.join(BASE, "rt-home")
for d in (OP_DIR, os.path.join(OP_DIR, "tools"), SOCK_DIR):
    os.makedirs(d); os.chown(d, OP_UID, OP_GID); os.chmod(d, 0o700)
os.makedirs(os.path.join(RT_DIR, "tools")); os.chmod(RT_DIR, 0o755)
os.chmod(os.path.join(RT_DIR, "tools"), 0o755)
os.makedirs(DB_DIR); os.chown(DB_DIR, OP_UID, RT_GID); os.chmod(DB_DIR, 0o710)
os.makedirs(RT_HOME); os.chown(RT_HOME, RT_UID, RT_GID); os.chmod(RT_HOME, 0o700)
for name in ("init_service.py", "init_database.py", "trusted_connection.py"):
    dst = os.path.join(OP_DIR, "tools", name)
    shutil.copyfile(os.path.join(ROOT, "tools", name), dst)
    os.chown(dst, OP_UID, OP_GID); os.chmod(dst, 0o600)
dst = os.path.join(OP_DIR, "schema.sql")
shutil.copyfile(os.path.join(ROOT, "schema.sql"), dst)
os.chown(dst, OP_UID, OP_GID); os.chmod(dst, 0o600)
for name in ("init_database.py", "trusted_connection.py"):
    dst = os.path.join(RT_DIR, "tools", name)
    shutil.copyfile(os.path.join(ROOT, "tools", name), dst)
    os.chmod(dst, 0o644)
# 模拟核心代码泄露到运行时目录 (仍不得初始化生产目录)
LEAK = os.path.join(RT_HOME, "leak"); os.makedirs(os.path.join(LEAK, "tools"))
for name in ("init_service.py", "trusted_connection.py"):
    shutil.copyfile(os.path.join(ROOT, "tools", name),
                    os.path.join(LEAK, "tools", name))
shutil.copyfile(os.path.join(ROOT, "schema.sql"), os.path.join(LEAK, "schema.sql"))
for dirpath, dirs, files in os.walk(LEAK):
    os.chown(dirpath, RT_UID, RT_GID)
    for fn in files:
        os.chown(os.path.join(dirpath, fn), RT_UID, RT_GID)
SOCK = os.path.join(SOCK_DIR, "init.sock")
DB_PATH = os.path.join(DB_DIR, "dialect.sqlite")

def drop(uid, gid, extra_groups=()):
    def preexec():
        os.setgroups(list(extra_groups))
        os.setgid(gid)
        os.setuid(uid)
    return preexec

def run_as(uid, gid, code, env_extra=None, extra_groups=()):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           "HOME": RT_HOME if uid == RT_UID else BASE,
           "DIALECT_DB_INIT_AUTHORIZED": "operator",  # 伪造环境变量
           "DIALECT_DB_INIT_SOCKET": SOCK}
    if env_extra:
        env.update(env_extra)
    return subprocess.run([sys.executable, "-c", code], capture_output=True,
                          text=True, env=env, timeout=60,
                          preexec_fn=drop(uid, gid, extra_groups))

# 启动运维 daemon (www-data, 附属运行时组以便 chgrp DB 文件)
daemon = subprocess.Popen(
    [sys.executable, os.path.join(OP_DIR, "tools", "init_service.py"),
     "serve", "--socket", SOCK, "--db-dir", DB_DIR,
     "--runtime-group", "nogroup"],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    preexec_fn=drop(OP_UID, OP_GID, (RT_GID,)))
ready = json.loads(daemon.stdout.readline())
check("D0 运维daemon以运维UID启动", ready.get("ready")
      and ready.get("operator_uid") == OP_UID, ready)
check("D0b socket目录0700/socket0600运维独占",
      oct(os.stat(SOCK_DIR).st_mode)[-3:] == "700"
      and oct(os.stat(SOCK).st_mode)[-3:] == "600"
      and os.stat(SOCK).st_uid == OP_UID,
      f"dir={oct(os.stat(SOCK_DIR).st_mode)} sock={oct(os.stat(SOCK).st_mode)}")

RT_CLIENT = f"import sys; sys.path.insert(0, {os.path.join(RT_DIR,'tools')!r}); "
# ===== A. 环境变量伪造 / import / CLI (运行时身份) =====
r = run_as(RT_UID, RT_GID, RT_CLIENT +
           f"import init_database; print(init_database.initialize_database({DB_PATH!r}))")
check("A1 运行时伪造环境变量import客户端initialize被拒",
      r.returncode != 0 and not os.path.exists(DB_PATH),
      (r.stdout + r.stderr).strip()[-200:])
r = run_as(RT_UID, RT_GID, RT_CLIENT +
           f"import init_database; print(init_database.migrate_database({DB_PATH!r}))")
check("A2 运行时伪造环境变量migrate被拒", r.returncode != 0,
      (r.stdout + r.stderr).strip()[-200:])
r = subprocess.run([sys.executable, os.path.join(RT_DIR, "tools", "init_database.py"),
                    "--socket", SOCK, DB_PATH], capture_output=True, text=True,
                   env=dict(os.environ, DIALECT_DB_INIT_AUTHORIZED="operator"),
                   preexec_fn=drop(RT_UID, RT_GID), timeout=60)
check("A3 运行时CLI初始化被拒且无文件",
      r.returncode != 0 and not os.path.exists(DB_PATH),
      (r.stdout + r.stderr).strip()[-200:])
r = run_as(RT_UID, RT_GID,
           f"import sys; sys.path.insert(0, {os.path.join(OP_DIR,'tools')!r}); "
           "import init_service; print('imported')")
check("A4 运行时无法读取运维独占初始化代码(import被拒)",
      r.returncode != 0, (r.stdout + r.stderr).strip()[-200:])
r = run_as(RT_UID, RT_GID,
           f"print(open({os.path.join(OP_DIR,'schema.sql')!r}).read()[:10])")
check("A5 运行时无法读取运维独占schema", r.returncode != 0,
      (r.stdout + r.stderr).strip()[-200:])
r = run_as(RT_UID, RT_GID,
           f"import sys; sys.path.insert(0, {os.path.join(LEAK,'tools')!r}); "
           f"import init_service; print(init_service._initialize({DB_PATH!r}))")
check("A6 泄露核心代码副本直调初始化生产目录被拒(目录owner校验)",
      r.returncode != 0 and not os.path.exists(DB_PATH),
      (r.stdout + r.stderr).strip()[-240:])
r = run_as(RT_UID, RT_GID,
           "import socket; s=socket.socket(socket.AF_UNIX); "
           f"s.connect({SOCK!r}); print('connected')")
check("A7 运行时直连运维socket被文件权限拒绝", r.returncode != 0,
      (r.stdout + r.stderr).strip()[-200:])

# ===== B. OS 身份: peer 校验 (socket 误配放宽时仍拒绝) =====
os.chmod(SOCK_DIR, 0o711); os.chmod(SOCK, 0o666)  # 模拟误配; peer 校验兜底
r = run_as(RT_UID, RT_GID, RT_CLIENT +
           f"import init_database; print(init_database.initialize_database({DB_PATH!r}))")
check("B1 socket误配0666时运行时peer UID仍被daemon拒绝",
      r.returncode != 0 and not os.path.exists(DB_PATH)
      and "peer uid=65534" in (r.stdout + r.stderr),
      (r.stdout + r.stderr).strip()[-240:])
os.chmod(SOCK, 0o600); os.chmod(SOCK_DIR, 0o700)
r = run_as(OP_UID, OP_GID,
           f"import sys; sys.path.insert(0, {os.path.join(OP_DIR,'tools')!r}); "
           f"import init_database; print(init_database.initialize_database({DB_PATH!r}, {SOCK!r}))",
           extra_groups=(RT_GID,))
check("B2 授权运维身份经socket初始化成功(peer=运维UID)",
      r.returncode == 0 and os.path.isfile(DB_PATH)
      and f"'peer_uid': {OP_UID}" in r.stdout,
      (r.stdout + r.stderr).strip()[-240:])
st = os.stat(DB_PATH)
check("B3 DB文件运维:运行时组0660", st.st_uid == OP_UID
      and st.st_gid == RT_GID and oct(st.st_mode)[-3:] == "660",
      f"uid={st.st_uid} gid={st.st_gid} mode={oct(st.st_mode)}")
ro = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
ver = ro.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
integrity = ro.execute("PRAGMA integrity_check").fetchone()[0]
fk = ro.execute("PRAGMA foreign_key_check").fetchall(); ro.close()
schema_hash = hashlib.sha256(open(os.path.join(ROOT, "schema.sql"), "rb").read()).hexdigest()
check("B4 schema版本/完整性/外键/钉住哈希",
      ver == 7 and integrity == "ok" and fk == []
      and schema_hash == "3469c6fc445d922a04987d88fece7f3c92d8132b8ff53fe1cc5fb2209122b9f4",
      f"ver={ver} integrity={integrity} fk={fk}")
before = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
r = run_as(OP_UID, OP_GID,
           f"import sys; sys.path.insert(0, {os.path.join(OP_DIR,'tools')!r}); "
           f"import init_database; print(init_database.migrate_database({DB_PATH!r}, {SOCK!r}))",
           extra_groups=(RT_GID,))
after = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
check("B5 运维迁移fail-closed且文件不变",
      r.returncode != 0 and before == after, (r.stdout + r.stderr).strip()[-200:])

# ===== C. 权限隔离 =====
r = run_as(RT_UID, RT_GID, f"import os; print(os.listdir({DB_DIR!r}))")
check("C1 运行时不能列DB目录(仅穿越)", r.returncode != 0,
      (r.stdout + r.stderr).strip()[-160:])
r = run_as(RT_UID, RT_GID,
           f"open({os.path.join(DB_DIR,'evil.sqlite')!r},'w').write('x')")
check("C2 运行时不能在DB目录创建文件",
      r.returncode != 0 and not os.path.exists(os.path.join(DB_DIR, "evil.sqlite")),
      (r.stdout + r.stderr).strip()[-160:])
r = run_as(RT_UID, RT_GID, f"import os; os.remove({DB_PATH!r})")
check("C3 运行时不能删除/替换生产DB文件",
      r.returncode != 0 and os.path.isfile(DB_PATH),
      (r.stdout + r.stderr).strip()[-160:])
r = run_as(RT_UID, RT_GID, RT_CLIENT +
           f"import init_database; print(init_database.initialize_database({os.path.join(DB_DIR,'second.sqlite')!r}))")
check("C4 初始化后运行时仍无可复用初始化权限(第二库被拒)",
      r.returncode != 0 and not os.path.exists(os.path.join(DB_DIR, "second.sqlite")),
      (r.stdout + r.stderr).strip()[-200:])
r = run_as(RT_UID, RT_GID, "import os; os.setuid(33); print(os.geteuid())")
check("C5 运行时不能自行切换到运维UID", r.returncode != 0,
      (r.stdout + r.stderr).strip()[-160:])

# ===== D. 正常运行 (运行时身份经可信连接) =====
flow = f'''
import sys, json, sqlite3
sys.path.insert(0, {os.path.join(RT_DIR, "tools")!r})
from trusted_connection import connect
db = connect({DB_PATH!r})
out = {{}}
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
def actor(a, basis):
    db.execute("UPDATE session_context SET actor=?,basis=? WHERE id=1", (a, basis)); db.commit()
actor("tester-1", "synthetic fix8")
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN","中国",None,"country","synthetic"),("361123","玉山县","CN","county","synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc')", ({NOW!r},))
actor("data-admin", "synthetic fixture")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,authorization_proof,rights_status) VALUES('S1','合成来源','public_dataset','Synthetic-1.0','allowed','allowed','proof','confirmed')")
db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,review_status,valid_from,valid_to,granted_by,basis) VALUES('AUTH1','S1','Synthetic-1.0','lt-v1','proof','allowed','allowed','allowed','allowed','allowed','granted','approved',?,?,'grantor','synthetic')", ({PAST!r}, {FUTURE!r}))
db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,created_at,updated_at) VALUES('R1','word','P1','合成词','合成表达','speaker_field','SP1','K1','S1','AUTH1','B','granted',?,?)", ({NOW!r}, {NOW!r}))
db.commit()
views = {{"text":"usable_text_corpus","commercial":"usable_commercial_corpus","ai_training":"usable_training_corpus","redistribution":"usable_export_corpus"}}
def in_view(pur):
    return db.execute(f"SELECT COUNT(*) FROM {{views[pur]}} WHERE record_id='R1'").fetchone()[0] == 1
out["before"] = {{p: in_view(p) for p in views}}
actor("rights-admin", "fix8 commercial change")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id='AUTH1'"); db.commit()
out["commercial_out"] = not in_view("commercial") and in_view("text")
q = db.execute("SELECT review_id FROM authorization_review_queue WHERE auth_id='AUTH1' AND affected_scopes='commercial' ORDER BY rowid DESC LIMIT 1").fetchone()[0]
cyc = db.execute("SELECT pending_cycle_commercial FROM source_authorization WHERE auth_id='AUTH1'").fetchone()[0]
actor("reviewer-2", "fix8 approval")
db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,purpose,approved_by,approved_at,basis) VALUES('RA-FIX8','source_authorization','AUTH1','S1','AUTH1',?,?,'commercial','reviewer-2',?,'fix8 approval')", (q, cyc, {NOW!r}))
db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,resolution_basis='fix8 approval' WHERE review_id=?", ({NOW!r}, q))
db.commit()
actor("reviewer-2", "fix8 clear")
db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'"); db.commit()
out["pending_cleared"] = db.execute("SELECT pending_commercial FROM source_authorization WHERE auth_id='AUTH1'").fetchone()[0] == 0
out["audit_rows"] = db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
db.close()
print(json.dumps(out))
'''
r = run_as(RT_UID, RT_GID, flow)
try:
    flow_out = json.loads(r.stdout.strip().splitlines()[-1])
except Exception:
    flow_out = {}
check("D1 运行时可信连接DDL/内部字段/审计直写被拒",
      flow_out.get("ddl_rejected") and flow_out.get("internal_rejected")
      and flow_out.get("audit_rejected"), (r.stdout + r.stderr).strip()[-300:])
check("D2 运行时正常业务写入五用途可用",
      flow_out.get("before") and all(flow_out["before"].values()), flow_out)
check("D3 权利变更退出+独立批准结案清除pending",
      flow_out.get("commercial_out") and flow_out.get("pending_cleared"), flow_out)
check("D4 审计记录完整", flow_out.get("audit_rows", 0) > 0, flow_out)

daemon.terminate()
try:
    daemon.wait(timeout=5)
except subprocess.TimeoutExpired:
    daemon.kill(); daemon.wait()
check("D5 daemon停止后socket清理", not os.path.exists(SOCK))
# 证据 DB 副本 (root harness 复制, 内容为运行时写入后的合成库)
os.makedirs(os.path.dirname(EVIDENCE_DB), exist_ok=True)
shutil.copyfile(DB_PATH, EVIDENCE_DB); os.chmod(EVIDENCE_DB, 0o644)
shutil.rmtree(BASE, ignore_errors=True)
passed = sum(1 for x in results if x["pass"])
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "blocked": 0,
               "operator_uid": OP_UID, "runtime_uid": RT_UID,
               "results": results,
               "db_sha256": hashlib.sha256(open(EVIDENCE_DB, "rb").read()).hexdigest(),
               "note": "synthetic data only; real dialect data = 0"},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS db={EVIDENCE_DB} json={JSON_PATH}")
sys.exit(0 if passed == len(results) else 1)
