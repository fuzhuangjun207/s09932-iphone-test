#!/usr/bin/env python3
"""S04 第二阶段 license_text_ref 失效反向测试: 真实 SQLite 文件库, 原始 SQL.
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix3.py [db_path] [json_path]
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
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix3.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix3_results.json")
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
def actor(a="tester-1", basis="synthetic fix3 test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis)); db.commit()
def ids(view, col="record_id"): return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}
VIEWS = ("usable_text_corpus","usable_commercial_corpus","usable_training_corpus","usable_export_corpus")

# fix5: pending 解除须先逐用途审批凭证(review_approval 绑定当前逐用途周期+队列行)
# + 队列以凭证同一批准人/时间/依据 resolved, 再以不同 basis 独立清 pending。
# 旧汇总 review_status approved 不再构成批准; 断言未降低, 仅适配批准流程。
def _approve(entity, eid, purposes):
    for pur in purposes:
        if entity == "auth":
            cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM source_authorization WHERE auth_id=?", (eid,)).fetchone()
            where, params = "auth_id=?", (eid,)
        else:
            cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM data_source WHERE source_id=?", (eid,)).fetchone()
            where, params = "source_id=? AND auth_id IS NULL", (eid,)
        latest = db.execute(f"SELECT review_id,status FROM authorization_review_queue WHERE {where} "
                            "AND cycle_id IS ? AND affected_scopes=? ORDER BY rowid DESC LIMIT 1",
                            (*params, cyc, pur)).fetchone()
        if not latest or latest[1] == "rejected":
            actor("queue-admin", "re-review queue synthetic")
            qid = "RQ-TEST-" + pur + "-" + eid
            # 同周期拒绝后重审可能重名, 加随机后缀
            qid = db.execute("SELECT 'RQ-TEST-'||lower(hex(randomblob(6)))").fetchone()[0]
            db.execute("INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
                       "VALUES(?,?,?,?,?,?)",
                       (qid, sid, eid if entity == "auth" else None,
                        "re-review after rejection synthetic", pur, cyc))
            db.commit()
        else:
            qid = latest[0]
        actor("reviewer-2", "re-review approved synthetic")
        db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,"
                   "cycle_id,purpose,approved_by,approved_at,basis) VALUES('RA-TEST-'||lower(hex(randomblob(6))),?,?,?,?,?,?,?,?,?,?)",
                   ("source_authorization" if entity == "auth" else "data_source", eid, sid,
                    eid if entity == "auth" else None, qid, cyc, pur,
                    "reviewer-2", NOW, "re-review approved synthetic"))
        db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',"
                   "resolved_at=?,resolution_basis='re-review approved synthetic' WHERE review_id=?",
                   (NOW, qid))
        db.commit()
    actor("reviewer-2", "pending clear after approval synthetic")
def approve_auth(aid, purposes): _approve("auth", aid, purposes)
def approve_source(sid, purposes): _approve("source", sid, purposes)
ALL_PURPOSES = ["text","audio","commercial","ai_training","redistribution"]

actor()
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)",
    [("CN","中国",None,"country","synthetic"),("361123","玉山县","CN","county","synthetic")])
db.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
           "authorization_proof,rights_status) VALUES('S1','合成-S1','public_dataset','Synthetic-1.0',"
           "'allowed','allowed','proof-S1','confirmed')")
def auth(aid, ref, commercial="allowed"):
    db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,license_text_ref,proof_ref,"
               "scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,status,"
               "review_status,valid_from,valid_to,granted_by,basis) VALUES(?,?,?,?,?,?,?,?,?,?,?,'approved',?,?,?,?)",
               (aid,"S1","Synthetic-1.0",ref,"proof-"+aid,"allowed","allowed",commercial,"allowed","allowed",
                "granted",PAST,FUTURE,"synthetic-grantor","synthetic"))
auth("AUTH1","license-text-v1")
auth("AUTH2",None,commercial="forbidden")  # 商业真实范围 forbidden, 用于批准后仍须满足范围
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
           "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'synthetic-doc-K1')",(NOW,))
def rec(rid, auth_id):
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
               "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
               "created_at,updated_at) VALUES(?,?,?,?,?,'speaker_field','SP1','K1','S1',?,'B','granted',?,?)",
               (rid,"word","P1","合成词-"+rid,"合成表达-"+rid,auth_id,NOW,NOW))
rec("R1","AUTH1"); rec("R2","AUTH2")
db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id)"
           " VALUES('AU1','R1','SP1','synthetic://AU1',?,'pass','K1')",("0"*64,))
db.commit()
check_("变更前R1进四用途集且AU1进usable_audio",
       all("R1" in ids(v) for v in VIEWS) and "AU1" in ids("usable_audio","audio_id"))
RIGHTS = ("license_name,proof_ref,scope_text,scope_audio,scope_commercial,scope_ai_training,"
          "scope_redistribution,status,review_status,valid_from,valid_to,revoked_at,granted_by,supersedes_auth_id")
before = db.execute(f"SELECT {RIGHTS} FROM source_authorization WHERE auth_id='AUTH1'").fetchone()
# ---- 仅 license_text_ref 变化 ----
actor("rights-admin","license text reference replaced synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-v2' WHERE auth_id='AUTH1'"); db.commit()
after = db.execute(f"SELECT {RIGHTS} FROM source_authorization WHERE auth_id='AUTH1'").fetchone()
check_("本次变更确实由license_text_ref单独触发(其他权利字段不变,仅review_status被失效为pending_review)",
       before[:8] == after[:8] and before[8] == "approved" and after[8] == "pending_review"
       and before[9:] == after[9:], (before, after))
pend = db.execute("SELECT pending_text,pending_audio,pending_commercial,pending_ai_training,"
                  "pending_redistribution FROM source_authorization WHERE auth_id='AUTH1'").fetchone()
check_("修改license_text_ref后五用途pending全=1", pend == (1,1,1,1,1), pend)
check_("修改license_text_ref后五种用途全部退出(含音频)",
       all("R1" not in ids(v) for v in VIEWS) and "AU1" not in ids("usable_audio","audio_id"))
q = db.execute("SELECT affected_scopes,status FROM authorization_review_queue WHERE auth_id='AUTH1'").fetchall()
check_("复审队列记录正确(逐用途五行覆盖全部五用途,pending)",
       sorted(q) == sorted((x,"pending") for x in ALL_PURPOSES), q)
aud = db.execute("SELECT before_json,after_json FROM audit_log WHERE entity_type='source_authorization' "
                 "AND entity_id='AUTH1' AND action='update' ORDER BY audit_id DESC LIMIT 1").fetchone()
check_("审计记录包含修改前后的license_text_ref",
       aud and json.loads(aud[0])["license_text_ref"]=="license-text-v1"
       and json.loads(aud[1])["license_text_ref"]=="license-text-v2", aud)
rejected("license_text_ref变更与清除pending同批被拒(复审批准须独立操作)", lambda: db.execute(
    "UPDATE source_authorization SET license_text_ref='license-text-v3',pending_text=0 WHERE auth_id='AUTH1'"))
# ---- 复审拒绝不恢复 ----
actor("reviewer-1","re-review rejected synthetic")
db.execute("UPDATE authorization_review_queue SET status='rejected',resolved_by='reviewer-1',resolved_at=?,"
           "resolution_basis='re-review rejected synthetic' WHERE auth_id='AUTH1' AND status='pending'",(NOW,)); db.commit()
check_("复审拒绝后五种用途仍不可用",
       all("R1" not in ids(v) for v in VIEWS) and "AU1" not in ids("usable_audio","audio_id"))
# ---- 复审批准(独立一步)后恢复 ----
approve_auth("AUTH1", ALL_PURPOSES)
db.execute("UPDATE source_authorization SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE auth_id='AUTH1'"); db.commit()
check_("复审批准后五用途恢复(真实授权范围均allowed)",
       all("R1" in ids(v) for v in VIEWS) and "AU1" in ids("usable_audio","audio_id"))
check_("复审批准入审计", db.execute(
    "SELECT COUNT(*) FROM audit_log WHERE entity_type='source_authorization' AND entity_id='AUTH1' "
    "AND action='rights_rereview_approved' AND actor='reviewer-2'").fetchone()[0]>=1)
# ---- NULL -> 值 同样触发; 批准后仍须满足真实范围(commercial=forbidden) ----
check_("变更前R2文字可用但商业因真实范围forbidden不可用",
       "R2" in ids("usable_text_corpus") and "R2" not in ids("usable_commercial_corpus"))
actor("rights-admin","license text ref filled synthetic")
db.execute("UPDATE source_authorization SET license_text_ref='license-text-new' WHERE auth_id='AUTH2'"); db.commit()
check_("license_text_ref由NULL变值同样五用途pending退出",
       db.execute("SELECT pending_text+pending_audio+pending_commercial+pending_ai_training"
                  "+pending_redistribution FROM source_authorization WHERE auth_id='AUTH2'").fetchone()[0]==5
       and "R2" not in ids("usable_text_corpus"))
approve_auth("AUTH2", ALL_PURPOSES)
db.execute("UPDATE source_authorization SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE auth_id='AUTH2'"); db.commit()
check_("复审批准后仍须满足真实授权范围(文字恢复,商业仍forbidden退出)",
       "R2" in ids("usable_text_corpus") and "R2" not in ids("usable_commercial_corpus"))
# ---- 同类字段排查: granted_by / data_source.authorization_proof 审计 ----
actor("rights-admin","grantor corrected synthetic")
db.execute("UPDATE source_authorization SET granted_by='synthetic-grantor-2' WHERE auth_id='AUTH1'"); db.commit()
check_("granted_by变更同样五用途pending退出(同类证明字段无遗漏)",
       all("R1" not in ids(v) for v in VIEWS))
approve_auth("AUTH1", ALL_PURPOSES)
db.execute("UPDATE source_authorization SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE auth_id='AUTH1'"); db.commit()
actor("rights-admin","source proof replaced synthetic")
db.execute("UPDATE data_source SET authorization_proof='proof-S1-v2' WHERE source_id='S1'"); db.commit()
aud2 = db.execute("SELECT before_json,after_json FROM audit_log WHERE entity_type='data_source' "
                  "AND entity_id='S1' ORDER BY audit_id DESC LIMIT 1").fetchone()
check_("data_source.authorization_proof变更五用途退出且审计含前后证明引用",
       "R1" not in ids("usable_text_corpus") and aud2
       and json.loads(aud2[0])["authorization_proof"]=="proof-S1"
       and json.loads(aud2[1])["authorization_proof"]=="proof-S1-v2", aud2)
approve_source("S1", ALL_PURPOSES)
db.execute("UPDATE data_source SET pending_text=0,pending_audio=0,pending_commercial=0,"
           "pending_ai_training=0,pending_redistribution=0 WHERE source_id='S1'"); db.commit()
check_("全部复审批准后恢复可用", all("R1" in ids(v) for v in VIEWS))
db.commit(); db.close()
failed = [r for r in results if not r["pass"]]
out = {"synthetic_only": True, "real_dialect_data_records": 0,
       "db_path": os.path.basename(DB_PATH),
       "db_sha256": hashlib.sha256(open(DB_PATH,"rb").read()).hexdigest(),
       "schema_sha256": hashlib.sha256(schema.encode()).hexdigest(),
       "total": len(results), "passed": len(results)-len(failed), "failed": len(failed),
       "results": results}
with open(JSON_PATH,"w",encoding="utf-8") as f: json.dump(out,f,ensure_ascii=False,indent=2)
print(f"\n{out['passed']}/{out['total']} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(1 if failed else 0)
