#!/usr/bin/env python3
"""S04 第二阶段 fix5: 单用途复审凭证整改反向测试.
真实 SQLite 文件库, 原始 SQL 直接执行数据库触发器 (非应用层判断).
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix5.py [db_path] [json_path]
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
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix5.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix5_results.json")
TODAY = datetime.date.today(); PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat(); NOW = TODAY.isoformat()
YESTERDAY = (TODAY - datetime.timedelta(days=1)).isoformat()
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
def actor(a="tester-1", basis="synthetic fix5 test"):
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
def pend(table, idcol, eid):
    return db.execute(f"SELECT pending_text,pending_audio,pending_commercial,pending_ai_training,"
                      f"pending_redistribution,review_status FROM {table} WHERE {idcol}=?", (eid,)).fetchone()
def pur_state(table, idcol, eid, pur):
    return db.execute(f"SELECT pending_{pur},pending_cycle_{pur},review_status_{pur} FROM {table} WHERE {idcol}=?",
                      (eid,)).fetchone()
def latest_queue(entity, eid, pur, cycle=None):
    if entity == "auth":
        q = "SELECT review_id,cycle_id,status FROM authorization_review_queue WHERE auth_id=? AND affected_scopes=?"
        params = [eid, pur]
    else:
        q = ("SELECT review_id,cycle_id,status FROM authorization_review_queue WHERE source_id=? "
             "AND auth_id IS NULL AND affected_scopes=?")
        params = [eid, pur]
    if cycle is not None:
        q += " AND cycle_id IS ?"; params.append(cycle)
    return db.execute(q + " ORDER BY rowid DESC LIMIT 1", params).fetchone()
def credential(entity, eid, pur, basis=None, approver="reviewer-2"):
    """插入逐用途凭证 + 以凭证同一批准人/时间/依据结案队列 (不清 pending)."""
    basis = basis or f"approval basis {entity} {eid} {pur} synthetic"
    if entity == "auth":
        cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM source_authorization WHERE auth_id=?", (eid,)).fetchone()
    else:
        cyc, sid = db.execute(f"SELECT pending_cycle_{pur},source_id FROM data_source WHERE source_id=?", (eid,)).fetchone()
    q = latest_queue(entity, eid, pur, cyc)
    actor(approver, basis)
    db.execute("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,"
               "cycle_id,purpose,approved_by,approved_at,basis) "
               "VALUES('RA-FIX5-'||lower(hex(randomblob(6))),?,?,?,?,?,?,?,?,?,?)",
               ("source_authorization" if entity == "auth" else "data_source", eid, sid,
                eid if entity == "auth" else None, q[0], cyc, pur, approver, NOW, basis))
    db.execute("UPDATE authorization_review_queue SET status='resolved',resolved_by=?,resolved_at=?,"
               "resolution_basis=? WHERE review_id=?", (approver, NOW, basis, q[0]))
    db.commit()
    return q, cyc, basis
def clear(entity, eid, pur, basis=None):
    actor("reviewer-2", basis or f"clear basis {entity} {eid} {pur} synthetic")
    table, idcol = ("source_authorization", "auth_id") if entity == "auth" else ("data_source", "source_id")
    db.execute(f"UPDATE {table} SET pending_{pur}=0 WHERE {idcol}=?", (eid,)); db.commit()
def approve_and_clear(entity, eid, pur):
    credential(entity, eid, pur); clear(entity, eid, pur)

# ===== A. source_authorization 五用途逐项只改单 scope =====
for pur in PURPOSES:
    sid, aid, rid = make("A" + pur[:3].upper())
    check_(f"auth[{pur}]变更前五用途可用", all(in_view(rid, x) for x in PURPOSES))
    # 先建立旧周期批准: scope->unknown, 凭证批准+结案+清 pending
    actor("rights-admin", f"auth {pur} scope to unknown synthetic")
    db.execute(f"UPDATE source_authorization SET scope_{pur}='unknown' WHERE auth_id=?", (aid,)); db.commit()
    old_q, old_cyc, _ = credential("auth", aid, pur, basis=f"old approval {pur} synthetic")
    clear("auth", aid, pur, basis=f"old clear {pur} synthetic")
    # 再次变更回 allowed: 新周期, 旧批准不得借用
    actor("rights-admin", f"auth {pur} scope restored synthetic")
    db.execute(f"UPDATE source_authorization SET scope_{pur}='allowed' WHERE auth_id=?", (aid,)); db.commit()
    st = pur_state("source_authorization", "auth_id", aid, pur)
    new_q = latest_queue("auth", aid, pur)
    # 注: commercial/training/export 视图派生自 usable_text_corpus, text pending 时
    # 派生视图随之退出是既有口径; 未误伤以逐用途 pending/状态未变为准。
    others_ok = all(pur_state("source_authorization", "auth_id", aid, x)[0] == 0
                    and pur_state("source_authorization", "auth_id", aid, x)[2] == "approved"
                    and (pur == "text" or in_view(rid, x)) for x in PURPOSES if x != pur)
    check_(f"auth[{pur}]只改scope_{pur}:仅该用途pending+新周期+逐用途pending_review,汇总pending_review,其他用途不误伤",
           st[0] == 1 and st[1] != old_cyc and st[2] == "pending_review"
           and pend("source_authorization", "auth_id", aid)[5] == "pending_review"
           and not in_view(rid, pur) and others_ok, st)
    actor("reviewer-2", f"approval basis auth {aid} {pur} synthetic")
    rejected(f"auth[{pur}]无本周期凭证直接resolved新队列被拒(旧批准不能结案)", lambda q=new_q: db.execute(
        "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
        "resolution_basis=? WHERE review_id=?", (NOW, f"approval basis auth {aid} {pur} synthetic", q[0])))
    rejected(f"auth[{pur}]借旧周期队列/周期伪造凭证被拒", lambda q=old_q, c=old_cyc: db.execute(
        "INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
        "purpose,approved_by,approved_at,basis) VALUES('RA-FAKE-OLD', 'source_authorization',?,?,?,?,?,?,'reviewer-2',?,?)",
        (aid, sid, aid, q[0], c, pur, NOW, f"approval basis auth {aid} {pur} synthetic")))
    rejected(f"auth[{pur}]新队列配旧cycle_id凭证被拒", lambda q=new_q, c=old_cyc: db.execute(
        "INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
        "purpose,approved_by,approved_at,basis) VALUES('RA-FAKE-MIX', 'source_authorization',?,?,?,?,?,?,'reviewer-2',?,?)",
        (aid, sid, aid, q[0], c, pur, NOW, f"approval basis auth {aid} {pur} synthetic")))
    actor("reviewer-2", f"clear basis auth {aid} {pur} synthetic")
    rejected(f"auth[{pur}]无本周期本用途批准直接清pending被拒", lambda: db.execute(
        f"UPDATE source_authorization SET pending_{pur}=0 WHERE auth_id=?", (aid,)))
    rejected(f"auth[{pur}]手动汇总review_status=approved不能替代凭证被拒", lambda: db.execute(
        "UPDATE source_authorization SET review_status='approved' WHERE auth_id=?", (aid,)))
    # 本周期凭证+结案; 同 basis 清 pending 被拒(批准与清pending同批), 独立 basis 才可清
    _, _, appr_basis = credential("auth", aid, pur)
    actor("reviewer-2", appr_basis)
    rejected(f"auth[{pur}]批准与清pending同批(同basis)被拒", lambda: db.execute(
        f"UPDATE source_authorization SET pending_{pur}=0 WHERE auth_id=?", (aid,)))
    clear("auth", aid, pur)
    check_(f"auth[{pur}]本周期凭证批准后仅该用途恢复,其他用途仍可用",
           in_view(rid, pur) and all(in_view(rid, x) for x in PURPOSES)
           and pend("source_authorization", "auth_id", aid)[:5] == (0, 0, 0, 0, 0))

# ===== B. data_source commercial_use / redistribution 单字段逐项 =====
for pur, field in [("commercial", "commercial_use"), ("redistribution", "redistribution")]:
    sid, aid, rid = make("B" + pur[:3].upper())
    actor("rights-admin", f"ds {field} to unknown synthetic")
    db.execute(f"UPDATE data_source SET {field}='unknown' WHERE source_id=?", (sid,)); db.commit()
    old_q, old_cyc, _ = credential("ds", sid, pur, basis=f"ds old approval {pur} synthetic")
    clear("ds", sid, pur, basis=f"ds old clear {pur} synthetic")
    actor("rights-admin", f"ds {field} restored synthetic")
    db.execute(f"UPDATE data_source SET {field}='allowed' WHERE source_id=?", (sid,)); db.commit()
    st = pur_state("data_source", "source_id", sid, pur)
    new_q = latest_queue("ds", sid, pur)
    others_ok = all(pur_state("data_source", "source_id", sid, x)[0] == 0 and in_view(rid, x)
                    for x in PURPOSES if x != pur)
    check_(f"ds[{pur}]只改{field}:仅该用途pending+新周期+逐用途pending_review,汇总pending_review,其他不误伤",
           st[0] == 1 and st[1] != old_cyc and st[2] == "pending_review"
           and pend("data_source", "source_id", sid)[5] == "pending_review"
           and not in_view(rid, pur) and others_ok, st)
    actor("reviewer-2", f"approval basis ds {sid} {pur} synthetic")
    rejected(f"ds[{pur}]无本周期凭证直接resolved被拒(旧批准不能结案)", lambda q=new_q: db.execute(
        "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
        "resolution_basis=? WHERE review_id=?", (NOW, f"approval basis ds {sid} {pur} synthetic", q[0])))
    rejected(f"ds[{pur}]借旧周期凭证被拒", lambda q=old_q, c=old_cyc: db.execute(
        "INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
        "purpose,approved_by,approved_at,basis) VALUES('RA-FAKE-DSOLD','data_source',?,?,NULL,?,?,?,'reviewer-2',?,?)",
        (sid, sid, q[0], c, pur, NOW, f"approval basis ds {sid} {pur} synthetic")))
    actor("reviewer-2", f"clear basis ds {sid} {pur} synthetic")
    rejected(f"ds[{pur}]无本周期本用途批准直接清pending被拒", lambda: db.execute(
        f"UPDATE data_source SET pending_{pur}=0 WHERE source_id=?", (sid,)))
    rejected(f"ds[{pur}]手动汇总approved不能替代凭证被拒", lambda: db.execute(
        "UPDATE data_source SET review_status='approved' WHERE source_id=?", (sid,)))
    _, _, appr_basis = credential("ds", sid, pur)
    actor("reviewer-2", appr_basis)
    rejected(f"ds[{pur}]批准与清pending同批(同basis)被拒", lambda: db.execute(
        f"UPDATE data_source SET pending_{pur}=0 WHERE source_id=?", (sid,)))
    clear("ds", sid, pur)
    check_(f"ds[{pur}]本周期凭证批准后仅该用途恢复", in_view(rid, pur)
           and all(in_view(rid, x) for x in PURPOSES)
           and pend("data_source", "source_id", sid)[:5] == (0, 0, 0, 0, 0))

# ===== C. data_source 其他来源权利字段逐项(全用途失效) =====
DS_FIELDS = [("license", "'Synthetic-2.0'"), ("authorization_proof", "'proof-replaced-synthetic'"),
             ("expires_at", f"'{FUTURE}'"), ("rights_status", "'needs_application'")]
for field, val in DS_FIELDS:
    sid, aid, rid = make("C" + field[:4].upper())
    actor("rights-admin", f"ds {field} changed synthetic")
    db.execute(f"UPDATE data_source SET {field}={val} WHERE source_id=?", (sid,)); db.commit()
    p = pend("data_source", "source_id", sid)
    check_(f"ds[{field}]变更五用途pending+汇总pending_review+逐用途pending_review",
           p == (1, 1, 1, 1, 1, "pending_review")
           and all(pur_state("data_source", "source_id", sid, x)[2] == "pending_review" for x in PURPOSES), p)
    q = latest_queue("ds", sid, "text")
    actor("reviewer-2", f"approval basis ds {sid} text synthetic")
    rejected(f"ds[{field}]无凭证直接resolved被拒", lambda q=q: db.execute(
        "UPDATE authorization_review_queue SET status='resolved',resolved_by='reviewer-2',resolved_at=?,"
        "resolution_basis=? WHERE review_id=?", (NOW, f"approval basis ds {sid} text synthetic", q[0])))
    actor("reviewer-2", f"clear basis ds {sid} text synthetic")
    rejected(f"ds[{field}]无批准直接清pending被拒", lambda: db.execute(
        "UPDATE data_source SET pending_text=0 WHERE source_id=?", (sid,)))
    approve_and_clear("ds", sid, "text")
    check_(f"ds[{field}]仅text凭证批准后清pending,其余四用途仍pending不错误恢复",
           pend("data_source", "source_id", sid)[:5] == (0, 1, 1, 1, 1))
# ds revoked_at/rights_status=revoked 终局
sid, aid, rid = make("CREV")
actor("rights-admin", "ds revoked synthetic")
db.execute("UPDATE data_source SET rights_status='revoked',revoked_at=? WHERE source_id=?", (NOW, sid)); db.commit()
check_("ds[revoked]撤销后五pending且退出可用集",
       pend("data_source", "source_id", sid)[:5] == (1, 1, 1, 1, 1) and not in_view(rid, "text"))
rejected("ds[revoked]撤销不可逆", lambda: db.execute(
    "UPDATE data_source SET rights_status='confirmed',revoked_at=NULL WHERE source_id=?", (sid,)))

# ===== D. 未受影响用途旧队列/凭证不被单用途变更失效(逐用途周期核心) =====
sid, aid, rid = make("DKEEP")
actor("rights-admin", "auth text scope unknown synthetic")
db.execute("UPDATE source_authorization SET scope_text='unknown' WHERE auth_id=?", (aid,)); db.commit()
text_cyc = pur_state("source_authorization", "auth_id", aid, "text")[1]
actor("rights-admin", "auth commercial scope unknown synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
check_("单用途变更不推进其他用途周期(text周期不变,commercial新周期)",
       pur_state("source_authorization", "auth_id", aid, "text")[1] == text_cyc
       and pur_state("source_authorization", "auth_id", aid, "commercial")[1] != text_cyc
       and pend("source_authorization", "auth_id", aid)[:5] == (1, 0, 1, 0, 0))
actor("rights-admin", "auth text scope restored synthetic")
db.execute("UPDATE source_authorization SET scope_text='allowed' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "text")
check_("text新周期批准恢复,commercial仍pending退出(不错误恢复)",
       in_view(rid, "text") and not in_view(rid, "commercial")
       and pend("source_authorization", "auth_id", aid)[:5] == (0, 0, 1, 0, 0))
actor("rights-admin", "auth commercial scope restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "commercial")
check_("commercial随后批准恢复,五用途可用", all(in_view(rid, x) for x in PURPOSES))

# ===== E. 直接 SQL 篡改/伪造 =====
sid, aid, rid = make("EFORGE")
actor("rights-admin", "auth commercial unknown synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
q = latest_queue("auth", aid, "commercial"); cyc = q[1]
actor("reviewer-2", "approval basis forge synthetic")
base = ("INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
        "purpose,approved_by,approved_at,basis) VALUES(?,'source_authorization',?,?,?,?,?,?,?,?,?)")
rejected("伪造批准人(与session actor不一致)被拒", lambda: db.execute(base,
    ("RA-F1", aid, sid, aid, q[0], cyc, "commercial", "fake-reviewer", NOW, "approval basis forge synthetic")))
rejected("伪造批准时间(非当日)被拒", lambda: db.execute(base,
    ("RA-F2", aid, sid, aid, q[0], cyc, "commercial", "reviewer-2", YESTERDAY, "approval basis forge synthetic")))
rejected("伪造批准依据(与session basis不一致)被拒", lambda: db.execute(base,
    ("RA-F3", aid, sid, aid, q[0], cyc, "commercial", "reviewer-2", NOW, "fake basis")))
rejected("凭证用途与队列不一致被拒", lambda: db.execute(base,
    ("RA-F4", aid, sid, aid, q[0], cyc, "text", "reviewer-2", NOW, "approval basis forge synthetic")))
rejected("凭证实体与队列不一致被拒", lambda: db.execute(base,
    ("RA-F5", "AUTH-OTHER", sid, "AUTH-OTHER", q[0], cyc, "commercial", "reviewer-2", NOW, "approval basis forge synthetic")))
rejected("权利变更人自批(同批权利+批准)被拒", lambda: (
    db.execute("UPDATE session_context SET actor='rights-admin',basis='self approval synthetic' WHERE id=1"),
    db.execute(base, ("RA-F6", aid, sid, aid, q[0], cyc, "commercial", "rights-admin", NOW, "self approval synthetic"))))
actor("reviewer-2", "auth commercial unknown synthetic")  # 与权利变更同 basis
rejected("批准依据与权利变更依据相同(同批)被拒", lambda: db.execute(base,
    ("RA-F7", aid, sid, aid, q[0], cyc, "commercial", "reviewer-2", NOW, "auth commercial unknown synthetic")))
actor("rights-admin", "auth commercial restored synthetic")
rejected("同一语句权利变更+汇总批准被拒", lambda: db.execute(
    "UPDATE source_authorization SET scope_commercial='allowed',review_status='approved' WHERE auth_id=?", (aid,)))
rejected("同一语句批准+清pending被拒", lambda: db.execute(
    "UPDATE source_authorization SET review_status='approved',pending_commercial=0 WHERE auth_id=?", (aid,)))
rejected("直接改队列cycle_id被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET cycle_id='RC-fake' WHERE review_id=?", (q[0],)))
rejected("直接改队列affected_scopes被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET affected_scopes='text' WHERE review_id=?", (q[0],)))
rejected("直接改队列created_by被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET created_by='fake' WHERE review_id=?", (q[0],)))
rejected("重复插入同周期同用途队列行被拒", lambda: db.execute(
    "INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
    "VALUES('RQ-DUP',?,?,'dup synthetic','commercial',?)", (sid, aid, cyc)))
rejected("插入旧/伪周期队列行被拒", lambda: db.execute(
    "INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
    "VALUES('RQ-OLDCYC',?,?,'old synthetic','commercial','RC-old')", (sid, aid)))
rejected("插入未pending用途队列行被拒", lambda: db.execute(
    "INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
    "VALUES('RQ-NOPEND',?,?,'x synthetic','text',?)", (sid, aid, cyc)))
# 正规批准后篡改终局
actor("rights-admin", "auth commercial restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
q2, cyc2, basis2 = credential("auth", aid, "commercial")
actor("reviewer-2", "tamper synthetic")
rejected("直接改已resolved队列结案人被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET resolved_by='fake' WHERE review_id=?", (q2[0],)))
rejected("直接改已resolved队列状态被拒", lambda: db.execute(
    "UPDATE authorization_review_queue SET status='pending' WHERE review_id=?", (q2[0],)))
rejected("删除队列行被拒", lambda: db.execute(
    "DELETE FROM authorization_review_queue WHERE review_id=?", (q2[0],)))
cred_id = db.execute("SELECT approval_id FROM review_approval WHERE queue_id=?", (q2[0],)).fetchone()[0]
rejected("修改审批凭证被拒", lambda: db.execute(
    "UPDATE review_approval SET approved_by='fake' WHERE approval_id=?", (cred_id,)))
rejected("删除审批凭证被拒", lambda: db.execute(
    "DELETE FROM review_approval WHERE approval_id=?", (cred_id,)))
actor("reviewer-2", basis2)
rejected("同队列重复凭证被拒", lambda: db.execute(base,
    ("RA-DUP", aid, sid, aid, q2[0], cyc2, "commercial", "reviewer-2", NOW, basis2)))
clear("auth", aid, "commercial")
check_("篡改尝试后正规流程仍恢复商业", in_view(rid, "commercial"))
actor("data-admin", "synthetic fixture")
rejected("插入授权时伪造逐用途approved被拒", lambda: db.execute(
    "INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,review_status,"
    "review_status_commercial) VALUES('AUTH-FAKE',?,'Synthetic-1.0','proof-fake','allowed','approved','approved')", (sid,)))
rejected("插入授权时伪造逐用途周期被拒", lambda: db.execute(
    "INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,review_status,"
    "pending_cycle_text) VALUES('AUTH-FAKE2',?,'Synthetic-1.0','proof-fake','allowed','approved','RC-fake')", (sid,)))

# ===== F. 多用途同时变更 / 拒绝后重新复审 / 双层 / 批准不等于授权 =====
sid, aid, rid = make("FMULTI")
actor("rights-admin", "auth text+commercial unknown synthetic")
db.execute("UPDATE source_authorization SET scope_text='unknown',scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
check_("多用途同时变更仅受影响两用途pending退出(ai_training逐用途状态未误伤)",
       pend("source_authorization", "auth_id", aid)[:5] == (1, 0, 1, 0, 0)
       and not in_view(rid, "text")
       and pur_state("source_authorization", "auth_id", aid, "ai_training")[2] == "approved")
actor("rights-admin", "auth text+commercial restored synthetic")
db.execute("UPDATE source_authorization SET scope_text='allowed',scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "text")
check_("多用途变更仅批准text时commercial仍退出", in_view(rid, "text") and not in_view(rid, "commercial"))
approve_and_clear("auth", aid, "commercial")
check_("多用途变更commercial批准后恢复", in_view(rid, "commercial"))

sid, aid, rid = make("FREJ")
actor("rights-admin", "auth commercial unknown synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
q = latest_queue("auth", aid, "commercial")
actor("reviewer-1", "re-review rejected synthetic")
db.execute("UPDATE authorization_review_queue SET status='rejected',resolved_by='reviewer-1',resolved_at=?,"
           "resolution_basis='re-review rejected synthetic' WHERE review_id=?", (NOW, q[0])); db.commit()
actor("reviewer-2", "clear basis rejected synthetic")
rejected("队列拒绝后清pending被拒", lambda: db.execute(
    "UPDATE source_authorization SET pending_commercial=0 WHERE auth_id=?", (aid,)))
actor("reviewer-2", "approval basis rejected queue synthetic")
rejected("对已拒绝队列行发凭证被拒", lambda: db.execute(
    "INSERT INTO review_approval(approval_id,entity_type,entity_id,source_id,auth_id,queue_id,cycle_id,"
    "purpose,approved_by,approved_at,basis) VALUES('RA-REJQ','source_authorization',?,?,?,?,?,'commercial',"
    "'reviewer-2',?,'approval basis rejected queue synthetic')", (aid, sid, aid, q[0], q[1], NOW)))
actor("queue-admin", "re-review queue synthetic")
cyc = pur_state("source_authorization", "auth_id", aid, "commercial")[1]
db.execute("INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id) "
           "VALUES('RQ-REJ-NEW',?,?,'re-review after rejection synthetic','commercial',?)", (sid, aid, cyc)); db.commit()
actor("rights-admin", "auth commercial restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "commercial")
check_("拒绝后重新复审(新周期新队列+凭证)恢复", in_view(rid, "commercial"))

sid, aid, rid = make("FDUAL")
actor("rights-admin", "dual commercial unknown synthetic")
db.execute("UPDATE data_source SET commercial_use='unknown' WHERE source_id=?", (sid,))
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id=?", (aid,)); db.commit()
actor("rights-admin", "dual commercial restored synthetic")
db.execute("UPDATE data_source SET commercial_use='allowed' WHERE source_id=?", (sid,))
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "commercial")
check_("双层pending仅批准auth层仍不进商业集", not in_view(rid, "commercial"))
approve_and_clear("ds", sid, "commercial")
check_("双层pending两层都批准后恢复商业", in_view(rid, "commercial"))

sid, aid, rid = make("FFORB")
actor("rights-admin", "auth commercial forbidden synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='forbidden' WHERE auth_id=?", (aid,)); db.commit()
approve_and_clear("auth", aid, "commercial")
check_("凭证批准后真实范围forbidden仍不进商业集,文字可用",
       not in_view(rid, "commercial") and in_view(rid, "text")
       and pend("source_authorization", "auth_id", aid)[:5] == (0, 0, 0, 0, 0))
check_("凭证入审计", db.execute(
    "SELECT COUNT(*) FROM audit_log WHERE entity_type='review_approval' AND action='review_approved'").fetchone()[0] >= 20)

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
