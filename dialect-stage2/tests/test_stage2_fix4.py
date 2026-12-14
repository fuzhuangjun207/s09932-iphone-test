#!/usr/bin/env python3
"""S04 第二阶段第三轮整改: 复审批准与 pending 解除强制绑定反向测试.
真实 SQLite 文件库, 原始 SQL 直接执行数据库触发器 (非应用层判断).
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix4.py [db_path] [json_path]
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
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix4.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix4_results.json")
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
def rejected(name, fn):
    try:
        fn(); db.commit(); check_(name, False, "unexpectedly accepted")
    except sqlite3.Error as e:
        db.rollback(); check_(name, True, f"sqlite3.{type(e).__name__}: {e}")
def actor(a="tester-1", basis="synthetic fix4 test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis)); db.commit()
def ids(view, col="record_id"): return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}
PURPOSES = ["text", "audio", "commercial", "ai_training", "redistribution"]
VIEWS = {"text": "usable_text_corpus", "commercial": "usable_commercial_corpus",
         "ai_training": "usable_training_corpus", "redistribution": "usable_export_corpus"}

actor()
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN", "中国", None, "country", "synthetic"), ("361123", "玉山县", "CN", "county", "synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
           "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc-K1')", (NOW,))
def make(sid, aid, rid, commercial="allowed"):
    db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
               "authorization_proof,rights_status) VALUES(?,?,'public_dataset','Synthetic-1.0',"
               "'allowed','allowed',?,'confirmed')", (sid, "合成-" + sid, "proof-" + sid))
    db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,"
               "scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,"
               "review_status,valid_from,valid_to,granted_by,basis) VALUES(?,?, 'Synthetic-1.0','license-text-v1',?,"
               "'allowed','allowed',?,'allowed','allowed','granted','approved',?,?, 'synthetic-grantor','synthetic')",
               (aid, sid, "proof-" + aid, commercial, PAST, FUTURE))
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
               "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
               "created_at,updated_at) VALUES(?, 'word','P1',?,?,'speaker_field','SP1','K1',?,?,'B','granted',?,?)",
               (rid, "合成词-" + rid, "合成表达-" + rid, sid, aid, NOW, NOW))
    db.commit()
make("S-A", "AUTH-A", "R-A")
make("S-B", "AUTH-B", "R-B", commercial="forbidden")
make("S-C", "AUTH-C", "R-C")
make("S-D", "AUTH-D", "R-D")
db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id)"
           " VALUES('AU-A','R-A','SP1','synthetic://AU-A',?,'pass','K1')", ("0" * 64,))
db.commit()
def pend_auth(aid):
    return db.execute("SELECT pending_text,pending_audio,pending_commercial,pending_ai_training,"
                      "pending_redistribution,review_status FROM source_authorization WHERE auth_id=?", (aid,)).fetchone()
def pend_ds(sid):
    return db.execute("SELECT pending_text,pending_audio,pending_commercial,pending_ai_training,"
                      "pending_redistribution,review_status FROM data_source WHERE source_id=?", (sid,)).fetchone()
# fix5 适配: 结案须先有逐用途审批凭证, 再以凭证同一批准人/时间/依据 resolved;
# 清 pending 用不同 basis 独立操作。断言数量/强度不变。
def _credential(entity, eid, pur):
    if entity == "auth":
        cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM source_authorization WHERE auth_id=?", (eid,)).fetchone()
        q = db.execute("SELECT review_id FROM authorization_review_queue WHERE auth_id=? AND affected_scopes=? "
                       "AND cycle_id IS ? AND status IN ('pending','in_review') ORDER BY rowid DESC LIMIT 1",
                       (eid, pur, cyc)).fetchone()
    else:
        cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM data_source WHERE source_id=?", (eid,)).fetchone()
        q = db.execute("SELECT review_id FROM authorization_review_queue WHERE source_id=? AND auth_id IS NULL "
                       "AND affected_scopes=? AND cycle_id IS ? AND status IN ('pending','in_review') "
                       "ORDER BY rowid DESC LIMIT 1", (eid, pur, cyc)).fetchone()
    actor("reviewer-2", "re-review approved synthetic")
    if not db.execute("SELECT 1 FROM review_approval WHERE queue_id=?", (q[0],)).fetchone():
        db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,"
                   "cycle_id,purpose,approved_by,approved_at,basis) "
                   "VALUES('RA-FIX4-'||lower(hex(randomblob(6))),?,?,?,?,?,?,?,?,?,?)",
                   ("source_authorization" if entity == "auth" else "data_source", eid, sid,
                    eid if entity == "auth" else None, q[0], cyc, pur,
                    "reviewer-2", NOW, "re-review approved synthetic"))
    db.commit(); return q[0]
def resolve_auth_queue(aid, pur):
    qid = _credential("auth", aid, pur)
    db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
               "resolution_basis='re-review approved synthetic' WHERE review_id=?", (NOW, qid)); db.commit()
    actor("reviewer-2", "pending clear after approval synthetic")
def resolve_ds_queue(sid, pur):
    qid = _credential("ds", sid, pur)
    db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
               "resolution_basis='re-review approved synthetic' WHERE review_id=?", (NOW, qid)); db.commit()
    actor("reviewer-2", "pending clear after approval synthetic")

# ===== source_authorization 层 =====
check_("变更前R-A四用途+音频可用", all("R-A" in ids(v) for v in VIEWS.values())
       and "AU-A" in ids("usable_audio", "audio_id"))
actor("rights-admin", "license text replaced synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v2' WHERE auth_id='AUTH-A'"); db.commit()
check_("权利变更后五pending+review_status=pending_review+逐用途队列pending",
       pend_auth("AUTH-A") == (1, 1, 1, 1, 1, "pending_review")
       and sorted(db.execute("SELECT affected_scopes,status FROM authorization_review_queue "
                             "WHERE auth_id='AUTH-A'").fetchall()) == sorted((x, "pending") for x in PURPOSES),
       pend_auth("AUTH-A"))
actor("reviewer-2", "actor and basis only synthetic")
rejected("只有actor和basis直接清除pending被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-A'"))
rejected("review_status=pending_review时队列resolved被拒(auth层)", lambda: db.execute(
    "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
    "resolution_basis='x' WHERE auth_id='AUTH-A' AND affected_scopes='text'", (NOW,)))
actor("reviewer-1", "start review synthetic")
db.execute("UPDATE authorization_review_queue SET status='in_review' WHERE auth_id='AUTH-A' AND affected_scopes='text'")
db.commit()
rejected("队列in_review时清除pending被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-A'"))
_credential("auth", "AUTH-A", "text")
actor("reviewer-2", "pending clear after approval synthetic")
rejected("凭证已批准但队列仍in_review未结案清除pending被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-A'"))
rejected("队列结案缺resolution_basis被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=? "
    "WHERE auth_id='AUTH-A' AND affected_scopes='text'", (NOW,)))
# 五用途分别审批、分别恢复
resolve_auth_queue("AUTH-A", "text")
db.execute("UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-A'"); db.commit()
check_("仅text获批恢复,其余四用途仍退出(auth层分用途)",
       "R-A" in ids(VIEWS["text"]) and "R-A" not in ids(VIEWS["commercial"])
       and "AU-A" not in ids("usable_audio", "audio_id") and pend_auth("AUTH-A")[:5] == (0, 1, 1, 1, 1))
for pur in ["audio", "commercial", "ai_training", "redistribution"]:
    resolve_auth_queue("AUTH-A", pur)
    db.execute(f"UPDATE source_authorization SET pending_{pur}=0 WHERE auth_id='AUTH-A'"); db.commit()
check_("五用途分别审批后全部恢复(auth层)",
       all("R-A" in ids(v) for v in VIEWS.values()) and "AU-A" in ids("usable_audio", "audio_id")
       and pend_auth("AUTH-A")[:5] == (0, 0, 0, 0, 0))
# 旧周期批准不得借用 + 同批操作被拒
actor("reviewer-1", "reset review synthetic")
db.execute("UPDATE source_authorization SET review_status='pending_review' WHERE auth_id='AUTH-A'"); db.commit()
rejected("权利变更与复审批准同批被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET license_text_ref='license-text-v3',review_status='approved' WHERE auth_id='AUTH-A'"))
actor("rights-admin", "license text replaced again synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v3' WHERE auth_id='AUTH-A'"); db.commit()
rejected("复审批准与pending解除同批被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET review_status='approved',pending_text=0 WHERE auth_id='AUTH-A'"))
actor("reviewer-2", "pending clear after approval synthetic")
rejected("新周期队列pending时借旧周期resolved/旧approved清除被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-A'"))
for pur in PURPOSES:
    resolve_auth_queue("AUTH-A", pur)
db.execute("UPDATE source_authorization SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE auth_id='AUTH-A'"); db.commit()
check_("新周期逐用途批准后恢复(auth层)", "R-A" in ids(VIEWS["text"]))
# rejected: review_status rejected + 队列 rejected 均不得清
actor("rights-admin", "license text replaced synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v2' WHERE auth_id='AUTH-B'"); db.commit()
actor("reviewer-1", "review rejected synthetic")
db.execute("UPDATE source_authorization SET review_status='rejected' WHERE auth_id='AUTH-B'"); db.commit()
check_("review rejected后队列一并rejected", db.execute(
    "SELECT COUNT(*) FROM authorization_review_queue WHERE auth_id='AUTH-B' AND status='rejected'").fetchone()[0] == 5)
actor("reviewer-2", "actor and basis only synthetic")
rejected("review_status=rejected时清除pending被拒(auth层)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=0 WHERE auth_id='AUTH-B'"))
rejected("队列rejected终局改resolved被拒(auth层)", lambda: db.execute(
    "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
    "resolution_basis='x' WHERE auth_id='AUTH-B' AND affected_scopes='text'", (NOW,)))
# 拒绝后重新复审: 新建队列行 + review approved + 逐用途 resolved, 批准后仍须满足真实范围
actor("queue-admin", "re-review queue synthetic")
cyc = db.execute("SELECT pending_cycle_text FROM source_authorization WHERE auth_id='AUTH-B'").fetchone()[0]
for pur in PURPOSES:
    db.execute("INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
               "VALUES('RQ-FIX4-B-'||?,'S-B','AUTH-B','re-review after rejection synthetic',?,?)", (pur, pur, cyc))
db.commit()
for pur in PURPOSES:
    resolve_auth_queue("AUTH-B", pur)
db.execute("UPDATE source_authorization SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE auth_id='AUTH-B'"); db.commit()
check_("复审批准但真实范围forbidden仍不进商业集,文字恢复(auth层)",
       "R-B" in ids(VIEWS["text"]) and "R-B" not in ids(VIEWS["commercial"]))
rejected("手动置pending被拒(只能权利变更触发)", lambda: db.execute(
    "UPDATE source_authorization SET pending_text=1 WHERE auth_id='AUTH-B'"))
rejected("手动改pending_cycle被拒", lambda: db.execute(
    "UPDATE source_authorization SET pending_cycle='RC-fake' WHERE auth_id='AUTH-B'"))
rejected("队列行直接以resolved插入被拒", lambda: db.execute(
    "INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id,status,"
    "resolved_by,resolved_at,resolution_basis) VALUES('RQ-FAKE','S-B','AUTH-B','x','text',?,'resolved','r',?,'x')",
    (cyc, NOW)))

# ===== data_source 层 =====
actor("rights-admin", "source license replaced synthetic")
db.execute("UPDATE data_source SET license='Synthetic-2.0' WHERE source_id='S-C'"); db.commit()
check_("ds权利变更后五pending+review_status=pending_review+逐用途队列pending",
       pend_ds("S-C") == (1, 1, 1, 1, 1, "pending_review")
       and sorted(db.execute("SELECT affected_scopes,status FROM authorization_review_queue "
                             "WHERE source_id='S-C' AND auth_id IS NULL").fetchall())
       == sorted((x, "pending") for x in PURPOSES), pend_ds("S-C"))
actor("reviewer-2", "actor and basis only synthetic")
rejected("只有actor和basis直接清除pending被拒(ds层)", lambda: db.execute(
    "UPDATE data_source SET pending_text=0 WHERE source_id='S-C'"))
rejected("ds review_status=pending_review时队列resolved被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
    "resolution_basis='x' WHERE source_id='S-C' AND auth_id IS NULL AND affected_scopes='text'", (NOW,)))
actor("reviewer-1", "start review synthetic")
db.execute("UPDATE authorization_review_queue SET status='in_review' WHERE source_id='S-C' "
           "AND auth_id IS NULL AND affected_scopes='text'"); db.commit()
rejected("队列in_review时清除pending被拒(ds层)", lambda: db.execute(
    "UPDATE data_source SET pending_text=0 WHERE source_id='S-C'"))
rejected("ds权利变更与复审批准同批被拒", lambda: db.execute(
    "UPDATE data_source SET license='Synthetic-3.0',review_status='approved' WHERE source_id='S-C'"))
rejected("ds复审批准与pending解除同批被拒", lambda: db.execute(
    "UPDATE data_source SET review_status='approved',pending_text=0 WHERE source_id='S-C'"))
_credential("ds", "S-C", "text")
actor("reviewer-2", "pending clear after approval synthetic")
rejected("ds凭证已批准但队列in_review未结案清除被拒", lambda: db.execute(
    "UPDATE data_source SET pending_text=0 WHERE source_id='S-C'"))
resolve_ds_queue("S-C", "text")
db.execute("UPDATE data_source SET pending_text=0 WHERE source_id='S-C'"); db.commit()
check_("ds仅text获批恢复,其余仍退出(分用途)",
       "R-C" in ids(VIEWS["text"]) and "R-C" not in ids(VIEWS["commercial"])
       and pend_ds("S-C")[:5] == (0, 1, 1, 1, 1))
for pur in ["audio", "commercial", "ai_training", "redistribution"]:
    resolve_ds_queue("S-C", pur)
    db.execute(f"UPDATE data_source SET pending_{pur}=0 WHERE source_id='S-C'"); db.commit()
check_("ds五用途分别审批后全部恢复", all("R-C" in ids(v) for v in VIEWS.values())
       and pend_ds("S-C")[:5] == (0, 0, 0, 0, 0))
# ds rejected
actor("rights-admin", "source license replaced synthetic")
db.execute("UPDATE data_source SET license='Synthetic-2.0' WHERE source_id='S-D'"); db.commit()
actor("reviewer-1", "review rejected synthetic")
db.execute("UPDATE data_source SET review_status='rejected' WHERE source_id='S-D'"); db.commit()
actor("reviewer-2", "actor and basis only synthetic")
rejected("ds review_status=rejected时清除pending被拒", lambda: db.execute(
    "UPDATE data_source SET pending_text=0 WHERE source_id='S-D'"))
check_("ds rejected后用途仍退出且pending保留",
       "R-D" not in ids(VIEWS["text"]) and pend_ds("S-D")[:5] == (1, 1, 1, 1, 1))
check_("队列批准/拒绝入审计", db.execute(
    "SELECT COUNT(*) FROM audit_log WHERE entity_type='authorization_review_queue' "
    "AND action IN ('review_resolved','review_rejected')").fetchone()[0] >= 10)

db.commit(); db.close()
failed = [r for r in results if not r["pass"]]
out = {"synthetic_only": True, "real_dialect_data_records": 0,
       "db_path": os.path.basename(DB_PATH),
       "db_sha256": hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest(),
       "schema_sha256": hashlib.sha256(schema.encode()).hexdigest(),
       "total": len(results), "passed": len(results) - len(failed), "failed": len(failed),
       "results": results}
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print(f"\n{out['passed']}/{out['total']} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(1 if failed else 0)
