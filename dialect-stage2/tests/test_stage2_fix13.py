#!/usr/bin/env python3
# S04 第二阶段 fix13: DB 四链文本复审 + JSON 注册表可信边界回归.
#
# P1-1: corpus/point/admin/class 四条来源链分别检查各自
# data_source.review_status_text (默认 pending_review 不得判 real),
# pending_text=0/权利 confirmed/许可证证明齐全/未撤销未过期/绑定
# 该 source_id 的有效文本授权; 四链 source_id 互异各自完整可 real.
# P1-2: JSON 自填 source_id/authorization_id/granted/approved/
# 许可证/证明字符串不构成证明; 必须有来源+授权注册表实体并逐链
# 核验存在/绑定/复审/scope/有效期/撤销/待复审, 无注册表
# fail-closed unknown (json_source_registry_unverifiable).
# 全部测试构造数据, 真实方言数据采集仍为 0; "真实口径"仅验证
# 统计逻辑, 不是真实方言覆盖. 临时资源经 OwnedResources 清理.
# 用法: python3 tests/test_stage2_fix13.py [json_path]
import copy, datetime, json, os, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import check, check_db

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix13_results.json")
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


def stats_ok(rep, classification, point_counts, total_points, real_data):
    """每场景全口径核对: 分类/点分类/覆盖/真实量/来源计数/contains."""
    present = {c for c, n in classification.items() if n} | {
        c for c, n in point_counts.items() if n}
    def sums(counts):
        return {c: sum(counts[c].values()) for c in counts}
    return (
        rep["classification_counts"] == classification
        and rep["point_classification_counts"] == point_counts
        and rep["coverage_summary_points"]["total_points"] == total_points
        and rep["real_dialect_data"] == real_data
        and rep["contains_real_data"] is ("real" in present)
        and rep["contains_unknown_data"] is ("unknown" in present)
        and rep["contains_synthetic_fixture"] is ("synthetic" in present)
        and rep["mixed_data"] is (len(present) > 1)
        and sums(rep["source_counts_by_classification"]) == classification
        and sums(rep["point_source_counts_by_classification"])
        == classification
        and sums(rep["admin_source_counts_by_classification"])
        == classification
        and sums(rep["class_source_counts_by_classification"])
        == classification)


REAL1 = ({"real": 1, "synthetic": 0, "unknown": 0},
         {"real": 1, "synthetic": 0, "unknown": 0}, 1, 1)
UNK1 = ({"real": 0, "synthetic": 0, "unknown": 1},
        {"real": 0, "synthetic": 0, "unknown": 1}, 0, 0)

# ===== A. 静态检查: 生产检查器先修, 不是只改夹具 =====
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
check_("A1 DB四链分别JOIN并提取各自review_status_text且_chain_problems检查",
       all(k in qc_src for k in (
           "ds.review_status_text AS source_review_status_text",
           "pds.review_status_text AS point_source_review_status_text",
           "ads.review_status_text AS admin_source_review_status_text",
           "cds.review_status_text AS class_source_review_status_text",
           '"review_status_text": r.get("source_review_status_text")',
           '"review_status_text": r.get(p + "review_status_text")',
           '_source_review_status_text_not_approved',
           '_source_pending_review_text',
           '_source_pending_text_missing')))
check_("A2 JSON注册表核验与无注册表fail-closed在生产检查器内",
       all(k in qc_src for k in (
           "json_source_registry_unverifiable", "_normalize_registries",
           "_json_chain_detail", "_authorization_not_found",
           "_authorization_source_mismatch",
           "_authorization_review_status_text_not_approved",
           "_auth_scope_text_not_allowed",
           "corpus_authorization_not_bound_to_record",
           "source_registry", "authorization_registry")))
check_("A3 fix11目录所有权与fix12孤立点拒绝不回退",
       "rmtree" not in guard_src and "scan_tree" in guard_src
       and "admin_data_version_alone_does_not_prove_real_point" in qc_src
       and "_classify_orphan_point" in qc_src)

# ===== DB 构造器 (测试构造数据) =====
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
FUTURE2 = (TODAY + datetime.timedelta(days=730)).isoformat()
NOW = TODAY.isoformat()
tmp = tempfile.mkdtemp(prefix="fix13-db-")


def add_source(db, sid, review="approved", rights="confirmed",
               auth="valid", lic="Test-Constructed-License-1.0",
               proof=None, name=None, pending_text=False):
    proof = proof if proof is not None else f"test-constructed-proof-{sid}"
    db.execute(
        "INSERT INTO data_source(source_id,name,source_type,license,"
        "commercial_use,redistribution,authorization_proof,rights_status,"
        "review_status) VALUES(?,?,?,?,?,?,?,?,?)",
        (sid, name or f"测试构造来源{sid}", "public_dataset", lic,
         "allowed", "allowed", proof, rights, review))
    auth_id = "AUTH-" + sid
    if auth is not None:
        status, areview, scope = "granted", "approved", "allowed"
        valid_from, valid_to, revoked_at = PAST, FUTURE, None
        if auth == "pending":
            areview = "pending_review"
        elif auth == "rejected":
            areview = "rejected"
        elif auth == "expired":
            valid_to = PAST
        elif auth == "revoked":
            status, revoked_at = "revoked", NOW
        elif auth == "not_yet":
            valid_from, valid_to = FUTURE, FUTURE2
        elif auth == "scope_forbidden":
            scope = "forbidden"
        elif auth != "valid":
            raise ValueError(auth)
        db.execute(
            "INSERT INTO source_authorization(auth_id,source_id,"
            "license_name,proof_ref,scope_text,status,review_status,"
            "valid_from,valid_to,revoked_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (auth_id, sid, lic or "Test-Constructed-License-1.0", proof,
             scope, status, areview, valid_from, valid_to, revoked_at))
    if pending_text:
        # 权利字段变更触发 pending_text=1 + review_status_text 待复审.
        db.execute("UPDATE data_source SET license=? WHERE source_id=?",
                   ("Test-Constructed-License-2.0", sid))
    return auth_id


def add_admin(db, code, source_id, version="test-constructed-admin-v1"):
    db.execute("INSERT INTO admin_division(code,name,level,data_version,"
               "source_id) VALUES(?,?,?,?,?)",
               (code, f"测试构造区划{code}", "county", version, source_id))


def add_class(db, cid, source_id):
    db.execute("INSERT INTO dialect_classification(class_id,level,name,"
               "source_id,credibility,review_status) VALUES(?,?,?,?,?,?)",
               (cid, "local_variant", f"测试构造分类{cid}", source_id,
                "sourced", "approved"))


def add_point(db, pid, admin, source_id, class_id=None, name=None):
    db.execute("INSERT INTO dialect_point(point_id,admin_code,class_id,"
               "point_name,granularity,survey_status,source_id)"
               " VALUES(?,?,?,?,?,?,?)",
               (pid, admin, class_id, name or f"测试构造点{pid}",
                "township", "planned", source_id))


def add_record(db, rid, point, admin, class_id, source_id, auth_id):
    db.execute(
        "INSERT INTO corpus_record(record_id,record_type,point_id,"
        "admin_code,class_id,mandarin_text,dialect_text,corpus_origin,"
        "source_id,source_authorization_id,authenticity_grade,"
        "authorization_status,verification_status,created_at,updated_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (rid, "word", point, admin, class_id, "测试词" + rid,
         "测试表达" + rid, "public_dataset", source_id, auth_id, "B",
         "granted", "unverified", NOW, NOW))


def build_db(name, setup):
    path = os.path.join(tmp, name + ".sqlite")
    _operator_init_impl(ROOT, path)
    db = trusted_connect(path)
    db.execute("UPDATE session_context SET actor='tester',"
               "basis='fix13 source review and registry test' WHERE id=1")
    db.commit()
    setup(db)
    db.commit()
    db.close()
    rep = check_db(path)
    evidence[name] = rep
    return path, rep


def complete_setup(prefix, overrides=None):
    """四链 source_id 互异; overrides[prefix] 传给 add_source."""
    overrides = overrides or {}
    def setup(db):
        auths = {}
        for chain in ("corpus", "point", "admin", "class"):
            sid = f"SRC-{chain.upper()}-{prefix}"
            auths[chain] = add_source(db, sid, **overrides.get(chain, {}))
        add_admin(db, f"ADM-{prefix}", f"SRC-ADMIN-{prefix}")
        add_class(db, f"CLS-{prefix}", f"SRC-CLASS-{prefix}")
        add_point(db, f"P-{prefix}", f"ADM-{prefix}",
                  f"SRC-POINT-{prefix}", f"CLS-{prefix}")
        add_record(db, f"R-{prefix}", f"P-{prefix}", f"ADM-{prefix}",
                   f"CLS-{prefix}", f"SRC-CORPUS-{prefix}",
                   auths["corpus"])
    return setup


# ===== B. DB 四链文本复审 =====
_, rep = build_db("db_all_approved_distinct", complete_setup("B1"))
cls = rep["classification"]["R-B1"]
check_("B1 DB四链approved且source_id互异完整通过real",
       stats_ok(rep, *REAL1)
       and rep["point_classification"]["P-B1"] == ["real"]
       and rep["source_counts_by_classification"]["real"]
       == {"SRC-CORPUS-B1": 1}
       and rep["point_source_counts_by_classification"]["real"]
       == {"SRC-POINT-B1": 1}
       and rep["admin_source_counts_by_classification"]["real"]
       == {"SRC-ADMIN-B1": 1}
       and rep["class_source_counts_by_classification"]["real"]
       == {"SRC-CLASS-B1": 1}
       and len({cls["source_chain"][k]["source_id"]
                for k in ("corpus", "point", "admin", "class")}) == 4
       and all(cls["source_chain"][k]["review_status_text"] == "approved"
               and cls["source_chain"][k]["pending_text"] == 0
               and cls["source_chain"][k]["problems"] == []
               and cls["source_chain"][k]["valid_auth_id"]
               for k in ("corpus", "point", "admin", "class")), cls)

for idx, chain in enumerate(("corpus", "point", "admin", "class")):
    tag = f"B{2 + idx}"
    _, rep = build_db(
        f"db_{chain}_pending_review",
        complete_setup(tag, {chain: {"review": "pending_review"}}))
    cls = rep["classification"][f"R-{tag}"]
    others = [k for k in ("corpus", "point", "admin", "class")
              if k != chain]
    check_(f"{tag} DB {chain}链review_status_text=pending_review unknown不污染真实total",
           stats_ok(rep, *UNK1)
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and f"{chain}_source_review_status_text_not_approved:"
               "pending_review" in cls["reasons"]
           and cls["source_chain"][chain]["review_status_text"]
           == "pending_review"
           and all(cls["source_chain"][k]["review_status_text"]
                   == "approved"
                   and cls["source_chain"][k]["problems"] == []
                   for k in others)
           and rep["source_counts_by_classification"]["unknown"]
           == {f"SRC-CORPUS-{tag}": 1}
           and rep["point_source_counts_by_classification"]["unknown"]
           == {f"SRC-POINT-{tag}": 1}
           and rep["admin_source_counts_by_classification"]["unknown"]
           == {f"SRC-ADMIN-{tag}": 1}
           and rep["class_source_counts_by_classification"]["unknown"]
           == {f"SRC-CLASS-{tag}": 1}, cls["reasons"])

for idx, chain in enumerate(("corpus", "point", "admin", "class")):
    tag = f"B{6 + idx}"
    _, rep = build_db(
        f"db_{chain}_rejected",
        complete_setup(tag, {chain: {"review": "rejected"}}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链review_status_text=rejected不得real",
           stats_ok(rep, *UNK1)
           and f"{chain}_source_review_status_text_not_approved:rejected"
           in cls["reasons"]
           and cls["source_chain"][chain]["problems"], cls["reasons"])

_, rep = build_db("db_point_pending_text",
                  complete_setup("B10", {"point": {"pending_text": True}}))
cls = rep["classification"]["R-B10"]
check_("B10 DB pending_text=1不得real",
       stats_ok(rep, *UNK1)
       and cls["source_chain"]["point"]["pending_text"] == 1
       and "point_source_pending_review_text" in cls["reasons"], cls)

_, rep = build_db("db_source_approved_auth_pending",
                  complete_setup("B11", {"point": {"auth": "pending"}}))
cls = rep["classification"]["R-B11"]
check_("B11 DB来源复审approved但授权文本待审不得real",
       stats_ok(rep, *UNK1)
       and cls["source_chain"]["point"]["review_status_text"]
       == "approved"
       and "point_source_authorization_missing_or_invalid"
       in cls["reasons"], cls["reasons"])

for tag, auth in (("B12", "expired"), ("B13", "revoked"),
                  ("B14", "not_yet")):
    _, rep = build_db(f"db_point_auth_{auth}",
                      complete_setup(tag, {"point": {"auth": auth}}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB授权{auth}不得real",
           stats_ok(rep, *UNK1)
           and "point_source_authorization_missing_or_invalid"
           in cls["reasons"]
           and cls["source_chain"]["point"]["valid_auth_id"] is None,
           cls["reasons"])

def _corpus_auth_expires(db):
    complete_setup("B15")(db)
    # schema 守卫禁止以已过期授权新建 granted 记录; 记录建成后授权
    # 到期, 检查器仍须判 unknown.
    db.execute("UPDATE source_authorization SET valid_to=? "
               "WHERE auth_id='AUTH-SRC-CORPUS-B15'", (PAST,))


_, rep = build_db("db_corpus_auth_expired", _corpus_auth_expires)
cls = rep["classification"]["R-B15"]
check_("B15 DB corpus绑定授权过期不得real",
       stats_ok(rep, *UNK1) and "auth_not_currently_valid" in cls["reasons"],
       cls["reasons"])


def _orphan_pending(db):
    add_source(db, "SRC-POINT-B16", review="pending_review")
    add_source(db, "SRC-ADMIN-B16")
    add_admin(db, "ADM-B16", "SRC-ADMIN-B16")
    add_point(db, "P-B16", "ADM-B16", "SRC-POINT-B16")


_, rep = build_db("db_orphan_point_pending_review", _orphan_pending)
detail = rep["point_classification_detail"]["P-B16"]
check_("B16 DB孤立点point链待复审unknown不计真实total_points",
       rep["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 0}
       and rep["point_classification"]["P-B16"] == ["unknown"]
       and rep["point_classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 1}
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0
       and rep["contains_unknown_data"] is True
       and rep["contains_real_data"] is False
       and rep["mixed_data"] is False
       and "point_source_review_status_text_not_approved:pending_review"
       in detail["reasons"]
       and detail["source_chain"]["admin"]["problems"] == [], detail)


def _mixed_db(db):
    complete_setup("B17")(db)
    complete_setup("B17U", {"admin": {"review": "pending_review"}})(db)


_, rep = build_db("db_mixed_real_unknown_pending", _mixed_db)
check_("B17 DB混合真实不受待审未知污染且未知不进真实total",
       stats_ok(rep, {"real": 1, "synthetic": 0, "unknown": 1},
                {"real": 1, "synthetic": 0, "unknown": 1}, 1, 1)
       and rep["point_classification"]["P-B17"] == ["real"]
       and rep["point_classification"]["P-B17U"] == ["unknown"],
       rep["classification_counts"])


def _synthetic_db(db):
    auth = add_source(db, "SRC-SYN13", lic="Synthetic-License",
                      proof="synthetic-proof", name="合成来源")
    add_admin(db, "ADM-SYN13", "SRC-SYN13", version="synthetic")
    add_class(db, "CLS-SYN13", "SRC-SYN13")
    add_point(db, "P-SYN13", "ADM-SYN13", "SRC-SYN13", "CLS-SYN13",
              name="合成测试点")
    add_record(db, "R-SYN13", "P-SYN13", "ADM-SYN13", "CLS-SYN13",
               "SRC-SYN13", auth)


_, rep = build_db("db_pure_synthetic", _synthetic_db)
check_("B18 DB纯合成只进synthetic真实口径全零",
       stats_ok(rep, {"real": 0, "synthetic": 1, "unknown": 0},
                {"real": 0, "synthetic": 1, "unknown": 0}, 0, 0)
       and rep["point_classification"]["P-SYN13"] == ["synthetic"], rep)

cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     "--db", os.path.join(tmp, "db_corpus_pending_review.sqlite")],
    capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
check_("B19 CLI DB corpus待复审unknown真实total=0",
       cli_rep.get("classification_counts", {}).get("unknown") == 1
       and cli_rep.get("coverage_summary_points", {}).get("total_points")
       == 0 and cli_rep.get("real_dialect_data") == 0, cli.returncode)

# ===== C. JSON 注册表可信边界 =====
CHAINS = ("corpus", "point", "admin", "class")


def json_record(tag="J13"):
    rec = {"record_id": f"j13-{tag}", "point_id": f"JP-{tag}",
           "admin_code": f"ADM-{tag}", "class_id": f"CLS-{tag}",
           "mandarin_text": "甲", "dialect_text": "测试表达甲",
           "authenticity_grade": "B", "verification_status": "unverified",
           "authorization_status": "granted", "version": 1,
           "source_id": f"SRC-CORPUS-{tag}",
           "source_authorization_id": f"AUTH-CORPUS-{tag}",
           "source_license": "Test-Constructed-License-1.0",
           "source_rights_status": "confirmed",
           "auth_scope_text": "allowed", "corpus_origin": "public_dataset"}
    for chain in ("point", "admin", "class"):
        rec[f"{chain}_source_id"] = f"SRC-{chain.upper()}-{tag}"
        rec[f"{chain}_source_license"] = "Test-Constructed-License-1.0"
        rec[f"{chain}_source_proof"] = f"test-constructed-{chain}-proof"
        rec[f"{chain}_source_rights_status"] = "confirmed"
        rec[f"{chain}_source_authorization_id"] = \
            f"AUTH-{chain.upper()}-{tag}"
        rec[f"{chain}_authorization_status"] = "granted"
        rec[f"{chain}_auth_scope_text"] = "allowed"
    return rec


def json_registries(tag="J13"):
    sources, auths = [], []
    for chain in CHAINS:
        sid = f"SRC-{chain.upper()}-{tag}"
        proof = ("test-constructed-corpus-proof" if chain == "corpus"
                 else f"test-constructed-{chain}-proof")
        sources.append({
            "source_id": sid, "name": f"测试构造{chain}来源",
            "source_type": "public_dataset",
            "license": "Test-Constructed-License-1.0",
            "authorization_proof": proof, "rights_status": "confirmed",
            "revoked_at": None, "expires_at": None,
            "review_status_text": "approved", "pending_text": 0})
        auths.append({
            "authorization_id": f"AUTH-{chain.upper()}-{tag}",
            "source_id": sid, "status": "granted",
            "review_status_text": "approved", "scope_text": "allowed",
            "valid_from": PAST, "valid_to": FUTURE,
            "revoked_at": None, "pending_text": 0})
    return sources, auths


def json_check(name, rec, sources="default", auths="default"):
    if sources == "default" or auths == "default":
        ds, da = json_registries()
        sources = ds if sources == "default" else sources
        auths = da if auths == "default" else auths
    rep = check([rec], source_registry=sources,
                authorization_registry=auths)
    evidence[name] = rep
    return rep


def reasons_of(rep, rec):
    return rep["classification"][rec["record_id"]]["reasons"]


rec = json_record()
rep = check([rec])  # 自填字段完整但无任何注册表
evidence["json_self_filled_no_registry"] = rep
check_("C1 JSON仅完整自填ID/许可证/证明/granted不能直接real",
       stats_ok(rep, *UNK1)
       and rep["point_classification"]["JP-J13"] == ["unknown"]
       and "json_source_registry_unverifiable" in reasons_of(rep, rec)
       and rep["json_source_registry_verifiable"] is False, reasons_of(rep, rec))

rec = json_record()
rec["source_id"] = "SRC-GHOST-J13"
rep = json_check("json_source_not_found", rec)
check_("C2 JSON source_id在注册表不存在unknown",
       stats_ok(rep, *UNK1)
       and "corpus_source_not_found:SRC-GHOST-J13" in reasons_of(rep, rec),
       reasons_of(rep, rec))

rec = json_record()
rec["point_source_authorization_id"] = "AUTH-GHOST-J13"
rep = json_check("json_authorization_not_found", rec)
check_("C3 JSON authorization_id在注册表不存在unknown",
       stats_ok(rep, *UNK1)
       and "point_authorization_not_found:AUTH-GHOST-J13"
       in reasons_of(rep, rec), reasons_of(rep, rec))

rec = json_record()
rec["point_source_authorization_id"] = "AUTH-ADMIN-J13"  # 属另一 source
rep = json_check("json_authorization_wrong_source", rec)
check_("C4 JSON authorization_id属另一source_id unknown",
       stats_ok(rep, *UNK1)
       and any(r.startswith("point_authorization_source_mismatch:")
               for r in reasons_of(rep, rec)), reasons_of(rep, rec))

for tag, chain, review in (("C5", "point", "pending_review"),
                           ("C6", "admin", "rejected")):
    rec = json_record()
    sources, auths = json_registries()
    for entity in sources:
        if entity["source_id"] == f"SRC-{chain.upper()}-J13":
            entity["review_status_text"] = review
    rep = json_check(f"json_{chain}_source_{review}", rec, sources, auths)
    check_(f"{tag} JSON {chain}来源文本复审{review} unknown",
           stats_ok(rep, *UNK1)
           and f"{chain}_source_review_status_text_not_approved:{review}"
           in reasons_of(rep, rec), reasons_of(rep, rec))

for tag, chain, review in (("C7", "point", "pending_review"),
                           ("C8", "class", "rejected")):
    rec = json_record()
    sources, auths = json_registries()
    for entity in auths:
        if entity["authorization_id"] == f"AUTH-{chain.upper()}-J13":
            entity["review_status_text"] = review
    rep = json_check(f"json_{chain}_auth_{review}", rec, sources, auths)
    check_(f"{tag} JSON {chain}授权文本复审{review} unknown",
           stats_ok(rep, *UNK1)
           and f"{chain}_authorization_review_status_text_not_approved:"
               f"{review}" in reasons_of(rep, rec), reasons_of(rep, rec))

for tag, mutate, needle in (
        ("C9", lambda a: a.update(valid_to=PAST),
         "point_authorization_valid_to_expired"),
        ("C10", lambda a: a.update(revoked_at=NOW, status="revoked"),
         "point_authorization_revoked"),
        ("C11", lambda a: a.update(valid_from=FUTURE, valid_to=FUTURE2),
         "point_authorization_valid_from_not_yet_effective"),
        ("C12", lambda a: a.update(scope_text="forbidden"),
         "point_auth_scope_text_not_allowed:forbidden")):
    rec = json_record()
    # 自填 scope 仍写 allowed, 注册表实体决定结果 (C12 另报 mismatch).
    sources, auths = json_registries()
    for entity in auths:
        if entity["authorization_id"] == "AUTH-POINT-J13":
            mutate(entity)
    rep = json_check(f"json_point_auth_{tag}", rec, sources, auths)
    check_(f"{tag} JSON授权{needle} unknown不污染真实total",
           stats_ok(rep, *UNK1)
           and any(needle in r for r in reasons_of(rep, rec)),
           reasons_of(rep, rec))

rec = json_record()
rep = json_check("json_all_chains_registry_verified", rec)
cls = rep["classification"][rec["record_id"]]
check_("C13 JSON四链独立完整授权正确绑定才real",
       stats_ok(rep, *REAL1)
       and rep["point_classification"]["JP-J13"] == ["real"]
       and rep["json_source_registry_verifiable"] is True
       and rep["json_source_registry_counts"]
       == {"sources": 4, "authorizations": 4}
       and rep["source_counts_by_classification"]["real"]
       == {"SRC-CORPUS-J13": 1}
       and rep["point_source_counts_by_classification"]["real"]
       == {"SRC-POINT-J13": 1}
       and rep["admin_source_counts_by_classification"]["real"]
       == {"SRC-ADMIN-J13": 1}
       and rep["class_source_counts_by_classification"]["real"]
       == {"SRC-CLASS-J13": 1}
       and len({cls["source_chain"][k]["source_id"] for k in CHAINS}) == 4
       and all(cls["source_chain"][k]["problems"] == []
               and cls["source_chain"][k]["authorization"]["source_id"]
               == cls["source_chain"][k]["source_id"] for k in CHAINS),
       cls)

rec = json_record()
rep = json_check("json_empty_registries", rec, [], [])
check_("C14 JSON空注册表fail-closed实体不存在unknown",
       stats_ok(rep, *UNK1)
       and "corpus_source_not_found:SRC-CORPUS-J13" in reasons_of(rep, rec)
       and "corpus_authorization_not_found:AUTH-CORPUS-J13"
       in reasons_of(rep, rec), reasons_of(rep, rec))

rec = json_record()
rec["source_authorization_id"] = "AUTH-POINT-J13"  # 与 corpus source 不绑
rep = json_check("json_corpus_auth_binding_mismatch", rec)
check_("C15 JSON corpus授权与记录source_id绑定不符unknown",
       stats_ok(rep, *UNK1)
       and any(r.startswith("corpus_authorization_source_mismatch:")
               for r in reasons_of(rep, rec)), reasons_of(rep, rec))

rec = json_record()
sources, auths = json_registries()
for entity in sources:
    if entity["source_id"] == "SRC-CLASS-J13":
        entity["pending_text"] = 1
rep = json_check("json_class_source_pending_text", rec, sources, auths)
check_("C16 JSON来源pending_text=1 unknown",
       stats_ok(rep, *UNK1)
       and "class_source_pending_review_text" in reasons_of(rep, rec),
       reasons_of(rep, rec))

rec = json_record()
rec["point_source_review_status_text"] = "approved"  # 自填 approved
sources, auths = json_registries()
for entity in sources:
    if entity["source_id"] == "SRC-POINT-J13":
        entity["review_status_text"] = "pending_review"
rep = json_check("json_self_approved_registry_pending", rec, sources, auths)
check_("C17 JSON自填approved但注册表pending_review仍unknown",
       stats_ok(rep, *UNK1)
       and "point_source_review_status_text_not_approved:pending_review"
       in reasons_of(rep, rec), reasons_of(rep, rec))

real_rec = json_record("JMIX")
unknown_rec = json_record("JMIXU")
unknown_rec["admin_source_id"] = "SRC-GHOST-JMIXU"
synth_rec = json_record("JMIXS")
synth_rec["source_license"] = "Synthetic-License"
sources, auths = json_registries("JMIX")
rep = check([real_rec, unknown_rec, synth_rec], source_registry=sources,
            authorization_registry=auths)
evidence["json_mixed_real_unknown_synthetic"] = rep
check_("C18 JSON混合真实/未知/合成隔离未知不污染真实total_points",
       stats_ok(rep, {"real": 1, "synthetic": 1, "unknown": 1},
                {"real": 1, "synthetic": 1, "unknown": 1}, 1, 1)
       and rep["point_classification"]["JP-JMIX"] == ["real"]
       and rep["point_classification"]["JP-JMIXU"] == ["unknown"]
       and rep["point_classification"]["JP-JMIXS"] == ["synthetic"],
       rep["classification_counts"])

# CLI: 顶层 dict 带注册表可 real; 纯数组无注册表 unknown.
cli_in = os.path.join(tmp, "json_cli.json")
sources, auths = json_registries()
with open(cli_in, "w", encoding="utf-8") as f:
    json.dump({"records": [json_record()], "source_registry": sources,
               "authorization_registry": auths}, f, ensure_ascii=False)
cli_ok = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"), cli_in],
    capture_output=True, text=True, timeout=120)
with open(cli_in, "w", encoding="utf-8") as f:
    json.dump([json_record()], f, ensure_ascii=False)
cli_no = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"), cli_in],
    capture_output=True, text=True, timeout=120)
rep_ok = json.loads(cli_ok.stdout) if cli_ok.returncode == 0 else {}
rep_no = json.loads(cli_no.stdout) if cli_no.returncode == 0 else {}
evidence["json_cli_with_registry"] = rep_ok
evidence["json_cli_without_registry"] = rep_no
check_("C19 CLI JSON带注册表real无注册表unknown",
       rep_ok.get("real_dialect_data") == 1
       and rep_ok.get("coverage_summary_points", {}).get("total_points")
       == 1
       and rep_no.get("real_dialect_data") == 0
       and rep_no.get("classification_counts", {}).get("unknown") == 1
       and rep_no.get("coverage_summary_points", {}).get("total_points")
       == 0, (cli_ok.returncode, cli_no.returncode))

dispose(tmp)
passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": len(blocked_list), "blocked_items": blocked_list,
               "note": "test-constructed records/points/registries only; "
                       "real-provenance chains verify statistics logic "
                       "and are not real dialect coverage; real dialect "
                       "data collected = 0",
               "real_dialect_data_collected": 0,
               "evidence": evidence, "results": results},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS failed={failed} "
      f"blocked={len(blocked_list)} json={JSON_PATH}")
sys.exit(2 if blocked_list else (0 if failed == 0 else 1))
