#!/usr/bin/env python3
"""S04 第二阶段整改反向测试: 真实 SQLite 文件库, 原始 SQL 直触约束.
全部合成数据, 非真实方言语料, 不采集不训练.
用法: python3 tests/test_stage2_remediation.py [db_path] [json_path]
"""
import sqlite3, sys, os, json, hashlib, shutil, datetime
ROOT = os.path.join(os.path.dirname(__file__), "..")

# fix8: 建库走运维初始化服务 (Unix socket + SO_PEERCRED peer UID 校验)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _operator_init import operator_init as _operator_init_impl
def _operator_init(path):
    _operator_init_impl(ROOT, path)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from trusted_connection import connect as trusted_connect
sys.path.insert(0, os.path.join(ROOT, "tools"))
from dialect_quality_check import check, check_db
from replay_tombstones import export_tombstones, replay_tombstones

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_remediation.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_remediation_results.json")
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
if os.path.exists(DB_PATH):
    os.remove(DB_PATH)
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

def actor(a="tester-1", basis="synthetic remediation test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis))
    db.commit()

def ids(view, col="record_id"):
    return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}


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
db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)", [
    ("CN", "中国", None, "country", "synthetic"), ("36", "江西省", "CN", "province", "synthetic"),
    ("3611", "上饶市", "36", "prefecture", "synthetic"), ("361123", "玉山县", "3611", "county", "synthetic")])
db.executemany("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity,survey_status) VALUES(?,?,?,?,?)", [
    ("P1", "361123", "合成点甲", "township", "planned"),
    ("P2", "361123", "合成点乙", "village", "planned"),
    ("P-COV", "361123", "合成覆盖点", "township", "planned")])
db.commit()

def source(sid, license_="Synthetic-License-1.0", commercial="allowed", redist="allowed",
           rights="confirmed", proof="synthetic-proof-ref"):
    db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,"
               "redistribution,authorization_proof,rights_status) VALUES(?,?,?,?,?,?,?,?)",
               (sid, "合成来源-" + sid, "public_dataset", license_, commercial, redist, proof, rights))

def auth(aid, sid, text="allowed", audio="allowed", commercial="allowed", ai="allowed",
         redist="allowed", review="approved", valid_to=FUTURE, status="granted"):
    db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,"
               "scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,"
               "status,review_status,valid_from,valid_to,granted_by,basis) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (aid, sid, "Synthetic-License-1.0", "synthetic-proof-" + aid, text, audio,
                commercial, ai, redist, status, review, PAST, valid_to, "synthetic-grantor", "synthetic"))

source("S-FULL"); auth("AUTH-FULL", "S-FULL")
source("S-COMM-UNKNOWN", commercial="unknown", redist="forbidden")
auth("AUTH-COMM-UNKNOWN", "S-COMM-UNKNOWN", commercial="unknown", ai="forbidden", redist="forbidden")
source("S-PROOF-ONLY", license_=None, commercial="unknown", redist="unknown", rights="unknown")
source("S-C-KNOWN", license_=None, commercial="unknown", redist="unknown", rights="unknown", proof=None)
source("S-EXPIRED"); auth("AUTH-EXPIRED", "S-EXPIRED", valid_to=PAST)
source("S-REVOKE"); auth("AUTH-REVOKE", "S-REVOKE")
source("S-NEEDS-APP", commercial="needs_application", redist="needs_application")
auth("AUTH-NEEDS-APP", "S-NEEDS-APP", commercial="needs_application", redist="needs_application")
source("S-PENDING-REVIEW")
auth("AUTH-PENDING-REVIEW", "S-PENDING-REVIEW", review="pending_review")
source("S-CHANGE", commercial="unknown")
auth("AUTH-CHANGE", "S-CHANGE", commercial="unknown")
db.commit()

def speaker_consent(sp, scopes, expires=None, signed=None):
    db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES(?,'P1','45-59')", (sp,))
    db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,"
               "scope_commercial,scope_ai_training,scope_redistribution,expires_at,document_ref) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)",
               ("K-" + sp, sp, signed or NOW, *scopes, expires, "synthetic-doc-" + sp))

speaker_consent("SP-ALL", (1, 1, 1, 1, 1))
speaker_consent("SP-TEXTONLY", (1, 0, 0, 0, 0))
speaker_consent("SP-AUDIOONLY", (0, 1, 0, 0, 0))
speaker_consent("SP-NOCOMM", (1, 1, 0, 1, 1))
speaker_consent("SP-NOAI", (1, 1, 1, 0, 1))
speaker_consent("SP-NOREDIST", (1, 1, 1, 1, 0))
speaker_consent("SP-WD", (1, 1, 1, 1, 1))
speaker_consent("SP-EXP", (1, 1, 1, 1, 1), expires=PAST, signed=(TODAY-datetime.timedelta(days=730)).isoformat())
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP-NOCONSENT','P1','30-44')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP-EMPTY','P1','30-44')")
db.commit()
rejected("同意范围全空登记被拒", lambda: db.execute(
    "INSERT INTO consent_record(consent_id,speaker_id,signed_at,document_ref) "
    "VALUES('K-EMPTY','SP-EMPTY',?,'synthetic-doc')", (NOW,)))

def rec(rid, grade, auth_status, point="P1", speaker=None, consent=None, source_id="S-FULL",
        auth_id="auto", verif="unverified"):
    if auth_id == "auto":  # 精确绑定: 默认绑该来源自己的授权记录(无授权记录的来源为 None, 仅候选)
        row = db.execute("SELECT auth_id FROM source_authorization WHERE source_id=? "
                         "ORDER BY auth_id LIMIT 1", (source_id,)).fetchone()
        auth_id = row[0] if row else None
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,"
               "corpus_origin,speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,"
               "authorization_status,verification_status,created_at,updated_at) "
               "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (rid, "word", point, "合成词-" + rid, "合成表达-" + rid,
                "speaker_field" if speaker else "public_dataset", speaker, consent,
                source_id, auth_id, grade, auth_status, verif, NOW, NOW))

def audio(aid, rid, sp, quality="pass"):
    db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,"
               "quality_status,consent_id) VALUES(?,?,?,?,?,?,?)",
               (aid, rid, sp, "synthetic://" + aid, "0" * 64, quality, "K-" + sp))

def member(mid, purpose, rid=None, aid=None):
    db.execute("INSERT INTO dataset_membership(membership_id,purpose,record_id,audio_id,created_by,basis) "
               "VALUES(?,?,?,?,?,?)", (mid, purpose, rid, aid, "tester-1", "synthetic"))

# --- P0 来源授权 ---
rec("R-FULL", "B", "granted", speaker="SP-ALL", consent="K-SP-ALL", auth_id="AUTH-FULL"); db.commit()
check_("全授权B进文字/商业/训练/导出集",
       all("R-FULL" in ids(v) for v in
           ("usable_text_corpus", "usable_commercial_corpus", "usable_training_corpus", "usable_export_corpus")))
member("M-FULL-COMM", "commercial", rid="R-FULL"); db.commit()
check_("全授权可入商业用途集", db.execute(
    "SELECT COUNT(*) FROM dataset_membership WHERE membership_id='M-FULL-COMM'").fetchone()[0] == 1)

rec("R-COMM-UNKNOWN", "B", "granted", point="P2", source_id="S-COMM-UNKNOWN"); db.commit()
check_("commercial unknown的B进文字集但不进商业集",
       "R-COMM-UNKNOWN" in ids("usable_text_corpus")
       and "R-COMM-UNKNOWN" not in ids("usable_commercial_corpus"))
check_("redistribution forbidden不进导出集", "R-COMM-UNKNOWN" not in ids("usable_export_corpus"))
check_("ai forbidden不进训练集", "R-COMM-UNKNOWN" not in ids("usable_training_corpus"))
rejected("commercial unknown入商业用途集被拒", lambda: member("M-BAD-COMM", "commercial", rid="R-COMM-UNKNOWN"))
rejected("redistribution forbidden入导出用途集被拒", lambda: member("M-BAD-EXP", "redistribution", rid="R-COMM-UNKNOWN"))
rejected("ai forbidden入训练用途集被拒", lambda: member("M-BAD-AI", "ai_training", rid="R-COMM-UNKNOWN"))

rec("R-NEEDS-APP", "B", "granted", point="P2", source_id="S-NEEDS-APP"); db.commit()
check_("needs_application不进商业/导出集",
       "R-NEEDS-APP" in ids("usable_text_corpus")
       and "R-NEEDS-APP" not in ids("usable_commercial_corpus")
       and "R-NEEDS-APP" not in ids("usable_export_corpus"))
rejected("授权复审未通过的B入库被拒",
         lambda: rec("R-PENDING-REVIEW", "B", "granted", source_id="S-PENDING-REVIEW"))
rejected("仅authorization_proof非空的B入库被拒",
         lambda: rec("R-PROOF-ONLY", "B", "granted", source_id="S-PROOF-ONLY"))
rec("R-C-UNKNOWN", "C", "pending", point="P2", source_id="S-C-KNOWN"); db.commit()
row = db.execute("SELECT source_known,rights_confirmed_text,in_usable_text FROM corpus_rights_state "
                 "WHERE record_id='R-C-UNKNOWN'").fetchone()
check_("C权利未知:来源已知但权利未确认,不进可用集只进候选集",
       row == (1, 0, 0) and "R-C-UNKNOWN" in ids("candidate_corpus")
       and "R-C-UNKNOWN" not in ids("usable_text_corpus"), row)
rejected("C权利未知手动改authorization_status=granted被拒", lambda: db.execute(
    "UPDATE corpus_record SET authorization_status='granted',version=version+1 WHERE record_id='R-C-UNKNOWN'"))

rec("R-EXPIRED", "C", "pending", source_id="S-EXPIRED"); db.commit()
check_("授权到期不进可用集", "R-EXPIRED" not in ids("usable_text_corpus")
       and "R-EXPIRED" in ids("candidate_corpus"))
rejected("授权到期手动granted被拒", lambda: db.execute(
    "UPDATE corpus_record SET authorization_status='granted',version=version+1 WHERE record_id='R-EXPIRED'"))

# A 升级: 无授权记录不得靠手动 granted 升级; 有授权+核验才可
rec("R-A-NOAUTH", "C", "pending", source_id="S-C-KNOWN"); db.commit()
db.execute("INSERT INTO verification_record VALUES('V-A-NOAUTH','R-A-NOAUTH','local_user','VER-1','correct','synthetic',?)", (NOW,)); db.commit()
rejected("A升级无真实授权记录(手动granted+升级)被拒", lambda: db.execute(
    "UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',"
    "authorization_status='granted',version=version+1 WHERE record_id='R-A-NOAUTH'"))
rec("R-A", "C", "granted", speaker="SP-ALL", consent="K-SP-ALL"); db.commit()
db.execute("INSERT INTO verification_record VALUES('V-A','R-A','local_user','VER-1','correct','synthetic',?)", (NOW,))
db.execute("UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',"
           "version=version+1 WHERE record_id='R-A'"); db.commit()
check_("A升级有授权范围+correct核验成功且进verified集",
       "R-A" in ids("verified_corpus"))

# --- P0 同意五范围独立 ---
rejected("scope_text=0以granted入库被拒(文字)",
         lambda: rec("R-TEXT0-GRANTED", "C", "granted", speaker="SP-AUDIOONLY", consent="K-SP-AUDIOONLY"))
rec("R-AUDIOONLY", "C", "pending", speaker="SP-AUDIOONLY", consent="K-SP-AUDIOONLY"); db.commit()
audio("AU-AUDIOONLY", "R-AUDIOONLY", "SP-AUDIOONLY"); db.commit()
check_("audio=1 text=0只进音频集不推导文字集",
       "AU-AUDIOONLY" in ids("usable_audio", "audio_id")
       and "R-AUDIOONLY" not in ids("usable_text_corpus"))
rejected("scope_text=0入文字用途集被拒", lambda: member("M-BAD-TEXT", "text", rid="R-AUDIOONLY"))
member("M-AUDIOONLY", "audio", aid="AU-AUDIOONLY"); db.commit()
check_("audio=1可入音频用途集", True)

rec("R-TEXTONLY", "C", "granted", speaker="SP-TEXTONLY", consent="K-SP-TEXTONLY"); db.commit()
check_("scope_text=1进文字集", "R-TEXTONLY" in ids("usable_text_corpus"))
rejected("scope_audio=0登记音频被拒", lambda: audio("AU-BAD", "R-TEXTONLY", "SP-TEXTONLY"))
check_("scope_audio=0不进usable_audio", "AU-BAD" not in ids("usable_audio", "audio_id"))

for rid, sp, view, purpose in (
        ("R-NOCOMM", "SP-NOCOMM", "usable_commercial_corpus", "commercial"),
        ("R-NOAI", "SP-NOAI", "usable_training_corpus", "ai_training"),
        ("R-NOREDIST", "SP-NOREDIST", "usable_export_corpus", "redistribution")):
    rec(rid, "C", "granted", speaker=sp, consent="K-" + sp); db.commit()
    check_(f"同意无{purpose}范围不进相应用途集(文字集仍在)",
           rid in ids("usable_text_corpus") and rid not in ids(view))
    rejected(f"同意无{purpose}范围入用途集被拒",
             lambda rid=rid, purpose=purpose: member("M-BAD-" + rid, purpose, rid=rid))

rejected("有发音人无consent_id入库被拒(精确绑定)", lambda: rec(
    "R-NOCONSENT", "C", "pending", speaker="SP-NOCONSENT"))
check_("同意不存在不进文字可用集", "R-NOCONSENT" not in ids("usable_text_corpus"))
rejected("同意不存在登记音频被拒(FK/触发器)", lambda: db.execute(
    "INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id) "
    "VALUES('AU-NOCONSENT','R-NOCONSENT','SP-NOCONSENT','synthetic://x',?,'pass','K-NONEXIST')", ("0" * 64,)))
rec("R-CONSENT-EXPIRED", "C", "pending", speaker="SP-EXP", consent="K-SP-EXP"); db.commit()
check_("同意到期不进可用集", "R-CONSENT-EXPIRED" not in ids("usable_text_corpus"))

# 音频质量/继承: quality fail 不进 usable_audio
audio("AU-FULL", "R-FULL", "SP-ALL"); db.commit()
check_("全授权音频进usable_audio", "AU-FULL" in ids("usable_audio", "audio_id"))
db.execute("UPDATE audio_file SET quality_status='fail' WHERE audio_id='AU-FULL'"); db.commit()
check_("音频质量fail退出usable_audio", "AU-FULL" not in ids("usable_audio", "audio_id"))
db.execute("UPDATE audio_file SET quality_status='pass' WHERE audio_id='AU-FULL'"); db.commit()

# --- 覆盖: 候选/建档/真实/核验/录音, 条数与点数 ---
rec("R-COV-1", "B", "granted", point="P-COV", speaker="SP-ALL", consent="K-SP-ALL")
rec("R-COV-2", "C", "granted", point="P-COV", speaker="SP-ALL", consent="K-SP-ALL")
db.execute("INSERT INTO verification_record VALUES('V-COV','R-COV-2','local_user','VER-1','correct','synthetic',?)", (NOW,))
db.execute("UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',"
           "version=version+1 WHERE record_id='R-COV-2'")
rec("R-COV-CAND", "C", "pending", point="P-COV", source_id="S-C-KNOWN")
db.commit()
cov = db.execute("SELECT candidate_records,archived_records,real_records,verified_records,audio_records "
                 "FROM point_coverage WHERE point_id='P-COV'").fetchone()
check_("point_coverage区分候选/建档/真实/核验(真实只算可用A/B,核验只算可用A)",
       cov == (1, 3, 2, 1, 0), cov)
summ = db.execute("SELECT total_points,candidate_points,archived_points,real_corpus_points_AB,"
                  "locally_verified_points_A,audio_points FROM coverage_summary").fetchone()
check_("coverage_summary按DISTINCT point_id(同点多条只算1点)",
       summ[0] == 3 and summ[3] >= 1 and summ[4] >= 1, summ)

# --- 发音人撤回全退出 + 覆盖不计 ---
rec("R-WD", "B", "granted", point="P-COV", speaker="SP-WD", consent="K-SP-WD"); db.commit()
audio("AU-WD", "R-WD", "SP-WD"); db.commit()
before = db.execute("SELECT real_records,audio_records FROM point_coverage WHERE point_id='P-COV'").fetchone()
check_("撤回前计入真实/录音覆盖", before == (3, 1), before)
actor("data-admin-1", "speaker withdrawal request synthetic")
db.execute("UPDATE consent_record SET withdrawn_at=? WHERE consent_id='K-SP-WD'", (NOW,)); db.commit()
check_("发音人撤回后文字/商业/训练/导出/音频全退出",
       all("R-WD" not in ids(v) for v in ("usable_text_corpus", "usable_commercial_corpus",
           "usable_training_corpus", "usable_export_corpus", "verified_corpus"))
       and "AU-WD" not in ids("usable_audio", "audio_id"))
after = db.execute("SELECT real_records,audio_records FROM point_coverage WHERE point_id='P-COV'").fetchone()
check_("point_coverage撤回后不计", after == (2, 0), after)
rejected("撤回后入商业用途集被拒", lambda: member("M-BAD-WD", "commercial", rid="R-WD"))
rejected("同意撤回不可逆", lambda: db.execute(
    "UPDATE consent_record SET withdrawn_at=NULL WHERE consent_id='K-SP-WD'"))
rejected("撤回后改同意范围被拒", lambda: db.execute(
    "UPDATE consent_record SET scope_text=0 WHERE consent_id='K-SP-WD'"))
check_("撤回自动建墓碑", db.execute(
    "SELECT COUNT(*) FROM data_deletion_log WHERE entity_type='consent_record' AND entity_id='K-SP-WD'"
).fetchone()[0] == 1)
actor()

# --- 来源撤销自动退出 + 授权变更审计/复审 ---
rec("R-REVOKE", "B", "granted", point="P2", source_id="S-REVOKE"); db.commit()
check_("撤销前在可用集", "R-REVOKE" in ids("usable_text_corpus"))
actor("rights-admin-1", "source revocation notice synthetic")
db.execute("UPDATE source_authorization SET status='revoked',revoked_at=? WHERE auth_id='AUTH-REVOKE'", (NOW,)); db.commit()
check_("来源授权撤销后关联语料自动退出可用集", "R-REVOKE" not in ids("usable_text_corpus"))
audit_row = db.execute("SELECT actor,basis,before_json,after_json,occurred_at FROM audit_log "
                       "WHERE entity_type='source_authorization' AND entity_id='AUTH-REVOKE' AND action='revoke'").fetchone()
check_("授权撤销可追溯(操作者/依据/前后值/时间)",
       audit_row and audit_row[0] == "rights-admin-1" and "granted" in audit_row[2]
       and "revoked" in audit_row[3] and bool(audit_row[4]), audit_row)
check_("授权变更触发复审队列", db.execute(
    "SELECT COUNT(*) FROM authorization_review_queue WHERE auth_id='AUTH-REVOKE'").fetchone()[0] >= 1)
rejected("授权撤销不可逆", lambda: db.execute(
    "UPDATE source_authorization SET status='granted',revoked_at=NULL WHERE auth_id='AUTH-REVOKE'"))
actor()

rec("R-CHANGE", "B", "granted", point="P2", source_id="S-CHANGE"); db.commit()
check_("变更前文字可用但商业不可用(unknown)",
       "R-CHANGE" in ids("usable_text_corpus") and "R-CHANGE" not in ids("usable_commercial_corpus"))
actor("rights-admin-2", "commercial scope confirmed by new proof synthetic")
db.execute("UPDATE data_source SET commercial_use='allowed' WHERE source_id='S-CHANGE'")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id='AUTH-CHANGE'")
db.commit()
check_("商业范围变更后复审前商业不生效, 文字用途不受无关变更影响(分用途失效)",
       "R-CHANGE" in ids("usable_text_corpus")
       and "R-CHANGE" not in ids("usable_commercial_corpus")
       and db.execute("SELECT pending_commercial FROM source_authorization WHERE auth_id='AUTH-CHANGE'").fetchone()[0] == 1
       and db.execute("SELECT pending_commercial FROM data_source WHERE source_id='S-CHANGE'").fetchone()[0] == 1)
check_("授权变更前后值入审计", db.execute(
    "SELECT COUNT(*) FROM audit_log WHERE entity_type='source_authorization' AND entity_id='AUTH-CHANGE' "
    "AND before_json LIKE '%\"scope_commercial\":\"unknown\"%' "
    "AND after_json LIKE '%\"scope_commercial\":\"allowed\"%'").fetchone()[0] == 1)
approve_auth("AUTH-CHANGE", ["commercial"]); approve_source("S-CHANGE", ["commercial"])
db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH-CHANGE'")
db.execute("UPDATE data_source SET pending_commercial=0 WHERE source_id='S-CHANGE'"); db.commit()
check_("复审通过后新商业范围生效",
       "R-CHANGE" in ids("usable_commercial_corpus")
       and db.execute("SELECT COUNT(*) FROM authorization_review_queue WHERE auth_id='AUTH-CHANGE' "
                      "AND status='resolved'").fetchone()[0] >= 1)
actor()
rejected("无操作者/依据变更授权被拒", lambda: (
    db.execute("UPDATE session_context SET actor=NULL,basis=NULL WHERE id=1"),
    db.execute("UPDATE source_authorization SET scope_text='forbidden' WHERE auth_id='AUTH-CHANGE'")))
actor()

# --- 审计自动留痕与防篡改 ---
actor("editor-1", "corpus correction synthetic")
rejected("语料更新不递增version被拒", lambda: db.execute(
    "UPDATE corpus_record SET meaning='x' WHERE record_id='R-FULL'"))
actor("editor-1", "corpus correction synthetic")
db.execute("UPDATE corpus_record SET meaning='合成释义',version=version+1 WHERE record_id='R-FULL'"); db.commit()
vlog = db.execute("SELECT change_type,changed_by,before_json,after_json FROM record_version_log "
                  "WHERE record_id='R-FULL' ORDER BY version DESC LIMIT 1").fetchone()
check_("语料修改自动版本审计(操作者/前后值)",
       vlog and vlog[0] == "update" and vlog[1] == "editor-1" and bool(vlog[2]) and bool(vlog[3]), vlog)
db.execute("UPDATE corpus_record SET withdrawn=1,authorization_status='withdrawn',version=version+1 "
           "WHERE record_id='R-C-UNKNOWN'"); db.commit()
check_("语料撤回退出候选集且自动建墓碑",
       "R-C-UNKNOWN" not in ids("candidate_corpus")
       and db.execute("SELECT COUNT(*) FROM data_deletion_log WHERE entity_type='corpus_record' "
                      "AND entity_id='R-C-UNKNOWN'").fetchone()[0] == 1)
check_("语料创建/修改/升级/撤回均有版本审计",
       {r[0] for r in db.execute("SELECT DISTINCT change_type FROM record_version_log")}
       >= {"create", "update", "upgrade", "withdraw"})
rejected("审计日志不可更新", lambda: db.execute("UPDATE audit_log SET actor='x' WHERE audit_id=1"))
rejected("审计日志不可删除", lambda: db.execute("DELETE FROM audit_log WHERE audit_id=1"))
rejected("审计日志不可普通直写伪造", lambda: db.execute(
    "INSERT INTO audit_log(entity_type,entity_id,action,actor) VALUES('x','y','create','forger')"))
rejected("版本日志不可更新", lambda: db.execute(
    "UPDATE record_version_log SET changed_by='x' WHERE record_id='R-FULL'"))
rejected("版本日志不可删除", lambda: db.execute(
    "DELETE FROM record_version_log WHERE record_id='R-FULL'"))
rejected("语料物理删除被拒", lambda: db.execute("DELETE FROM corpus_record WHERE record_id='R-FULL'"))
actor()

# --- 墓碑状态机 ---
db.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) "
           "VALUES('DEL-TEST','speaker','SP-EMPTY','legal_request',?,'pending')", (NOW,)); db.commit()
rejected("墓碑跳级pending->backup_purged被拒", lambda: db.execute(
    "UPDATE data_deletion_log SET status='backup_purged',primary_deleted_at=?,backup_purged_at=? "
    "WHERE deletion_id='DEL-TEST'", (NOW, NOW)))
rejected("墓碑primary_deleted无时间戳被拒", lambda: db.execute(
    "UPDATE data_deletion_log SET status='primary_deleted' WHERE deletion_id='DEL-TEST'"))
db.execute("UPDATE data_deletion_log SET status='primary_deleted',primary_deleted_at=? "
           "WHERE deletion_id='DEL-TEST'", (NOW,)); db.commit()
rejected("墓碑跳级primary_deleted->verified被拒", lambda: db.execute(
    "UPDATE data_deletion_log SET status='verified',backup_purged_at=?,verified_by='VER-1' "
    "WHERE deletion_id='DEL-TEST'", (NOW,)))
db.execute("UPDATE data_deletion_log SET status='backup_purged',backup_purged_at=? "
           "WHERE deletion_id='DEL-TEST'", (NOW,)); db.commit()
rejected("墓碑verified无复核人被拒", lambda: db.execute(
    "UPDATE data_deletion_log SET status='verified' WHERE deletion_id='DEL-TEST'"))
db.execute("UPDATE data_deletion_log SET status='verified',verified_by='VER-1' "
           "WHERE deletion_id='DEL-TEST'"); db.commit()
check_("墓碑单向推进至verified成功", db.execute(
    "SELECT status FROM data_deletion_log WHERE deletion_id='DEL-TEST'").fetchone()[0] == "verified")
rejected("墓碑不可删除", lambda: db.execute("DELETE FROM data_deletion_log WHERE deletion_id='DEL-TEST'"))
rejected("墓碑不可回退", lambda: db.execute(
    "UPDATE data_deletion_log SET status='pending' WHERE deletion_id='DEL-TEST'"))
rejected("墓碑实体不可篡改", lambda: db.execute(
    "UPDATE data_deletion_log SET entity_id='SP-ALL' WHERE deletion_id='DEL-TEST'"))

# --- 恢复备份先重放墓碑 ---
backup_path = DB_PATH + ".backup"
restored_path = DB_PATH + ".restored"
for p in (backup_path, restored_path):
    if os.path.exists(p):
        os.remove(p)
_operator_init(backup_path)
bdb = trusted_connect(backup_path)
bdb.execute("UPDATE session_context SET actor='tester-1',basis='synthetic backup' WHERE id=1")
bdb.execute("INSERT INTO admin_division(code,name,level,data_version) VALUES('361123','玉山县','county','synthetic')")
bdb.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
bdb.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
            "authorization_proof,rights_status) VALUES('S1','合成','field_collection','Synthetic','allowed','allowed','proof','confirmed')")
bdb.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,scope_audio,"
            "scope_commercial,scope_ai_training,scope_redistribution,review_status,valid_from,valid_to) "
            "VALUES('AUTH1','S1','Synthetic','proof','allowed','allowed','allowed','allowed','allowed','approved',?,?)",
            (PAST, FUTURE))
bdb.execute("INSERT INTO speaker(speaker_id,point_id) VALUES('SP1','P1')")
bdb.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
            "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'doc')", (NOW,))
bdb.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,speaker_id,"
            "consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,created_at,updated_at) "
            "VALUES('RB1','word','P1','合成','合成表达','speaker_field','SP1','K1','S1','AUTH1','B','granted',?,?)", (NOW, NOW))
bdb.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id) "
            "VALUES('AUB1','RB1','SP1','synthetic://b',?,'pass','K1')", ("0" * 64,))
bdb.commit()
check_("备份时语料/音频可用", bdb.execute("SELECT COUNT(*) FROM usable_text_corpus").fetchone()[0] == 1
       and bdb.execute("SELECT COUNT(*) FROM usable_audio").fetchone()[0] == 1)
shutil.copyfile(backup_path, restored_path)  # 旧备份(撤回前)
bdb.execute("UPDATE session_context SET actor='data-admin-1',basis='withdrawal after backup' WHERE id=1")
bdb.execute("UPDATE consent_record SET withdrawn_at=? WHERE consent_id='K1'", (NOW,))
bdb.commit(); bdb.close()
tombs = export_tombstones(backup_path)
rdb = trusted_connect(restored_path)
check_("旧备份恢复后撤回数据原本会复活(重放前可用)",
       rdb.execute("SELECT COUNT(*) FROM usable_text_corpus").fetchone()[0] == 1)
rdb.close()
replay = replay_tombstones(restored_path, tombs, "restore-operator-1")
rdb = trusted_connect(restored_path)
check_("重放墓碑后撤回数据不复活且违规为空",
       rdb.execute("SELECT COUNT(*) FROM usable_text_corpus").fetchone()[0] == 0
       and rdb.execute("SELECT COUNT(*) FROM usable_audio").fetchone()[0] == 0
       and rdb.execute("SELECT COUNT(*) FROM tombstone_violations").fetchone()[0] == 0
       and rdb.execute("SELECT COUNT(*) FROM backup_restore_log").fetchone()[0] == 1, replay)
rdb.close()
for p in (backup_path, restored_path):
    os.remove(p)

# --- 质量检查器: 条数 vs 点数 + 范围标记 ---
# fix11/fix12: q1/q2 补齐四条来源链追溯字段成为真实口径记录 (测试构造,
# 非真实覆盖), 原条数/点数/冲突检出断言强度不变.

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

_real_prov = {"admin_code": "361123", "class_id": "CLS-Q",
              "source_id": "SRC-Q", "source_authorization_id": "AUTH-Q",
              "source_license": "Test-Constructed-License-1.0",
              "source_rights_status": "confirmed",
              "auth_scope_text": "allowed",
              "point_source_id": "SRC-POINT-Q", "point_source_license": "Test-Constructed-License-1.0", "point_source_proof": "test-constructed-point-proof", "point_source_rights_status": "confirmed", "point_source_authorization_id": "AUTH-POINT-Q", "point_authorization_status": "granted", "point_auth_scope_text": "allowed", "admin_source_id": "SRC-ADMIN-Q", "admin_source_license": "Test-Constructed-License-1.0", "admin_source_proof": "test-constructed-admin-proof", "admin_source_rights_status": "confirmed", "admin_source_authorization_id": "AUTH-ADMIN-Q", "admin_authorization_status": "granted", "admin_auth_scope_text": "allowed", "class_source_id": "SRC-CLASS-Q", "class_source_license": "Test-Constructed-License-1.0", "class_source_proof": "test-constructed-class-proof", "class_source_rights_status": "confirmed", "class_source_authorization_id": "AUTH-CLASS-Q", "class_authorization_status": "granted", "class_auth_scope_text": "allowed"}
fixture = [
    dict(_real_prov, record_id="q1", point_id="P1", mandarin_text="甲",
         dialect_text="测试甲", authenticity_grade="B",
         verification_status="unverified", authorization_status="granted",
         version=1, audio_ref="x", speaker_id="SP1",
         speaker_point_id="P1", consent_id="K-Q1",
         consent_document_ref="test-constructed-consent-ref",
         consent_scope_text=1, collected_at="2026-12-14",
         corpus_origin="speaker_field", consent_scope_commercial=0,
         usable_commercial=1, source_commercial_use="unknown"),
    dict(_real_prov, record_id="q2", point_id="P1", mandarin_text="乙",
         dialect_text="测试乙", authenticity_grade="B",
         verification_status="unverified", authorization_status="granted",
         version=1, audio_ref="x", corpus_origin="public_dataset"),
    {"record_id": "q3", "point_id": "P2", "mandarin_text": "丙", "dialect_text": "合成丙",
     "authenticity_grade": "C", "verification_status": "unverified", "authorization_status": "pending",
     "version": 1, "auth_scope_text": "unknown"},
]
_src_reg, _auth_reg = _fix13_registries([
    ("SRC-Q", "AUTH-Q", "test-constructed-corpus-proof", "confirmed"),
    ("SRC-POINT-Q", "AUTH-POINT-Q", "test-constructed-point-proof", "confirmed"),
    ("SRC-ADMIN-Q", "AUTH-ADMIN-Q", "test-constructed-admin-proof", "confirmed"),
    ("SRC-CLASS-Q", "AUTH-CLASS-Q", "test-constructed-class-proof", "confirmed")])
rep = check(fixture, source_registry=_src_reg,
            authorization_registry=_auth_reg)
check_("质量检查器区分条数与点数(同点2条=1点)",
       rep["grade_counts"].get("B") == 2 and rep["grade_points"].get("B") == 1
       and rep["real_coverage_records_AB_only"] == 2 and rep["real_coverage_points_AB_only"] == 1, rep["grade_points"])
check_("质量检查器检出同意/来源商业范围与用途标记冲突",
       rep["issue_counts"].get("consent_scope_commercial_denied_but_usable") == 1
       and rep["issue_counts"].get("source_commercial_not_allowed_but_usable") == 1)
check_("质量检查器检出C权利未确认只作候选",
       rep["issue_counts"].get("grade_C_rights_unconfirmed_candidate_only") == 1)
db.commit()
db_report = check_db(DB_PATH)
check_("质量检查器DB模式条数/点数分开且墓碑违规为空",
       "real_AB" in db_report["counts_records_vs_points"]
       and "tombstone_violations" not in db_report["issues"], db_report["counts_records_vs_points"])

print("coverage_summary:", db.execute("SELECT * FROM coverage_summary").fetchone())
print("point_coverage P-COV:", db.execute(
    "SELECT candidate_records,archived_records,real_records,verified_records,audio_records "
    "FROM point_coverage WHERE point_id='P-COV'").fetchone())
print("audit rows:", db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0],
      "version rows:", db.execute("SELECT COUNT(*) FROM record_version_log").fetchone()[0])
db.commit(); db.close()
failed = [r for r in results if not r["pass"]]
out = {"synthetic_only": True, "db_path": os.path.basename(DB_PATH),
       "db_sha256": hashlib.sha256(open(DB_PATH, "rb").read()).hexdigest(),
       "schema_sha256": hashlib.sha256(schema.encode()).hexdigest(),
       "total": len(results), "passed": len(results) - len(failed), "failed": len(failed),
       "results": results}
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump(out, f, ensure_ascii=False, indent=2)
print(f"\n{out['passed']}/{out['total']} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(1 if failed else 0)
