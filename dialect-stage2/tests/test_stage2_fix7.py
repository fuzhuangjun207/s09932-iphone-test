#!/usr/bin/env python3
"""S04 第二阶段 fix7: 可信连接初始化窗口攻击测试.

真实 SQLite 文件库 + 原始 SQL。普通运行时连接
(tools/trusted_connection.py) 不接受 schema_sql, 打开即安装 authorizer
并校验完整初始化; 建库只能走运维入口 tools/init_database.py
(运维 daemon peer UID 校验 + 固定 schema 哈希钉住 + 原子落位 + 不返回连接)。
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix7.py [db_path] [json_path]
"""
import sqlite3, sys, os, json, hashlib, datetime, glob, shutil, subprocess
ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "tools"))
from trusted_connection import connect as trusted_connect
import init_database

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix7.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix7_results.json")
TODAY = datetime.date.today(); PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat(); NOW = TODAY.isoformat()
os.environ.pop("DIALECT_DB_INIT_SOCKET", None)  # 普通调用方无运维服务
# fix8: 运维 daemon (本测试进程身份=运维身份, peer UID 真实校验)
import tempfile as _tf
_sock_dir = _tf.mkdtemp(prefix="fix7-init-sock-"); os.chmod(_sock_dir, 0o700)
SOCK = os.path.join(_sock_dir, "init.sock")
_daemon = subprocess.Popen(
    [sys.executable, os.path.join(ROOT, "tools", "init_service.py"), "serve",
     "--socket", SOCK, "--db-dir", os.path.dirname(os.path.abspath(DB_PATH))],
    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
_ready = json.loads(_daemon.stdout.readline())
assert _ready.get("ready") and _ready.get("operator_uid") == os.geteuid(), _ready
for suffix in ("", ".attack", ".second", ".partial", ".empty", ".wrongver"):
    if os.path.exists(DB_PATH + suffix):
        os.remove(DB_PATH + suffix)
results = []
def check_(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)})
    print(("PASS" if cond else "FAIL"), name, detail)
def fails(name, fn):
    try:
        fn(); check_(name, False, "unexpectedly accepted")
    except Exception as e:
        check_(name, True, f"{type(e).__name__}: {e}")
def run_cli(args, operator=False):
    env = dict(os.environ)
    env.pop("DIALECT_DB_INIT_SOCKET", None)
    env["DIALECT_DB_INIT_AUTHORIZED"] = "operator"  # 伪造环境变量不应授权
    if operator:
        env["DIALECT_DB_INIT_SOCKET"] = SOCK
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools", "init_database.py")] + args,
        capture_output=True, text=True, env=env)
def rejected_sql(name, conn, sql, params=()):
    try:
        conn.execute(sql, params); conn.commit()
        check_(name, False, "unexpectedly accepted")
    except sqlite3.Error as e:
        conn.rollback(); check_(name, True, f"sqlite3.{type(e).__name__}: {e}")

ATK = DB_PATH + ".attack"
# ===== A. 初始化入口攻击 (普通调用方) =====
fails("A1 运行时connect传入schema_sql被拒(TypeError,无初始化窗口)",
      lambda: trusted_connect(ATK, schema_sql="DROP TRIGGER trg_audit_no_direct_insert;"))
check_("A1b 攻击未创建文件", not os.path.exists(ATK))
fails("A2 运行时connect不存在文件被拒且不创建空文件",
      lambda: trusted_connect(ATK))
check_("A2b 文件仍不存在", not os.path.exists(ATK))
fails("A3 运行时connect(':memory:')被拒", lambda: trusted_connect(":memory:"))
r = run_cli([ATK])
check_("A4 伪造环境变量无运维服务调用初始化CLI被拒且无文件",
      r.returncode != 0 and not os.path.exists(ATK), r.stderr.strip()[:160])
env_bad = dict(os.environ, DIALECT_DB_INIT_AUTHORIZED="yes")
r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "init_database.py"), ATK],
                   capture_output=True, text=True, env=env_bad)
check_("A5 错误运维环境值调用初始化CLI被拒",
      r.returncode != 0 and not os.path.exists(ATK), r.stderr.strip()[:160])
fails("A6 普通调用方直接import调用initialize_database被拒(无运维服务)",
      lambda: init_database.initialize_database(ATK))
r = run_cli(["--schema", "evil.sql", ATK], operator=True)
check_("A7 初始化CLI拒绝--schema任意SQL选项",
      r.returncode == 2 and not os.path.exists(ATK), r.stderr.strip()[:160])
r = run_cli([ATK, "DROP TRIGGER trg_audit_no_direct_insert"], operator=True)
check_("A8 初始化CLI拒绝额外SQL参数",
      r.returncode == 2 and not os.path.exists(ATK), r.stderr.strip()[:160])
r = run_cli(["--migrate", ATK])
check_("A9 无运维环境调用迁移入口被拒", r.returncode != 0, r.stderr.strip()[:160])
# 部分初始化 / 空文件 / 错误版本: 运行时一律 fail-closed
raw = sqlite3.connect(DB_PATH + ".partial")
raw.execute("CREATE TABLE schema_version(version INTEGER)")
raw.execute("INSERT INTO schema_version VALUES(7)"); raw.commit(); raw.close()
fails("A10 部分初始化库(仅schema_version)运行时connect被拒",
      lambda: trusted_connect(DB_PATH + ".partial"))
open(DB_PATH + ".empty", "wb").close()
fails("A11 空文件运行时connect被拒", lambda: trusted_connect(DB_PATH + ".empty"))

# ===== B. 正常运维初始化 =====
r = run_cli([DB_PATH], operator=True)
check_("B1 运维初始化CLI成功", r.returncode == 0 and os.path.isfile(DB_PATH),
      (r.stdout + r.stderr).strip()[:200])
ro = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
ver = ro.execute("SELECT MAX(version) FROM schema_version").fetchone()[0]
counts = {t: ro.execute(
    "SELECT COUNT(*) FROM sqlite_master WHERE type=? AND name NOT LIKE 'sqlite_%'", (t,)).fetchone()[0]
    for t in ("table", "trigger", "view")}
crit = {x[0] for x in ro.execute(
    "SELECT name FROM sqlite_master WHERE type='trigger'")}
ro.close()
check_("B2 schema版本=7且表19/触发器88/视图14",
      ver == 7 and counts == {"table": 19, "trigger": 88, "view": 14},
      f"version={ver} counts={counts}")
check_("B3 关键守卫触发器齐全",
      {"trg_session_internal_guard", "trg_audit_no_direct_insert",
       "trg_vlog_no_direct_insert"} <= crit)
check_("B4 初始化文件权限0600", oct(os.stat(DB_PATH).st_mode)[-3:] == "600",
      oct(os.stat(DB_PATH).st_mode))
schema_bytes = open(os.path.join(ROOT, "schema.sql"), "rb").read()
check_("B5 钉住哈希与仓库schema.sql一致",
      hashlib.sha256(schema_bytes).hexdigest() == init_database.PINNED_SCHEMA_SHA256)
db = trusted_connect(DB_PATH)
rejected_sql("B6 初始化后运行时DDL DROP TRIGGER被拒(authorizer已启用)",
             db, "DROP TRIGGER trg_audit_no_direct_insert")
rejected_sql("B7 初始化后运行时CREATE TABLE被拒", db, "CREATE TABLE evil(x)")
rejected_sql("B8 初始化后改internal_audit_write被拒",
             db, "UPDATE session_context SET internal_audit_write=1 WHERE id=1")
rejected_sql("B9 初始化后直写audit_log被拒",
             db, "INSERT INTO audit_log(entity_type,entity_id,action,actor) VALUES('x','y','create','forger')")
rejected_sql("B10 初始化后改pending_cycle被拒",
             db, "UPDATE source_authorization SET pending_cycle_text='RC-forged'")
# 初始化不返回连接: 运维进程内调用只得结果字典, 之后只能运行时连接
out = init_database.initialize_database(DB_PATH + ".second", SOCK)
check_("B11 初始化不返回未保护连接(仅结果字典)",
      isinstance(out, dict) and not isinstance(out, sqlite3.Connection), out)
db2 = trusted_connect(DB_PATH + ".second")
rejected_sql("B12 第二库运行时连接同样已锁定", db2, "DROP TRIGGER trg_audit_no_direct_insert")
db2.close()
# 覆盖已有库 / 错误版本 / 迁移 fail-closed
before = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
r = run_cli([DB_PATH], operator=True)
after = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
check_("B13 初始化拒绝覆盖已有库且原库不变",
      r.returncode != 0 and before == after, r.stderr.strip()[:160])
shutil.copyfile(DB_PATH, DB_PATH + ".wrongver")
raw = sqlite3.connect(DB_PATH + ".wrongver")
raw.execute("UPDATE schema_version SET version=6"); raw.commit(); raw.close()
fails("B14 错误schema版本运行时connect被拒",
      lambda: trusted_connect(DB_PATH + ".wrongver"))
r = run_cli(["--migrate", DB_PATH], operator=True)
after = hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest()
check_("B15 迁移入口fail-closed拒绝且文件不变",
      r.returncode != 0 and before == after, r.stderr.strip()[:200])
r = run_cli(["--migrate", DB_PATH + ".partial"], operator=True)
check_("B16 部分初始化库迁移被拒", r.returncode != 0, r.stderr.strip()[:200])
fails("B17 迁移失败后部分库仍不可作业务库",
      lambda: trusted_connect(DB_PATH + ".partial"))

# ===== C. 正常运行流程回归 (fix5 凭证机制不回退) =====
def actor(a="tester-1", basis="synthetic fix7 test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis)); db.commit()
PURPOSES = ["text", "audio", "commercial", "ai_training", "redistribution"]
VIEWS = {"text": "usable_text_corpus", "commercial": "usable_commercial_corpus",
         "ai_training": "usable_training_corpus", "redistribution": "usable_export_corpus"}
def ids(view, col="record_id"): return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}
def in_view(rid, pur):
    if pur == "audio": return "AU-1" in ids("usable_audio", "audio_id")
    return rid in ids(VIEWS[pur])
actor()
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN", "中国", None, "country", "synthetic"), ("361123", "玉山县", "CN", "county", "synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
           "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc-K1')", (NOW,))
actor("data-admin", "synthetic fixture")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
           "authorization_proof,rights_status) VALUES('S1','合成来源','public_dataset','Synthetic-1.0',"
           "'allowed','allowed','proof-S1','confirmed')")
db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,"
           "scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,"
           "review_status,valid_from,valid_to,granted_by,basis) VALUES('AUTH1','S1','Synthetic-1.0',"
           "'license-text-v1','proof-AUTH1','allowed','allowed','allowed','allowed','allowed','granted',"
           "'approved',?,?,'synthetic-grantor','synthetic')", (PAST, FUTURE))
db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
           "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
           "created_at,updated_at) VALUES('R1','word','P1','合成词','合成表达','speaker_field','SP1','K1',"
           "'S1','AUTH1','B','granted',?,?)", (NOW, NOW))
db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id)"
           " VALUES('AU-1','R1','SP1','synthetic://AU-1',?,'pass','K1')", ("0" * 64,))
db.commit()
check_("C1 前置五用途可用", all(in_view("R1", x) for x in PURPOSES))
def latest_queue(pur):
    return db.execute("SELECT review_id,cycle_id,status FROM authorization_review_queue "
                      "WHERE auth_id='AUTH1' AND affected_scopes=? ORDER BY rowid DESC LIMIT 1",
                      (pur,)).fetchone()
def credential(pur, basis):
    cyc = db.execute(f"SELECT pending_cycle_{pur} FROM source_authorization WHERE auth_id='AUTH1'").fetchone()[0]
    q = latest_queue(pur)
    actor("reviewer-2", basis)
    db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,"
               "cycle_id,purpose,approved_by,approved_at,basis) VALUES('RA-FIX7-'||lower(hex(randomblob(6))),"
               "'source_authorization','AUTH1','S1','AUTH1',?,?,?,'reviewer-2',?,?)",
               (q[0], cyc, pur, NOW, basis))
    db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',"
               "resolved_at=?,resolution_basis=? WHERE review_id=?", (NOW, basis, q[0]))
    db.commit(); return q
def clear(pur, basis):
    actor("reviewer-2", basis)
    db.execute(f"UPDATE source_authorization SET pending_{pur}=0 WHERE auth_id='AUTH1'"); db.commit()
actor("rights-admin", "fix7 commercial change synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id='AUTH1'"); db.commit()
check_("C2 权利变更生成复审队列且商业退出",
      latest_queue("commercial")[2] == "pending" and not in_view("R1", "commercial"))
old_q = credential("commercial", "approval commercial synthetic")
clear("commercial", "clear commercial synthetic")
check_("C3 独立批准+结案+独立清除后恢复(范围仍unknown故商业仍退出,其他可用)",
      not in_view("R1", "commercial") and in_view("R1", "text"))
actor("rights-admin", "fix7 commercial restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id='AUTH1'"); db.commit()
actor("reviewer-2", "clear reuse old credential synthetic")
rejected_sql("C4 旧周期凭证不能清新pending",
             db, "UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'")
credential("commercial", "approval commercial round2 synthetic")
clear("commercial", "clear commercial round2 synthetic")
check_("C5 本周期批准后商业恢复", in_view("R1", "commercial"))
actor("rights-admin", "fix7 license change synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v2' WHERE auth_id='AUTH1'"); db.commit()
for pur in PURPOSES:
    credential(pur, f"approval {pur} synthetic")
    clear(pur, f"clear {pur} synthetic")
check_("C6 五用途分别批准恢复全部可用", all(in_view("R1", x) for x in PURPOSES))
audit_n = db.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id='AUTH1'").fetchone()[0]
check_("C7 审计完整且内部标志复位",
      audit_n >= 5 and db.execute(
          "SELECT internal_audit_write FROM session_context WHERE id=1").fetchone()[0] == 0,
      audit_n)

# ===== D. 连接生命周期 =====
db.commit(); db.close()
db = trusted_connect(DB_PATH)
rejected_sql("D1 重开后authorizer仍拒绝DDL", db, "DROP TRIGGER trg_audit_no_direct_insert")
rejected_sql("D2 重开后仍拒绝改内部标志",
             db, "UPDATE session_context SET internal_audit_write=1 WHERE id=1")
actor("tester-1", "reopen write synthetic")
check_("D3 重开后正常业务写入可用",
      db.execute("SELECT actor FROM session_context WHERE id=1").fetchone()[0] == "tester-1")
db.close()
missing_parent = os.path.join(os.path.dirname(os.path.abspath(DB_PATH)),
                              "fix7-no-such-dir", "x.sqlite")
r = run_cli([missing_parent], operator=True)
check_("D4 初始化父目录不存在时失败且不产生文件",
      r.returncode != 0 and not os.path.exists(missing_parent),
      r.stderr.strip()[:160])
leftovers = glob.glob(os.path.join(os.path.dirname(os.path.abspath(DB_PATH)),
                                   ".dialect-init-*"))
check_("D5 初始化无临时文件残留", leftovers == [], leftovers)
fails("D6 运行时connect目录路径被拒",
      lambda: trusted_connect(os.path.dirname(os.path.abspath(DB_PATH))))
db = trusted_connect(DB_PATH)
check_("D7 全部攻击/失败后主库仍可运行时打开且数据完好",
      db.execute("SELECT COUNT(*) FROM corpus_record WHERE record_id='R1'").fetchone()[0] == 1)
db.close()
for suffix in (".attack", ".second", ".partial", ".empty", ".wrongver"):
    if os.path.exists(DB_PATH + suffix):
        os.remove(DB_PATH + suffix)

_daemon.terminate(); _daemon.wait(timeout=5)
if os.path.exists(SOCK): os.remove(SOCK)
os.rmdir(_sock_dir)
passed = sum(1 for r in results if r["pass"])
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "results": results,
               "db_sha256": hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest(),
               "schema_sha256": hashlib.sha256(schema_bytes).hexdigest(),
               "note": "synthetic data only; real dialect data = 0"},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(0 if passed == len(results) else 1)
