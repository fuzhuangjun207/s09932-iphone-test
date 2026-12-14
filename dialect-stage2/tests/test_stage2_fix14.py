#!/usr/bin/env python3
# S04 第二阶段 fix14: DB 来源/授权日期严格校验回归.
#
# P1-1: DB data_source.expires_at 必须严格 ISO 日期 (恰
# YYYY-MM-DD 且真实日历日期); 非法/空白/过期 -> unknown 并报
# <chain>_source_expiry_invalid_date / <chain>_source_expired.
# P1-2: DB source_authorization.valid_from/valid_to 同样严格;
# SQL 有效授权候选子查询同步严格校验 (date() 往返一致), 非法
# 授权不得进入候选集; 无有效候选时 Python 层逐条核验绑定授权
# 日期给出具体原因. corpus/point/admin/class 四链统一, JSON
# 注册表与 DB 同一 _date_problem 规则同口径.
# schema v7 中 expires_at/valid_from/valid_to 均可空: NULL 按
# 可空语义允许 (无到期/无起止界), 空字符串不是 NULL, 判非法.
# 全部测试构造数据 (真实 SQLite 文件库 + 原始 SQL), 真实方言
# 数据采集仍为 0; "真实口径"仅验证统计逻辑, 不是真实覆盖.
# 临时资源经 OwnedResources 清理.
# 用法: python3 tests/test_stage2_fix14.py [json_path]
import datetime, json, os, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import check, check_db

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix14_results.json")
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
CHAINS = ("corpus", "point", "admin", "class")

# ===== A. 静态检查: 生产检查器先修, 不是只改夹具 =====
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
schema_src = open(os.path.join(ROOT, "schema.sql"),
                  encoding="utf-8").read()
check_("A1 DB来源/授权日期严格校验在生产检查器内且无字符串截取比较",
       all(k in qc_src for k in (
           "_parse_strict_date", "_STRICT_DATE_RE", "_date_problem",
           "_auth_date_problems", "_source_expiry_invalid_date",
           "_authorization_valid_from", "_authorization_valid_to"))
       and 'str(chain["expires_at"])[:10]' not in qc_src
       and 'str(r["auth_valid_from"])[:10]' not in qc_src
       and 'str(r["auth_valid_to"])[:10]' not in qc_src
       and "value in (None, \"\")" not in qc_src)
check_("A2 SQL有效授权候选集严格日期校验且Python层给出具体原因",
       all(k in qc_src for k in (
           "_strict_date_sql", "length({expr}) = 10",
           "date({expr}) = {expr}", "substr({expr}, 1, 4) <> '0000'",
           '_strict_date_sql("va.valid_from")',
           '_strict_date_sql("va.valid_to")',
           "_auth_candidates_by_source",
           "bound_valid_from", "bound_valid_to")))
check_("A3 schema v7三日期字段可空未改且fix11/fix12/fix13机制不回退",
       "  expires_at TEXT,\n" in schema_src
       and "  valid_from TEXT,\n  valid_to TEXT,\n" in schema_src
       and "expires_at TEXT NOT NULL" not in schema_src
       and "valid_from TEXT NOT NULL" not in schema_src
       and "valid_to TEXT NOT NULL" not in schema_src
       and "rmtree" not in guard_src and "scan_tree" in guard_src
       and "admin_data_version_alone_does_not_prove_real_point" in qc_src
       and "_source_review_status_text_not_approved" in qc_src
       and "json_source_registry_unverifiable" in qc_src)

# ===== DB 构造器 (测试构造数据, 原始 SQL) =====
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
FUTURE2 = (TODAY + datetime.timedelta(days=730)).isoformat()
NOW = TODAY.isoformat()
DEFAULT = object()
tmp = tempfile.mkdtemp(prefix="fix14-db-")


def add_source(db, sid, expires_at=None, valid_from=DEFAULT,
               valid_to=DEFAULT, lic="Test-Constructed-License-1.0",
               proof=None, name=None):
    """来源+绑定授权; 日期原样写入 (含非法值), 复审 approved."""
    proof = proof if proof is not None else f"test-constructed-proof-{sid}"
    db.execute(
        "INSERT INTO data_source(source_id,name,source_type,license,"
        "commercial_use,redistribution,authorization_proof,rights_status,"
        "review_status,expires_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (sid, name or f"测试构造来源{sid}", "public_dataset", lic,
         "allowed", "allowed", proof, "confirmed", "approved",
         expires_at))
    auth_id = "AUTH-" + sid
    vf = PAST if valid_from is DEFAULT else valid_from
    vt = FUTURE if valid_to is DEFAULT else valid_to
    db.execute(
        "INSERT INTO source_authorization(auth_id,source_id,"
        "license_name,proof_ref,scope_text,status,review_status,"
        "valid_from,valid_to,revoked_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (auth_id, sid, lic, proof, "allowed", "granted", "approved",
         vf, vt, None))
    return auth_id


def add_extra_auth(db, auth_id, sid, valid_from=PAST, valid_to=FUTURE):
    db.execute(
        "INSERT INTO source_authorization(auth_id,source_id,"
        "license_name,proof_ref,scope_text,status,review_status,"
        "valid_from,valid_to,revoked_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (auth_id, sid, "Test-Constructed-License-1.0",
         f"test-constructed-proof-{sid}", "allowed", "granted",
         "approved", valid_from, valid_to, None))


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
               "basis='fix14 strict date test' WHERE id=1")
    db.commit()
    setup(db)
    db.commit()
    db.close()
    rep = check_db(path)
    evidence[name] = rep
    return path, rep


def complete_setup(prefix, overrides=None):
    """四链 source_id 互异; overrides[chain] 传给 add_source."""
    overrides = overrides or {}
    def setup(db):
        auths = {}
        for chain in CHAINS:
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


def chain_ok_others(cls, bad_chain):
    return all(cls["source_chain"][k]["problems"] == []
               for k in CHAINS if k != bad_chain)


def source_counts_ok(rep, tag, cls_name):
    return (
        rep["source_counts_by_classification"][cls_name]
        == {f"SRC-CORPUS-{tag}": 1}
        and rep["point_source_counts_by_classification"][cls_name]
        == {f"SRC-POINT-{tag}": 1}
        and rep["admin_source_counts_by_classification"][cls_name]
        == {f"SRC-ADMIN-{tag}": 1}
        and rep["class_source_counts_by_classification"][cls_name]
        == {f"SRC-CLASS-{tag}": 1})


# ===== B. DB 来源 expires_at (point 链隔离, corpus 链合法) =====
_, rep = build_db("db_source_expires_future",
                  complete_setup("B1", {"point": {"expires_at": FUTURE}}))
cls = rep["classification"]["R-B1"]
check_("B1 DB来源合法未来expires_at允许继续核验real",
       stats_ok(rep, *REAL1) and source_counts_ok(rep, "B1", "real")
       and rep["point_classification"]["P-B1"] == ["real"]
       and cls["source_chain"]["point"]["expires_at"] == FUTURE
       and all(cls["source_chain"][k]["problems"] == [] for k in CHAINS),
       cls["reasons"])

for tag, value, needle in (
        ("B2", PAST, f"point_source_expired:{PAST}"),
        ("B3", "not-a-date", "point_source_expiry_invalid_date:not-a-date"),
        ("B4", "2026-13-40", "point_source_expiry_invalid_date:2026-13-40"),
        ("B5", "2099-02-30", "point_source_expiry_invalid_date:2099-02-30"),
        ("B6", "", "point_source_expiry_invalid_date:"),
        ("B7", "   ", "point_source_expiry_invalid_date:   "),
        ("B8", FUTURE + "T00:00:00",
         f"point_source_expiry_invalid_date:{FUTURE}T00:00:00")):
    _, rep = build_db(f"db_source_expires_{tag}",
                      complete_setup(tag, {"point": {"expires_at": value}}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB来源expires_at={value!r} unknown具体原因不污染真实total",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and needle in cls["reasons"]
           and needle in cls["source_chain"]["point"]["problems"]
           and chain_ok_others(cls, "point"), cls["reasons"])

_, rep = build_db("db_source_expires_null", complete_setup("B9"))
cls = rep["classification"]["R-B9"]
check_("B9 DB来源expires_at=NULL按schema可空语义允许real",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["expires_at"] is None
       and all(cls["source_chain"][k]["problems"] == [] for k in CHAINS),
       cls["reasons"])

# ===== C. DB 授权 valid_from/valid_to (point 链隔离) =====
_, rep = build_db("db_auth_valid_range", complete_setup("C1"))
cls = rep["classification"]["R-C1"]
check_("C1 DB授权合法有效期允许real且SQL候选选中",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-SRC-POINT-C1", cls["reasons"])

for tag, kwargs, needle in (
        ("C2", {"valid_from": FUTURE, "valid_to": FUTURE2},
         f"point_authorization_valid_from_not_yet_effective:{FUTURE}"),
        ("C3", {"valid_from": None, "valid_to": PAST},
         f"point_authorization_valid_to_expired:{PAST}"),
        ("C4", {"valid_from": "not-a-date", "valid_to": None},
         "point_authorization_valid_from_invalid_date:not-a-date"),
        ("C5", {"valid_to": "not-a-date"},
         "point_authorization_valid_to_invalid_date:not-a-date"),
        ("C6", {"valid_from": "2026-02-30"},
         "point_authorization_valid_from_invalid_date:2026-02-30"),
        ("C7", {"valid_to": "2099-02-30"},
         "point_authorization_valid_to_invalid_date:2099-02-30"),
        ("C8", {"valid_from": ""},
         "point_authorization_valid_from_invalid_date:"),
        ("C9", {"valid_from": None, "valid_to": ""},
         "point_authorization_valid_to_invalid_date:"),
        ("C10", {"valid_from": "   ", "valid_to": None},
         "point_authorization_valid_from_invalid_date:   "),
        ("C11", {"valid_to": FUTURE + "T00:00:00"},
         f"point_authorization_valid_to_invalid_date:{FUTURE}T00:00:00")):
    _, rep = build_db(f"db_auth_date_{tag}",
                      complete_setup(tag, {"point": kwargs}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB授权日期{kwargs} unknown具体原因SQL候选为空不污染真实total",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and needle in cls["reasons"]
           and "point_source_authorization_missing_or_invalid"
           in cls["reasons"]
           and cls["source_chain"]["point"]["valid_auth_id"] is None
           and needle in cls["source_chain"]["point"]["problems"]
           and chain_ok_others(cls, "point"), cls["reasons"])

_, rep = build_db(
    "db_auth_null_range",
    complete_setup("C12", {"point": {"valid_from": None,
                                     "valid_to": None}}))
cls = rep["classification"]["R-C12"]
check_("C12 DB授权valid_from/valid_to=NULL按schema可空语义允许real",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-SRC-POINT-C12", cls["reasons"])


def _invalid_plus_valid_auth(db):
    complete_setup("C13", {"point": {"valid_from": "not-a-date",
                                     "valid_to": None}})(db)
    add_extra_auth(db, "AUTH-EXTRA-VALID-C13", "SRC-POINT-C13")


_, rep = build_db("db_auth_invalid_excluded_valid_exists",
                  _invalid_plus_valid_auth)
cls = rep["classification"]["R-C13"]
check_("C13 DB非法授权被SQL候选集排除且同源合法授权可real",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-EXTRA-VALID-C13"
       and cls["source_chain"]["point"]["problems"] == [],
       cls["reasons"])


def _bound_invalid_other_valid(db):
    # corpus 绑定授权 valid_to=not-a-date (schema 字符串守卫放行,
    # 检查器必须拒绝); 同 source 另有合法授权也不能洗白绑定关系.
    complete_setup("C14", {"corpus": {"valid_to": "not-a-date"}})(db)
    add_extra_auth(db, "AUTH-EXTRA-VALID-C14", "SRC-CORPUS-C14")


_, rep = build_db("db_corpus_bound_auth_invalid_other_valid",
                  _bound_invalid_other_valid)
cls = rep["classification"]["R-C14"]
check_("C14 DB corpus绑定授权非法日期unknown即使同源另有合法授权",
       stats_ok(rep, *UNK1)
       and "corpus_authorization_valid_to_invalid_date:not-a-date"
       in cls["reasons"]
       and "auth_not_currently_valid" in cls["reasons"]
       and cls["source_chain"]["corpus"]["valid_auth_id"]
       == "AUTH-EXTRA-VALID-C14", cls["reasons"])

# ===== D. 四条来源链统一严格规则 =====
for idx, chain in enumerate(CHAINS):
    tag = f"D{1 + idx}"
    _, rep = build_db(
        f"db_{chain}_source_invalid_date",
        complete_setup(tag, {chain: {"expires_at": "not-a-date"}}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链来源日期异常unknown其余三链无问题",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and f"{chain}_source_expiry_invalid_date:not-a-date"
           in cls["reasons"]
           and chain_ok_others(cls, chain), cls["reasons"])

for idx, chain in enumerate(CHAINS):
    tag = f"D{5 + idx}"
    # corpus 绑定授权以 valid_to 非法构造 (记录插入字符串守卫
    # 放行 not-a-date); 其余链以 valid_from 非法构造.
    kwargs = ({"valid_to": "not-a-date"} if chain == "corpus"
              else {"valid_from": "not-a-date", "valid_to": None})
    needle = (f"{chain}_authorization_valid_to_invalid_date:not-a-date"
              if chain == "corpus" else
              f"{chain}_authorization_valid_from_invalid_date:not-a-date")
    _, rep = build_db(f"db_{chain}_auth_invalid_date",
                      complete_setup(tag, {chain: kwargs}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链授权日期异常unknown具体原因",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and needle in cls["reasons"]
           and cls["source_chain"][chain]["valid_auth_id"] is None
           and chain_ok_others(cls, chain), cls["reasons"])

legal_all = {chain: {"expires_at": FUTURE} for chain in CHAINS}
_, rep = build_db("db_four_chains_distinct_legal_dates",
                  complete_setup("D9", legal_all))
cls = rep["classification"]["R-D9"]
check_("D9 DB四链互异但来源/授权日期均合法仍real",
       stats_ok(rep, *REAL1) and source_counts_ok(rep, "D9", "real")
       and len({cls["source_chain"][k]["source_id"] for k in CHAINS}) == 4
       and all(cls["source_chain"][k]["problems"] == []
               and cls["source_chain"][k]["expires_at"] == FUTURE
               and cls["source_chain"][k]["valid_auth_id"]
               for k in CHAINS), cls["reasons"])

# ===== E. 孤立方言点来源日期异常不计真实 total_points =====
def orphan_setup(prefix, overrides=None):
    overrides = overrides or {}
    def setup(db):
        for chain in ("point", "admin", "class"):
            add_source(db, f"SRC-{chain.upper()}-{prefix}",
                       **overrides.get(chain, {}))
        add_admin(db, f"ADM-{prefix}", f"SRC-ADMIN-{prefix}")
        add_class(db, f"CLS-{prefix}", f"SRC-CLASS-{prefix}")
        add_point(db, f"P-{prefix}", f"ADM-{prefix}",
                  f"SRC-POINT-{prefix}", f"CLS-{prefix}")
    return setup


for idx, chain in enumerate(("point", "admin", "class")):
    tag = f"E{1 + idx}"
    _, rep = build_db(
        f"db_orphan_{chain}_source_invalid_date",
        orphan_setup(tag, {chain: {"expires_at": "not-a-date"}}))
    detail = rep["point_classification_detail"][f"P-{tag}"]
    check_(f"{tag} DB孤立点{chain}链来源日期异常unknown不计真实total_points",
           rep["classification_counts"]
           == {"real": 0, "synthetic": 0, "unknown": 0}
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and rep["point_classification_counts"]
           == {"real": 0, "synthetic": 0, "unknown": 1}
           and rep["coverage_summary_points"]["total_points"] == 0
           and rep["real_dialect_data"] == 0
           and rep["contains_unknown_data"] is True
           and rep["contains_real_data"] is False
           and f"{chain}_source_expiry_invalid_date:not-a-date"
           in detail["reasons"]
           and rep["point_source_counts_by_point_classification"]
           ["unknown"] == {f"SRC-POINT-{tag}": 1}, detail["reasons"])

_, rep = build_db("db_orphan_legal_dates",
                  orphan_setup("E4", {"point": {"expires_at": FUTURE},
                                      "admin": {"expires_at": FUTURE},
                                      "class": {"expires_at": FUTURE}}))
detail = rep["point_classification_detail"]["P-E4"]
check_("E4 DB孤立点三链日期均合法计真实total_points",
       rep["point_classification"]["P-E4"] == ["real"]
       and rep["point_classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0}
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["real_dialect_data"] == 0
       and all(detail["source_chain"][k]["problems"] == []
               for k in ("point", "admin", "class")), detail["reasons"])

# ===== F. JSON/DB 同口径对照 (point 链同一组日期) =====
def json_record(tag="J14"):
    rec = {"record_id": f"j14-{tag}", "point_id": f"JP-{tag}",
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


def json_registries(tag="J14", point_expires=None, point_vf=DEFAULT,
                    point_vt=DEFAULT):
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
            "revoked_at": None,
            "expires_at": point_expires if chain == "point" else None,
            "review_status_text": "approved", "pending_text": 0})
        vf = PAST if point_vf is DEFAULT else point_vf
        vt = FUTURE if point_vt is DEFAULT else point_vt
        auths.append({
            "authorization_id": f"AUTH-{chain.upper()}-{tag}",
            "source_id": sid, "status": "granted",
            "review_status_text": "approved", "scope_text": "allowed",
            "valid_from": vf if chain == "point" else PAST,
            "valid_to": vt if chain == "point" else FUTURE,
            "revoked_at": None, "pending_text": 0})
    return sources, auths


def json_point_rep(name, **kwargs):
    rec = json_record()
    sources, auths = json_registries(**kwargs)
    rep = check([rec], source_registry=sources,
                authorization_registry=auths)
    evidence[name] = rep
    return rec, rep


# (tag, db point kwargs, json kwargs, expected stats, needle or None)
for tag, db_kw, json_kw, expected, needle in (
        ("F1", {"expires_at": FUTURE}, {"point_expires": FUTURE},
         REAL1, None),
        ("F2", {"expires_at": "not-a-date"},
         {"point_expires": "not-a-date"}, UNK1,
         "point_source_expiry_invalid_date:not-a-date"),
        ("F3", {"expires_at": PAST}, {"point_expires": PAST}, UNK1,
         f"point_source_expired:{PAST}"),
        ("F4", {"valid_from": FUTURE, "valid_to": FUTURE2},
         {"point_vf": FUTURE, "point_vt": FUTURE2}, UNK1,
         f"point_authorization_valid_from_not_yet_effective:{FUTURE}"),
        ("F5", {"valid_from": None, "valid_to": PAST},
         {"point_vf": None, "point_vt": PAST}, UNK1,
         f"point_authorization_valid_to_expired:{PAST}"),
        ("F6", {"valid_from": "not-a-date", "valid_to": None},
         {"point_vf": "not-a-date", "point_vt": None}, UNK1,
         "point_authorization_valid_from_invalid_date:not-a-date"),
        ("F7", {"expires_at": ""}, {"point_expires": ""}, UNK1,
         "point_source_expiry_invalid_date:"),
        ("F8", {"valid_from": None, "valid_to": None},
         {"point_vf": None, "point_vt": None}, REAL1, None)):
    _, db_rep = build_db(f"parity_db_{tag}",
                         complete_setup(tag, {"point": db_kw}))
    rec, json_rep = json_point_rep(f"parity_json_{tag}", **json_kw)
    db_cls = db_rep["classification"][f"R-{tag}"]
    json_cls = json_rep["classification"][rec["record_id"]]
    same = (
        db_rep["classification_counts"]
        == json_rep["classification_counts"]
        and db_rep["point_classification_counts"]
        == json_rep["point_classification_counts"]
        and db_rep["coverage_summary_points"]["total_points"]
        == json_rep["coverage_summary_points"]["total_points"]
        and db_rep["real_dialect_data"] == json_rep["real_dialect_data"]
        and db_cls["class"] == json_cls["class"])
    check_(f"{tag} JSON/DB同组日期分类一致({db_cls['class']})同口径",
           stats_ok(db_rep, *expected) and stats_ok(json_rep, *expected)
           and same
           and (needle is None or (needle in db_cls["reasons"]
                                   and needle in json_cls["reasons"])),
           (db_cls["reasons"], json_cls["reasons"]))

# ===== G. 混合隔离 + CLI =====
def _mixed_db(db):
    complete_setup("G1")(db)
    complete_setup("G1U", {"point": {"expires_at": "not-a-date"}})(db)
    auth = add_source(db, "SRC-SYN14", lic="Synthetic-License",
                      proof="synthetic-proof", name="合成来源")
    add_admin(db, "ADM-SYN14", "SRC-SYN14", version="synthetic")
    add_class(db, "CLS-SYN14", "SRC-SYN14")
    add_point(db, "P-SYN14", "ADM-SYN14", "SRC-SYN14", "CLS-SYN14",
              name="合成测试点")
    add_record(db, "R-SYN14", "P-SYN14", "ADM-SYN14", "CLS-SYN14",
               "SRC-SYN14", auth)


_, rep = build_db("db_mixed_real_unknown_invalid_synthetic", _mixed_db)
check_("G1 DB混合真实/非法日期未知/合成隔离真实total_points不被污染",
       stats_ok(rep, {"real": 1, "synthetic": 1, "unknown": 1},
                {"real": 1, "synthetic": 1, "unknown": 1}, 1, 1)
       and rep["point_classification"]["P-G1"] == ["real"]
       and rep["point_classification"]["P-G1U"] == ["unknown"]
       and rep["point_classification"]["P-SYN14"] == ["synthetic"]
       and "point_source_expiry_invalid_date:not-a-date"
       in rep["classification"]["R-G1U"]["reasons"],
       rep["classification_counts"])

cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     "--db", os.path.join(tmp, "db_source_expires_B3.sqlite")],
    capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
evidence["db_cli_invalid_source_date"] = cli_rep
check_("G2 CLI DB非法来源日期unknown真实total=0具体原因",
       cli_rep.get("classification_counts", {}).get("unknown") == 1
       and cli_rep.get("coverage_summary_points", {}).get("total_points")
       == 0 and cli_rep.get("real_dialect_data") == 0
       and "point_source_expiry_invalid_date:not-a-date" in cli_rep.get(
           "classification", {}).get("R-B3", {}).get("reasons", []),
       cli.returncode)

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
