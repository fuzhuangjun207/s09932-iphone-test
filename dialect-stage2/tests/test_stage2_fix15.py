#!/usr/bin/env python3
# S04 第二阶段 fix15: SQLite 旧版本日期规范化兼容性回归.
#
# P1: fix14 _strict_date_sql 仅靠 date(x)=x; 旧版 SQLite (实测
# 官方 3.37.2 amalgamation) date('2026-02-30') 不规范化、原样
# 返回, 不存在的日历日期可通过 SQL 有效授权候选集. fix15 叠加
# date(x, '+0 days') = x 强制规范化再比较, 不依赖 date() 默认
# 规范化行为; 保留 length=10、年份非 0000、NULL 按 schema v7
# 可空语义、有效期边界比较. SQL 与 Python _parse_strict_date
# 边界逐值对照; 非法日期不得进入 SQL 有效授权候选集, 不得污染
# real_dialect_data / coverage total_points / 来源统计.
# 覆盖 DB 来源 expires_at、授权 valid_from/valid_to、corpus/
# point/admin/class 四链、孤立方言点、corpus 绑定授权、JSON/DB
# 分类一致性. 全部测试构造数据, 真实方言数据采集仍为 0.
# 可选环境 DIALECT_OLD_SQLITE_BIN 指向旧版 sqlite3 二进制时,
# 另以该二进制实测同一 SQL 表达式矩阵 (证据记录其版本).
# 用法: python3 tests/test_stage2_fix15.py [json_path]
import datetime, json, os, sqlite3, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import (check, check_db, _parse_strict_date,
                                   _date_problem, _strict_date_sql)

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix15_results.json")
results, blocked_list = [], []
evidence = {"sqlite_version_python": sqlite3.sqlite_version,
            "strict_date_sql_expression": _strict_date_sql("x")}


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
INVALID = ["2026-02-30", "2026-02-31", "2026-04-31", "2026-06-31",
           "2025-02-29", "not-a-date", "2026-13-40", "", "   ",
           "2026-02-28T00:00:00"]
LEGAL = ["2024-02-29", "2026-02-28", "2028-02-29"]

# ===== A. 静态检查: 强制规范化在生产检查器内, 历史机制不回退 =====
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
schema_src = open(os.path.join(ROOT, "schema.sql"),
                  encoding="utf-8").read()
check_("A1 SQL严格日期叠加'+0 days'强制规范化不依赖date()默认规范化",
       all(k in qc_src for k in (
           "_strict_date_sql", "length({expr}) = 10",
           "date({expr}) = {expr}",
           "date({expr}, '+0 days') = {expr}",
           "substr({expr}, 1, 4) <> '0000'",
           '_strict_date_sql("va.valid_from")',
           '_strict_date_sql("va.valid_to")')))
check_("A2 fix11/fix12/fix13/fix14机制标记不回退",
       "rmtree" not in guard_src and "scan_tree" in guard_src
       and "admin_data_version_alone_does_not_prove_real_point" in qc_src
       and "_source_review_status_text_not_approved" in qc_src
       and "json_source_registry_unverifiable" in qc_src
       and "_parse_strict_date" in qc_src
       and "_source_expiry_invalid_date" in qc_src
       and "_auth_candidates_by_source" in qc_src)
check_("A3 schema v7三日期字段可空未改",
       "  expires_at TEXT,\n" in schema_src
       and "  valid_from TEXT,\n  valid_to TEXT,\n" in schema_src
       and "expires_at TEXT NOT NULL" not in schema_src
       and "valid_from TEXT NOT NULL" not in schema_src
       and "valid_to TEXT NOT NULL" not in schema_src)

# ===== B. SQL 表达式与 Python 严格解析逐值边界一致 =====
mem = sqlite3.connect(":memory:")
expr = _strict_date_sql("x")
sql_matrix = {}
for value in INVALID + LEGAL + ["0000-01-01", "2026-00-10",
                                "2026-01-00", "2099-02-30"]:
    sql_val = mem.execute(
        f"SELECT {expr} FROM (SELECT ? AS x)", (value,)).fetchone()[0]
    py_ok = _parse_strict_date(value) is not None
    sql_matrix[value] = {"sql": sql_val, "python_strict_ok": py_ok,
                         "date_default": mem.execute(
                             "SELECT date(?)", (value,)).fetchone()[0],
                         "date_plus0": mem.execute(
                             "SELECT date(?, '+0 days')",
                             (value,)).fetchone()[0]}
    check_(f"B SQL/Python严格日期边界一致 {value!r} -> "
           f"{'合法' if py_ok else '拒绝'}",
           bool(sql_val) is py_ok, sql_matrix[value])
evidence["sql_python_matrix_current_sqlite"] = sql_matrix
null_sql = mem.execute(
    f"SELECT {expr} FROM (SELECT NULL AS x)").fetchone()[0]
check_("B-NULL SQL严格表达式对NULL非真且Python按可空语义放行",
       null_sql is None
       and _date_problem("point", "source_expiry", None, "expiry") is None
       and _date_problem("point", "authorization_valid_from", None,
                         "valid_from") is None
       and _date_problem("point", "authorization_valid_to", None,
                         "valid_to") is None,
       null_sql)

old_bin = os.environ.get("DIALECT_OLD_SQLITE_BIN")
if old_bin:
    def old_query(sql):
        out = subprocess.run([old_bin, ":memory:", sql],
                             capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()
    old_version = old_query("SELECT sqlite_version();")
    old_matrix = {}
    for value in INVALID + LEGAL + ["2099-02-30"]:
        lit = "'" + value.replace("'", "''") + "'"
        old_matrix[value] = {
            "date_default": old_query(f"SELECT date({lit});") or None,
            "date_plus0": old_query(
                f"SELECT date({lit}, '+0 days');") or None,
            "strict_expr": old_query(
                f"SELECT {_strict_date_sql(lit)};")}
    evidence["old_sqlite"] = {"binary": old_bin, "version": old_version,
                              "matrix": old_matrix}
    check_(f"B-OLD 旧版SQLite {old_version} 实测严格表达式拒绝不存在"
           "日历日期且放行合法闰日",
           all(old_matrix[v]["strict_expr"] in ("0", "")
               for v in INVALID + ["2099-02-30"])
           and all(old_matrix[v]["strict_expr"] == "1" for v in LEGAL)
           and old_matrix["2026-02-30"]["date_default"] == "2026-02-30"
           and old_matrix["2026-02-30"]["date_plus0"] == "2026-03-02",
           old_matrix["2026-02-30"])
else:
    evidence["old_sqlite"] = {"binary": None,
                              "note": "DIALECT_OLD_SQLITE_BIN unset; "
                                      "structural '+0 days' check only"}
    check_("B-OLD 严格表达式含'+0 days'强制规范化(旧版实测见证据)",
           "date({expr}, '+0 days') = {expr}" in qc_src
           and "+0 days" in expr, expr)

# ===== DB 构造器 (测试构造数据, 原始 SQL, 沿用 fix14 方式) =====
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
DEFAULT = object()
tmp = tempfile.mkdtemp(prefix="fix15-db-")


def add_source(db, sid, expires_at=None, valid_from=DEFAULT,
               valid_to=DEFAULT, lic="Test-Constructed-License-1.0",
               proof=None, name=None):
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
               "basis='fix15 sqlite date compat test' WHERE id=1")
    db.commit()
    setup(db)
    db.commit()
    db.close()
    rep = check_db(path)
    evidence[name] = rep
    return path, rep


def complete_setup(prefix, overrides=None):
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


# ===== C. DB 来源 expires_at 非法矩阵 (point 链隔离) =====
for idx, value in enumerate(INVALID):
    tag = f"C{idx + 1}"
    _, rep = build_db(f"db_source_expires_{tag}",
                      complete_setup(tag, {"point": {"expires_at": value}}))
    cls = rep["classification"][f"R-{tag}"]
    needle = f"point_source_expiry_invalid_date:{value}"
    check_(f"{tag} DB来源expires_at={value!r} unknown不污染真实total/来源统计",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and needle in cls["reasons"]
           and needle in cls["source_chain"]["point"]["problems"]
           and chain_ok_others(cls, "point"), cls["reasons"])

# ===== D. DB 授权 valid_from 非法矩阵: 不得进入 SQL 候选集 =====
for idx, value in enumerate(INVALID):
    tag = f"D{idx + 1}"
    _, rep = build_db(
        f"db_auth_valid_from_{tag}",
        complete_setup(tag, {"point": {"valid_from": value,
                                       "valid_to": None}}))
    cls = rep["classification"][f"R-{tag}"]
    needle = f"point_authorization_valid_from_invalid_date:{value}"
    check_(f"{tag} DB授权valid_from={value!r} SQL候选为空unknown不污染真实total",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and needle in cls["reasons"]
           and "point_source_authorization_missing_or_invalid"
           in cls["reasons"]
           and cls["source_chain"]["point"]["valid_auth_id"] is None
           and chain_ok_others(cls, "point"), cls["reasons"])

# ===== E. DB 授权 valid_to 非法矩阵: 不得进入 SQL 候选集 =====
for idx, value in enumerate(INVALID):
    tag = f"E{idx + 1}"
    _, rep = build_db(
        f"db_auth_valid_to_{tag}",
        complete_setup(tag, {"point": {"valid_from": None,
                                       "valid_to": value}}))
    cls = rep["classification"][f"R-{tag}"]
    needle = f"point_authorization_valid_to_invalid_date:{value}"
    check_(f"{tag} DB授权valid_to={value!r} SQL候选为空unknown不污染真实total",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and needle in cls["reasons"]
           and "point_source_authorization_missing_or_invalid"
           in cls["reasons"]
           and cls["source_chain"]["point"]["valid_auth_id"] is None
           and chain_ok_others(cls, "point"), cls["reasons"])

# ===== F. 合法闰日/月末/NULL 边界 =====
for tag, kwargs, note in (
        ("F1", {"valid_from": "2024-02-29", "valid_to": None},
         "valid_from合法闰日2024-02-29"),
        ("F2", {"valid_from": "2026-02-28", "valid_to": None},
         "valid_from合法月末2026-02-28"),
        ("F3", {"valid_from": None, "valid_to": "2028-02-29"},
         "valid_to合法未来闰日2028-02-29"),
        ("F4", {"expires_at": "2028-02-29"},
         "来源expires_at合法未来闰日2028-02-29"),
        ("F5", {"expires_at": None, "valid_from": None,
                "valid_to": None},
         "expires_at/valid_from/valid_to全NULL可空语义")):
    _, rep = build_db(f"db_legal_{tag}",
                      complete_setup(tag, {"point": kwargs}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB{note}允许real且SQL候选选中",
           stats_ok(rep, *REAL1) and source_counts_ok(rep, tag, "real")
           and cls["source_chain"]["point"]["valid_auth_id"]
           == f"AUTH-SRC-POINT-{tag}"
           and all(cls["source_chain"][k]["problems"] == []
                   for k in CHAINS), cls["reasons"])

_, rep = build_db("db_legal_expired_F6",
                  complete_setup("F6", {"point": {
                      "valid_from": None, "valid_to": "2026-02-28"}}))
cls = rep["classification"]["R-F6"]
check_("F6 DB valid_to=2026-02-28合法日期但已过期报expired非invalid",
       stats_ok(rep, *UNK1)
       and "point_authorization_valid_to_expired:2026-02-28"
       in cls["reasons"]
       and not any("invalid_date" in r for r in cls["reasons"])
       and cls["source_chain"]["point"]["valid_auth_id"] is None,
       cls["reasons"])

# ===== G. 四条来源链统一: 来源/授权不存在日历日期 =====
for idx, chain in enumerate(CHAINS):
    tag = f"G{1 + idx}"
    # corpus 链记录插入守卫按字符串比较有效期, 过去字符串的非法
    # 日期在插入层即被拦; 用未来字符串的不存在日期 2099-02-30
    # 构造, 检查器仍须以 invalid_date 拒绝 (其余链用 2026-02-30).
    bad = "2099-02-30" if chain == "corpus" else "2026-02-30"
    _, rep = build_db(
        f"db_{chain}_source_feb30",
        complete_setup(tag, {chain: {"expires_at": bad}}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链来源expires_at={bad} unknown其余三链无问题",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and f"{chain}_source_expiry_invalid_date:{bad}"
           in cls["reasons"]
           and chain_ok_others(cls, chain), cls["reasons"])

for idx, chain in enumerate(CHAINS):
    tag = f"G{5 + idx}"
    kwargs = ({"valid_to": "2099-02-30"} if chain == "corpus"
              else {"valid_from": "2026-02-30", "valid_to": None})
    needle = (f"{chain}_authorization_valid_to_invalid_date:2099-02-30"
              if chain == "corpus" else
              f"{chain}_authorization_valid_from_invalid_date:2026-02-30")
    _, rep = build_db(f"db_{chain}_auth_feb30",
                      complete_setup(tag, {chain: kwargs}))
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链授权不存在日历日期 unknown且SQL候选为空",
           stats_ok(rep, *UNK1) and source_counts_ok(rep, tag, "unknown")
           and needle in cls["reasons"]
           and cls["source_chain"][chain]["valid_auth_id"] is None
           and chain_ok_others(cls, chain), cls["reasons"])

# ===== H. 孤立方言点统计 =====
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
    tag = f"H{1 + idx}"
    _, rep = build_db(
        f"db_orphan_{chain}_feb30",
        orphan_setup(tag, {chain: {"expires_at": "2026-02-30"}}))
    detail = rep["point_classification_detail"][f"P-{tag}"]
    check_(f"{tag} DB孤立点{chain}链expires_at=2026-02-30 unknown不计真实total_points",
           rep["classification_counts"]
           == {"real": 0, "synthetic": 0, "unknown": 0}
           and rep["point_classification"][f"P-{tag}"] == ["unknown"]
           and rep["point_classification_counts"]
           == {"real": 0, "synthetic": 0, "unknown": 1}
           and rep["coverage_summary_points"]["total_points"] == 0
           and rep["real_dialect_data"] == 0
           and f"{chain}_source_expiry_invalid_date:2026-02-30"
           in detail["reasons"]
           and rep["point_source_counts_by_point_classification"]
           ["unknown"] == {f"SRC-POINT-{tag}": 1}, detail["reasons"])

_, rep = build_db("db_orphan_auth_feb30",
                  orphan_setup("H4", {"point": {
                      "valid_from": "2026-02-30", "valid_to": None}}))
detail = rep["point_classification_detail"]["P-H4"]
check_("H4 DB孤立点point链授权valid_from=2026-02-30 unknown候选为空不计total",
       rep["point_classification"]["P-H4"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0
       and "point_authorization_valid_from_invalid_date:2026-02-30"
       in detail["reasons"]
       and detail["source_chain"]["point"]["valid_auth_id"] is None,
       detail["reasons"])

_, rep = build_db("db_orphan_legal_leap",
                  orphan_setup("H5", {
                      "point": {"expires_at": "2028-02-29",
                                "valid_from": "2024-02-29"},
                      "admin": {"expires_at": "2028-02-29"},
                      "class": {"expires_at": "2028-02-29"}}))
detail = rep["point_classification_detail"]["P-H5"]
check_("H5 DB孤立点三链合法闰日计真实total_points",
       rep["point_classification"]["P-H5"] == ["real"]
       and rep["point_classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0}
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["real_dialect_data"] == 0
       and all(detail["source_chain"][k]["problems"] == []
               for k in ("point", "admin", "class")), detail["reasons"])

# ===== I. SQL 候选集排除与 corpus 绑定授权 =====
def _invalid_from_plus_valid(db):
    complete_setup("I1", {"point": {"valid_from": "2026-02-30",
                                    "valid_to": None}})(db)
    add_extra_auth(db, "AUTH-EXTRA-VALID-I1", "SRC-POINT-I1")


_, rep = build_db("db_invalid_from_excluded_valid_exists",
                  _invalid_from_plus_valid)
cls = rep["classification"]["R-I1"]
check_("I1 DB valid_from=2026-02-30授权被SQL候选集排除同源合法授权可real",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-EXTRA-VALID-I1"
       and cls["source_chain"]["point"]["problems"] == [],
       cls["reasons"])


def _invalid_to_plus_valid(db):
    complete_setup("I2", {"point": {"valid_from": None,
                                    "valid_to": "2026-04-31"}})(db)
    add_extra_auth(db, "AUTH-EXTRA-VALID-I2", "SRC-POINT-I2")


_, rep = build_db("db_invalid_to_excluded_valid_exists",
                  _invalid_to_plus_valid)
cls = rep["classification"]["R-I2"]
check_("I2 DB valid_to=2026-04-31授权被SQL候选集排除同源合法授权可real",
       stats_ok(rep, *REAL1)
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-EXTRA-VALID-I2"
       and cls["source_chain"]["point"]["problems"] == [],
       cls["reasons"])


def _bound_feb30_other_valid(db):
    complete_setup("I3", {"corpus": {"valid_to": "2099-02-30"}})(db)
    add_extra_auth(db, "AUTH-EXTRA-VALID-I3", "SRC-CORPUS-I3")


_, rep = build_db("db_corpus_bound_feb30_other_valid",
                  _bound_feb30_other_valid)
cls = rep["classification"]["R-I3"]
check_("I3 DB corpus绑定授权valid_to=2099-02-30 unknown即使同源另有合法授权",
       stats_ok(rep, *UNK1)
       and "corpus_authorization_valid_to_invalid_date:2099-02-30"
       in cls["reasons"]
       and "auth_not_currently_valid" in cls["reasons"]
       and cls["source_chain"]["corpus"]["valid_auth_id"]
       == "AUTH-EXTRA-VALID-I3", cls["reasons"])

# ===== J. JSON/DB 分类一致性 (point 链同一组日期) =====
def json_record(tag="J15"):
    rec = {"record_id": f"j15-{tag}", "point_id": f"JP-{tag}",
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


def json_registries(tag="J15", point_expires=None, point_vf=DEFAULT,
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


for tag, db_kw, json_kw, expected, needle in (
        ("J1", {"expires_at": "2026-02-30"},
         {"point_expires": "2026-02-30"}, UNK1,
         "point_source_expiry_invalid_date:2026-02-30"),
        ("J2", {"valid_from": "2025-02-29", "valid_to": None},
         {"point_vf": "2025-02-29", "point_vt": None}, UNK1,
         "point_authorization_valid_from_invalid_date:2025-02-29"),
        ("J3", {"valid_from": "2024-02-29", "valid_to": None},
         {"point_vf": "2024-02-29", "point_vt": None}, REAL1, None),
        ("J4", {"expires_at": "2028-02-29"},
         {"point_expires": "2028-02-29"}, REAL1, None),
        ("J5", {"expires_at": None, "valid_from": None,
                "valid_to": None},
         {"point_expires": None, "point_vf": None, "point_vt": None},
         REAL1, None),
        ("J6", {"valid_from": None, "valid_to": "2026-06-31"},
         {"point_vf": None, "point_vt": "2026-06-31"}, UNK1,
         "point_authorization_valid_to_invalid_date:2026-06-31")):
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

# ===== K. 混合隔离 + CLI =====
def _mixed_db(db):
    complete_setup("K1")(db)
    complete_setup("K1U", {"point": {"valid_from": "2026-02-30",
                                     "valid_to": None}})(db)
    auth = add_source(db, "SRC-SYN15", lic="Synthetic-License",
                      proof="synthetic-proof", name="合成来源")
    add_admin(db, "ADM-SYN15", "SRC-SYN15", version="synthetic")
    add_class(db, "CLS-SYN15", "SRC-SYN15")
    add_point(db, "P-SYN15", "ADM-SYN15", "SRC-SYN15", "CLS-SYN15",
              name="合成测试点")
    add_record(db, "R-SYN15", "P-SYN15", "ADM-SYN15", "CLS-SYN15",
               "SRC-SYN15", auth)


_, rep = build_db("db_mixed_real_feb30_unknown_synthetic", _mixed_db)
check_("K1 DB混合真实/2026-02-30未知/合成隔离真实total_points不被污染",
       stats_ok(rep, {"real": 1, "synthetic": 1, "unknown": 1},
                {"real": 1, "synthetic": 1, "unknown": 1}, 1, 1)
       and rep["point_classification"]["P-K1"] == ["real"]
       and rep["point_classification"]["P-K1U"] == ["unknown"]
       and rep["point_classification"]["P-SYN15"] == ["synthetic"]
       and "point_authorization_valid_from_invalid_date:2026-02-30"
       in rep["classification"]["R-K1U"]["reasons"]
       and rep["classification"]["R-K1U"]["source_chain"]["point"]
       ["valid_auth_id"] is None,
       rep["classification_counts"])

cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     "--db", os.path.join(tmp, "db_auth_valid_from_D1.sqlite")],
    capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
evidence["db_cli_feb30_auth"] = cli_rep
check_("K2 CLI DB valid_from=2026-02-30 unknown真实total=0具体原因",
       cli_rep.get("classification_counts", {}).get("unknown") == 1
       and cli_rep.get("coverage_summary_points", {}).get("total_points")
       == 0 and cli_rep.get("real_dialect_data") == 0
       and "point_authorization_valid_from_invalid_date:2026-02-30"
       in cli_rep.get("classification", {}).get("R-D1", {})
       .get("reasons", []),
       cli.returncode)

dispose(tmp)
passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": len(blocked_list), "blocked_items": blocked_list,
               "sqlite_version_python": sqlite3.sqlite_version,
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
