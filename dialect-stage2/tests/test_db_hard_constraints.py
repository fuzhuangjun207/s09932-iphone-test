#!/usr/bin/env python3
"""SQLite 硬约束证据测试: 直接建文件库, 不经 Python 质量检查器.
全部合成数据, 非真实方言语料. 用法: python3 tests/test_db_hard_constraints.py [db_path] [json_path]
"""
import sqlite3, sys, os, json, hashlib
ROOT = os.path.join(os.path.dirname(__file__), "..")

# fix8: 建库走运维初始化服务 (Unix socket + SO_PEERCRED peer UID 校验)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _operator_init import operator_init as _operator_init_impl
def _operator_init(path):
    _operator_init_impl(ROOT, path)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from trusted_connection import connect as trusted_connect
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "evidence", "stage2_hard_constraints.sqlite")
JSON_PATH = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "evidence", "stage2_hard_constraints_results.json")
if os.path.exists(DB_PATH): os.remove(DB_PATH)
schema = open(os.path.join(ROOT, "schema.sql"), encoding="utf-8").read()
_operator_init(DB_PATH)
db = trusted_connect(DB_PATH)
results = []
def check(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond), "detail": str(detail)})
    print(("PASS" if cond else "FAIL"), name, detail)
def rejected(name, fn):
    try:
        fn(); db.commit(); check(name, False, "insert/update unexpectedly accepted")
    except sqlite3.Error as e:
        db.rollback(); check(name, True, f"sqlite3.{type(e).__name__}: {e}")

db.executemany("INSERT INTO admin_division(code,name,parent_code,level,data_version) VALUES(?,?,?,?,?)", [
    ("CN","中国",None,"country","synthetic"),("36","江西省","CN","province","synthetic"),
    ("3611","上饶市","36","prefecture","synthetic"),("361123","玉山县","3611","county","synthetic")])
db.executemany("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity,survey_status) VALUES(?,?,?,?,?)", [
    ("P1","361123","合成点甲","township","planned"),("P2","361123","合成点乙","village","planned")])
db.execute("UPDATE session_context SET actor='tester',basis='synthetic test' WHERE id=1")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,authorization_proof,rights_status) VALUES('S1','合成授权来源','field_collection','Synthetic-License','allowed','allowed','synthetic-proof','confirmed')")
db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,review_status) VALUES('AUTH-S1','S1','Synthetic-License','synthetic-proof','allowed','allowed','allowed','allowed','allowed','approved')")
db.execute("INSERT INTO data_source(source_id,name,source_type,authorization_proof) VALUES('S-NOPROOF','合成仅证明来源','public_dataset','proof-only')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP1','P1','45-59')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP2','P1','30-44')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES('K1','SP1','2026-12-14',1,1,1,1,1,'synthetic-doc')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES('K2','SP2','2026-12-14',1,1,1,1,1,'synthetic-doc')")
db.commit()
def rec(rid, grade, verif, auth, point="P1", speaker="SP1", source="S1", m=None):
    db.execute("""INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,
      corpus_origin,speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,verification_status,created_at,updated_at)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (rid,"word",point,m or rid,"合成表达-"+rid,("speaker_field" if speaker else "public_dataset"),speaker,("K1" if speaker=="SP1" else "K2" if speaker=="SP2" else None),source,("AUTH-S1" if source=="S1" else None),grade,auth,verif,"2026-12-14","2026-12-14"))

# A-E 插入/授权/核验
rejected("A直接插入伪造被拒", lambda: rec("BAD-A-DIRECT","A","locally_verified","granted"))
rec("R-A","C","unverified","granted"); db.commit()
rejected("C无核验记录升级A被拒", lambda: db.execute(
    "UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',version=version+1 WHERE record_id='R-A'"))
db.execute("INSERT INTO verification_record VALUES('V1','R-A','local_user','VERIFIER-1','correct','synthetic','2026-12-14')")
db.execute("UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',version=version+1 WHERE record_id='R-A'"); db.commit()
check("C+correct核验+授权升级A成功", db.execute("SELECT authenticity_grade FROM corpus_record WHERE record_id='R-A'").fetchone()[0]=="A")
rec("R-A2","C","unverified","granted", m="同点第二条")
db.execute("INSERT INTO verification_record VALUES('V2','R-A2','local_user','VERIFIER-1','correct','synthetic','2026-12-14')")
db.execute("UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',version=version+1 WHERE record_id='R-A2'"); db.commit()
rejected("B仅证明无授权记录被拒", lambda: rec("BAD-B","B","unverified","granted",source="S-NOPROOF"))
rec("R-B","B","unverified","granted",point="P2"); db.commit()
rec("R-C-GRANTED","C","unverified","granted",point="P2"); db.commit()
rec("R-C-PENDING","C","unverified","pending",point="P2"); db.commit()
rec("R-C-MISSING","C","unverified","missing",point="P2"); db.commit()
rejected("C无来源被拒", lambda: rec("BAD-C","C","unverified","granted",source=None))
rec("R-C-NOAUTH-PROMOTE","C","unverified","pending",point="P2"); db.commit()
db.execute("INSERT INTO verification_record VALUES('V3','R-C-NOAUTH-PROMOTE','local_user','VERIFIER-1','correct','synthetic','2026-12-14')"); db.commit()
rejected("A升级无授权(granted)被拒", lambda: db.execute(
    "UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',version=version+1 WHERE record_id='R-C-NOAUTH-PROMOTE'"))
db.execute("UPDATE corpus_record SET withdrawn=1,authorization_status='withdrawn',version=version+1 WHERE record_id='R-C-NOAUTH-PROMOTE'"); db.commit()
rec("R-D","D","unverified","pending",speaker=None,source=None,point=None); db.commit()
rec("R-E","E","unverified","not_applicable_legacy",speaker=None,source=None,point=None); db.commit()
rejected("D改级冒充A被拒", lambda: db.execute(
    "UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',authorization_status='granted',point_id='P1',source_id='S1',version=version+1 WHERE record_id='R-D'"))
rejected("E改级冒充B被拒", lambda: db.execute(
    "UPDATE corpus_record SET authenticity_grade='B',authorization_status='granted',point_id='P1',source_id='S1',version=version+1 WHERE record_id='R-E'"))
usable = {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")}
check("可用集=授权A/B/C,未授权C与D/E排除", usable=={"R-A","R-A2","R-B","R-C-GRANTED"}, sorted(usable))
check("已验证集只有A", {r[0] for r in db.execute("SELECT record_id FROM verified_corpus")}=={"R-A","R-A2"})
# 音频 + DISTINCT 覆盖 (P1 两条 A 只算 1 点; P2 B 算 1 点)
db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id) VALUES('AU1','R-A','SP1','synthetic://au1',?,'pass','K1')", ("0"*64,))
db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,file_ref,sha256,quality_status,consent_id) VALUES('AU2','R-A2','SP1','synthetic://au2',?,'pass','K1')", ("1"*64,))
db.commit()
summ = db.execute("SELECT total_points,real_corpus_points_AB,locally_verified_points_A,audio_points,unverified_authorized_points_C FROM coverage_summary").fetchone()
check("覆盖按DISTINCT点(同点2条只算1)", summ==(2,2,1,1,1), summ)
# 撤回终局
db.execute("UPDATE corpus_record SET withdrawn=1,authorization_status='withdrawn',version=version+1 WHERE record_id='R-B'"); db.commit()
check("撤回退出可用集", "R-B" not in {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")})
rejected("撤回后恢复withdrawn=0被拒", lambda: db.execute("UPDATE corpus_record SET withdrawn=0,version=version+1 WHERE record_id='R-B'"))
rejected("撤回后改回granted被拒", lambda: db.execute("UPDATE corpus_record SET authorization_status='granted',version=version+1 WHERE record_id='R-B'"))
# 同意撤回传播到可用集/音频
rec("R-CONSENT","C","unverified","granted",speaker="SP2"); db.commit()
check("同意有效时C在可用集", "R-CONSENT" in {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")})
db.execute("UPDATE consent_record SET withdrawn_at='2026-12-14' WHERE consent_id='K2'"); db.commit()
check("同意撤回后语料退出可用集(即使行内granted)", "R-CONSENT" not in {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")})
rejected("同意撤回不可逆", lambda: db.execute("UPDATE consent_record SET withdrawn_at=NULL WHERE consent_id='K2'"))
# 音频删除终局
db.execute("UPDATE audio_file SET withdrawn=1,deletion_status='withdrawal_pending_delete' WHERE audio_id='AU1'"); db.commit()
check("音频撤回退出usable_audio", "AU1" not in {r[0] for r in db.execute("SELECT audio_id FROM usable_audio")})
db.execute("UPDATE audio_file SET deletion_status='deleted',deleted_at='2026-12-14',deletion_verified_by='VERIFIER-1' WHERE audio_id='AU1'"); db.commit()
rejected("音频删除后恢复active被拒", lambda: db.execute("UPDATE audio_file SET deletion_status='active',withdrawn=0 WHERE audio_id='AU1'"))
check("音频撤回自动墓碑可查", db.execute("SELECT status FROM data_deletion_log WHERE entity_type='audio_file' AND entity_id='AU1'").fetchone()[0]=="pending")
db.execute("UPDATE data_deletion_log SET status='primary_deleted',primary_deleted_at='2026-12-14' WHERE entity_type='audio_file' AND entity_id='AU1'"); db.commit()
check("墓碑推进primary_deleted", db.execute("SELECT status FROM data_deletion_log WHERE entity_type='audio_file' AND entity_id='AU1'").fetchone()[0]=="primary_deleted")
grades = db.execute("SELECT authenticity_grade,records FROM grade_stats ORDER BY authenticity_grade").fetchall()
print("grade_stats:", grades)
print("coverage_summary:", db.execute("SELECT * FROM coverage_summary").fetchone())
print("usable_corpus:", sorted(r[0] for r in db.execute("SELECT record_id FROM usable_corpus")))
db.commit(); db.close()
failed=[r for r in results if not r["pass"]]
out={"synthetic_only":True,"db_path":os.path.basename(DB_PATH),
     "db_sha256":hashlib.sha256(open(DB_PATH,'rb').read()).hexdigest(),
     "schema_sha256":hashlib.sha256(schema.encode()).hexdigest(),
     "total":len(results),"passed":len(results)-len(failed),"failed":len(failed),"results":results}
with open(JSON_PATH,"w",encoding="utf-8") as f: json.dump(out,f,ensure_ascii=False,indent=2)
print(f"\n{out['passed']}/{out['total']} PASS db={DB_PATH} json={JSON_PATH}")
sys.exit(1 if failed else 0)
