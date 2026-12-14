#!/usr/bin/env python3
# S04 第二阶段 fix12: P1 来源链整改回归.
#
# 无来源方言点不能认定真实: corpus/point/admin/class 四条来源链
# 分别核验 (存在/许可证/证明/权利确认/授权有效), 任一缺失进
# unknown 并给出具体原因, 不计真实覆盖 total_points; 不同来源
# 各自完整时按实际核验不错误拒绝; 合成只进 synthetic_fixture_*.
# 全部测试构造数据, 真实方言数据采集仍为 0; "真实口径"仅验证
# 统计逻辑, 不是真实方言覆盖. 临时资源经 OwnedResources 完整
# 清单逐项清理 (fix11 所有权不回退).
# 用法: python3 tests/test_stage2_fix12.py [json_path]
import datetime, json, os, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import check, check_db

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix12_results.json")
results, blocked_list, evidence = [], [], {}


def check_(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond),
                    "detail": str(detail)[:800]})
    print(("PASS" if cond else "FAIL"), name, str(detail)[:300], flush=True)


def dispose(path):
    if not os.path.lexists(path):
        return
    owned = OwnedResources()
    owned.register(path)
    rep = owned.cleanup()
    assert not rep["refused"], rep


# ===== A. 静态检查: 旧误判逻辑已移除, 四链分别核验 =====
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
check_("A1 无 point_source_id 不再判 real 且 data_version 不作来源证明",
       'p["point_source_id"] is None' not in qc_src
       and "admin_data_version_alone_does_not_prove_real_point" in qc_src
       and "_classify_orphan_point" in qc_src)
check_("A2 SQL 分别获取 corpus/point/admin/class 来源链与有效授权",
       all(k in qc_src for k in (
           "pds.source_id = p.source_id", "ads.source_id = ad.source_id",
           "cds.source_id = dc.source_id", "ds.source_id = c.source_id",
           "_valid_auth_sql", "point_source_valid_auth_id",
           "admin_source_valid_auth_id", "class_source_valid_auth_id",
           "corpus_source_valid_auth_id", "_source_missing", "_source_not_found",
           "_chain_problems", "_chain_markers")))
check_("A3 fix11 目录清理完整所有权不回退",
       "rmtree" not in guard_src and "shutil" not in guard_src
       and "scan_tree" in guard_src and "def seal" in guard_src)

# ===== 构造器 (测试构造数据) =====
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
tmp = tempfile.mkdtemp(prefix="fix12-db-")


def add_source(db, sid, rights="confirmed", lic="Test-Constructed-License-1.0",
               proof=None, auth="valid", name=None):
    proof = proof if proof is not None else f"test-constructed-proof-{sid}"
    db.execute(
        "INSERT INTO data_source(source_id,name,source_type,license,"
        "commercial_use,redistribution,authorization_proof,rights_status,"
        "review_status) VALUES(?,?,?,?,?,?,?,?,?)",
        (sid, name or f"测试构造来源{sid}", "public_dataset", lic,
         "allowed", "allowed", proof, rights, "approved"))
    if auth is None:
        return None
    auth_id = "AUTH-" + sid
    if auth == "valid":
        vals = (auth_id, sid, lic or "Test-Constructed-License-1.0", proof,
                "allowed", "granted", "approved", PAST, FUTURE)
    elif auth == "pending":
        vals = (auth_id, sid, lic or "Test-Constructed-License-1.0", proof,
                "allowed", "pending", "pending_review", PAST, FUTURE)
    elif auth == "expired":
        vals = (auth_id, sid, lic or "Test-Constructed-License-1.0", proof,
                "allowed", "granted", "approved", PAST, PAST)
    else:
        raise ValueError(auth)
    db.execute(
        "INSERT INTO source_authorization(auth_id,source_id,license_name,"
        "proof_ref,scope_text,status,review_status,valid_from,valid_to)"
        " VALUES(?,?,?,?,?,?,?,?,?)", vals)
    return auth_id


def add_admin(db, code, source_id, version="test-constructed-admin-v1"):
    db.execute("INSERT INTO admin_division(code,name,level,data_version,"
               "source_id) VALUES(?,?,?,?,?)",
               (code, f"测试构造区划{code}", "county", version, source_id))


def add_class(db, cid, source_id, cred="sourced", review="approved",
              name=None):
    db.execute("INSERT INTO dialect_classification(class_id,level,name,"
               "source_id,credibility,review_status) VALUES(?,?,?,?,?,?)",
               (cid, "local_variant", name or f"测试构造分类{cid}",
                source_id, cred, review))


def add_point(db, pid, admin, source_id, class_id=None, name=None):
    db.execute("INSERT INTO dialect_point(point_id,admin_code,class_id,"
               "point_name,granularity,survey_status,source_id)"
               " VALUES(?,?,?,?,?,?,?)",
               (pid, admin, class_id, name or f"测试构造点{pid}",
                "township", "planned", source_id))


def add_record(db, rid, point, admin, class_id, source_id, auth_id,
               grade="B"):
    db.execute(
        "INSERT INTO corpus_record(record_id,record_type,point_id,"
        "admin_code,class_id,mandarin_text,dialect_text,corpus_origin,"
        "source_id,source_authorization_id,authenticity_grade,"
        "authorization_status,verification_status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (rid, "word", point, admin, class_id, "测试词" + rid,
         "测试表达" + rid, "public_dataset", source_id, auth_id, grade,
         "granted", "unverified", NOW, NOW))


def build_db(name, setup):
    path = os.path.join(tmp, name + ".sqlite")
    _operator_init_impl(ROOT, path)
    db = trusted_connect(path)
    db.execute("UPDATE session_context SET actor='tester',"
               "basis='fix12 source chain test' WHERE id=1")
    db.commit()
    setup(db)
    db.commit()
    db.close()
    rep = check_db(path)
    evidence[name] = rep
    return path, rep


def complete_record_setup(prefix, point_rights="confirmed",
                          admin_source="complete", class_source="complete",
                          corpus_source="complete"):
    """四链互异来源的记录; 可把某一链改成不完整."""
    def setup(db):
        corpus_auth = add_source(
            db, f"SRC-CORPUS-{prefix}",
            rights="confirmed" if corpus_source == "complete"
            else "unknown")
        add_source(db, f"SRC-POINT-{prefix}", rights=point_rights)
        if admin_source == "complete":
            add_source(db, f"SRC-ADMIN-{prefix}")
            admin_sid = f"SRC-ADMIN-{prefix}"
        elif admin_source == "missing":
            admin_sid = None
        else:
            admin_sid = f"SRC-GHOST-ADMIN-{prefix}"
        if class_source == "complete":
            add_source(db, f"SRC-CLASS-{prefix}")
            class_sid = f"SRC-CLASS-{prefix}"
        elif class_source == "missing":
            class_sid = None
        else:
            class_sid = f"SRC-GHOST-CLASS-{prefix}"
        add_admin(db, f"ADM-{prefix}", admin_sid)
        add_class(db, f"CLS-{prefix}", class_sid)
        add_point(db, f"P-{prefix}", f"ADM-{prefix}",
                  f"SRC-POINT-{prefix}", f"CLS-{prefix}")
        add_record(db, f"R-{prefix}", f"P-{prefix}", f"ADM-{prefix}",
                   f"CLS-{prefix}", f"SRC-CORPUS-{prefix}", corpus_auth)
    return setup


def synthetic_setup(db):
    auth = add_source(db, "SRC-SYN12", lic="Synthetic-License",
                      proof="synthetic-proof", name="合成来源")
    add_admin(db, "ADM-SYN12", "SRC-SYN12", version="synthetic")
    add_class(db, "CLS-SYN12", "SRC-SYN12", cred="unverified",
              review="pending", name="合成分类")
    add_point(db, "P-SYN12", "ADM-SYN12", "SRC-SYN12", "CLS-SYN12",
              name="合成测试点")
    add_record(db, "R-SYN12", "P-SYN12", "ADM-SYN12", "CLS-SYN12",
               "SRC-SYN12", auth)
    add_point(db, "P-SYN12-ORPHAN", "ADM-SYN12", "SRC-SYN12",
              "CLS-SYN12", name="合成孤立点")


# ===== B. 孤立方言点来源链 =====
_, rep = build_db("orphan_no_source", lambda db: (
    add_admin(db, "ADM-B1", None),
    add_point(db, "P-B1", "ADM-B1", None)))
detail = rep["point_classification_detail"]["P-B1"]
check_("B1 无记录无point_source_id孤立点 unknown 不计真实total_points",
       rep["point_classification"]["P-B1"] == ["unknown"]
       and rep["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 0}
       and rep["point_classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 1}
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 1
       and rep["real_dialect_data"] == 0
       and "point_source_missing" in detail["reasons"]
       and "admin_source_missing" in detail["reasons"]
       and "admin_data_version_alone_does_not_prove_real_point"
       in detail["reasons"]
       and rep["point_source_counts_by_point_classification"]["unknown"]
       == {"None": 1}
       and rep["source_counts_by_classification"]
       == {"real": {}, "synthetic": {}, "unknown": {}}
       and "P-B1" in rep["issues"].get("unknown_point_provenance", []),
       detail["reasons"])

def _orphan_ghost(db):
    add_source(db, "SRC-ADMIN-B2")
    add_admin(db, "ADM-B2", "SRC-ADMIN-B2")
    add_point(db, "P-B2", "ADM-B2", "SRC-GHOST-B2")

_, rep = build_db("orphan_source_not_found", _orphan_ghost)
detail = rep["point_classification_detail"]["P-B2"]
check_("B2 无记录有point_source_id但来源不存在 unknown",
       rep["point_classification"]["P-B2"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 1 and rep["real_dialect_data"] == 0
       and "point_source_not_found:SRC-GHOST-B2" in detail["reasons"]
       and detail["source_chain"]["admin"]["problems"] == []
       and detail["source_chain"]["point"]["source_id"] == "SRC-GHOST-B2",
       detail["reasons"])

def _orphan_rights(db):
    add_source(db, "SRC-ADMIN-B3")
    add_source(db, "SRC-POINT-B3", rights="unknown")
    add_admin(db, "ADM-B3", "SRC-ADMIN-B3")
    add_point(db, "P-B3", "ADM-B3", "SRC-POINT-B3")

_, rep = build_db("orphan_rights_unconfirmed", _orphan_rights)
detail = rep["point_classification_detail"]["P-B3"]
check_("B3 无记录有来源但权利未确认 unknown",
       rep["point_classification"]["P-B3"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0
       and "point_source_rights_not_confirmed" in detail["reasons"],
       detail["reasons"])

def _orphan_no_auth(db):
    add_source(db, "SRC-ADMIN-B3B")
    add_source(db, "SRC-POINT-B3B", auth=None)
    add_admin(db, "ADM-B3B", "SRC-ADMIN-B3B")
    add_point(db, "P-B3B", "ADM-B3B", "SRC-POINT-B3B")

_, rep = build_db("orphan_authorization_missing", _orphan_no_auth)
detail = rep["point_classification_detail"]["P-B3B"]
check_("B3b 来源权利确认但无有效授权 unknown",
       rep["point_classification"]["P-B3B"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and "point_source_authorization_missing_or_invalid"
       in detail["reasons"], detail["reasons"])

def _orphan_complete(db):
    add_source(db, "SRC-POINT-B4")
    add_source(db, "SRC-ADMIN-B4")
    add_source(db, "SRC-CLASS-B4")
    add_admin(db, "ADM-B4", "SRC-ADMIN-B4")
    add_class(db, "CLS-B4", "SRC-CLASS-B4")
    add_point(db, "P-B4", "ADM-B4", "SRC-POINT-B4", "CLS-B4")

_, rep = build_db("orphan_complete_chain", _orphan_complete)
detail = rep["point_classification_detail"]["P-B4"]
check_("B4 无记录完整来源链孤立点按真实方言点统计",
       rep["point_classification"]["P-B4"] == ["real"]
       and rep["point_classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0}
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 0}
       and rep["real_dialect_data"] == 0
       and rep["contains_real_data"] is True
       and detail["reasons"] == ["complete_point_admin_source_chain"]
       and all(detail["source_chain"][k]["problems"] == []
               for k in ("point", "admin", "class"))
       and rep["point_source_counts_by_point_classification"]["real"]
       == {"SRC-POINT-B4": 1}
       and rep["admin_source_counts_by_point_classification"]["real"]
       == {"SRC-ADMIN-B4": 1}, detail)

def _orphan_admin_missing(db):
    add_source(db, "SRC-POINT-B5")
    add_admin(db, "ADM-B5", None)
    add_point(db, "P-B5", "ADM-B5", "SRC-POINT-B5")

_, rep = build_db("orphan_admin_source_missing", _orphan_admin_missing)
detail = rep["point_classification_detail"]["P-B5"]
check_("B5 区划来源缺失不得认定真实来源完整 (孤立点)",
       rep["point_classification"]["P-B5"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and "admin_source_missing" in detail["reasons"]
       and detail["source_chain"]["point"]["problems"] == [],
       detail["reasons"])

# ===== C. 记录四链关系 =====
_, rep = build_db("record_point_source_incomplete",
                  complete_record_setup("C1", point_rights="unknown"))
cls = rep["classification"]["R-C1"]
check_("C1 方言点来源与语料来源不一致且点链未核验不得real",
       cls["class"] == "unknown"
       and "point_source_rights_not_confirmed" in cls["reasons"]
       and rep["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 1}
       and rep["point_classification"]["P-C1"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 1 and rep["real_dialect_data"] == 0
       and rep["source_counts_by_classification"]["unknown"]
       == {"SRC-CORPUS-C1": 1}
       and rep["point_source_counts_by_classification"]["unknown"]
       == {"SRC-POINT-C1": 1}
       and cls["source_chain"]["corpus"]["problems"] == []
       and cls["source_chain"]["admin"]["problems"] == [],
       cls["reasons"])

_, rep = build_db("record_admin_source_missing",
                  complete_record_setup("C2", admin_source="missing"))
cls = rep["classification"]["R-C2"]
check_("C2 记录区划来源缺失不得认定真实",
       cls["class"] == "unknown"
       and "admin_source_missing" in cls["reasons"]
       and rep["classification_counts"]["unknown"] == 1
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0
       and rep["admin_source_counts_by_classification"]["unknown"]
       == {"None": 1}, cls["reasons"])

_, rep = build_db("record_class_source_not_found",
                  complete_record_setup("C3", class_source="ghost"))
cls = rep["classification"]["R-C3"]
check_("C3 分类来源不存在不得认定真实并给出原因",
       cls["class"] == "unknown"
       and "class_source_not_found:SRC-GHOST-CLASS-C3" in cls["reasons"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0, cls["reasons"])

_, rep = build_db("record_all_sources_different_complete",
                  complete_record_setup("C4"))
cls = rep["classification"]["R-C4"]
check_("C4 区划/方言点/语料/分类来源互异但各自完整按实际核验real",
       cls["class"] == "real"
       and rep["classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0}
       and rep["point_classification"]["P-C4"] == ["real"]
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["coverage_summary_points"]["real_corpus_points_AB"] == 1
       and rep["real_dialect_data"] == 1
       and rep["source_counts_by_classification"]["real"]
       == {"SRC-CORPUS-C4": 1}
       and rep["point_source_counts_by_classification"]["real"]
       == {"SRC-POINT-C4": 1}
       and rep["admin_source_counts_by_classification"]["real"]
       == {"SRC-ADMIN-C4": 1}
       and rep["class_source_counts_by_classification"]["real"]
       == {"SRC-CLASS-C4": 1}
       and all(cls["source_chain"][k]["problems"] == []
               and cls["source_chain"][k]["valid_auth_id"]
               for k in ("corpus", "point", "admin", "class")),
       cls)

# ===== D. 合成/混合/未知隔离与纯类统计 =====
_, rep = build_db("pure_synthetic_points", synthetic_setup)
check_("D1 合成方言点只进synthetic不进真实覆盖",
       rep["classification_counts"]
       == {"real": 0, "synthetic": 1, "unknown": 0}
       and rep["point_classification"]["P-SYN12"] == ["synthetic"]
       and rep["point_classification"]["P-SYN12-ORPHAN"] == ["synthetic"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and all(v == 0 for v in rep["coverage_summary_points"].values())
       and rep["synthetic_fixture_coverage_summary_points"]
       ["synthetic_total_points"] == 2
       and rep["real_dialect_data"] == 0, rep["point_classification"])

def _mixed(db):
    complete_record_setup("D2")(db)
    synthetic_setup(db)
    add_admin(db, "ADM-D2-UNK", None)
    add_point(db, "P-D2-UNK", "ADM-D2-UNK", None)

_, rep = build_db("mixed_real_synthetic_unknown_point", _mixed)
check_("D2 混合库真实记录正常不受合成/未知点影响",
       rep["classification_counts"]
       == {"real": 1, "synthetic": 1, "unknown": 0}
       and rep["point_classification_counts"]
       == {"real": 1, "synthetic": 2, "unknown": 1}
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["synthetic_fixture_coverage_summary_points"]
       ["synthetic_total_points"] == 2
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 1 and rep["real_dialect_data"] == 1
       and rep["mixed_data"] is True
       and rep["source_counts_by_classification"]["real"]
       == {"SRC-CORPUS-D2": 1}
       and rep["source_counts_by_classification"]["synthetic"]
       == {"SRC-SYN12": 1}, rep["point_classification_counts"])

def _unknown_not_pollute(db):
    complete_record_setup("D3")(db)
    add_admin(db, "ADM-D3-U1", None)
    add_point(db, "P-D3-U1", "ADM-D3-U1", None)
    add_source(db, "SRC-ADMIN-D3X")
    add_admin(db, "ADM-D3-U2", "SRC-ADMIN-D3X")
    add_point(db, "P-D3-U2", "ADM-D3-U2", "SRC-GHOST-D3")
    add_source(db, "SRC-POINT-D3U", rights="unknown")
    add_admin(db, "ADM-D3-U3", "SRC-ADMIN-D3X")
    add_point(db, "P-D3-U3", "ADM-D3-U3", "SRC-POINT-D3U")

_, rep = build_db("unknown_points_do_not_pollute_real",
                  _unknown_not_pollute)
check_("D3 未知来源方言点不污染真实total_points",
       rep["coverage_summary_points"]["total_points"] == 1
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 3 and rep["real_dialect_data"] == 1
       and rep["point_classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 3}
       and rep["classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0},
       rep["point_classification"])

_, pure_real = build_db("pure_real_record", complete_record_setup("D4"))
_, pure_unknown = build_db("pure_unknown_orphan", lambda db: (
    add_admin(db, "ADM-D5", None), add_point(db, "P-D5", "ADM-D5", None)))
check_("D4 纯真实/纯未知统计关系正确",
       pure_real["real_dialect_data"] == 1
       and pure_real["coverage_summary_points"]["total_points"] == 1
       and pure_real["synthetic_fixture"] is False
       and pure_unknown["real_dialect_data"] == 0
       and pure_unknown["coverage_summary_points"]["total_points"] == 0
       and pure_unknown["unknown_coverage_summary_points"]
       ["unknown_total_points"] == 1
       and pure_unknown["contains_unknown_data"] is True
       and pure_unknown["contains_real_data"] is False)

# CLI: 孤立无来源点不计真实
orphan_path = os.path.join(tmp, "orphan_no_source.sqlite")
cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     "--db", orphan_path], capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
check_("D5 CLI 孤立无来源点 total_points=0 unknown=1",
       cli_rep.get("coverage_summary_points", {}).get("total_points") == 0
       and cli_rep.get("unknown_coverage_summary_points", {})
       .get("unknown_total_points") == 1
       and cli_rep.get("real_dialect_data") == 0, cli.returncode)

# ===== E. JSON 来源链同口径 =====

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

def json_chain(prefix, suffix):
    out = {}
    for pre in ("point", "admin", "class"):
        out[f"{pre}_source_id"] = f"SRC-{pre.upper()}-{suffix}"
        out[f"{pre}_source_license"] = "Test-Constructed-License-1.0"
        out[f"{pre}_source_proof"] = f"test-constructed-{pre}-proof"
        out[f"{pre}_source_rights_status"] = "confirmed"
        out[f"{pre}_source_authorization_id"] = f"AUTH-{pre.upper()}-{suffix}"
        out[f"{pre}_authorization_status"] = "granted"
        out[f"{pre}_auth_scope_text"] = "allowed"
    return out


real_json = dict(
    {"record_id": "j12-real", "point_id": "JP12-R",
     "admin_code": "ADM-J12", "class_id": "CLS-J12",
     "mandarin_text": "甲", "dialect_text": "测试表达甲",
     "authenticity_grade": "B", "verification_status": "unverified",
     "authorization_status": "granted", "version": 1,
     "source_id": "SRC-CORPUS-J12",
     "source_authorization_id": "AUTH-CORPUS-J12",
     "source_license": "Test-Constructed-License-1.0",
     "source_rights_status": "confirmed", "auth_scope_text": "allowed",
     "corpus_origin": "public_dataset"}, **json_chain("x", "J12"))
no_point_json = dict(real_json, record_id="j12-nopoint",
                     point_id="JP12-U", point_source_id=None)
# fix13: 区划权利未确认须由注册表实体证明 (自填 unknown 与注册表
# confirmed 不一致只会报 mismatch), 故改用独立区划来源实体.
admin_bad_json = dict(real_json, record_id="j12-adminbad",
                      point_id="JP12-A",
                      admin_source_id="SRC-ADMIN-BADJ12",
                      admin_source_authorization_id="AUTH-ADMIN-BADJ12",
                      admin_source_rights_status="unknown")
synth_json = dict(real_json, record_id="j12-synth", point_id="JP12-S",
                  source_license="Synthetic-License")
_src_reg, _auth_reg = _fix13_registries([
    ("SRC-CORPUS-J12", "AUTH-CORPUS-J12", "test-constructed-corpus-proof", "confirmed"),
    ("SRC-POINT-J12", "AUTH-POINT-J12", "test-constructed-point-proof", "confirmed"),
    ("SRC-ADMIN-J12", "AUTH-ADMIN-J12", "test-constructed-admin-proof", "confirmed"),
    ("SRC-CLASS-J12", "AUTH-CLASS-J12", "test-constructed-class-proof", "confirmed"),
    ("SRC-ADMIN-BADJ12", "AUTH-ADMIN-BADJ12", "test-constructed-admin-proof", "unknown")])
mixed_json = check([real_json, no_point_json, admin_bad_json, synth_json],
                   source_registry=_src_reg,
                   authorization_registry=_auth_reg)
evidence["mixed_json"] = mixed_json
check_("E1 JSON 点来源缺失/区划权利未确认 unknown, 完整链 real, 合成隔离",
       mixed_json["classification_counts"]
       == {"real": 1, "synthetic": 1, "unknown": 2}
       and mixed_json["classification"]["j12-nopoint"]["class"]
       == "unknown"
       and "point_source_missing" in
       mixed_json["classification"]["j12-nopoint"]["reasons"]
       and "admin_source_rights_not_confirmed" in
       mixed_json["classification"]["j12-adminbad"]["reasons"]
       and mixed_json["point_classification"]["JP12-R"] == ["real"]
       and mixed_json["coverage_summary_points"]["total_points"] == 1
       and mixed_json["real_dialect_data"] == 1
       and mixed_json["source_counts_by_classification"]["real"]
       == {"SRC-CORPUS-J12": 1}
       and mixed_json["point_source_counts_by_classification"]["unknown"]
       == {"None": 1, "SRC-POINT-J12": 1},
       mixed_json["classification_counts"])

dispose(tmp)
passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": len(blocked_list), "blocked_items": blocked_list,
               "note": "test-constructed records/points only; "
                       "real-provenance chains verify statistics logic "
                       "and are not real dialect coverage; real dialect "
                       "data collected = 0",
               "real_dialect_data_collected": 0,
               "evidence": evidence, "results": results},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS failed={failed} "
      f"blocked={len(blocked_list)} json={JSON_PATH}")
sys.exit(2 if blocked_list else (0 if failed == 0 else 1))
