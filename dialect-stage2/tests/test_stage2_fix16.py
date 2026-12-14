#!/usr/bin/env python3
# S04 第二阶段 fix16: Python/SQLite 日期时区基准统一 UTC 回归.
#
# 问题: Python _date_problem 此前用 datetime.date.today()
# (本地时区), SQLite date('now') 为 UTC; 本地与 UTC 日期不
# 一致时 (如 UTC+8 已进下一天而 UTC 未切换) expires_at /
# valid_from / valid_to 边界判定分叉.
# fix16: Python 基准日只由 _utc_today() 以
# datetime.datetime.now(datetime.timezone.utc).date() 取得,
# 与 SQLite date('now') (UTC) 同基准; check()/check_db()
# 入口只解析一次可注入 as_of_date (date / 严格字符串 /
# 带时区 datetime 按 UTC 换算), 传给 DB 来源 expires_at、
# DB 授权 valid_from/valid_to、JSON 来源/授权注册表、
# SQL 有效授权候选集 (命名参数 :as_of_date) 与 TEMP 遮蔽
# 的 schema 视图, 全部同一 UTC 基准日, 不依赖真实系统
# 时间即可确定性复现午夜边界. NULL 按 schema v7 可空.
# 全部测试构造数据, 真实方言数据采集仍为 0; "真实口径"
# 记录仅验证统计逻辑, 不是真实方言覆盖.
# 用法: python3 tests/test_stage2_fix16.py [json_path]
import datetime, inspect, json, os, sqlite3, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import (
    check, check_db, _date_problem, _resolve_as_of_date,
    _strict_date_sql, _utc_today, _valid_auth_sql)

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix16_results.json")
results, blocked_list = [], []
evidence = {"sqlite_version_python": sqlite3.sqlite_version,
            "strict_date_sql_expression": _strict_date_sql("x"),
            "valid_auth_sql_default": _valid_auth_sql("'SRC-X'"),
            "valid_auth_sql_injected": _valid_auth_sql(
                "'SRC-X'", as_of_date="2027-01-15")}
UTC = datetime.timezone.utc
PLUS8 = datetime.timezone(datetime.timedelta(hours=8))
AS_OF = "2027-01-15"          # 未来基准日 (真实时钟在 2026 年)
DAY_BEFORE = "2027-01-14"
DAY_AFTER = "2027-01-16"
PAST = "2019-01-15"           # 宽有效期下界 (插入守卫可通过)
FUTURE = "2028-01-15"         # 宽有效期上界
CHAINS = ("corpus", "point", "admin", "class")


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


def stats_ok(rep, classification, point_counts, total_points, real_data,
             as_of=None):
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
        and rep.get("date_basis") == "UTC"
        and (as_of is None or rep.get("as_of_date") == as_of)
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

# ===== A. 静态检查: UTC 单一基准, 历史机制不回退 =====
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
schema_src = open(os.path.join(ROOT, "schema.sql"),
                  encoding="utf-8").read()
check_("A1 Python基准日只由UTC时钟取得无本地日期读取",
       "datetime.datetime.now(datetime.timezone.utc).date()" in qc_src
       and "date.today" not in qc_src
       and "localtime" not in qc_src
       and "datetime.datetime.now()" not in qc_src
       and "datetime.now()" not in qc_src
       and "_utc_today" in qc_src and "_resolve_as_of_date" in qc_src)
check_("A2 SQL候选集缺省date('now')为UTC且可注入:as_of_date命名参数",
       "date('now')" in _valid_auth_sql("'SRC-X'")
       and ":as_of_date" not in _valid_auth_sql("'SRC-X'")
       and "date(:as_of_date)" in _valid_auth_sql(
           "'SRC-X'", as_of_date=AS_OF)
       and "date('now')" not in _valid_auth_sql(
           "'SRC-X'", as_of_date=AS_OF)
       and "date({expr}, '+0 days') = {expr}" in qc_src)
check_("A3 check/check_db提供可注入as_of_date且报告标注UTC基准",
       "as_of_date" in inspect.signature(check).parameters
       and "as_of_date" in inspect.signature(check_db).parameters
       and "as_of_date" in inspect.signature(_date_problem).parameters
       and '"date_basis": "UTC"' in qc_src
       and "CREATE TEMP VIEW" in qc_src
       and "--as-of-date" in qc_src)
check_("A4 fix11/fix12/fix13/fix14/fix15机制标记不回退",
       "rmtree" not in guard_src and "scan_tree" in guard_src
       and "admin_data_version_alone_does_not_prove_real_point" in qc_src
       and "_source_review_status_text_not_approved" in qc_src
       and "json_source_registry_unverifiable" in qc_src
       and "_parse_strict_date" in qc_src
       and "_source_expiry_invalid_date" in qc_src
       and "_auth_candidates_by_source" in qc_src
       and "date({expr}, '+0 days') = {expr}" in qc_src)
check_("A5 schema v7三日期字段可空未改且视图date('now')为UTC",
       "  expires_at TEXT,\n" in schema_src
       and "  valid_from TEXT,\n  valid_to TEXT,\n" in schema_src
       and "expires_at TEXT NOT NULL" not in schema_src
       and "valid_from TEXT NOT NULL" not in schema_src
       and "valid_to TEXT NOT NULL" not in schema_src
       and "date('now')" in schema_src
       and "localtime" not in schema_src)

# ===== B. UTC 午夜/UTC+8 边界: 时刻 -> 基准日 =====
# UTC+8 比 UTC 先切换 (UTC 16:00 = +8 次日 00:00); UTC 午夜
# 时 +8 已是当日 08:00, 日期不再变化且与 UTC 日期一致.
INSTANTS = [
    ("B1 UTC 23:59:59未切换基准日为当日",
     datetime.datetime(2027, 1, 14, 23, 59, 59, tzinfo=UTC),
     "2027-01-14", "2027-01-15"),
    ("B2 UTC 00:00:00已切换基准日进下一天",
     datetime.datetime(2027, 1, 15, 0, 0, 0, tzinfo=UTC),
     "2027-01-15", "2027-01-15"),
    ("B3 UTC15:59:59时UTC+8 23:59:59同日未切换",
     datetime.datetime(2027, 1, 14, 15, 59, 59, tzinfo=UTC),
     "2027-01-14", "2027-01-14"),
    ("B4 UTC未切换但UTC+8已进下一天(UTC16:00=+8次日00:00)基准仍UTC日",
     datetime.datetime(2027, 1, 14, 16, 0, 0, tzinfo=UTC),
     "2027-01-14", "2027-01-15"),
    ("B5 UTC20:00时UTC+8次日04:00基准仍UTC日不随本地进位",
     datetime.datetime(2027, 1, 14, 20, 0, 0, tzinfo=UTC),
     "2027-01-14", "2027-01-15"),
    ("B6 UTC刚切换00:00时UTC+8已08:00日期未再变且与UTC一致",
     datetime.datetime(2027, 1, 15, 0, 0, 0, tzinfo=UTC),
     "2027-01-15", "2027-01-15"),
    ("B7 UTC+8 07:59:59(UTC前日23:59:59)基准为UTC前日",
     datetime.datetime(2027, 1, 15, 7, 59, 59, tzinfo=PLUS8),
     "2027-01-14", "2027-01-15"),
    ("B8 UTC+8 08:00:00(UTC 00:00:00)基准进UTC当日",
     datetime.datetime(2027, 1, 15, 8, 0, 0, tzinfo=PLUS8),
     "2027-01-15", "2027-01-15"),
    ("B9 UTC+8本地午夜00:00不触发基准切换(UTC仍前日16:00)",
     datetime.datetime(2027, 1, 15, 0, 0, 0, tzinfo=PLUS8),
     "2027-01-14", "2027-01-15"),
]
instant_matrix = {}
for name, instant, expect_utc, expect_plus8 in INSTANTS:
    resolved = _resolve_as_of_date(instant).isoformat()
    plus8_date = instant.astimezone(PLUS8).date().isoformat()
    instant_matrix[name] = {
        "instant_utc": instant.astimezone(UTC).isoformat(),
        "instant_plus8": instant.astimezone(PLUS8).isoformat(),
        "resolved_as_of": resolved, "plus8_local_date": plus8_date}
    check_(name, resolved == expect_utc and plus8_date == expect_plus8
           and _utc_today(instant).isoformat() == expect_utc,
           instant_matrix[name])
evidence["utc_instant_matrix"] = instant_matrix

check_("B10 as_of_date的date/严格字符串/带时区datetime解析一致",
       _resolve_as_of_date(datetime.date(2027, 1, 15)).isoformat() == AS_OF
       and _resolve_as_of_date(AS_OF).isoformat() == AS_OF
       and _resolve_as_of_date(datetime.datetime(
           2027, 1, 15, 8, 0, tzinfo=PLUS8)).isoformat() == AS_OF)
for name, bad in (("B11 as_of_date不存在日历日期拒绝不回落本地日期",
                   "2027-02-30"),
                  ("B12 as_of_date非日期字符串拒绝", "not-a-date")):
    try:
        _resolve_as_of_date(bad)
        raised = False
    except ValueError:
        raised = True
    check_(name, raised, bad)

mem = sqlite3.connect(":memory:")
sqlite_before = mem.execute("SELECT date('now')").fetchone()[0]
py_utc = _utc_today().isoformat()
sqlite_after = mem.execute("SELECT date('now')").fetchone()[0]
evidence["default_utc_today"] = {
    "python_utc": py_utc, "sqlite_date_now_before": sqlite_before,
    "sqlite_date_now_after": sqlite_after}
check_("B13 缺省Python UTC日期与SQLite date('now')同基准",
       py_utc in (sqlite_before, sqlite_after),
       evidence["default_utc_today"])

# Python 边界语义: 等于基准日仍有效.
check_("B14 Python expires_at/valid_to等于基准日未过期前一日过期",
       _date_problem("point", "source", AS_OF, "expiry",
                     as_of_date=AS_OF) is None
       and _date_problem("point", "authorization_valid_to", AS_OF,
                         "valid_to", as_of_date=AS_OF) is None
       and _date_problem("point", "source", DAY_BEFORE, "expiry",
                         as_of_date=AS_OF)
       == f"point_source_expired:{DAY_BEFORE}"
       and _date_problem("point", "authorization_valid_to", DAY_BEFORE,
                         "valid_to", as_of_date=AS_OF)
       == f"point_authorization_valid_to_expired:{DAY_BEFORE}")
check_("B15 Python valid_from等于基准日已生效晚于基准未生效",
       _date_problem("point", "authorization_valid_from", AS_OF,
                     "valid_from", as_of_date=AS_OF) is None
       and _date_problem("point", "authorization_valid_from", DAY_AFTER,
                         "valid_from", as_of_date=AS_OF)
       == f"point_authorization_valid_from_not_yet_effective:{DAY_AFTER}")
check_("B16 Python三日期NULL可空在任意基准日均放行",
       all(_date_problem("point", label, None, kind, as_of_date=asof)
           is None
           for label, kind in (("source", "expiry"),
                               ("authorization_valid_from", "valid_from"),
                               ("authorization_valid_to", "valid_to"))
           for asof in ("2020-01-01", AS_OF, "2030-01-01")))

# ===== C. SQL 有效授权候选集直接参数化核验 =====
mem.executescript(
    "CREATE TABLE source_authorization(auth_id TEXT, source_id TEXT,"
    " status TEXT, review_status_text TEXT, scope_text TEXT,"
    " pending_text INT, revoked_at TEXT, valid_from TEXT,"
    " valid_to TEXT);")
SQL_AUTHS = [
    ("AUTH-FROM-EQ", AS_OF, None), ("AUTH-FROM-LATE", DAY_AFTER, None),
    ("AUTH-TO-EQ", None, AS_OF), ("AUTH-TO-EARLY", None, DAY_BEFORE),
    ("AUTH-NULL", None, None), ("AUTH-INVALID", "2027-02-30", None),
]
for auth_id, vf, vt in SQL_AUTHS:
    mem.execute(
        "INSERT INTO source_authorization VALUES(?,?,?,?,?,?,?,?,?)",
        (auth_id, "SRC-" + auth_id, "granted", "approved", "allowed",
         0, None, vf, vt))
sql_matrix = {}
for auth_id, vf, vt in SQL_AUTHS:
    sid = "SRC-" + auth_id
    # source_expr 为 SQL 表达式; 以字面量表达式 + 命名参数执行.
    got = mem.execute(
        "SELECT " + _valid_auth_sql(f"'{sid}'", as_of_date=AS_OF),
        {"as_of_date": AS_OF}).fetchone()[0]
    sql_matrix[auth_id] = {"valid_from": vf, "valid_to": vt,
                           "candidate_at_as_of": got}
evidence["sql_candidate_matrix"] = sql_matrix
check_("C1 SQL候选valid_from=基准日选中晚于基准排除与Python一致",
       sql_matrix["AUTH-FROM-EQ"]["candidate_at_as_of"] == "AUTH-FROM-EQ"
       and sql_matrix["AUTH-FROM-LATE"]["candidate_at_as_of"] is None,
       sql_matrix)
check_("C2 SQL候选valid_to=基准日选中早于基准排除与Python一致",
       sql_matrix["AUTH-TO-EQ"]["candidate_at_as_of"] == "AUTH-TO-EQ"
       and sql_matrix["AUTH-TO-EARLY"]["candidate_at_as_of"] is None,
       sql_matrix)
check_("C3 SQL候选NULL可空选中且非法日期2027-02-30仍排除(fix15保留)",
       sql_matrix["AUTH-NULL"]["candidate_at_as_of"] == "AUTH-NULL"
       and sql_matrix["AUTH-INVALID"]["candidate_at_as_of"] is None,
       sql_matrix)
# 同一授权随注入基准日翻转, 不随真实时钟.
flip = {}
for asof in (DAY_BEFORE, AS_OF, DAY_AFTER):
    flip[asof] = mem.execute(
        "SELECT " + _valid_auth_sql("'SRC-AUTH-FROM-EQ'",
                                    as_of_date=asof),
        {"as_of_date": asof}).fetchone()[0]
evidence["sql_candidate_flip"] = flip
check_("C4 SQL候选随注入基准日翻转(前日排除/当日后选中)",
       flip == {DAY_BEFORE: None, AS_OF: "AUTH-FROM-EQ",
                DAY_AFTER: "AUTH-FROM-EQ"}, flip)

# ===== DB 构造器 (测试构造数据, 原始 SQL, 沿用 fix15 方式) =====
NOW = _utc_today().isoformat()
DEFAULT = object()
tmp = tempfile.mkdtemp(prefix="fix16-db-")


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
               "basis='fix16 utc date basis test' WHERE id=1")
    db.commit()
    setup(db)
    db.commit()
    db.close()
    return path


def recheck(name, path, as_of):
    rep = check_db(path, as_of_date=as_of)
    evidence[name] = rep
    return rep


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


# ===== D. DB point 链边界: 同一 DB 随注入基准日翻转 =====
path = build_db("db_point_valid_from_eq",
                complete_setup("D1", {"point": {"valid_from": AS_OF,
                                                "valid_to": None}}))
rep = recheck("db_point_valid_from_before", path, DAY_BEFORE)
cls = rep["classification"]["R-D1"]
check_("D1 DB valid_from晚于基准日(基准前日)unknown候选为空total不污染",
       stats_ok(rep, *UNK1, as_of=DAY_BEFORE)
       and source_counts_ok(rep, "D1", "unknown")
       and f"point_authorization_valid_from_not_yet_effective:{AS_OF}"
       in cls["reasons"]
       and cls["source_chain"]["point"]["valid_auth_id"] is None
       and chain_ok_others(cls, "point"), cls["reasons"])
rep = recheck("db_point_valid_from_at", path, AS_OF)
cls = rep["classification"]["R-D1"]
check_("D2 DB valid_from=基准日real候选选中total=1",
       stats_ok(rep, *REAL1, as_of=AS_OF)
       and source_counts_ok(rep, "D1", "real")
       and cls["source_chain"]["point"]["valid_auth_id"]
       == "AUTH-SRC-POINT-D1"
       and all(cls["source_chain"][k]["problems"] == [] for k in CHAINS),
       cls["reasons"])
rep = recheck("db_point_valid_from_after", path, DAY_AFTER)
check_("D3 DB valid_from早于基准日(基准次日)仍real",
       stats_ok(rep, *REAL1, as_of=DAY_AFTER)
       and rep["classification"]["R-D1"]["class"] == "real")

path = build_db("db_point_valid_to_eq",
                complete_setup("D2", {"point": {"valid_from": None,
                                                "valid_to": AS_OF}}))
for tag, asof, expected, cls_name in (
        ("D4", DAY_BEFORE, REAL1, "real"), ("D5", AS_OF, REAL1, "real")):
    rep = recheck(f"db_point_valid_to_{tag}", path, asof)
    cls = rep["classification"]["R-D2"]
    check_(f"{tag} DB valid_to=基准日{'前日' if tag == 'D4' else '当日'}"
           "未过期real候选选中",
           stats_ok(rep, *expected, as_of=asof)
           and cls["source_chain"]["point"]["valid_auth_id"]
           == "AUTH-SRC-POINT-D2", cls["reasons"])
rep = recheck("db_point_valid_to_after", path, DAY_AFTER)
cls = rep["classification"]["R-D2"]
check_("D6 DB valid_to早于基准日(基准次日)unknown过期候选为空total=0",
       stats_ok(rep, *UNK1, as_of=DAY_AFTER)
       and source_counts_ok(rep, "D2", "unknown")
       and f"point_authorization_valid_to_expired:{AS_OF}" in cls["reasons"]
       and cls["source_chain"]["point"]["valid_auth_id"] is None
       and chain_ok_others(cls, "point"), cls["reasons"])

path = build_db("db_point_expires_eq",
                complete_setup("D3", {"point": {"expires_at": AS_OF}}))
rep = recheck("db_point_expires_at", path, AS_OF)
check_("D7 DB来源expires_at=基准日当日未过期real",
       stats_ok(rep, *REAL1, as_of=AS_OF)
       and rep["classification"]["R-D3"]["class"] == "real")
rep = recheck("db_point_expires_after", path, DAY_AFTER)
cls = rep["classification"]["R-D3"]
check_("D8 DB来源expires_at早于基准日unknown过期total不污染",
       stats_ok(rep, *UNK1, as_of=DAY_AFTER)
       and f"point_source_expired:{AS_OF}" in cls["reasons"]
       and chain_ok_others(cls, "point"), cls["reasons"])

path = build_db("db_point_nulls", complete_setup("D4", {
    chain: {"expires_at": None, "valid_from": None, "valid_to": None}
    for chain in CHAINS}))
for tag, asof in (("D9", "2020-01-01"), ("D10", "2030-01-01")):
    rep = recheck(f"db_point_nulls_{tag}", path, asof)
    cls = rep["classification"]["R-D4"]
    check_(f"{tag} DB三日期NULL可空在基准日{asof}real候选选中",
           stats_ok(rep, *REAL1, as_of=asof)
           and cls["source_chain"]["point"]["valid_auth_id"]
           == "AUTH-SRC-POINT-D4", cls["reasons"])

# ===== E. 四链独立核验同一 UTC 基准 =====
for idx, chain in enumerate(("point", "admin", "class")):
    tag = f"E{1 + idx * 2}"
    path = build_db(f"db_e_{chain}_valid_from_eq",
                    complete_setup(tag, {chain: {"valid_from": AS_OF,
                                                 "valid_to": None}}))
    rep = recheck(f"db_{chain}_valid_from_before", path, DAY_BEFORE)
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链valid_from晚于基准unknown其余三链无问题",
           stats_ok(rep, *UNK1, as_of=DAY_BEFORE)
           and source_counts_ok(rep, tag, "unknown")
           and f"{chain}_authorization_valid_from_not_yet_effective:{AS_OF}"
           in cls["reasons"]
           and cls["source_chain"][chain]["valid_auth_id"] is None
           and chain_ok_others(cls, chain), cls["reasons"])
    rep = recheck(f"db_{chain}_valid_from_at", path, AS_OF)
    cls = rep["classification"][f"R-{tag}"]
    check_(f"E{2 + idx * 2} DB {chain}链valid_from=基准日real四链全过",
           stats_ok(rep, *REAL1, as_of=AS_OF)
           and cls["source_chain"][chain]["valid_auth_id"]
           == f"AUTH-SRC-{chain.upper()}-{tag}"
           and all(cls["source_chain"][k]["problems"] == []
                   for k in CHAINS), cls["reasons"])

# corpus 链插入守卫以真实 date('now') 校验, valid_from 边界
# 用可插入的过去日期构造, 再以注入基准日翻转 (真实时钟下
# 该授权早已生效, 结果翻转只能来自注入基准).
CORPUS_FROM = "2026-01-15"
path = build_db("db_corpus_valid_from_eq", complete_setup(
    "E7", {"corpus": {"valid_from": CORPUS_FROM, "valid_to": None}}))
rep = recheck("db_corpus_valid_from_before", path, "2026-01-14")
cls = rep["classification"]["R-E7"]
check_("E7 DB corpus链valid_from晚于注入基准unknown其余三链无问题",
       stats_ok(rep, *UNK1, as_of="2026-01-14")
       and f"corpus_authorization_valid_from_not_yet_effective:"
           f"{CORPUS_FROM}" in cls["reasons"]
       and "auth_not_currently_valid" in cls["reasons"]
       and cls["source_chain"]["corpus"]["valid_auth_id"] is None
       and chain_ok_others(cls, "corpus"), cls["reasons"])
rep = recheck("db_corpus_valid_from_at", path, CORPUS_FROM)
cls = rep["classification"]["R-E7"]
check_("E8 DB corpus链valid_from=注入基准日real四链全过",
       stats_ok(rep, *REAL1, as_of=CORPUS_FROM)
       and cls["source_chain"]["corpus"]["valid_auth_id"]
       == "AUTH-SRC-CORPUS-E7"
       and all(cls["source_chain"][k]["problems"] == [] for k in CHAINS),
       cls["reasons"])

path = build_db("db_corpus_valid_to_eq", complete_setup(
    "E9", {"corpus": {"valid_from": None, "valid_to": AS_OF}}))
rep = recheck("db_corpus_valid_to_at", path, AS_OF)
check_("E9 DB corpus链valid_to=基准日real可用集同基准",
       stats_ok(rep, *REAL1, as_of=AS_OF)
       and rep["classification"]["R-E9"]["class"] == "real")
rep = recheck("db_corpus_valid_to_after", path, DAY_AFTER)
cls = rep["classification"]["R-E9"]
check_("E10 DB corpus链valid_to早于基准unknown过期可用集total=0",
       stats_ok(rep, *UNK1, as_of=DAY_AFTER)
       and f"corpus_authorization_valid_to_expired:{AS_OF}"
       in cls["reasons"]
       and cls["source_chain"]["corpus"]["valid_auth_id"] is None
       and chain_ok_others(cls, "corpus"), cls["reasons"])

for idx, chain in enumerate(CHAINS):
    tag = f"E{11 + idx}"
    path = build_db(f"db_e_{chain}_expires_eq",
                    complete_setup(tag, {chain: {"expires_at": AS_OF}}))
    rep = recheck(f"db_{chain}_expires_after", path, DAY_AFTER)
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链expires_at早于基准unknown其余三链无问题",
           stats_ok(rep, *UNK1, as_of=DAY_AFTER)
           and source_counts_ok(rep, tag, "unknown")
           and f"{chain}_source_expired:{AS_OF}" in cls["reasons"]
           and chain_ok_others(cls, chain), cls["reasons"])

for idx, chain in enumerate(("admin", "class")):
    tag = f"E{15 + idx}"
    path = build_db(f"db_e_{chain}_valid_to_eq", complete_setup(
        tag, {chain: {"valid_from": None, "valid_to": AS_OF}}))
    rep = recheck(f"db_{chain}_valid_to_after", path, DAY_AFTER)
    cls = rep["classification"][f"R-{tag}"]
    check_(f"{tag} DB {chain}链valid_to早于基准unknown候选为空",
           stats_ok(rep, *UNK1, as_of=DAY_AFTER)
           and f"{chain}_authorization_valid_to_expired:{AS_OF}"
           in cls["reasons"]
           and cls["source_chain"][chain]["valid_auth_id"] is None
           and chain_ok_others(cls, chain), cls["reasons"])

# ===== F. JSON/DB 同基准同口径 =====
def json_record(tag="J16"):
    rec = {"record_id": f"j16-{tag}", "point_id": f"JP-{tag}",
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


def json_registries(tag="J16", overrides=None):
    overrides = overrides or {}
    sources, auths = [], []
    for chain in CHAINS:
        sid = f"SRC-{chain.upper()}-{tag}"
        proof = ("test-constructed-corpus-proof" if chain == "corpus"
                 else f"test-constructed-{chain}-proof")
        ov = overrides.get(chain, {})
        sources.append({
            "source_id": sid, "name": f"测试构造{chain}来源",
            "source_type": "public_dataset",
            "license": "Test-Constructed-License-1.0",
            "authorization_proof": proof, "rights_status": "confirmed",
            "revoked_at": None, "expires_at": ov.get("expires_at"),
            "review_status_text": "approved", "pending_text": 0})
        auths.append({
            "authorization_id": f"AUTH-{chain.upper()}-{tag}",
            "source_id": sid, "status": "granted",
            "review_status_text": "approved", "scope_text": "allowed",
            "valid_from": ov.get("valid_from", PAST),
            "valid_to": ov.get("valid_to", FUTURE),
            "revoked_at": None, "pending_text": 0})
    return sources, auths


def json_rep(name, overrides, as_of, tag="J16"):
    rec = json_record(tag)
    sources, auths = json_registries(tag, overrides)
    rep = check([rec], source_registry=sources,
                authorization_registry=auths, as_of_date=as_of)
    evidence[name] = rep
    return rec, rep


PARITY = [
    ("F1", {"point": {"valid_from": AS_OF, "valid_to": None}},
     DAY_BEFORE, UNK1,
     f"point_authorization_valid_from_not_yet_effective:{AS_OF}"),
    ("F2", {"point": {"valid_from": AS_OF, "valid_to": None}},
     AS_OF, REAL1, None),
    ("F3", {"point": {"valid_from": None, "valid_to": AS_OF}},
     AS_OF, REAL1, None),
    ("F4", {"point": {"valid_from": None, "valid_to": AS_OF}},
     DAY_AFTER, UNK1, f"point_authorization_valid_to_expired:{AS_OF}"),
    ("F5", {"point": {"expires_at": AS_OF}}, AS_OF, REAL1, None),
    ("F6", {"point": {"expires_at": AS_OF}}, DAY_AFTER, UNK1,
     f"point_source_expired:{AS_OF}"),
    ("F7", {chain: {"expires_at": None, "valid_from": None,
                    "valid_to": None} for chain in CHAINS},
     "2030-01-01", REAL1, None),
    ("F8", {"corpus": {"valid_from": AS_OF, "valid_to": None}},
     DAY_BEFORE, UNK1,
     f"corpus_authorization_valid_from_not_yet_effective:{AS_OF}"),
]
for tag, overrides, asof, expected, needle in PARITY:
    # DB 侧 corpus valid_from=未来日期无法插入 (守卫用真实
    # date('now')); F8 的 DB 对照改用 E7 同型过去日期构造.
    if tag == "F8":
        db_path = build_db("parity_db_F8", complete_setup(
            "F8", {"corpus": {"valid_from": CORPUS_FROM,
                              "valid_to": None}}))
        db_rep = recheck("parity_db_F8_rep", db_path, "2026-01-14")
        rec, j_rep = json_rep("parity_json_F8", {
            "corpus": {"valid_from": CORPUS_FROM, "valid_to": None}},
            "2026-01-14")
        needle = (f"corpus_authorization_valid_from_not_yet_effective:"
                  f"{CORPUS_FROM}")
        asof = "2026-01-14"
    else:
        db_path = build_db(f"parity_db_{tag}",
                           complete_setup(tag, overrides))
        db_rep = recheck(f"parity_db_{tag}_rep", db_path, asof)
        rec, j_rep = json_rep(f"parity_json_{tag}", overrides, asof)
    db_cls = db_rep["classification"][f"R-{tag}"]
    json_cls = j_rep["classification"][rec["record_id"]]
    same = (
        db_rep["classification_counts"] == j_rep["classification_counts"]
        and db_rep["point_classification_counts"]
        == j_rep["point_classification_counts"]
        and db_rep["coverage_summary_points"]["total_points"]
        == j_rep["coverage_summary_points"]["total_points"]
        and db_rep["real_dialect_data"] == j_rep["real_dialect_data"]
        and db_rep["as_of_date"] == j_rep["as_of_date"] == asof
        and db_cls["class"] == json_cls["class"])
    check_(f"{tag} JSON/DB同注入基准{asof}分类一致({db_cls['class']})",
           stats_ok(db_rep, *expected, as_of=asof)
           and stats_ok(j_rep, *expected, as_of=asof) and same
           and (needle is None or (needle in db_cls["reasons"]
                                   and needle in json_cls["reasons"])),
           (db_cls["reasons"], json_cls["reasons"]))

# ===== G. 时刻注入 check_db/check: UTC 午夜翻转 =====
path = build_db("db_instant_valid_from", complete_setup(
    "G1", {"point": {"valid_from": AS_OF, "valid_to": None}}))
for tag, instant, expected, asof in (
        ("G1", datetime.datetime(2027, 1, 14, 23, 59, 59, tzinfo=UTC),
         UNK1, DAY_BEFORE),
        ("G2", datetime.datetime(2027, 1, 15, 0, 0, 0, tzinfo=UTC),
         REAL1, AS_OF),
        ("G3", datetime.datetime(2027, 1, 15, 7, 59, 59, tzinfo=PLUS8),
         UNK1, DAY_BEFORE),
        ("G4", datetime.datetime(2027, 1, 15, 8, 0, 0, tzinfo=PLUS8),
         REAL1, AS_OF)):
    rep = check_db(path, as_of_date=instant)
    evidence[f"db_instant_{tag}"] = rep
    check_(f"{tag} DB时刻注入{instant.isoformat()}按UTC基准{asof}分类",
           stats_ok(rep, *expected, as_of=asof), rep["classification_counts"])
for tag, instant, expected, asof in (
        ("G5", datetime.datetime(2027, 1, 15, 7, 59, 59, tzinfo=PLUS8),
         UNK1, DAY_BEFORE),
        ("G6", datetime.datetime(2027, 1, 15, 8, 0, 0, tzinfo=PLUS8),
         REAL1, AS_OF)):
    rec, rep = json_rep(f"json_instant_{tag}",
                        {"point": {"valid_from": AS_OF, "valid_to": None}},
                        instant)
    check_(f"{tag} JSON时刻注入{instant.isoformat()}按UTC基准{asof}分类",
           stats_ok(rep, *expected, as_of=asof), rep["classification_counts"])

# ===== H. 孤立方言点同基准 =====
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


path = build_db("db_orphan_valid_from", orphan_setup(
    "H1", {"point": {"valid_from": AS_OF, "valid_to": None}}))
rep = recheck("db_orphan_valid_from_before", path, DAY_BEFORE)
detail = rep["point_classification_detail"]["P-H1"]
check_("H1 DB孤立点valid_from晚于基准unknown不计真实total_points",
       rep["point_classification"]["P-H1"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and rep["real_dialect_data"] == 0
       and f"point_authorization_valid_from_not_yet_effective:{AS_OF}"
       in detail["reasons"]
       and detail["source_chain"]["point"]["valid_auth_id"] is None,
       detail["reasons"])
rep = recheck("db_orphan_valid_from_at", path, AS_OF)
check_("H2 DB孤立点valid_from=基准日计真实total_points",
       rep["point_classification"]["P-H1"] == ["real"]
       and rep["coverage_summary_points"]["total_points"] == 1
       and rep["real_dialect_data"] == 0)
path = build_db("db_orphan_admin_expires", orphan_setup(
    "H3", {"admin": {"expires_at": AS_OF}}))
rep = recheck("db_orphan_admin_expires_after", path, DAY_AFTER)
detail = rep["point_classification_detail"]["P-H3"]
check_("H3 DB孤立点admin链expires_at早于基准unknown不计total",
       rep["point_classification"]["P-H3"] == ["unknown"]
       and rep["coverage_summary_points"]["total_points"] == 0
       and f"admin_source_expired:{AS_OF}" in detail["reasons"],
       detail["reasons"])
path = build_db("db_orphan_nulls", orphan_setup("H4", {
    "point": {"expires_at": None, "valid_from": None, "valid_to": None},
    "admin": {"expires_at": None, "valid_from": None, "valid_to": None},
    "class": {"expires_at": None, "valid_from": None, "valid_to": None}}))
rep = recheck("db_orphan_nulls_far", path, "2030-01-01")
check_("H4 DB孤立点三链NULL可空远期基准仍计真实total_points",
       rep["point_classification"]["P-H4"] == ["real"]
       and rep["coverage_summary_points"]["total_points"] == 1)

# ===== I. 混合隔离 + 基准翻转, total_points 不被污染 =====
def _mixed_db(db):
    complete_setup("I1")(db)
    complete_setup("I1U", {"point": {"valid_from": AS_OF,
                                     "valid_to": None}})(db)
    auth = add_source(db, "SRC-SYN16", lic="Synthetic-License",
                      proof="synthetic-proof", name="合成来源")
    add_admin(db, "ADM-SYN16", "SRC-SYN16", version="synthetic")
    add_class(db, "CLS-SYN16", "SRC-SYN16")
    add_point(db, "P-SYN16", "ADM-SYN16", "SRC-SYN16", "CLS-SYN16",
              name="合成测试点")
    add_record(db, "R-SYN16", "P-SYN16", "ADM-SYN16", "CLS-SYN16",
               "SRC-SYN16", auth)


path = build_db("db_mixed_as_of", _mixed_db)
rep = recheck("db_mixed_before", path, DAY_BEFORE)
check_("I1 DB混合真实/未生效未知/合成隔离真实total_points不被污染",
       stats_ok(rep, {"real": 1, "synthetic": 1, "unknown": 1},
                {"real": 1, "synthetic": 1, "unknown": 1}, 1, 1,
                as_of=DAY_BEFORE)
       and rep["point_classification"]["P-I1"] == ["real"]
       and rep["point_classification"]["P-I1U"] == ["unknown"]
       and rep["point_classification"]["P-SYN16"] == ["synthetic"]
       and rep["classification"]["R-I1U"]["source_chain"]["point"]
       ["valid_auth_id"] is None,
       rep["classification_counts"])
rep = recheck("db_mixed_at", path, AS_OF)
check_("I2 DB同一混合库基准日到达后未知转真实total_points=2合成仍隔离",
       stats_ok(rep, {"real": 2, "synthetic": 1, "unknown": 0},
                {"real": 2, "synthetic": 1, "unknown": 0}, 2, 2,
                as_of=AS_OF)
       and rep["point_classification"]["P-I1U"] == ["real"],
       rep["classification_counts"])

# ===== J. CLI --as-of-date / 缺省 UTC / 非法基准 fail-closed =====
cli_path = os.path.join(tmp, "db_point_valid_from_eq.sqlite")
for tag, cli_asof, expected_total, expected_cls in (
        ("J1", DAY_BEFORE, 0, "unknown"), ("J2", AS_OF, 1, "real")):
    cli = subprocess.run(
        [sys.executable, os.path.join(ROOT, "tools",
                                      "dialect_quality_check.py"),
         "--db", cli_path, "--as-of-date", cli_asof],
        capture_output=True, text=True, timeout=120)
    cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
    evidence[f"db_cli_{tag}"] = cli_rep
    check_(f"{tag} CLI DB --as-of-date {cli_asof}分类{expected_cls}"
           f"total={expected_total}标注UTC",
           cli_rep.get("as_of_date") == cli_asof
           and cli_rep.get("date_basis") == "UTC"
           and cli_rep.get("classification", {}).get("R-D1", {})
           .get("class") == expected_cls
           and cli_rep.get("coverage_summary_points", {})
           .get("total_points") == expected_total,
           cli.returncode)

rec = json_record("J16")
sources, auths = json_registries(
    "J16", {"point": {"valid_from": AS_OF, "valid_to": None}})
json_file = os.path.join(tmp, "cli_records.json")
src_file = os.path.join(tmp, "cli_sources.json")
auth_file = os.path.join(tmp, "cli_auths.json")
for fp, payload in ((json_file, [rec]), (src_file, sources),
                    (auth_file, auths)):
    with open(fp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     json_file, "--source-registry", src_file,
     "--authorization-registry", auth_file,
     f"--as-of-date={DAY_BEFORE}"],
    capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
evidence["json_cli_J3"] = cli_rep
check_("J3 CLI JSON --as-of-date=基准前日unknown标注UTC基准",
       cli_rep.get("as_of_date") == DAY_BEFORE
       and cli_rep.get("date_basis") == "UTC"
       and cli_rep.get("classification_counts", {}).get("unknown") == 1
       and cli_rep.get("coverage_summary_points", {}).get("total_points")
       == 0, cli.returncode)

rep_default = check_db(cli_path)
evidence["db_default_as_of"] = {
    "as_of_date": rep_default["as_of_date"],
    "date_basis": rep_default["date_basis"],
    "python_utc_today": _utc_today().isoformat()}
check_("J4 DB缺省基准为当前UTC日期并标注date_basis=UTC",
       rep_default["date_basis"] == "UTC"
       and rep_default["as_of_date"] in (
           sqlite_before, sqlite_after, _utc_today().isoformat()),
       evidence["db_default_as_of"])
rec, rep_default_json = json_rep("json_default_as_of", {}, None)
check_("J5 JSON缺省基准为当前UTC日期并标注date_basis=UTC",
       rep_default_json["date_basis"] == "UTC"
       and rep_default_json["as_of_date"] in (
           sqlite_before, sqlite_after, _utc_today().isoformat()),
       rep_default_json["as_of_date"])

for tag, fn in (("J6", lambda: check_db(cli_path,
                                        as_of_date="2027-02-30")),
                ("J7", lambda: check([], as_of_date="not-a-date"))):
    try:
        fn()
        raised = False
    except ValueError:
        raised = True
    check_(f"{tag} 非法as_of_date fail-closed抛错不回落本地日期", raised)

dispose(tmp)
passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": len(blocked_list), "blocked_items": blocked_list,
               "sqlite_version_python": sqlite3.sqlite_version,
               "date_basis": "UTC",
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
