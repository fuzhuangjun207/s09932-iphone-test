#!/usr/bin/env python3
"""第二阶段数据库/质量工具测试. 全部为合成测试数据, 不是真实方言语料."""
import sqlite3, sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
from dialect_quality_check import check

ROOT = os.path.join(os.path.dirname(__file__), "..")

# fix8: 建库走运维初始化服务 (Unix socket + SO_PEERCRED peer UID 校验)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _operator_init import operator_init as _operator_init_impl
def _operator_init(path):
    _operator_init_impl(ROOT, path)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from trusted_connection import connect as trusted_connect
import tempfile as _tempfile
_db_path = os.path.join(_tempfile.mkdtemp(prefix="stage2-test-"), "test.sqlite")
_operator_init(_db_path)
db = trusted_connect(_db_path)
ok = []
def expect(name, cond):
    ok.append((name, bool(cond))); print(("PASS" if cond else "FAIL"), name)

# 合成区划/分类/方言点: 同县两个方言点并存
db.executemany("INSERT INTO admin_division(code,name,level,data_version) VALUES(?,?,?,?)", [
    ("CN","中国","country","test"),("36","江西省","province","test"),
    ("3611","上饶市","prefecture","test"),("361123","玉山县","county","test")])
db.execute("UPDATE admin_division SET parent_code='36' WHERE code='3611'")
db.execute("UPDATE admin_division SET parent_code='3611' WHERE code='361123'")
db.executemany("INSERT INTO dialect_point(point_id,admin_code,point_name,granularity,survey_status) VALUES(?,?,?,?,?)", [
    ("P-TEST-1","361123","合成测试点甲(非真实调查点)","township","planned"),
    ("P-TEST-2","361123","合成测试点乙(非真实调查点)","village","not_collected")])
expect("同县多方言点并存", db.execute(
    "SELECT COUNT(*) FROM dialect_point WHERE admin_code='361123'").fetchone()[0] == 2)

db.execute("UPDATE session_context SET actor='tester',basis='synthetic test' WHERE id=1")
db.execute("INSERT INTO data_source(source_id,name,source_type,license,commercial_use,redistribution,authorization_proof,rights_status) VALUES('S-TEST','合成测试来源','field_collection','Synthetic-License','allowed','allowed','synthetic-proof-ref','confirmed')")
db.execute("INSERT INTO source_authorization(auth_id,source_id,license_name,proof_ref,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,review_status) VALUES('AUTH-TEST','S-TEST','Synthetic-License','synthetic-proof','allowed','allowed','allowed','allowed','allowed','approved')")
db.execute("INSERT INTO speaker(speaker_id,point_id,age_band) VALUES('SP-TEST','P-TEST-1','45-59')")
db.execute("INSERT INTO consent_record(consent_id,speaker_id,signed_at,scope_text,scope_audio,scope_commercial,scope_ai_training,scope_redistribution,document_ref) VALUES('C-TEST','SP-TEST','2026-12-14',1,1,1,1,1,'test-only')")

def rec(rid, grade, verif, auth, m="测试词", d="合成表达", point="P-TEST-1"):
    db.execute("""INSERT INTO corpus_record(record_id,record_type,point_id,mandarin_text,dialect_text,
      corpus_origin,speaker_id,consent_id,source_id,source_authorization_id,authenticity_grade,authorization_status,verification_status,
      created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (rid,"word",point,m,d,"speaker_field","SP-TEST","C-TEST","S-TEST","AUTH-TEST",grade,auth,verif,"2026-12-14","2026-12-14"))

rec("R-A","C","unverified","granted")
db.execute("INSERT INTO verification_record VALUES('V-A','R-A','local_user','VERIFIER-TEST','correct','synthetic','2026-12-14')")
db.execute("UPDATE corpus_record SET authenticity_grade='A',verification_status='locally_verified',version=version+1 WHERE record_id='R-A'")
rec("R-B","B","unverified","granted", m="测试词二", d="合成表达二")
rec("R-D","D","unverified","pending", m="测试词三", d="AI草稿表达")
rec("R-E","E","unverified","not_applicable_legacy", m="旧词", d="旧表达")
expect("可用集只含授权A/B/C", {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")} == {"R-A","R-B"})
expect("已验证集只有A", {r[0] for r in db.execute("SELECT record_id FROM verified_corpus")} == {"R-A"})
try:
    rec("R-BAD-A","A","unverified","granted", m="坏数据", d="坏")
    expect("A级无当地核验被约束拒绝", False)
except sqlite3.IntegrityError:
    expect("A级无当地核验被约束拒绝", True)
try:
    rec("R-BAD-D","D","locally_verified","granted", m="坏数据二", d="坏二")
    expect("D级标已核验被约束拒绝", False)
except sqlite3.IntegrityError:
    expect("D级标已核验被约束拒绝", True)
db.execute("UPDATE corpus_record SET withdrawn=1,authorization_status='withdrawn',version=version+1 WHERE record_id='R-B'")
expect("撤回后退出可用集", "R-B" not in {r[0] for r in db.execute("SELECT record_id FROM usable_corpus")})
cov = db.execute("SELECT real_records,verified_records FROM point_coverage WHERE point_id='P-TEST-1'").fetchone()
expect("覆盖分子只认A/B授权且撤回不计", cov == (1, 1))
summ = db.execute("SELECT total_points,real_corpus_points_AB,locally_verified_points_A FROM coverage_summary").fetchone()
expect("覆盖汇总按DISTINCT方言点", summ == (2, 1, 1))

# 质量检查器: 合成问题集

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

fixture = [
 {"record_id":"1","point_id":"P1","mandarin_text":"甲","dialect_text":"甲","authenticity_grade":"E","verification_status":"unverified","authorization_status":"not_applicable_legacy","version":1,"lexicon_key":"地区甲"},
 {"record_id":"2","point_id":"P1","mandarin_text":"甲","dialect_text":"甲","authenticity_grade":"E","verification_status":"unverified","authorization_status":"not_applicable_legacy","version":1,"lexicon_key":"地区甲"},
 {"record_id":"3","point_id":"P2","mandarin_text":"甲","dialect_text":"甲","authenticity_grade":"E","verification_status":"unverified","authorization_status":"not_applicable_legacy","version":1,"lexicon_key":"地区乙"},
 {"record_id":"4","point_id":"P1","mandarin_text":"乙","dialect_text":"合成乙","authenticity_grade":"A","verification_status":"unverified","authorization_status":"missing"},
 {"record_id":"5","point_id":"P1","mandarin_text":"丙","dialect_text":"合成丙","authenticity_grade":"D","verification_status":"locally_verified","authorization_status":"pending","version":1},
 {"record_id":"6","point_id":"P1","mandarin_text":"丁","dialect_text":"合成丁","authenticity_grade":"B","verification_status":"unverified","authorization_status":"granted","version":1,"withdrawn":1,"usable":1},
 # fix11/fix12: 四条来源链完整的真实口径记录 (测试构造, 非真实覆盖); 记录4
 # 授权缺失按未知处理, 真实覆盖只计本条, 原断言强度不变.
 {"record_id":"7","point_id":"P3","admin_code":"361123","class_id":"CLS-T","mandarin_text":"戊","dialect_text":"测试表达戊","authenticity_grade":"B","verification_status":"unverified","authorization_status":"granted","version":1,"source_id":"SRC-T","source_authorization_id":"AUTH-T","source_license":"Test-Constructed-License-1.0","source_rights_status":"confirmed","auth_scope_text":"allowed","corpus_origin":"public_dataset","point_source_id":"SRC-POINT-T","point_source_license":"Test-Constructed-License-1.0","point_source_proof":"test-constructed-point-proof","point_source_rights_status":"confirmed","point_source_authorization_id":"AUTH-POINT-T","point_authorization_status":"granted","point_auth_scope_text":"allowed","admin_source_id":"SRC-ADMIN-T","admin_source_license":"Test-Constructed-License-1.0","admin_source_proof":"test-constructed-admin-proof","admin_source_rights_status":"confirmed","admin_source_authorization_id":"AUTH-ADMIN-T","admin_authorization_status":"granted","admin_auth_scope_text":"allowed","class_source_id":"SRC-CLASS-T","class_source_license":"Test-Constructed-License-1.0","class_source_proof":"test-constructed-class-proof","class_source_rights_status":"confirmed","class_source_authorization_id":"AUTH-CLASS-T","class_authorization_status":"granted","class_auth_scope_text":"allowed"},
]
_src_reg, _auth_reg = _fix13_registries([
    ("SRC-T", "AUTH-T", "test-constructed-corpus-proof", "confirmed"),
    ("SRC-POINT-T", "AUTH-POINT-T", "test-constructed-point-proof", "confirmed"),
    ("SRC-ADMIN-T", "AUTH-ADMIN-T", "test-constructed-admin-proof", "confirmed"),
    ("SRC-CLASS-T", "AUTH-CLASS-T", "test-constructed-class-proof", "confirmed")])
rep = check(fixture, source_registry=_src_reg,
            authorization_registry=_auth_reg)
expect("检出重复", rep["issue_counts"].get("duplicate") == 1)
expect("检出同形", rep["issue_counts"].get("homograph") == 3)
expect("检出共用词库组", rep["shared_lexicon_groups"] == [["地区乙","地区甲"]] or
       rep["shared_lexicon_groups"] == [["地区甲","地区乙"]])
expect("检出A级无核验/授权缺失/音频缺失",
       "4" in rep["issues"]["grade_A_without_local_verification"] and
       "4" in rep["issues"]["authorization_missing"] and
       "4" in rep["issues"]["audio_missing"])
expect("检出D级误标核验", "5" in rep["issues"]["grade_D_marked_verified"])
expect("检出撤回仍可用", "6" in rep["issues"]["withdrawn_still_usable"])
expect("真实覆盖只计A/B", rep["real_coverage_records_AB_only"] == 1 and rep["draft_or_legacy_DE_excluded"] == 4)
expect("质量检查器条数与点数分开", rep["grade_counts"].get("E") == 3 and rep["grade_points"].get("E") == 2)

failed = [n for n, v in ok if not v]
print(f"\n{len(ok)-len(failed)}/{len(ok)} PASS")
sys.exit(1 if failed else 0)
