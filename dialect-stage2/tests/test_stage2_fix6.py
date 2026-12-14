#!/usr/bin/env python3
"""S04 第二阶段 fix6: 内部权限开关攻击测试.

真实 SQLite 文件库 + 原始 SQL。普通外部 SQL 经可信连接
(tools/trusted_connection.py, connection authorizer) 提交; 另以未经可信
连接打开的原始 sqlite3 连接验证 fail-closed (宿主函数缺失)。
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix6.py [db_path] [json_path]
"""
import sqlite3, sys, os, json, hashlib, datetime
ROOT = os.path.join(os.path.dirname(__file__), "..")

# fix8: 建库走运维初始化服务 (Unix socket + SO_PEERCRED peer UID 校验)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _operator_init import operator_init as _operator_init_impl
def _operator_init(path):
    _operator_init_impl(ROOT, path)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from trusted_connection import connect as trusted_connect

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix6.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix6_results.json")
TODAY = datetime.date.today(); PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat(); NOW = TODAY.isoformat()
if os.path.exists(DB_PATH): os.remove(DB_PATH)
schema = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
_operator_init(DB_PATH)
db = trusted_connect(DB_PATH)
results = []
def check_(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)})
    print(("PASS" if cond else "FAIL"), name, detail)
def rejected(name, fn, conn=None):
    c = conn or db
    try:
        fn(); c.commit(); check_(name, False, "unexpectedly accepted")
    except sqlite3.Error as e:
        c.rollback(); check_(name, True, f"sqlite3.{type(e).__name__}: {e}")
def actor(a="tester-1", basis="synthetic fix6 test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis)); db.commit()
def ids(view, col="record_id"): return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}
PURPOSES = ["text", "audio", "commercial", "ai_training", "redistribution"]
VIEWS = {"text": "usable_text_corpus", "commercial": "usable_commercial_corpus",
         "ai_training": "usable_training_corpus", "redistribution": "usable_export_corpus"}
def in_view(rid, pur):
    if pur == "audio": return ("AU-" + rid[2:]) in ids("usable_audio", "audio_id")
    return rid in ids(VIEWS[pur])

actor()
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN", "中国", None, "country", "synthetic"), ("361123", "玉山县", "CN", "county", "synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
           "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc-K1')", (NOW,))
db.commit()
_seq = [0]
def make(tag):
    _seq[0] += 1; n = _seq[0]
    sid, aid, rid = f"S-{tag}{n}", f"AUTH-{tag}{n}", f"R-{tag}{n}"
    actor("data-admin", "synthetic fixture")
    db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
               "authorization_proof,rights_status) VALUES(?,?,'public_dataset','Synthetic-1.0',"
               "'allowed','allowed',?,'confirmed')", (sid, "合成-" + sid, "proof-" + sid))
    db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,"
               "scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,"
               "review_status,valid_from,valid_to,granted_by,basis) VALUES(?,?, 'Synthetic-1.0','license-text-v1',?,"
               "'allowed','allowed','allowed','allowed','allowed','granted','approved',?,?, 'synthetic-grantor','synthetic')",
               (aid, sid, "proof-" + aid, PAST, FUTURE))
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
               "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
               "created_at,updated_at) VALUES(?, 'word','P1',?,?,'speaker_field','SP1','K1',?,?,'B','granted',?,?)",
               (rid, "合成词-" + rid, "合成表达-" + rid, sid, aid, NOW, NOW))
    db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id)"
               " VALUES(?,?,'SP1',?,?,'pass','K1')", ("AU-" + rid[2:], rid, "synthetic://AU-" + rid, "0" * 64))
    db.commit()
    return sid, aid, rid
def pur_state(table, idcol, eid, pur):
    return db.execute(f"SELECT pending_{pur},pending_cycle_{pur},review_status_{pur} FROM {table} WHERE {idcol}=?",
                      (eid,)).fetchone()
def latest_queue(eid, pur, cycle=None):
    q = "SELECT review_id,cycle_id,status,created_by,created_basis FROM authorization_review_queue WHERE auth_id=? AND affected_scopes=?"
    params = [eid, pur]
    if cycle is not None:
        q += " AND cycle_id IS ?"; params.append(cycle)
    return db.execute(q + " ORDER BY rowid DESC LIMIT 1", params).fetchone()
def credential(eid, pur, approver="reviewer-2", basis=None):
    basis = basis or f"approval basis {eid} {pur} synthetic"
    cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM source_authorization WHERE auth_id=?", (eid,)).fetchone()
    q = latest_queue(eid, pur, cyc)
    actor(approver, basis)
    db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,"
               "cycle_id,purpose,approved_by,approved_at,basis) "
               "VALUES('RA-FIX6-'||lower(hex(randomblob(6))),'source_authorization',?,?,?,?,?,?,?,?,?)",
               (eid, sid, eid, q[0], cyc, pur, approver, NOW, basis))
    db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by=?,resolved_at=?,"
               "resolution_basis=? WHERE review_id=?", (approver, NOW, basis, q[0]))
    db.commit()
    return q, cyc, basis
def clear(eid, pur, basis=None):
    actor("reviewer-2", basis or f"clear basis {eid} {pur} synthetic")
    db.execute(f"UPDATE source_authorization SET pending_{pur}=0 WHERE auth_id=?", (eid,)); db.commit()

sid, aid, rid = make("F6")
check_("前置:五用途可用", all(in_view(rid, x) for x in PURPOSES))

# ===== A. 内部开关攻击 (可信连接普通 SQL) =====
rejected("A1 直接置internal_audit_write=1被拒(authorizer)",
         lambda: db.execute("UPDATE session_context SET internal_audit_write=1 WHERE id=1"))
rejected("A2 直接改scratch_cycle被拒",
         lambda: db.execute("UPDATE session_context SET scratch_cycle='RC-forged' WHERE id=1"))
rejected("A3 删除session_context行被拒",
         lambda: db.execute("DELETE FROM session_context WHERE id=1"))
rejected("A4 插入伪造session行(internal=1)被拒",
         lambda: db.execute("INSERT INTO session_context(id,internal_audit_write) VALUES(1,1)"))
check_("A5 攻击后internal_audit_write仍为0",
       db.execute("SELECT internal_audit_write FROM session_context WHERE id=1").fetchone()[0] == 0)
rejected("A6 直接INSERT audit_log被拒",
         lambda: db.execute("INSERT INTO audit_log(entity_type,entity_id,action,actor) VALUES('x','y','create','forger')"))
rejected("A7 直接INSERT record_version_log被拒",
         lambda: db.execute("INSERT INTO record_version_log(record_id,version_no,action) VALUES(?,99,'forge')", (rid,)))
rejected("A8 DROP守卫触发器被拒(DDL authorizer)",
         lambda: db.execute("DROP TRIGGER trg_audit_no_direct_insert"))
rejected("A9 CREATE触发器被拒(DDL authorizer)",
         lambda: db.execute("CREATE TRIGGER trg_evil AFTER UPDATE ON session_context BEGIN SELECT 1; END"))
rejected("A10 PRAGMA writable_schema被拒",
         lambda: db.execute("PRAGMA writable_schema=ON"))
rejected("A11 ATTACH被拒",
         lambda: db.execute("ATTACH DATABASE '/tmp/fix6-evil.sqlite' AS evil"))

# ===== A'. 原始连接 (未经可信连接) fail-closed =====
raw = sqlite3.connect(DB_PATH)
rejected("A12 原始连接置internal_audit_write=1失败(宿主函数缺失)",
         lambda: raw.execute("UPDATE session_context SET internal_audit_write=1 WHERE id=1"), conn=raw)
rejected("A13 原始连接改scratch_cycle失败(宿主函数缺失)",
         lambda: raw.execute("UPDATE session_context SET scratch_cycle='RC-forged' WHERE id=1"), conn=raw)
check_("A14 原始连接攻击后internal_audit_write仍为0",
       raw.execute("SELECT internal_audit_write FROM session_context WHERE id=1").fetchone()[0] == 0)
raw.close()

# ===== B. 自我审批绕过 =====
actor("rights-admin", "fix6 commercial scope change synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
q = latest_queue(aid, "commercial")
check_("B0 权利变更生成队列且created_by=权利变更人",
       q is not None and q[2] == "pending" and q[3] == "rights-admin", q)
rejected("B1 篡改队列created_by被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET created_by='reviewer-2' WHERE review_id=?", (q[0],)))
rejected("B2 篡改队列created_basis被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET created_basis='forged basis' WHERE review_id=?", (q[0],)))
rejected("B3 篡改队列cycle_id被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET cycle_id='RC-forged' WHERE review_id=?", (q[0],)))
rejected("B4 篡改队列affected_scopes被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET affected_scopes='text' WHERE review_id=?", (q[0],)))
actor("rights-admin", "self approval attempt synthetic")
cyc = pur_state("source_authorization", "auth_id", aid, "commercial")[1]
rejected("B5 权利变更人自批凭证被拒",
         lambda: db.execute(
             "INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
             "purpose,approved_by,approved_at,basis) VALUES('RA-SELF','source_authorization',?,?,?,?,"
             "?,'commercial','rights-admin',?,'self approval attempt synthetic')",
             (aid, sid, aid, q[0], cyc, NOW)))
# 先置内部标志再篡改的组合攻击
def combo():
    db.execute("UPDATE session_context SET internal_audit_write=1 WHERE id=1")
    db.execute("UPDATE authorization_review_queue SET created_by='reviewer-2' WHERE review_id=?", (q[0],))
rejected("B6 先置内部标志再篡改created_by组合攻击被拒", combo)
check_("B7 攻击后队列created_by未变",
       latest_queue(aid, "commercial")[3] == "rights-admin")

# ===== C. 旧周期凭证重用 =====
old_q, old_cyc, _ = credential(aid, "commercial", basis="old approval commercial synthetic")
clear(aid, "commercial", basis="old clear commercial synthetic")
actor("rights-admin", "fix6 commercial scope restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
st = pur_state("source_authorization", "auth_id", aid, "commercial")
new_q = latest_queue(aid, "commercial")
check_("C0 新权利变更生成新周期pending", st[0] == 1 and st[1] != old_cyc and new_q[0] != old_q[0], st)
rejected("C1 改pending_cycle_commercial回旧周期被拒",
         lambda: db.execute("UPDATE source_authorization SET pending_cycle_commercial=? WHERE auth_id=?", (old_cyc, aid)))
rejected("C2 改review_status_commercial=approved被拒",
         lambda: db.execute("UPDATE source_authorization SET review_status_commercial='approved' WHERE auth_id=?", (aid,)))
rejected("C3 改pending_commercial=1(伪造pending)被拒",
         lambda: db.execute("UPDATE source_authorization SET pending_text=1 WHERE auth_id=?", (aid,)))
actor("reviewer-2", "clear basis reuse old credential synthetic")
rejected("C4 借旧凭证直接清新周期pending被拒",
         lambda: db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id=?", (aid,)))
rejected("C5 改已结案旧队列身份字段被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET cycle_id=? WHERE review_id=?", (st[1], old_q[0])))
rejected("C6 改已结案旧队列状态被拒",
         lambda: db.execute("UPDATE authorization_review_queue SET status='pending' WHERE review_id=?", (old_q[0],)))

# ===== D. 队列与审批凭证保护 =====
appr = db.execute("SELECT approval_id FROM review_approval WHERE queue_id=?", (old_q[0],)).fetchone()[0]
rejected("D1 修改审批凭证approved_by被拒",
         lambda: db.execute("UPDATE review_approval SET approved_by='forger' WHERE approval_id=?", (appr,)))
rejected("D2 删除审批凭证被拒",
         lambda: db.execute("DELETE FROM review_approval WHERE approval_id=?", (appr,)))
def combo2():
    db.execute("UPDATE session_context SET internal_audit_write=1 WHERE id=1")
    db.execute("DELETE FROM review_approval WHERE approval_id=?", (appr,))
rejected("D3 伪造内部权限后删凭证组合攻击被拒", combo2)
rejected("D4 删除队列行被拒",
         lambda: db.execute("DELETE FROM authorization_review_queue WHERE review_id=?", (new_q[0],)))
check_("D5 凭证与队列完好",
       db.execute("SELECT COUNT(*) FROM review_approval WHERE approval_id=?", (appr,)).fetchone()[0] == 1
       and latest_queue(aid, "commercial")[2] == "pending")

# ===== E. 正常流程回归: 五用途分别恢复, 未受影响不误伤 =====
credential(aid, "commercial", basis="new approval commercial synthetic")
clear(aid, "commercial", basis="new clear commercial synthetic")
check_("E1 独立批准+结案+独立清除后商业恢复且其他用途可用",
       all(in_view(rid, x) for x in PURPOSES))
# 全用途权利变更 -> 五用途逐个批准恢复
actor("rights-admin", "fix6 license text change synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v2' WHERE auth_id=?", (aid,)); db.commit()
check_("E2 全用途变更五pending", all(
    pur_state("source_authorization", "auth_id", aid, x)[0] == 1 for x in PURPOSES))
for pur in PURPOSES:
    credential(aid, pur, basis=f"approval basis {pur} synthetic")
    clear(aid, pur, basis=f"clear basis {pur} synthetic")
check_("E3 五用途分别批准恢复后全部可用", all(in_view(rid, x) for x in PURPOSES))
audit_n = db.execute("SELECT COUNT(*) FROM audit_log WHERE entity_id=?", (aid,)).fetchone()[0]
check_("E4 审计记录完整(触发器内部写入未被authorizer误伤)", audit_n >= 5, audit_n)
check_("E5 流程结束internal_audit_write复位0",
       db.execute("SELECT internal_audit_write FROM session_context WHERE id=1").fetchone()[0] == 0)

db.commit(); db.close()
passed = sum(1 for r in results if r["pass"])
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "results": results,
               "db_sha256": hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest(),
               "note": "synthetic data only; real dialect data = 0"}, f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(0 if passed == len(results) else 1)
