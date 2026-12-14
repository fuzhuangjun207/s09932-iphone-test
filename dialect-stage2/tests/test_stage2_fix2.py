#!/usr/bin/env python3
"""S04 第二阶段第二轮补充整改反向测试: 真实 SQLite 文件库, 原始 SQL.
全部合成数据, 非真实方言语料 (真实方言数据仍为 0), 不采集不训练.
用法: python3 tests/test_stage2_fix2.py [db_path] [json_path]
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
from dialect_quality_check import check_db
from replay_tombstones import export_tombstones, replay_tombstones

DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_fix2.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_fix2_results.json")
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
def actor(a="tester-1", basis="synthetic fix2 test"):
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (a, basis)); db.commit()
def ids(view, col="record_id"): return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}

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
def source(sid, commercial="allowed", redist="allowed"):
    db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
               "authorization_proof,rights_status) VALUES(?,?,?,?,?,?,?,?)",
               (sid,"合成-"+sid,"public_dataset","Synthetic-1.0",commercial,redist,"proof-"+sid,"confirmed"))
def auth(aid, sid, **kw):
    sc = dict(text="allowed",audio="allowed",commercial="allowed",ai="allowed",redist="allowed"); sc.update(kw)
    db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,scope_audio,"
               "scope_commercial,scope_ai_training,scope_redistribution,status,review_status,valid_from,valid_to,"
               "granted_by,basis) VALUES(?,?,?,?,?,?,?,?,?,?,'approved',?,?,?,?)",
               (aid,sid,"Synthetic-1.0","proof-"+aid,sc["text"],sc["audio"],sc["commercial"],sc["ai"],
                sc["redist"],"granted",PAST,FUTURE,"synthetic-grantor","synthetic"))
def speaker(sp, consents):
    db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES(?,'P1','45-59')",(sp,))
    for cid, scopes in consents:
        db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,"
                   "scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES(?,?,?,?,?,?,?,?,?)",
                   (cid,sp,NOW,*scopes,"synthetic-doc-"+cid))
def rec(rid, grade="B", status="granted", speaker_id=None, consent=None, source_id="S1", auth_id="AUTH1"):
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
               "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
               "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (rid,"word","P1","合成词-"+rid,"合成表达-"+rid,
                "speaker_field" if speaker_id else "public_dataset",
                speaker_id,consent,source_id,auth_id,grade,status,NOW,NOW))
def audio(aid, rid, sp, consent):
    db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id)"
               " VALUES(?,?,?,?,?,'pass',?)",(aid,rid,sp,"synthetic://"+aid,"0"*64,consent))

source("S1"); auth("AUTH1","S1")
source("S2"); auth("AUTH2A","S2"); auth("AUTH2B","S2",commercial="forbidden",redist="forbidden")
speaker("SP1",[("K1-TEXT",(1,0,0,0,0)),("K1-ALL",(1,1,1,1,1))])
speaker("SP2",[("K2-ALL",(1,1,1,1,1))])
db.commit()

# ---- P0-02 精确绑定 ----
rec("R-OK",speaker_id="SP1",consent="K1-ALL"); db.commit()
check_("精确绑定B进全部用途集", all("R-OK" in ids(v) for v in
    ("usable_text_corpus","usable_commercial_corpus","usable_training_corpus","usable_export_corpus")))
rejected("consent_id为空的发音人语料入库被拒(不借用同发音人其他同意)",
         lambda: rec("R-NOCONSENT",speaker_id="SP1",consent=None))
rejected("source_authorization_id为空的受授权来源B入库被拒(不借用同来源其他授权)",
         lambda: rec("R-NOAUTH",auth_id=None))
rejected("错误发音人同意记录绑定被拒", lambda: rec("R-WRONGK",speaker_id="SP1",consent="K2-ALL"))
rejected("错误来源授权记录绑定被拒", lambda: rec("R-WRONGA",source_id="S1",auth_id="AUTH2A"))
# 同一发音人多份同意不得借用: 绑 text-only 同意, 不得因另有 all 同意进商业/音频
rec("R-TEXTONLY",speaker_id="SP1",consent="K1-TEXT"); db.commit()
check_("同发音人多份同意不互相借用(绑text-only不进商业集)",
       "R-TEXTONLY" in ids("usable_text_corpus") and "R-TEXTONLY" not in ids("usable_commercial_corpus"))
rejected("绑text-only同意登记音频被拒(不借用all同意的录音范围)",
         lambda: audio("AU-BORROW","R-TEXTONLY","SP1","K1-ALL"))
# 同一来源多份授权不得借用: 绑 commercial forbidden 的 AUTH2B
rec("R-AUTH2B",source_id="S2",auth_id="AUTH2B"); db.commit()
check_("同来源多份授权不互相借用(绑forbidden授权不进商业/导出集)",
       "R-AUTH2B" in ids("usable_text_corpus") and "R-AUTH2B" not in ids("usable_commercial_corpus")
       and "R-AUTH2B" not in ids("usable_export_corpus"))
# UPDATE 改绑定重新校验
rejected("UPDATE consent_id为空被拒", lambda: db.execute(
    "UPDATE corpus_record SET consent_id=NULL,version=version+1 WHERE record_id='R-OK'"))
rejected("UPDATE speaker_id与consent不匹配被拒", lambda: db.execute(
    "UPDATE corpus_record SET speaker_id='SP2',version=version+1 WHERE record_id='R-OK'"))
rejected("UPDATE source_authorization_id为空(granted)被拒", lambda: db.execute(
    "UPDATE corpus_record SET source_authorization_id=NULL,version=version+1 WHERE record_id='R-OK'"))
rejected("UPDATE source_id与授权不匹配被拒", lambda: db.execute(
    "UPDATE corpus_record SET source_id='S2',version=version+1 WHERE record_id='R-OK'"))
db.execute("UPDATE corpus_record SET consent_id='K1-TEXT',version=version+1 WHERE record_id='R-OK'"); db.commit()
check_("UPDATE改绑同发音人另一同意后按新同意范围(退出商业集)",
       "R-OK" in ids("usable_text_corpus") and "R-OK" not in ids("usable_commercial_corpus"))
db.execute("UPDATE corpus_record SET consent_id='K1-ALL',version=version+1 WHERE record_id='R-OK'"); db.commit()
# 公开数据显式类型: 无发音人须 public_dataset, 不得伪装 speaker_field
rejected("无发音人伪装speaker_field被拒", lambda: db.execute(
    "INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
    "source_id,source_authorization_id,authenticity_grade,authorization_status,created_at,updated_at) "
    "VALUES('R-FAKE','word','P1','合成','合成','speaker_field','S1','AUTH1','B','granted',?,?)",(NOW,NOW)))
rec("R-PUBLIC"); db.commit()
check_("公开数据显式public_dataset+精确授权绑定可用", "R-PUBLIC" in ids("usable_text_corpus"))

# ---- P0-01 来源权利变更分用途失效 ----
actor("rights-admin","license terms changed synthetic")
db.execute("UPDATE data_source SET license='Synthetic-2.0' WHERE source_id='S1'"); db.commit()
check_("来源许可变更后复审前全部用途立即退出(不沿用旧confirmed)",
       all("R-OK" not in ids(v) for v in ("usable_text_corpus","usable_commercial_corpus",
           "usable_training_corpus","usable_export_corpus"))
       and db.execute("SELECT pending_text+pending_commercial FROM data_source WHERE source_id='S1'").fetchone()[0]==2)
check_("权利变更入复审队列且标注受影响范围", db.execute(
    "SELECT COUNT(*) FROM authorization_review_queue WHERE source_id='S1' AND auth_id IS NULL "
    "AND status='pending' AND affected_scopes LIKE '%text%'").fetchone()[0]>=1)
rejected("权利变更与复审批准同批清除pending被拒", lambda: db.execute(
    "UPDATE data_source SET license='Synthetic-3.0',pending_text=0 WHERE source_id='S1'"))
actor("reviewer-1","re-review rejected synthetic")
db.execute("UPDATE authorization_review_queue SET status='rejected',resolved_by='reviewer-1',"
           "resolved_at=?,resolution_basis='re-review rejected synthetic' WHERE source_id='S1' AND auth_id IS NULL AND status='pending'",(NOW,)); db.commit()
check_("复审拒绝后不恢复", "R-OK" not in ids("usable_text_corpus"))
approve_source("S1", ["text"])
db.execute("UPDATE data_source SET pending_text=0 WHERE source_id='S1'"); db.commit()
check_("复审批准只恢复获批范围(文字恢复,商业仍退出)",
       "R-OK" in ids("usable_text_corpus") and "R-OK" not in ids("usable_commercial_corpus"))
approve_source("S1", ["audio","commercial","ai_training","redistribution"])
db.execute("UPDATE data_source SET pending_audio=0,pending_commercial=0,pending_ai_training=0,"
           "pending_redistribution=0 WHERE source_id='S1'"); db.commit()
check_("其余范围批准后全部恢复", all("R-OK" in ids(v) for v in
    ("usable_commercial_corpus","usable_training_corpus","usable_export_corpus")))
check_("复审批准入审计(操作者/依据)", db.execute(
    "SELECT COUNT(*) FROM audit_log WHERE entity_type='data_source' AND entity_id='S1' "
    "AND action='rights_rereview_approved' AND actor='reviewer-2'").fetchone()[0]>=1)
# 仅商业字段变更不撤销无关用途
actor("rights-admin","commercial terms changed synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='unknown' WHERE auth_id='AUTH1'"); db.commit()
check_("授权商业范围变更只退出商业集,文字/训练/导出不受影响",
       "R-OK" in ids("usable_text_corpus") and "R-OK" not in ids("usable_commercial_corpus")
       and "R-OK" in ids("usable_training_corpus") and "R-OK" in ids("usable_export_corpus"))
approve_auth("AUTH1", ["commercial"])
db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'"); db.commit()
check_("商业复审批准后仍因scope=unknown不进商业集(批准不等于授权)",
       "R-OK" not in ids("usable_commercial_corpus"))
actor("rights-admin","commercial restored synthetic")
db.execute("UPDATE source_authorization SET scope_commercial='allowed' WHERE auth_id='AUTH1'"); db.commit()
check_("商业范围再次变更复审前仍退出", "R-OK" not in ids("usable_commercial_corpus"))
approve_auth("AUTH1", ["commercial"])
db.execute("UPDATE source_authorization SET pending_commercial=0 WHERE auth_id='AUTH1'"); db.commit()
check_("商业复审批准后恢复", "R-OK" in ids("usable_commercial_corpus"))
actor()

# ---- P1-03 speaker 墓碑传播 (主库直接建墓碑) ----
speaker("SP-TOMB",[("K-TOMB",(1,1,1,1,1))]); db.commit()
rec("R-TOMB-1",speaker_id="SP-TOMB",consent="K-TOMB")
rec("R-TOMB-2",speaker_id="SP-TOMB",consent="K-TOMB"); db.commit()
audio("AU-TOMB","R-TOMB-1","SP-TOMB","K-TOMB"); db.commit()
check_("墓碑前语料/音频可用", "R-TOMB-1" in ids("usable_text_corpus")
       and "AU-TOMB" in ids("usable_audio","audio_id"))
actor("data-admin","speaker deletion request synthetic")
db.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) "
           "VALUES('DEL-SP-TOMB','speaker','SP-TOMB','legal_request',?,'pending')",(NOW,)); db.commit()
check_("speaker墓碑后关联语料/音频立即退出全部用途集(视图层)",
       all(r not in ids(v) for r in ("R-TOMB-1","R-TOMB-2") for v in
           ("usable_text_corpus","usable_commercial_corpus","usable_training_corpus","usable_export_corpus"))
       and "AU-TOMB" not in ids("usable_audio","audio_id"))
check_("tombstone_violations检出发音人墓碑仍有未传播关联数据", db.execute(
    "SELECT COUNT(*) FROM tombstone_violations WHERE entity_type='speaker' AND entity_id='SP-TOMB'").fetchone()[0]==1)
rejected("已墓碑发音人重新插入复活被拒", lambda: db.execute(
    "INSERT INTO speaker(speaker_id,point_id) VALUES('SP-TOMB','P1')"))
rejected("已墓碑发音人新同意复活被拒", lambda: db.execute(
    "INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,document_ref) "
    "VALUES('K-TOMB-2','SP-TOMB',?,1,'synthetic-doc')",(NOW,)))
rejected("已墓碑发音人新语料复活被拒", lambda: rec("R-TOMB-3",speaker_id="SP-TOMB",consent="K-TOMB"))
rejected("换绑到已墓碑发音人复活被拒", lambda: db.execute(
    "UPDATE corpus_record SET speaker_id='SP-TOMB',consent_id='K-TOMB',version=version+1 WHERE record_id='R-PUBLIC'"))
actor()

# ---- 旧备份恢复: speaker 墓碑重放 (真实关联: 1发音人+2语料+1音频) ----
backup_path, restored_path = DB_PATH+".backup", DB_PATH+".restored"
for pth in (backup_path, restored_path):
    if os.path.exists(pth): os.remove(pth)
_operator_init(backup_path)
bdb = trusted_connect(backup_path)
bdb.execute("UPDATE session_context SET actor='tester-1',basis='synthetic backup' WHERE id=1")
bdb.execute("INSERT INTO admin_division(code,name,level,data_version) VALUES('361123','玉山县','county','synthetic')")
bdb.execute("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity) VALUES('P1','361123','合成点','township')")
bdb.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,"
            "authorization_proof,rights_status) VALUES('S1','合成','field_collection','Synthetic','allowed','allowed','proof','confirmed')")
bdb.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,scope_audio,"
            "scope_commercial,scope_ai_training,scope_redistribution,review_status,valid_from,valid_to) "
            "VALUES('AUTH1','S1','Synthetic','proof','allowed','allowed','allowed','allowed','allowed','approved',?,?)",(PAST,FUTURE))
bdb.execute("INSERT INTO speaker(speaker_id,point_id) VALUES('SP1','P1')")
bdb.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,"
            "scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1',?,1,1,1,1,1,'doc')",(NOW,))
for rid in ("RB1","RB2"):
    bdb.execute("INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,corpus_origin,"
                "speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,"
                "created_at,updated_at) VALUES(?,'word','P1','合成','合成表达','speaker_field','SP1','K1','S1','AUTH1',"
                "'B','granted',?,?)",(rid,NOW,NOW))
bdb.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id) "
            "VALUES('AUB1','RB1','SP1','synthetic://b',?,'pass','K1')",("0"*64,))
bdb.commit()
check_("备份时2语料+1音频可用", bdb.execute("SELECT COUNT(*) FROM usable_text_corpus").fetchone()[0]==2
       and bdb.execute("SELECT COUNT(*) FROM usable_audio").fetchone()[0]==1)
shutil.copyfile(backup_path, restored_path)
bdb.execute("UPDATE session_context SET actor='data-admin-1',basis='speaker deletion after backup' WHERE id=1")
bdb.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) "
            "VALUES('DEL-SP1','speaker','SP1','legal_request',?,'pending')",(NOW,))
bdb.commit(); bdb.close()
tombs = export_tombstones(backup_path)
check_("墓碑导出含speaker实体", any(t["entity_type"]=="speaker" and t["entity_id"]=="SP1" for t in tombs), tombs)
replay = replay_tombstones(restored_path, tombs, "restore-operator-1")
rdb = trusted_connect(restored_path)
usable = {v: rdb.execute(f"SELECT COUNT(*) FROM {v}").fetchone()[0] for v in
          ("usable_text_corpus","usable_commercial_corpus","usable_training_corpus",
           "usable_export_corpus","usable_audio","verified_corpus")}
check_("speaker墓碑重放后文字/商业/训练/导出/音频全部退出", all(v==0 for v in usable.values()), usable)
check_("重放后tombstone_violations为0且关联实体墓碑齐全",
       rdb.execute("SELECT COUNT(*) FROM tombstone_violations").fetchone()[0]==0
       and rdb.execute("SELECT COUNT(DISTINCT entity_type||entity_id) FROM data_deletion_log").fetchone()[0]>=5, replay)
check_("重放后同意撤回/语料撤回/音频待删状态落库",
       rdb.execute("SELECT withdrawn_at IS NOT NULL FROM consent_record WHERE consent_id='K1'").fetchone()[0]==1
       and rdb.execute("SELECT COUNT(*) FROM corpus_record WHERE withdrawn=1").fetchone()[0]==2
       and rdb.execute("SELECT deletion_status FROM audio_file WHERE audio_id='AUB1'").fetchone()[0]
           =="withdrawal_pending_delete")
rep = check_db(restored_path)
check_("质量检查器重放后0复活数据", "tombstone_violations" not in rep["issues"]
       and "exact_binding_violations" not in rep["issues"], rep["issues"])
rdb.close()
for pth in (backup_path, restored_path): os.remove(pth)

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
