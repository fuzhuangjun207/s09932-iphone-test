#!/usr/bin/env python3
"""方言语料数据质量检查 (stdlib only; S04 第二阶段 fix16 版).

两种输入:
  1) JSON 数组文件: 每条语料 dict, 字段见 schema.sql corpus_record, 可选
     lexicon_key, 权利/同意字段, 以及来源性质追溯字段 (source_id/
     source_authorization_id/admin_code/class_id/source_license/
     source_rights_status/auth_scope_*/consent_id/consent_document_ref/
     speaker_point_id/collected_at/corpus_origin 等).
  2) --db <sqlite>: 读 schema 库的可用视图/覆盖视图/审计/墓碑做一致性检查.

fix11 P1-2 混合数据统计隔离 (逐条记录/逐数据来源, 不再整库清零):
  每条记录按其自身来源链分类为 synthetic / real / unknown:
   - synthetic: 任一明确合成标记 (合成许可证/证明/同意文档/区划
     data_version/方言点名/音频 synthetic:// 引用/AI 草稿等);
     只进 synthetic_fixture_* 统计, 永不进真实采集/覆盖/当地
     核验/真实录音/训练/导出.
   - real: 来源/区划/方言点/语料分类/发音人/同意/授权关系完整
     可追溯且无合成标记; 按原授权/真实性等级/当地核验/用途规则
     正常统计, 混合库中不被合成记录清零.
   - unknown: 无法证明来源性质 (来源链缺失/不完整); 标未知/待
     核验, 只进 unknown_* 统计, 不冒充真实, 也不冒充合成.
  --synthetic-fixture 语义: 调用方声明输入含合成夹具. 它只影响
  JSON 输入中完全无来源追溯字段的记录 (按声明归合成) 与报告的
  synthetic_fixture_declared 标记; 不能掩盖混合库中来源链完整的
  真实记录, 也不能把来源不明的记录洗成合成或真实.
  real_dialect_data 按实际符合真实统计条件的记录计算, 不写死 0.
  业务一致性/授权/待审/撤回/权限检查全部保留.

fix12 P1 来源链整改 (无来源方言点不能认定真实):
  语料 (corpus_record.source_id) / 方言点 (dialect_point.source_id) /
  行政区划 (admin_division.source_id) / 语料分类
  (dialect_classification.source_id) 四条来源链分别获取、分别核验,
  不混为一个来源, 不假设同一 source_id; 允许不同来源, 但每条链都须
  来源记录存在、许可证与授权证明齐全、权利 confirmed、未撤销/未
  过期/无待复审, 且有 granted+文本复审 approved+scope_text allowed
  且在有效期内的授权记录. 任一链 source_id 缺失/来源不存在/权利
  未确认/授权无效 -> unknown 并给出具体原因, 不计真实覆盖
  (含 coverage_summary_points.total_points 真实口径).
  admin_division.data_version 只是区划数据版本标记, 本身不构成
  来源证明: 无记录、无 point_source_id 的孤立方言点一律 unknown,
  不得仅凭 data_version 认定 real. 合成方言点只进
  synthetic_fixture_*; 未知只进 unknown_*.

fix13 P1-1 DB 四链文本复审: corpus/point/admin/class 四条链分别
  JOIN 各自 data_source.review_status_text 并分别提取 (不串用),
  _chain_problems 必须同时满足 review_status_text=approved、
  pending_text=0、rights_status=confirmed、许可证/授权证明齐全、
  未撤销未过期, 且存在绑定该 source_id 的有效文本授权
  (granted+授权文本复审 approved+scope_text allowed+无待复审+
  未撤销+在有效期内; corpus 授权另与记录绑定). 非 approved/缺失
  -> unknown 并给具体原因. 四链允许 source_id 互异, 不退回同源.

fix13 P1-2 JSON 可信边界: 记录自填 source_id/authorization_id/
  granted/approved/许可证/证明字符串只是待核验声明, 不是证明.
  JSON 判 real 必须另有可验证来源注册表 + 授权注册表 (由可信
  调用方以 check(..., source_registry=..., authorization_registry=...)
  或顶层 {"records": [...], "source_registry": [...],
  "authorization_registry": [...]} 或 CLI --source-registry/
  --authorization-registry 独立文件提供; 注册表本身是调用方断言的
  可信参考数据, 检查器只核验记录与注册表实体的一致性/绑定,
  不能证明注册表外部真实性). 来源实体须含 source_id/名称/类型/
  许可证/授权证明/权利状态/撤销/到期/review_status_text/
  pending_text; 授权实体须含 authorization_id/source_id/授权
  状态/review_status_text/scope_text/valid_from/valid_to/撤销/
  pending_text. 逐链验证来源与授权实体存在、授权 source_id 与
  该链 source_id 完全匹配、granted、文本复审 approved、
  scope_text allowed、未撤销、无待复审、在有效期; corpus 授权
  还须与记录 source_authorization_id 绑定且 source_id 与
  corpus_record.source_id 一致. 无注册表/实体不存在/绑定不符
  -> fail-closed unknown (json_source_registry_unverifiable 或
  具体原因), 虚假 ID 不能证明存在. JSON 规则不宽于 DB.

fix14 P1 DB/JSON 日期严格校验: data_source.expires_at 与
  source_authorization.valid_from/valid_to 不再字符串截取/比较.
  非 NULL 日期必须恰为 YYYY-MM-DD 且为真实日历日期 (拒绝
  not-a-date、2026-13-40、2026-02-30、空/空白字符串、带时间
  后缀/非规范格式); schema v7 中三字段均可空, NULL 按可空语义
  允许 (无到期/无起止界), 不擅自改 schema. 来源过期报
  <chain>_source_expired, 非法报
  <chain>_source_expiry_invalid_date; 授权非法/过期/未生效报
  <chain>_authorization_valid_from|valid_to_invalid_date、
  <chain>_authorization_valid_to_expired、
  <chain>_authorization_valid_from_not_yet_effective. DB 有效授权
  SQL 子查询同步严格校验 (length=10 且 date(x)=x 往返一致且
  年份非 0000, 再与 date('now') 比较), 非法授权不得进入候选集;
  无有效候选时 Python 层另查绑定该 source_id 的全部授权日期
  给出具体原因, 不只报笼统无有效授权. corpus 绑定授权单独
  严格校验. 四链 (corpus/point/admin/class) 与 JSON 注册表
  同一 _date_problem 规则, 同口径.

fix15 P1 SQLite 旧版本日期规范化兼容: 旧版 SQLite (实测官方
  3.37.2 amalgamation) 的 date('2026-02-30') 不规范化, 原样
  返回 '2026-02-30', 仅靠 date(x)=x 会让不存在的日历日期
  通过 SQL 有效授权候选集. _strict_date_sql 因此叠加
  date(x, '+0 days') = x 强制规范化再比较 (旧版实测
  date('2026-02-30', '+0 days') = '2026-03-02', 与原值不
  一致而被拒绝; 合法闰日 2024-02-29 规范化后不变). 不依赖
  date() 默认规范化行为; length=10、年份非 0000、NULL 可空
  语义与有效期边界比较均保留, 与 Python _parse_strict_date
  边界一致.

fix16 P1 Python/SQLite 日期时区基准统一 UTC: 此前 Python
  _date_problem 用本地时区日期, SQLite date('now') 为 UTC,
  本地与 UTC 日期不一致时 (如 UTC+8 已进下一天而 UTC 未切换)
  expires_at/valid_from/valid_to 边界判定不一致. 现统一:
  Python 基准日只由 _utc_today() 以
  datetime.datetime.now(datetime.timezone.utc).date() 取得,
  SQLite date('now') 本即 UTC 并明确该语义; DB 来源
  expires_at、DB 授权 valid_from/valid_to、JSON 来源/授权
  注册表、SQL 有效授权候选集、Python 分类共用同一基准日,
  任一函数不得各自读本地日期. check()/check_db() 入口只
  解析一次 as_of_date (可注入 date/严格 YYYY-MM-DD 字符串/
  带时区 datetime 按 UTC 换算, 供确定性测试; 缺省为当前
  UTC 日期), 再传给全部 Python 判定与 SQL 候选集命名参数
  :as_of_date; check_db 另以同一基准日建 TEMP 视图遮蔽
  schema 视图中的 date('now') (schema v7 文件不改), 使
  可用集/覆盖计数与分类同基准、同快照, 跨 UTC 午夜亦不
  分叉. 报告标注 as_of_date 与 date_basis=UTC.
"""
import datetime, json, re, sys, collections, hashlib

REAL_GRADES = {"A", "B"}
SCOPES = ["text", "audio", "commercial", "ai_training", "redistribution"]
PURPOSE_OF_SCOPE = {"text": "usable_text", "audio": "usable_audio",
                    "commercial": "usable_commercial", "ai_training": "usable_training",
                    "redistribution": "usable_export"}
CLASSES = ("real", "synthetic", "unknown")


def _points(records):
    return len({r.get("point_id") for r in records if r.get("point_id")})


def _synthetic_text(value):
    if value is None:
        return False
    text = str(value).lower()
    return "synthetic" in text or "合成" in text


CHAIN_PREFIXES = ("corpus", "point", "admin", "class")


_STRICT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_strict_date(value):
    """严格 ISO 日期: 恰 YYYY-MM-DD 且真实日历日期, 否则 None.

    拒绝空/空白字符串、not-a-date、2026-13-40、2026-02-30、
    带时间后缀与非规范格式; 不做 [:10] 截取. NULL 由调用方按
    schema v7 可空语义处理, 不在此判定.
    """
    if not isinstance(value, str) or not _STRICT_DATE_RE.match(value):
        return None
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        return None


def _utc_today(now=None):
    """当前 UTC 日期 (fix16 唯一读系统时钟处).

    缺省取 datetime.datetime.now(datetime.timezone.utc).date(),
    与 SQLite date('now') 同为 UTC, 不受本地时区影响. now 可
    注入带时区 datetime (按 UTC 换算日期) 供边界测试; 无时区
    datetime 按 UTC 时刻解释, 不按本地时区解释.
    """
    if now is None:
        return datetime.datetime.now(datetime.timezone.utc).date()
    if isinstance(now, datetime.datetime):
        if now.tzinfo is None:
            return now.date()
        return now.astimezone(datetime.timezone.utc).date()
    raise TypeError("now must be a datetime or None")


def _resolve_as_of_date(as_of_date=None):
    """解析统一基准日 as_of_date -> datetime.date (UTC 基准).

    None: 当前 UTC 日期 (_utc_today). date: 原样. 带时区
    datetime: 换算 UTC 后取日期 (无时区按 UTC 时刻). str:
    必须严格 YYYY-MM-DD 真实日历日期, 否则 ValueError.
    check()/check_db() 入口只解析一次并向下传递, 各判定函数
    不得各自读本地日期.
    """
    if as_of_date is None:
        return _utc_today()
    if isinstance(as_of_date, datetime.datetime):
        return _utc_today(as_of_date)
    if isinstance(as_of_date, datetime.date):
        return as_of_date
    if isinstance(as_of_date, str):
        parsed = _parse_strict_date(as_of_date)
        if parsed is None:
            raise ValueError(
                f"as_of_date must be strict YYYY-MM-DD: {as_of_date!r}")
        return parsed
    raise TypeError("as_of_date must be date/datetime/str/None")


def _date_problem(prefix, label, value, kind, as_of_date=None):
    """kind: expiry (过去=过期) / valid_from / valid_to.

    DB 与 JSON 共用同一规则: NULL 允许 (schema v7 可空), 非 NULL
    必须严格合法日期; 非法/过期/未生效均给具体原因. 边界与
    as_of_date (UTC 基准, 缺省当前 UTC 日期) 比较: 等于基准日
    仍有效 (expires_at/valid_to 当日未过期, valid_from 当日
    已生效), 与 SQL 候选集 <=/>= 同口径.
    """
    if value is None:
        return None
    parsed = _parse_strict_date(value)
    if parsed is None:
        if kind == "expiry":
            return f"{prefix}_source_expiry_invalid_date:{value}"
        return f"{prefix}_{label}_invalid_date:{value}"
    today = _resolve_as_of_date(as_of_date)
    if kind in ("expiry", "valid_to") and parsed < today:
        return f"{prefix}_{label}_expired:{value}"
    if kind == "valid_from" and parsed > today:
        return f"{prefix}_{label}_not_yet_effective:{value}"
    return None


def _auth_date_problems(prefix, valid_from, valid_to, as_of_date=None):
    problems = []
    for label, value, kind in (
            ("authorization_valid_from", valid_from, "valid_from"),
            ("authorization_valid_to", valid_to, "valid_to")):
        problem = _date_problem(prefix, label, value, kind,
                                as_of_date=as_of_date)
        if problem:
            problems.append(problem)
    return problems


def _chain_of(r, prefix):
    """从 JOIN 行提取一条来源链 (四链字段互不混用)."""
    if prefix == "corpus":
        chain = {"source_id": r.get("source_id"),
                "name": r.get("source_name"),
                "source_type": r.get("source_type"),
                "license": r.get("source_license"),
                "proof": r.get("source_proof"),
                "rights_status": r.get("source_rights_status"),
                "revoked_at": r.get("source_revoked_at"),
                "expires_at": r.get("source_expires_at"),
                "pending_text": r.get("source_pending_text"),
                "review_status_text": r.get("source_review_status_text"),
                "valid_auth_id": r.get("corpus_source_valid_auth_id"),
                "bound_auth_id": r.get("auth_id"),
                "bound_valid_from": r.get("auth_valid_from"),
                "bound_valid_to": r.get("auth_valid_to")}
    else:
        p = prefix + "_source_"
        chain = {"source_id": r.get(p + "id"),
                 "name": r.get(p + "name"),
                 "source_type": r.get(p + "type"),
                 "license": r.get(p + "license"),
                 "proof": r.get(p + "proof"),
                 "rights_status": r.get(p + "rights_status"),
                 "revoked_at": r.get(p + "revoked_at"),
                 "expires_at": r.get(p + "expires_at"),
                 "pending_text": r.get(p + "pending_text"),
                 "review_status_text": r.get(p + "review_status_text"),
                 "valid_auth_id": r.get(p + "valid_auth_id")}
    # fix14: 绑定该 source_id 的全部授权 (仅供无有效候选时给出
    # 具体日期原因; 有效候选判定仍由严格 SQL 子查询决定).
    candidates = r.get("_auth_candidates_by_source") or {}
    chain["_auth_candidates"] = candidates.get(chain["source_id"], [])
    return chain


def _chain_markers(prefix, chain):
    markers = []
    for field in ("license", "proof", "name"):
        if _synthetic_text(chain.get(field)):
            markers.append(
                f"synthetic_marker:{prefix}_source.{field}")
    if chain.get("source_type") == "ai_generated":
        markers.append(
            f"synthetic_marker:{prefix}_source.source_type=ai_generated")
    return markers


def _chain_problems(prefix, chain, require_auth=True, as_of_date=None):
    """一条来源链为何不能证明真实; 空列表=链完整可追溯."""
    if not chain.get("source_id"):
        return [f"{prefix}_source_missing"]
    if chain.get("name") is None:
        return [f"{prefix}_source_not_found:{chain['source_id']}"]
    problems = []
    if not str(chain.get("license") or "").strip():
        problems.append(f"{prefix}_source_license_missing")
    if not str(chain.get("proof") or "").strip():
        problems.append(f"{prefix}_source_authorization_proof_missing")
    if chain.get("rights_status") != "confirmed":
        problems.append(f"{prefix}_source_rights_not_confirmed")
    if chain.get("revoked_at"):
        problems.append(f"{prefix}_source_revoked_or_expired")
    # fix14: expires_at 严格日期校验 (NULL 按 schema v7 可空允许;
    # 非法/空白/过期均具体报错, 不再字符串截取比较).
    expiry_problem = _date_problem(
        prefix, "source", chain.get("expires_at"), "expiry",
        as_of_date=as_of_date)
    if expiry_problem:
        problems.append(expiry_problem)
    if chain.get("review_status_text") != "approved":
        problems.append(
            f"{prefix}_source_review_status_text_not_approved:"
            f"{chain.get('review_status_text')}")
    if chain.get("pending_text") is None:
        problems.append(f"{prefix}_source_pending_text_missing")
    elif chain.get("pending_text"):
        problems.append(f"{prefix}_source_pending_review_text")
    if require_auth and not chain.get("valid_auth_id"):
        problems.append(
            f"{prefix}_source_authorization_missing_or_invalid")
        # fix14: SQL 候选集已排除非法/过期/未生效授权; 再逐条
        # 核验绑定该 source_id 的全部授权日期, 给出具体原因,
        # 不以笼统无有效授权掩盖非法日期.
        for cand in chain.get("_auth_candidates") or []:
            for problem in _auth_date_problems(
                    prefix, cand.get("valid_from"),
                    cand.get("valid_to"), as_of_date=as_of_date):
                if problem not in problems:
                    problems.append(problem)
    # corpus 绑定授权日期单独严格校验: 即使同 source 另有有效
    # 授权, 记录绑定的授权非法/过期/未生效仍不得判 real.
    if chain.get("bound_auth_id"):
        for problem in _auth_date_problems(
                prefix, chain.get("bound_valid_from"),
                chain.get("bound_valid_to"), as_of_date=as_of_date):
            if problem not in problems:
                problems.append(problem)
    return problems


def _source_chain_detail(r, prefixes=CHAIN_PREFIXES, as_of_date=None):
    detail = {}
    for prefix in prefixes:
        chain = _chain_of(r, prefix)
        problems = _chain_problems(prefix, chain, as_of_date=as_of_date)
        public = {k: v for k, v in chain.items()
                  if not k.startswith("_")}
        detail[prefix] = dict(public, problems=problems)
    return detail



def _entity_field(entity, *names):
    for name in names:
        if isinstance(entity, dict) and entity.get(name) is not None:
            return entity.get(name)
    return None


def _registry_index(registry, id_names):
    """注册表 (list[entity] 或 {id: entity}) -> ({id: entity}, 重复 id 集).

    注册表缺失/类型不对返回 (None, set()): 调用方 fail-closed,
    不得把记录自填 ID 当作实体存在证明.
    """
    if registry is None:
        return None, set()
    entities = []
    if isinstance(registry, dict):
        for key, entity in registry.items():
            if not isinstance(entity, dict):
                return None, set()
            entity = dict(entity)
            entity.setdefault(id_names[0], key)
            entities.append(entity)
    elif isinstance(registry, list):
        entities = registry
    else:
        return None, set()
    index, duplicates = {}, set()
    for entity in entities:
        if not isinstance(entity, dict):
            return None, set()
        entity_id = _entity_field(entity, *id_names)
        if not entity_id:
            continue
        if entity_id in index:
            duplicates.add(entity_id)
        index[entity_id] = entity
    return index, duplicates


def _normalize_registries(source_registry, authorization_registry):
    sources, dup_sources = _registry_index(source_registry, ("source_id",))
    auths, dup_auths = _registry_index(
        authorization_registry, ("authorization_id", "auth_id"))
    verifiable = sources is not None and auths is not None
    return {"sources": sources or {}, "authorizations": auths or {},
            "duplicate_source_ids": dup_sources,
            "duplicate_authorization_ids": dup_auths,
            "verifiable": verifiable}


def _json_chain_fields(prefix, r):
    if prefix == "corpus":
        return {"source_id": r.get("source_id"),
                "authorization_id": r.get("source_authorization_id"),
                "self_license": r.get("source_license"),
                "self_proof": _entity_field(
                    r, "source_authorization_proof", "auth_proof_ref"),
                "self_rights_status": r.get("source_rights_status"),
                "self_review_status_text": r.get(
                    "source_review_status_text"),
                "self_authorization_status": r.get("authorization_status"),
                "self_scope_text": r.get("auth_scope_text")}
    p = prefix + "_source_"
    return {"source_id": r.get(p + "id"),
            "authorization_id": r.get(p + "authorization_id"),
            "self_license": r.get(p + "license"),
            "self_proof": r.get(p + "proof"),
            "self_rights_status": r.get(p + "rights_status"),
            "self_review_status_text": r.get(p + "review_status_text"),
            "self_authorization_status": r.get(
                prefix + "_authorization_status"),
            "self_scope_text": r.get(prefix + "_auth_scope_text")}


def _json_chain_detail(prefix, r, registries=None, as_of_date=None):
    """JSON 一条来源链对注册表实体的核验详情.

    自填字段只作待核验声明并与注册表比对; 来源/授权实体不存在、
    绑定不符、复审未通过、范围不允许、撤销/过期/未生效/待复审
    均给出具体问题, 任一问题即不得判 real.
    """
    fields = _json_chain_fields(prefix, r)
    detail = dict(fields, source=None, authorization=None, problems=[])
    problems = detail["problems"]
    if not fields["source_id"]:
        problems.append(f"{prefix}_source_missing")
        return detail
    if registries is None or not registries.get("verifiable"):
        problems.append("json_source_registry_unverifiable")
        problems.append(f"{prefix}_source_registry_unverifiable")
        return detail
    sid = fields["source_id"]
    if sid in registries["duplicate_source_ids"]:
        problems.append(f"{prefix}_source_registry_duplicate:{sid}")
    source = registries["sources"].get(sid)
    if source is None:
        problems.append(f"{prefix}_source_not_found:{sid}")
    else:
        detail["source"] = {
            "source_id": sid,
            "name": _entity_field(source, "name", "source_name"),
            "source_type": _entity_field(
                source, "source_type", "type"),
            "license": _entity_field(source, "license", "source_license"),
            "proof": _entity_field(
                source, "authorization_proof", "proof", "source_proof"),
            "rights_status": _entity_field(
                source, "rights_status", "source_rights_status"),
            "revoked_at": source.get("revoked_at"),
            "expires_at": source.get("expires_at"),
            "review_status_text": source.get("review_status_text"),
            "pending_text": source.get("pending_text")}
        src = detail["source"]
        if not str(src["name"] or "").strip():
            problems.append(f"{prefix}_source_name_missing")
        if not str(src["source_type"] or "").strip():
            problems.append(f"{prefix}_source_type_missing")
        elif src["source_type"] == "ai_generated":
            problems.append(f"{prefix}_source_type_ai_generated")
        if not str(src["license"] or "").strip():
            problems.append(f"{prefix}_source_license_missing")
        if not str(src["proof"] or "").strip():
            problems.append(
                f"{prefix}_source_authorization_proof_missing")
        if src["rights_status"] != "confirmed":
            problems.append(f"{prefix}_source_rights_not_confirmed")
        if src["review_status_text"] != "approved":
            problems.append(
                f"{prefix}_source_review_status_text_not_approved:"
                f"{src['review_status_text']}")
        if src["pending_text"] is None:
            problems.append(f"{prefix}_source_pending_text_missing")
        elif src["pending_text"]:
            problems.append(f"{prefix}_source_pending_review_text")
        if src["revoked_at"]:
            problems.append(f"{prefix}_source_revoked")
        expiry = _date_problem(prefix, "source", src["expires_at"],
                               "expiry", as_of_date=as_of_date)
        if expiry:
            problems.append(expiry)
        # 自填声明与注册表实体不一致: 不得采信自填值.
        for self_key, reg_key in (
                ("self_license", "license"), ("self_proof", "proof"),
                ("self_rights_status", "rights_status"),
                ("self_review_status_text", "review_status_text")):
            if fields[self_key] is not None \
                    and fields[self_key] != src[reg_key]:
                problems.append(
                    f"{prefix}_source_registry_mismatch:{reg_key}")
    auth_id = fields["authorization_id"]
    if not auth_id:
        problems.append(f"{prefix}_source_authorization_missing")
        return detail
    if auth_id in registries["duplicate_authorization_ids"]:
        problems.append(
            f"{prefix}_authorization_registry_duplicate:{auth_id}")
    auth = registries["authorizations"].get(auth_id)
    if auth is None:
        problems.append(f"{prefix}_authorization_not_found:{auth_id}")
        return detail
    detail["authorization"] = {
        "authorization_id": auth_id,
        "source_id": auth.get("source_id"),
        "status": _entity_field(auth, "status", "authorization_status"),
        "review_status_text": _entity_field(
            auth, "review_status_text", "auth_review_status_text"),
        "scope_text": _entity_field(auth, "scope_text", "auth_scope_text"),
        "valid_from": auth.get("valid_from"),
        "valid_to": auth.get("valid_to"),
        "revoked_at": auth.get("revoked_at"),
        "pending_text": auth.get("pending_text")}
    a = detail["authorization"]
    if a["source_id"] != sid:
        problems.append(
            f"{prefix}_authorization_source_mismatch:"
            f"{a['source_id']}!={sid}")
    if prefix == "corpus" and auth_id != r.get("source_authorization_id"):
        problems.append("corpus_authorization_not_bound_to_record")
    if a["status"] != "granted":
        problems.append(f"{prefix}_authorization_not_granted:{a['status']}")
    if a["review_status_text"] != "approved":
        problems.append(
            f"{prefix}_authorization_review_status_text_not_approved:"
            f"{a['review_status_text']}")
    if a["scope_text"] != "allowed":
        problems.append(
            f"{prefix}_auth_scope_text_not_allowed:{a['scope_text']}")
    if a["pending_text"] is None:
        problems.append(f"{prefix}_authorization_pending_text_missing")
    elif a["pending_text"]:
        problems.append(f"{prefix}_authorization_pending_review_text")
    if a["revoked_at"] or a["status"] == "revoked":
        problems.append(f"{prefix}_authorization_revoked")
    problems.extend(_auth_date_problems(
        prefix, a["valid_from"], a["valid_to"], as_of_date=as_of_date))
    if fields["self_authorization_status"] is not None \
            and fields["self_authorization_status"] != a["status"]:
        problems.append(
            f"{prefix}_authorization_registry_mismatch:status")
    if fields["self_scope_text"] is not None \
            and fields["self_scope_text"] != a["scope_text"]:
        problems.append(
            f"{prefix}_authorization_registry_mismatch:scope_text")
    return detail


def _json_chain_problems(prefix, r, registries=None, as_of_date=None):
    """JSON 一条来源链为何不能证明真实; 无注册表 fail-closed."""
    return _json_chain_detail(prefix, r, registries,
                              as_of_date=as_of_date)["problems"]


def _json_registry_markers(r, registries):
    markers = []
    if not registries or not registries.get("verifiable"):
        return markers
    for prefix in CHAIN_PREFIXES:
        sid = _json_chain_fields(prefix, r)["source_id"]
        source = registries["sources"].get(sid) if sid else None
        if not source:
            continue
        for field in ("license", "source_license", "authorization_proof",
                      "proof", "name", "source_name"):
            if _synthetic_text(source.get(field)):
                markers.append(
                    f"synthetic_marker:{prefix}_registry_source.{field}")
        if _entity_field(source, "source_type", "type") == "ai_generated":
            markers.append(
                f"synthetic_marker:{prefix}_registry_source"
                ".source_type=ai_generated")
    return markers


def _classify_json_record(r, declared_synthetic=False, registries=None,
                          as_of_date=None):
    """JSON 记录逐条分类. 返回 (class, reasons).

    fix13: 自填 ID/granted/approved/许可证/证明不构成证明; 四链
    必须经来源+授权注册表实体核验 (见 _json_chain_detail), 无
    可验证注册表 fail-closed unknown.
    """
    markers = []
    if r.get("synthetic_fixture") or r.get("is_synthetic") \
            or r.get("data_origin") == "synthetic" \
            or r.get("provenance_class") == "synthetic":
        markers.append("explicit_synthetic_flag")
    for field in ("source_license", "source_authorization_proof",
                  "auth_proof_ref", "consent_document_ref",
                  "admin_data_version", "point_name", "audio_ref",
                  "verification_comment", "source_name",
                  "point_source_license", "point_source_proof",
                  "point_source_name", "admin_source_license",
                  "admin_source_proof", "admin_source_name",
                  "class_source_license", "class_source_proof",
                  "class_source_name"):
        if _synthetic_text(r.get(field)):
            markers.append(f"synthetic_marker:{field}")
    if r.get("corpus_origin") == "ai_draft":
        markers.append("synthetic_marker:corpus_origin=ai_draft")
    if r.get("source_type") == "ai_generated":
        markers.append("synthetic_marker:source_type=ai_generated")
    markers.extend(_json_registry_markers(r, registries))
    if markers:
        return "synthetic", markers
    missing = []
    for field in ("point_id", "admin_code", "class_id", "source_id",
                  "source_authorization_id", "source_license",
                  "source_rights_status"):
        if not r.get(field):
            missing.append(f"missing:{field}")
    if r.get("source_rights_status") not in (None, "confirmed"):
        missing.append("source_rights_not_confirmed")
    if r.get("auth_scope_text") != "allowed":
        missing.append("auth_scope_text_not_allowed")
    if r.get("authorization_status") != "granted":
        missing.append("authorization_not_granted")
    # fix12 四链分别核验 + fix13 注册表实体核验 (含 corpus 链).
    for prefix in CHAIN_PREFIXES:
        missing.extend(_json_chain_problems(
            prefix, r, registries, as_of_date=as_of_date))
    if r.get("authenticity_grade") not in ("A", "B", "C"):
        missing.append("grade_not_ABC")
    if r.get("authenticity_grade") == "A" \
            and r.get("verification_status") != "locally_verified":
        missing.append("grade_A_without_local_verification")
    origin = r.get("corpus_origin")
    if r.get("speaker_id"):
        if origin not in (None, "speaker_field"):
            missing.append("speaker_origin_mismatch")
        if not r.get("consent_id"):
            missing.append("missing:consent_id")
        if r.get("consent_scope_text") != 1:
            missing.append("consent_scope_text_not_granted")
        if r.get("consent_withdrawn"):
            missing.append("consent_withdrawn")
        if not r.get("consent_document_ref"):
            missing.append("missing:consent_document_ref")
        if r.get("speaker_point_id") != r.get("point_id"):
            missing.append("speaker_point_mismatch")
        if not r.get("collected_at"):
            missing.append("missing:collected_at")
    elif origin not in (None, "public_dataset"):
        missing.append("origin_without_speaker_not_public_dataset")
    missing = list(dict.fromkeys(missing))
    if not missing:
        return "real", ["complete_provenance_chain",
                        "json_registry_verified_source_chains"]
    provenance_fields = ("source_id", "admin_code", "class_id",
                         "source_license", "consent_id",
                         "source_authorization_id", "point_source_id",
                         "admin_source_id", "class_source_id")
    if declared_synthetic and not any(r.get(f) for f in provenance_fields):
        return "synthetic", ["declared_synthetic_fixture_no_provenance"]
    return "unknown", missing


def _coverage_counts(records):
    """同一分类内按原口径计数 (条数/点数分开)."""
    real = [r for r in records if r.get("authenticity_grade") in REAL_GRADES
            and r.get("authorization_status") == "granted"]
    verified_a = [r for r in records if r.get("authenticity_grade") == "A"
                  and r.get("verification_status") == "locally_verified"
                  and r.get("authorization_status") == "granted"]
    archived = [r for r in records
                if r.get("authenticity_grade") in ("A", "B", "C")]
    return {
        "real_coverage_records_AB_only": len(real),
        "real_coverage_points_AB_only": _points(real),
        "verified_records_A_only": len(verified_a),
        "verified_points_A_only": _points(verified_a),
        "archived_records_ABC": len(archived),
        "archived_points_ABC": _points(archived),
    }


def check(records, synthetic_fixture=False, source_registry=None,
          authorization_registry=None, as_of_date=None):
    # 顶层 dict 形式: {"records": [...], "source_registry": [...],
    # "authorization_registry": [...]}; 注册表与记录自填字段分离.
    if isinstance(records, dict):
        if source_registry is None:
            source_registry = records.get("source_registry")
        if authorization_registry is None:
            authorization_registry = records.get("authorization_registry")
        if as_of_date is None:
            as_of_date = records.get("as_of_date")
        records = records.get("records") or []
    # fix16: 基准日只解析一次 (UTC), 全部分类/注册表判定共用.
    as_of = _resolve_as_of_date(as_of_date)
    registries = _normalize_registries(source_registry,
                                       authorization_registry)
    issues = collections.defaultdict(list)
    active = [r for r in records if not r.get("withdrawn")]
    seen = {}
    for r in active:
        k = (r.get("point_id"), r.get("mandarin_text"), r.get("dialect_text"))
        if k in seen:
            issues["duplicate"].append({"record_id": r["record_id"], "dup_of": seen[k]})
        seen[k] = r["record_id"]
    by_mandarin = collections.defaultdict(set)
    by_dialect = collections.defaultdict(set)
    for r in active:
        if r.get("mandarin_text") == r.get("dialect_text") or r.get("is_homograph"):
            issues["homograph"].append(r["record_id"])
        by_mandarin[(r.get("point_id"), r.get("mandarin_text"))].add(r.get("dialect_text"))
        by_dialect[(r.get("point_id"), r.get("dialect_text"))].add(r.get("mandarin_text"))
    for (point, m), ds in by_mandarin.items():
        if len(ds) > 1:
            issues["polysemy_or_variants"].append(
                {"point_id": point, "mandarin": m, "dialect_variants": sorted(x for x in ds if x)})
    for (point, d), ms in by_dialect.items():
        if len(ms) > 1:
            issues["reverse_polysemy"].append(
                {"point_id": point, "dialect": d, "mandarin_senses": sorted(x for x in ms if x)})
    verified = collections.defaultdict(set)
    for r in active:
        if r.get("authenticity_grade") in REAL_GRADES and r.get("verification_status") == "locally_verified":
            verified[(r.get("point_id"), r.get("mandarin_text"))].add(r.get("dialect_text"))
    for (point, m), ds in verified.items():
        if len(ds) > 1:
            issues["region_conflict_verified"].append(
                {"point_id": point, "mandarin": m, "variants": sorted(ds)})
    for r in active:
        g = r.get("authenticity_grade")
        rid = r["record_id"]
        if g in ("A", "B", "C") and not r.get("audio_ref"):
            issues["audio_missing"].append(rid)
        if g in ("A", "B", "C") and r.get("authorization_status") != "granted":
            issues["authorization_missing"].append(rid)
        if r.get("verification_status") != "locally_verified":
            issues["unverified"].append(rid)
        if not r.get("version"):
            issues["version_missing"].append(rid)
        if g == "A" and r.get("verification_status") != "locally_verified":
            issues["grade_A_without_local_verification"].append(rid)
        if g == "D" and r.get("verification_status") == "locally_verified":
            issues["grade_D_marked_verified"].append(rid)
        # --- 来源授权: proof 非空不等于权利确认 ---
        if g in ("A", "B", "C"):
            if r.get("source_rights_status") not in (None, "confirmed"):
                issues["source_rights_not_confirmed"].append(
                    {"record_id": rid, "rights_status": r.get("source_rights_status")})
            if "source_license" in r and not r.get("source_license"):
                issues["source_license_missing"].append(rid)
            for field, scope in (("source_commercial_use", "commercial"),
                                 ("source_redistribution", "redistribution")):
                v = r.get(field)
                if v in ("unknown", "forbidden", "needs_application") and r.get(PURPOSE_OF_SCOPE[scope]):
                    issues[f"source_{scope}_not_allowed_but_usable"].append(
                        {"record_id": rid, field: v})
            for scope in SCOPES:
                v = r.get(f"auth_scope_{scope}")
                if v in ("unknown", "forbidden", "needs_application") and r.get(PURPOSE_OF_SCOPE[scope]):
                    issues[f"auth_scope_{scope}_not_allowed_but_usable"].append(
                        {"record_id": rid, f"auth_scope_{scope}": v})
            if g == "C" and r.get("auth_scope_text") != "allowed":
                issues["grade_C_rights_unconfirmed_candidate_only"].append(rid)
        # --- 发音人同意五范围: 无对应范围不得标相应用途可用 ---
        if r.get("speaker_id"):
            if r.get("consent_withdrawn"):
                for scope in SCOPES:
                    if r.get(PURPOSE_OF_SCOPE[scope]):
                        issues["consent_withdrawn_but_usable"].append(
                            {"record_id": rid, "purpose": PURPOSE_OF_SCOPE[scope]})
            for scope in SCOPES:
                v = r.get(f"consent_scope_{scope}")
                if v == 0 and r.get(PURPOSE_OF_SCOPE[scope]):
                    issues[f"consent_scope_{scope}_denied_but_usable"].append(rid)
                if v is None and r.get(PURPOSE_OF_SCOPE[scope]):
                    issues[f"consent_scope_{scope}_unknown_but_usable"].append(rid)
    for r in records:
        if r.get("withdrawn") and (r.get("usable") or r.get("usable_text") or r.get("usable_audio")):
            issues["withdrawn_still_usable"].append(r["record_id"])
    lex = collections.defaultdict(set)
    for r in active:
        if r.get("lexicon_key"):
            lex[r["lexicon_key"]].add((r.get("mandarin_text"), r.get("dialect_text")))
    sig = {}
    for key, items in lex.items():
        h = hashlib.sha256(json.dumps(sorted(items), ensure_ascii=False).encode()).hexdigest()
        sig.setdefault(h, []).append(key)
    shared = [sorted(v) for v in sig.values() if len(v) > 1]

    # ===== fix11 逐条分类隔离统计 =====
    classified = {c: [] for c in CLASSES}
    classification = {}
    for r in active:
        cls, reasons = _classify_json_record(
            r, synthetic_fixture, registries, as_of_date=as_of)
        classified[cls].append(r)
        classification[r["record_id"]] = {
            "class": cls, "reasons": reasons,
            "source_id": r.get("source_id"),
            "point_source_id": r.get("point_source_id"),
            "admin_source_id": r.get("admin_source_id"),
            "class_source_id": r.get("class_source_id"),
            "point_id": r.get("point_id"),
            "admin_code": r.get("admin_code"),
            "class_id": r.get("class_id"),
            "speaker_id": r.get("speaker_id"),
            "consent_id": r.get("consent_id"),
            "source_chain": {prefix: _json_chain_detail(
                prefix, r, registries, as_of_date=as_of)
                for prefix in CHAIN_PREFIXES}}
    if classified["unknown"]:
        issues["unknown_provenance"] = [
            r["record_id"] for r in classified["unknown"]]
    grades = collections.Counter(r.get("authenticity_grade") for r in active)
    grade_points = {g: _points([r for r in active
                                if r.get("authenticity_grade") == g])
                    for g in sorted(grades, key=lambda x: str(x))}
    real_cov = _coverage_counts(classified["real"])
    synth_cov = _coverage_counts(classified["synthetic"])
    unknown_cov = _coverage_counts(classified["unknown"])
    # fix12: JSON 同样输出点分类/来源计数, 与 DB 口径一致可核对.
    point_classes = {}
    for r in active:
        if r.get("point_id"):
            point_classes.setdefault(r["point_id"], set()).add(
                classification[r["record_id"]]["class"])
    point_classes = {k: sorted(v) for k, v in point_classes.items()}

    def _src_counts(field):
        out = {}
        for c in CLASSES:
            counter = collections.Counter(
                r.get(field) for r in classified[c])
            out[c] = {str(k): v for k, v in sorted(
                counter.items(), key=lambda kv: str(kv[0]))}
        return out
    report = {
        "as_of_date": as_of.isoformat(),
        "date_basis": "UTC",
        "synthetic_fixture": bool(synthetic_fixture
                                  or classified["synthetic"]),
        "synthetic_fixture_declared": bool(synthetic_fixture),
        "contains_synthetic_fixture": bool(classified["synthetic"]),
        "contains_real_data": bool(classified["real"]),
        "contains_unknown_data": bool(classified["unknown"]),
        "mixed_data": sum(1 for c in CLASSES if classified[c]) > 1,
        "real_dialect_data": real_cov["real_coverage_records_AB_only"],
        "real_dialect_data_records":
            real_cov["real_coverage_records_AB_only"],
        "real_dialect_data_points":
            real_cov["real_coverage_points_AB_only"],
        "synthetic_fixture_records": len(classified["synthetic"]),
        "unknown_records": len(classified["unknown"]),
        "classification_counts": {c: len(classified[c]) for c in CLASSES},
        "json_source_registry_verifiable": registries["verifiable"],
        "json_source_registry_counts": {
            "sources": len(registries["sources"]),
            "authorizations": len(registries["authorizations"])},
        "classification": classification,
        "point_classification": point_classes,
        "point_classification_counts": {
            c: sum(1 for v in point_classes.values() if c in v)
            for c in CLASSES},
        "coverage_summary_points": {
            "total_points": sum(
                1 for v in point_classes.values() if "real" in v),
            "real_corpus_points_AB":
                real_cov["real_coverage_points_AB_only"],
            "locally_verified_points_A":
                real_cov["verified_points_A_only"],
            "archived_points_ABC": real_cov["archived_points_ABC"]},
        "source_counts_by_classification": _src_counts("source_id"),
        "point_source_counts_by_classification":
            _src_counts("point_source_id"),
        "admin_source_counts_by_classification":
            _src_counts("admin_source_id"),
        "class_source_counts_by_classification":
            _src_counts("class_source_id"),
        "total_active": len(active),
        "grade_counts": dict(sorted(grades.items(),
                                    key=lambda kv: str(kv[0]))),
        "grade_points": grade_points,
        "grade_counts_by_classification": {
            c: dict(sorted(collections.Counter(
                r.get("authenticity_grade")
                for r in classified[c]).items(),
                key=lambda kv: str(kv[0]))) for c in CLASSES},
        # 真实口径只含 real 分类记录; 合成/未知不混入, 真实不被清零.
        "real_coverage_records_AB_only":
            real_cov["real_coverage_records_AB_only"],
        "real_coverage_points_AB_only":
            real_cov["real_coverage_points_AB_only"],
        "verified_records_A_only": real_cov["verified_records_A_only"],
        "verified_points_A_only": real_cov["verified_points_A_only"],
        "archived_records_ABC": real_cov["archived_records_ABC"],
        "archived_points_ABC": real_cov["archived_points_ABC"],
        "synthetic_fixture_coverage": {
            "synthetic_" + k: v for k, v in synth_cov.items()},
        "unknown_coverage": {
            "unknown_" + k: v for k, v in unknown_cov.items()},
        "draft_or_legacy_DE_excluded": grades.get("D", 0) + grades.get("E", 0),
        "draft_or_legacy_DE_points_excluded": _points(
            [r for r in active if r.get("authenticity_grade") in ("D", "E")]),
        "shared_lexicon_groups": shared,
        "issues": {k: v for k, v in issues.items()},
        "issue_counts": {k: len(v) for k, v in issues.items()},
    }
    return report


def _classify_db_record(r, as_of_date=None):
    """DB 记录逐条分类 (r 为多表 JOIN 行 dict). 返回 (class, reasons).

    fix12: corpus/point/admin/class 四条来源链分别核验; 任一链
    缺失/不存在/权利未确认/授权无效 -> unknown 并给出具体原因.
    不同链允许不同 source_id, 但不得假设相同而跳过核验.
    """
    markers = []
    if _synthetic_text(r.get("admin_data_version")):
        markers.append("synthetic_marker:admin_division.data_version")
    if _synthetic_text(r.get("auth_license")):
        markers.append("synthetic_marker:source_authorization.license_name")
    if _synthetic_text(r.get("auth_proof")):
        markers.append("synthetic_marker:source_authorization.proof_ref")
    if _synthetic_text(r.get("consent_document_ref")):
        markers.append("synthetic_marker:consent_record.document_ref")
    if _synthetic_text(r.get("point_name")) or "非真实" in str(
            r.get("point_name") or ""):
        markers.append("synthetic_marker:dialect_point.point_name")
    if _synthetic_text(r.get("class_name")):
        markers.append("synthetic_marker:dialect_classification.name")
    for prefix in CHAIN_PREFIXES:
        markers.extend(_chain_markers(prefix, _chain_of(r, prefix)))
    if r.get("corpus_origin") == "ai_draft":
        markers.append("synthetic_marker:corpus_origin=ai_draft")
    if markers:
        return "synthetic", markers
    missing = []
    if not r.get("point_id") or not r.get("point_admin_code"):
        missing.append("missing:dialect_point")
    if not r.get("admin_division_code"):
        missing.append("admin_division_missing")
    if not r.get("admin_code") or r.get("admin_code") != r.get(
            "point_admin_code"):
        missing.append("admin_code_mismatch_or_missing")
    if not r.get("admin_data_version"):
        missing.append("missing:admin_division.data_version")
    if not r.get("class_id") or not r.get("class_name"):
        missing.append("missing:dialect_classification")
    elif r.get("class_review_status") != "approved" \
            or r.get("class_credibility") not in ("verified", "sourced"):
        missing.append("classification_not_approved_or_unsourced")
    # 四条来源链逐条核验 (corpus 授权另须与记录绑定, 见下).
    for prefix in CHAIN_PREFIXES:
        missing.extend(_chain_problems(
            prefix, _chain_of(r, prefix),
            require_auth=(prefix != "corpus"), as_of_date=as_of_date))
    if not r.get("source_authorization_id") or not r.get("auth_id"):
        missing.append("missing:source_authorization")
    elif r.get("auth_source_id") != r.get("source_id"):
        missing.append("auth_source_mismatch")
    else:
        if r.get("auth_status") != "granted" \
                or r.get("auth_review_text") != "approved" \
                or r.get("auth_scope_text") != "allowed":
            missing.append("auth_text_not_granted_approved_allowed")
        # fix14: corpus 绑定授权 valid_from/valid_to 严格校验,
        # 具体原因已由 corpus 链 _chain_problems 给出; 此处保留
        # 历史汇总原因 auth_not_currently_valid.
        bound_date_problems = _auth_date_problems(
            "corpus", r.get("auth_valid_from"), r.get("auth_valid_to"),
            as_of_date=as_of_date)
        if r.get("auth_revoked_at") or r.get("auth_pending_text") \
                or bound_date_problems:
            missing.append("auth_not_currently_valid")
    if r.get("authorization_status") != "granted":
        missing.append("authorization_not_granted")
    if r.get("authenticity_grade") not in ("A", "B", "C"):
        missing.append("grade_not_ABC")
    if r.get("authenticity_grade") == "A":
        if r.get("verification_status") != "locally_verified":
            missing.append("grade_A_without_local_verification")
        if not r.get("verification_ok"):
            missing.append("missing:verification_record_correct")
    if r.get("speaker_id"):
        if r.get("corpus_origin") != "speaker_field":
            missing.append("speaker_origin_mismatch")
        if r.get("speaker_point_id") != r.get("point_id"):
            missing.append("speaker_point_mismatch")
        if not r.get("consent_id") or not r.get("consent_speaker_id"):
            missing.append("missing:consent_record")
        elif r.get("consent_speaker_id") != r.get("speaker_id"):
            missing.append("consent_speaker_mismatch")
        elif r.get("consent_scope_text") != 1 \
                or r.get("consent_withdrawn_at"):
            missing.append("consent_text_not_granted_or_withdrawn")
        if not r.get("consent_document_ref"):
            missing.append("missing:consent_record.document_ref")
        if not r.get("collected_at"):
            missing.append("missing:collected_at")
    elif r.get("corpus_origin") != "public_dataset":
        missing.append("origin_without_speaker_not_public_dataset")
    if missing:
        return "unknown", list(dict.fromkeys(missing))
    return "real", ["complete_provenance_chain"]


def _classify_orphan_point(p, as_of_date=None):
    """无 (未撤回) 记录的方言点分类. 返回 (class, reasons).

    fix12: 不得仅凭 admin_data_version 认定 real; 方言点与区划
    (及已登记分类) 来源链完整可追溯才可计真实方言点, 否则
    unknown; 合成标记只进 synthetic.
    """
    markers = []
    if _synthetic_text(p.get("admin_data_version")):
        markers.append("synthetic_marker:admin_division.data_version")
    if _synthetic_text(p.get("point_name")) or "非真实" in str(
            p.get("point_name") or ""):
        markers.append("synthetic_marker:dialect_point.point_name")
    if _synthetic_text(p.get("class_name")):
        markers.append("synthetic_marker:dialect_classification.name")
    for prefix in ("point", "admin", "class"):
        markers.extend(_chain_markers(prefix, _chain_of(p, prefix)))
    if markers:
        return "synthetic", markers
    problems = []
    if not p.get("admin_division_code"):
        problems.append("admin_division_missing")
    if not p.get("admin_data_version"):
        problems.append("missing:admin_division.data_version")
    problems.extend(_chain_problems(
        "point", _chain_of(p, "point"), as_of_date=as_of_date))
    problems.extend(_chain_problems(
        "admin", _chain_of(p, "admin"), as_of_date=as_of_date))
    if p.get("class_id"):
        if not p.get("class_name"):
            problems.append("missing:dialect_classification")
        elif p.get("class_review_status") != "approved" \
                or p.get("class_credibility") not in (
                    "verified", "sourced"):
            problems.append(
                "classification_not_approved_or_unsourced")
        problems.extend(_chain_problems(
            "class", _chain_of(p, "class"), as_of_date=as_of_date))
    if problems:
        if p.get("admin_data_version") and not p.get("point_source_id"):
            problems.append(
                "admin_data_version_alone_does_not_prove_real_point")
        return "unknown", problems
    return "real", ["complete_point_admin_source_chain"]


def _strict_date_sql(expr):
    """SQL 严格日期: 恰 YYYY-MM-DD 且强制规范化后往返一致.

    length=10 拒绝带时间后缀/空白/非规范格式; date(expr)=expr
    拒绝 not-a-date、2026-13-40 (date 为 NULL). 但旧版 SQLite
    (实测 3.37.2) 对不存在的日历日期不做默认规范化:
    date('2026-02-30') 原样返回, 仅靠 date(expr)=expr 会误放
    行. fix15 叠加 date(expr, '+0 days') = expr 强制规范化再
    比较: 旧版实测 date('2026-02-30', '+0 days') 规范化为
    2026-03-02, 与原值不一致而拒绝; 2024-02-29 合法闰日规范
    化后不变而放行. 不依赖 date() 默认规范化行为, 新旧版本
    同口径, 且与 Python _parse_strict_date 边界一致. 年份
    0000 与 Python date 不一致, 一并拒绝. NULL 时本表达式为
    NULL (非真), 调用方按 schema v7 可空语义单独放行 NULL.
    """
    return (f"(length({expr}) = 10 AND date({expr}) = {expr}"
            f" AND date({expr}, '+0 days') = {expr}"
            f" AND substr({expr}, 1, 4) <> '0000')")


def _valid_auth_sql(source_expr, as_of_date=None):
    """某来源有效授权子查询: granted+文本复审 approved+scope allowed+无待复审+未撤销+严格日期在有效期内, 返回 auth_id.

    fix14: valid_from/valid_to 非 NULL 时先严格日期校验再与
    基准日比较, 非法日期不得进入有效授权候选集合
    (不得只在 Python 层检查而让 SQL 继续选中非法授权).
    NULL 按 schema v7 可空语义允许.
    fix15: 严格校验经 _strict_date_sql 的 '+0 days' 强制规范
    化, 旧版 SQLite (如 3.37.2) 不规范化不存在日历日期时
    亦不得进入候选集合.
    fix16: 基准日为 UTC. as_of_date 缺省时用 date('now')
    (SQLite 的 'now' 本即 UTC, 与 Python _utc_today 同基准);
    注入 as_of_date 时改用命名参数 date(:as_of_date), 调用方
    须以 {"as_of_date": "YYYY-MM-DD"} 绑定执行, 使 SQL 候选
    集与 Python 分类共用同一注入基准日, 不各自读时钟.
    边界含基准日: valid_from <= 基准日 <= valid_to.
    """
    basis = ("date('now')" if as_of_date is None
             else "date(:as_of_date)")
    return ("(SELECT va.auth_id FROM source_authorization va"
            f" WHERE va.source_id = {source_expr}"
            " AND va.status = 'granted'"
            " AND va.review_status_text = 'approved'"
            " AND va.scope_text = 'allowed'"
            " AND va.pending_text = 0 AND va.revoked_at IS NULL"
            " AND (va.valid_from IS NULL OR ("
            + _strict_date_sql("va.valid_from")
            + f" AND va.valid_from <= {basis}))"
            " AND (va.valid_to IS NULL OR ("
            + _strict_date_sql("va.valid_to")
            + f" AND va.valid_to >= {basis}))"
            " ORDER BY va.auth_id LIMIT 1)")


# fix16: check_db 以同一 as_of 基准日遮蔽 schema 视图的
# date('now') (UTC). 按依赖序建 TEMP 视图: 后建视图引用先建
# 的 TEMP 视图, 不回落到 main 中仍用真实 date('now') 的视图.
_AS_OF_VIEW_ORDER = (
    "usable_text_corpus", "usable_corpus",
    "usable_commercial_corpus", "usable_training_corpus",
    "usable_export_corpus", "usable_audio", "verified_corpus",
    "archived_corpus", "candidate_corpus", "corpus_rights_state",
    "point_coverage", "coverage_summary", "tombstone_violations")


def _install_as_of_temp_views(db, as_of):
    """在检查连接上以 as_of 基准日重建 schema 视图 (TEMP).

    schema v7 文件与库内视图定义不改; 仅把视图 SQL 中的
    date('now') 替换为 date('<as_of>') (as_of 为已校验的
    date 对象 isoformat, 无注入面) 并建为 TEMP VIEW 遮蔽
    main 视图, 使可用集/覆盖/墓碑等计数与 Python 分类、
    SQL 有效授权候选集同一 UTC 基准日同一快照. 注入过去/
    未来基准日测试时亦然, 不被真实系统日期污染. 库中不
    存在的视图跳过 (后续查询按原行为报错, 不掩盖缺失).
    返回实际遮蔽的视图名列表.
    """
    iso = _resolve_as_of_date(as_of).isoformat()
    installed = []
    for name in _AS_OF_VIEW_ORDER:
        row = db.execute(
            "SELECT sql FROM sqlite_master"
            " WHERE type = 'view' AND name = ?", (name,)).fetchone()
        if not row or not row[0]:
            continue
        sql = re.sub(r"^CREATE\s+VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?",
                     "CREATE TEMP VIEW ", row[0], flags=re.I)
        sql = re.sub(r"date\(\s*'now'\s*\)", f"date('{iso}')", sql,
                     flags=re.I)
        sql = re.sub(r'date\(\s*"now"\s*\)', f"date('{iso}')", sql,
                     flags=re.I)
        db.execute(sql)
        installed.append(name)
    return installed


def check_db(path, synthetic_fixture=False, as_of_date=None):
    """读 schema 文件库: 逐条分类隔离统计 + 一致性/审计/墓碑/复审检查.

    fix16: as_of_date 为统一 UTC 基准日 (可注入 date/严格
    字符串/带时区 datetime; 缺省当前 UTC 日期, 与 SQLite
    date('now') 同基准). 入口只解析一次, Python 分类、SQL
    有效授权候选集 (:as_of_date 命名参数) 与 TEMP 遮蔽的
    schema 视图共用同一基准日.
    """
    import sqlite3
    as_of = _resolve_as_of_date(as_of_date)
    as_of_params = {"as_of_date": as_of.isoformat()}
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    _install_as_of_temp_views(db, as_of)

    def one(sql, params=None):
        return db.execute(sql, params or {}).fetchone()[0]

    def rows(sql, params=None):
        return [dict(r) for r in db.execute(sql, params or {})]

    # ===== 逐条记录分类 (来源/区划/分类/发音人/同意/授权可追溯) =====
    # fix12: corpus/point/admin/class 四条来源链分别 JOIN 获取各自
    # 来源名称/许可证/授权证明/权利状态/撤销过期/待复审, 并分别
    # 子查询各自有效的授权记录 (granted+approved+allowed+有效期),
    # 不把四者混为一个来源, 不假设同一 source_id.
    records = rows("""
        SELECT c.record_id, c.point_id, c.admin_code, c.class_id,
               c.speaker_id, c.consent_id, c.source_id,
               c.source_authorization_id, c.authenticity_grade,
               c.authorization_status, c.verification_status,
               c.corpus_origin, c.collected_at, c.withdrawn,
               p.point_name, p.admin_code AS point_admin_code,
               p.source_id AS point_source_id,
               pds.name AS point_source_name,
               pds.source_type AS point_source_type,
               pds.license AS point_source_license,
               pds.authorization_proof AS point_source_proof,
               pds.rights_status AS point_source_rights_status,
               pds.revoked_at AS point_source_revoked_at,
               pds.expires_at AS point_source_expires_at,
               pds.pending_text AS point_source_pending_text,
               pds.review_status_text AS point_source_review_status_text,
               __POINT_VALID_AUTH__ AS point_source_valid_auth_id,
               ad.code AS admin_division_code,
               ad.data_version AS admin_data_version,
               ad.source_id AS admin_source_id,
               ads.name AS admin_source_name,
               ads.source_type AS admin_source_type,
               ads.license AS admin_source_license,
               ads.authorization_proof AS admin_source_proof,
               ads.rights_status AS admin_source_rights_status,
               ads.revoked_at AS admin_source_revoked_at,
               ads.expires_at AS admin_source_expires_at,
               ads.pending_text AS admin_source_pending_text,
               ads.review_status_text AS admin_source_review_status_text,
               __ADMIN_VALID_AUTH__ AS admin_source_valid_auth_id,
               dc.name AS class_name, dc.source_id AS class_source_id,
               dc.credibility AS class_credibility,
               dc.review_status AS class_review_status,
               cds.name AS class_source_name,
               cds.source_type AS class_source_type,
               cds.license AS class_source_license,
               cds.authorization_proof AS class_source_proof,
               cds.rights_status AS class_source_rights_status,
               cds.revoked_at AS class_source_revoked_at,
               cds.expires_at AS class_source_expires_at,
               cds.pending_text AS class_source_pending_text,
               cds.review_status_text AS class_source_review_status_text,
               __CLASS_VALID_AUTH__ AS class_source_valid_auth_id,
               ds.name AS source_name, ds.source_type,
               ds.license AS source_license,
               ds.authorization_proof AS source_proof,
               ds.rights_status AS source_rights_status,
               ds.revoked_at AS source_revoked_at,
               ds.expires_at AS source_expires_at,
               ds.pending_text AS source_pending_text,
               ds.review_status_text AS source_review_status_text,
               __CORPUS_VALID_AUTH__ AS corpus_source_valid_auth_id,
               sa.auth_id, sa.source_id AS auth_source_id,
               sa.license_name AS auth_license,
               sa.proof_ref AS auth_proof, sa.status AS auth_status,
               sa.scope_text AS auth_scope_text,
               sa.review_status_text AS auth_review_text,
               sa.valid_from AS auth_valid_from,
               sa.valid_to AS auth_valid_to,
               sa.revoked_at AS auth_revoked_at,
               sa.pending_text AS auth_pending_text,
               sp.point_id AS speaker_point_id,
               k.speaker_id AS consent_speaker_id,
               k.scope_text AS consent_scope_text,
               k.document_ref AS consent_document_ref,
               k.withdrawn_at AS consent_withdrawn_at,
               EXISTS (SELECT 1 FROM verification_record v
                       WHERE v.record_id = c.record_id
                         AND v.verdict = 'correct'
                         AND v.comment NOT LIKE '%synthetic%'
                         AND v.comment NOT LIKE '%合成%')
                   AS verification_ok
          FROM corpus_record c
          LEFT JOIN dialect_point p ON p.point_id = c.point_id
          LEFT JOIN admin_division ad ON ad.code = p.admin_code
          LEFT JOIN dialect_classification dc ON dc.class_id = c.class_id
          LEFT JOIN data_source ds ON ds.source_id = c.source_id
          LEFT JOIN data_source pds ON pds.source_id = p.source_id
          LEFT JOIN data_source ads ON ads.source_id = ad.source_id
          LEFT JOIN data_source cds ON cds.source_id = dc.source_id
          LEFT JOIN source_authorization sa
                 ON sa.auth_id = c.source_authorization_id
          LEFT JOIN speaker sp ON sp.speaker_id = c.speaker_id
          LEFT JOIN consent_record k ON k.consent_id = c.consent_id"""
        .replace("__POINT_VALID_AUTH__",
                 _valid_auth_sql("p.source_id", as_of_date=as_of))
        .replace("__ADMIN_VALID_AUTH__",
                 _valid_auth_sql("ad.source_id", as_of_date=as_of))
        .replace("__CLASS_VALID_AUTH__",
                 _valid_auth_sql("dc.source_id", as_of_date=as_of))
        .replace("__CORPUS_VALID_AUTH__",
                 _valid_auth_sql("c.source_id", as_of_date=as_of)),
        as_of_params)
    # fix14: 全部授权按 source_id 索引, 供无有效候选时逐条
    # 核验日期并给出具体原因 (候选判定仍由严格 SQL 决定).
    auth_by_source = collections.defaultdict(list)
    for a in rows("SELECT auth_id, source_id, status,"
                  " review_status_text, scope_text, pending_text,"
                  " revoked_at, valid_from, valid_to"
                  " FROM source_authorization ORDER BY auth_id"):
        auth_by_source[a["source_id"]].append(a)
    for r in records:
        r["_auth_candidates_by_source"] = auth_by_source
    classification = {}
    class_of = {}
    for r in records:
        cls, reasons = _classify_db_record(r, as_of_date=as_of)
        class_of[r["record_id"]] = cls
        classification[r["record_id"]] = {
            "class": cls, "reasons": reasons, "withdrawn": r["withdrawn"],
            "source_id": r["source_id"],
            "point_source_id": r["point_source_id"],
            "admin_source_id": r["admin_source_id"],
            "class_source_id": r["class_source_id"],
            "source_chain": _source_chain_detail(r, as_of_date=as_of),
            "point_id": r["point_id"],
            "admin_code": r["admin_code"], "class_id": r["class_id"],
            "speaker_id": r["speaker_id"], "consent_id": r["consent_id"],
            "source_authorization_id": r["source_authorization_id"],
            "authenticity_grade": r["authenticity_grade"]}
    active = [r for r in records if not r["withdrawn"]]

    # 音频逐条分类: 父记录分类 + 音频自身合成标记.
    audios = rows("SELECT audio_id, record_id, file_ref FROM audio_file")
    audio_class = {}
    for a in audios:
        if _synthetic_text(a["file_ref"]):
            audio_class[a["audio_id"]] = "synthetic"
        else:
            audio_class[a["audio_id"]] = class_of.get(
                a["record_id"], "unknown")
    audio_point = {a["audio_id"]: next(
        (r["point_id"] for r in records
         if r["record_id"] == a["record_id"]), None) for a in audios}

    def id_set(view, col="record_id"):
        return {r[0] for r in db.execute(f"SELECT {col} FROM {view}")}

    views = {
        "candidate": id_set("candidate_corpus"),
        "archived": id_set("archived_corpus"),
        "usable_text": id_set("usable_text_corpus"),
        "verified": id_set("verified_corpus"),
        "commercial": id_set("usable_commercial_corpus"),
        "training": id_set("usable_training_corpus"),
        "export": id_set("usable_export_corpus"),
    }
    usable_audio_ids = id_set("usable_audio", "audio_id")
    point_of = {r["record_id"]: r["point_id"] for r in records}
    grade_of = {r["record_id"]: r["authenticity_grade"] for r in records}

    def counts_for(cls):
        def rp(record_ids):
            ids = [i for i in record_ids if class_of.get(i) == cls]
            return {"records": len(ids),
                    "points": len({point_of[i] for i in ids
                                   if point_of.get(i)})}
        audio_ids = [i for i in usable_audio_ids
                     if audio_class.get(i) == cls]
        return {
            "candidate": rp(views["candidate"]),
            "archived": rp(views["archived"]),
            "real_AB": rp([i for i in views["usable_text"]
                           if grade_of.get(i) in REAL_GRADES]),
            "verified_A": rp(views["verified"]),
            "audio": {"records": len(audio_ids),
                      "points": len({audio_point[i] for i in audio_ids
                                     if audio_point.get(i)})},
            "commercial": rp(views["commercial"]),
            "training": rp(views["training"]),
            "export": rp(views["export"]),
        }

    # 方言点分类: 有未撤回记录的点按记录分类集合 (记录分类已含
    # 点/区划/分类来源链核验); 无记录孤立点按 _classify_orphan_point
    # 分别核验点/区划/分类来源链, 不得仅凭 data_version 认定 real.
    points = rows("""
        SELECT p.point_id, p.point_name, p.admin_code,
               p.class_id, p.source_id AS point_source_id,
               pds.name AS point_source_name,
               pds.source_type AS point_source_type,
               pds.license AS point_source_license,
               pds.authorization_proof AS point_source_proof,
               pds.rights_status AS point_source_rights_status,
               pds.revoked_at AS point_source_revoked_at,
               pds.expires_at AS point_source_expires_at,
               pds.pending_text AS point_source_pending_text,
               pds.review_status_text AS point_source_review_status_text,
               __POINT_VALID_AUTH__ AS point_source_valid_auth_id,
               ad.code AS admin_division_code,
               ad.data_version AS admin_data_version,
               ad.source_id AS admin_source_id,
               ads.name AS admin_source_name,
               ads.source_type AS admin_source_type,
               ads.license AS admin_source_license,
               ads.authorization_proof AS admin_source_proof,
               ads.rights_status AS admin_source_rights_status,
               ads.revoked_at AS admin_source_revoked_at,
               ads.expires_at AS admin_source_expires_at,
               ads.pending_text AS admin_source_pending_text,
               ads.review_status_text AS admin_source_review_status_text,
               __ADMIN_VALID_AUTH__ AS admin_source_valid_auth_id,
               dc.name AS class_name, dc.source_id AS class_source_id,
               dc.credibility AS class_credibility,
               dc.review_status AS class_review_status,
               cds.name AS class_source_name,
               cds.source_type AS class_source_type,
               cds.license AS class_source_license,
               cds.authorization_proof AS class_source_proof,
               cds.rights_status AS class_source_rights_status,
               cds.revoked_at AS class_source_revoked_at,
               cds.expires_at AS class_source_expires_at,
               cds.pending_text AS class_source_pending_text,
               cds.review_status_text AS class_source_review_status_text,
               __CLASS_VALID_AUTH__ AS class_source_valid_auth_id
          FROM dialect_point p
          LEFT JOIN admin_division ad ON ad.code = p.admin_code
          LEFT JOIN dialect_classification dc ON dc.class_id = p.class_id
          LEFT JOIN data_source pds ON pds.source_id = p.source_id
          LEFT JOIN data_source ads ON ads.source_id = ad.source_id
          LEFT JOIN data_source cds ON cds.source_id = dc.source_id"""
        .replace("__POINT_VALID_AUTH__",
                 _valid_auth_sql("p.source_id", as_of_date=as_of))
        .replace("__ADMIN_VALID_AUTH__",
                 _valid_auth_sql("ad.source_id", as_of_date=as_of))
        .replace("__CLASS_VALID_AUTH__",
                 _valid_auth_sql("dc.source_id", as_of_date=as_of)),
        as_of_params)
    for p in points:
        p["_auth_candidates_by_source"] = auth_by_source
    point_classes = {}
    point_detail = {}
    for p in points:
        record_ids = [r["record_id"] for r in active
                      if r["point_id"] == p["point_id"]]
        cls_set = {class_of[i] for i in record_ids}
        orphan = not cls_set
        if orphan:
            cls, reasons = _classify_orphan_point(p, as_of_date=as_of)
            cls_set = {cls}
        else:
            reasons = sorted({
                reason for i in record_ids
                for reason in classification[i]["reasons"]})
        point_classes[p["point_id"]] = sorted(cls_set)
        point_detail[p["point_id"]] = {
            "classes": sorted(cls_set), "orphan": orphan,
            "reasons": reasons, "record_ids": record_ids,
            "admin_code": p["admin_code"],
            "admin_data_version": p["admin_data_version"],
            "point_source_id": p["point_source_id"],
            "admin_source_id": p["admin_source_id"],
            "class_source_id": p["class_source_id"],
            "source_chain": _source_chain_detail(
                p, ("point", "admin", "class"), as_of_date=as_of)}

    def summary_for(cls, counts):
        return {
            "total_points": sum(1 for v in point_classes.values()
                                if cls in v),
            "candidate_points": counts["candidate"]["points"],
            "archived_points": counts["archived"]["points"],
            "real_corpus_points_AB": counts["real_AB"]["points"],
            "locally_verified_points_A": counts["verified_A"]["points"],
            "audio_points": counts["audio"]["points"],
            "unverified_authorized_points_C": len({
                point_of[i] for i in views["usable_text"]
                if class_of.get(i) == cls and grade_of.get(i) == "C"
                and point_of.get(i)}),
            "commercial_points": counts["commercial"]["points"],
            "training_points": counts["training"]["points"],
            "export_points": counts["export"]["points"],
        }

    counts = {c: counts_for(c) for c in CLASSES}
    summaries = {c: summary_for(c, counts[c]) for c in CLASSES}

    # ===== 业务一致性检查 (保留, 不按分类过滤) =====
    issues = {}
    violations = rows("SELECT * FROM tombstone_violations")
    if violations:
        issues["tombstone_violations"] = violations
    unattributed = one("SELECT COUNT(*) FROM audit_log WHERE actor='unattributed'")
    if unattributed:
        issues["audit_unattributed"] = unattributed
    pending_reviews = one("SELECT COUNT(*) FROM authorization_review_queue "
                          "WHERE status IN ('pending','in_review')")
    binding = rows("""
        SELECT record_id, 'speaker_without_consent_id' AS problem FROM corpus_record
         WHERE speaker_id IS NOT NULL AND consent_id IS NULL
        UNION ALL SELECT record_id, 'granted_or_B_without_source_authorization_id' FROM corpus_record
         WHERE (authenticity_grade='B' OR authorization_status='granted')
           AND source_authorization_id IS NULL
        UNION ALL SELECT c.record_id, 'consent_speaker_mismatch' FROM corpus_record c
         JOIN consent_record k ON k.consent_id=c.consent_id WHERE k.speaker_id<>c.speaker_id
        UNION ALL SELECT c.record_id, 'auth_source_mismatch' FROM corpus_record c
         JOIN source_authorization sa ON sa.auth_id=c.source_authorization_id
         WHERE sa.source_id<>c.source_id""")
    if binding:
        issues["exact_binding_violations"] = binding
    pending_rights = {
        "data_source": one("SELECT COUNT(*) FROM data_source WHERE pending_text+pending_audio+"
                           "pending_commercial+pending_ai_training+pending_redistribution>0"),
        "source_authorization": one("SELECT COUNT(*) FROM source_authorization WHERE pending_text+"
                                    "pending_audio+pending_commercial+pending_ai_training+"
                                    "pending_redistribution>0")}
    stale = rows("""
        SELECT membership_id, purpose, record_id, audio_id FROM dataset_membership m
        WHERE (purpose='text' AND record_id NOT IN (SELECT record_id FROM usable_text_corpus))
           OR (purpose='commercial' AND record_id NOT IN (SELECT record_id FROM usable_commercial_corpus))
           OR (purpose='ai_training' AND record_id NOT IN (SELECT record_id FROM usable_training_corpus))
           OR (purpose='redistribution' AND record_id NOT IN (SELECT record_id FROM usable_export_corpus))
           OR (purpose='audio' AND audio_id NOT IN (SELECT audio_id FROM usable_audio))""")
    if stale:
        issues["stale_dataset_membership"] = stale
    unknown_ids = [r["record_id"] for r in active
                   if class_of[r["record_id"]] == "unknown"]
    if unknown_ids:
        issues["unknown_provenance"] = unknown_ids
    unknown_point_ids = sorted(
        pid for pid, v in point_classes.items() if "unknown" in v)
    if unknown_point_ids:
        issues["unknown_point_provenance"] = unknown_point_ids
    synthetic_markers = {
        "admin_division_data_version_synthetic": one(
            "SELECT COUNT(*) FROM admin_division WHERE data_version='synthetic'"),
        "data_source_license_synthetic": one(
            "SELECT COUNT(*) FROM data_source WHERE license LIKE 'Synthetic-%'"),
        "consent_document_ref_synthetic": one(
            "SELECT COUNT(*) FROM consent_record WHERE document_ref='synthetic-doc'"),
    }
    db.close()

    class_counts = {c: sum(1 for r in active
                           if class_of[r["record_id"]] == c)
                    for c in CLASSES}
    def _record_source_counts(field):
        out = {}
        for c in CLASSES:
            counter = collections.Counter(
                r[field] for r in active
                if class_of[r["record_id"]] == c)
            out[c] = {str(k): v for k, v in sorted(
                counter.items(), key=lambda kv: str(kv[0]))}
        return out

    def _point_source_counts(field):
        out = {}
        for c in CLASSES:
            counter = collections.Counter(
                p[field] for p in points
                if c in point_classes[p["point_id"]])
            out[c] = {str(k): v for k, v in sorted(
                counter.items(), key=lambda kv: str(kv[0]))}
        return out

    source_counts = _record_source_counts("source_id")
    point_class_counts = {
        c: sum(1 for v in point_classes.values() if c in v)
        for c in CLASSES}
    present_classes = {c for c in CLASSES
                       if class_counts[c] or point_class_counts[c]}
    report = {
        "mode": "db",
        "as_of_date": as_of.isoformat(),
        "date_basis": "UTC",
        # 声明只作标记; 合成存在性按逐条分类判定, 真实不被清零.
        "synthetic_fixture": bool(synthetic_fixture
                                  or "synthetic" in present_classes),
        "synthetic_fixture_declared": bool(synthetic_fixture),
        "contains_synthetic_fixture": "synthetic" in present_classes,
        "contains_real_data": "real" in present_classes,
        "contains_unknown_data": "unknown" in present_classes,
        "mixed_data": len(present_classes) > 1,
        "synthetic_markers_detected": synthetic_markers,
        "real_dialect_data": counts["real"]["real_AB"]["records"],
        "real_dialect_data_records": counts["real"]["real_AB"]["records"],
        "real_dialect_data_points": counts["real"]["real_AB"]["points"],
        "synthetic_fixture_records": class_counts["synthetic"],
        "unknown_records": class_counts["unknown"],
        "classification_counts": class_counts,
        "classification": classification,
        "source_counts_by_classification": source_counts,
        "point_source_counts_by_classification":
            _record_source_counts("point_source_id"),
        "admin_source_counts_by_classification":
            _record_source_counts("admin_source_id"),
        "class_source_counts_by_classification":
            _record_source_counts("class_source_id"),
        "point_source_counts_by_point_classification":
            _point_source_counts("point_source_id"),
        "admin_source_counts_by_point_classification":
            _point_source_counts("admin_source_id"),
        "point_classification": point_classes,
        "point_classification_counts": point_class_counts,
        "point_classification_detail": point_detail,
        "pending_authorization_reviews": pending_reviews,
        "pending_rights_entities": pending_rights,
        "issues": issues,
        "issue_counts": {k: (len(v) if isinstance(v, list) else v)
                         for k, v in issues.items()},
        # 真实口径只含 real 分类; 合成/未知各入其隔离字段.
        "coverage_summary_points": summaries["real"],
        "counts_records_vs_points": counts["real"],
        "synthetic_fixture_coverage_summary_points": {
            "synthetic_" + k: v for k, v in summaries["synthetic"].items()},
        "synthetic_fixture_counts_records_vs_points": {
            ("synthetic_grade_AB" if k == "real_AB"
             else "synthetic_" + k): v
            for k, v in counts["synthetic"].items()},
        "unknown_coverage_summary_points": {
            "unknown_" + k: v for k, v in summaries["unknown"].items()},
        "unknown_counts_records_vs_points": {
            ("unknown_grade_AB" if k == "real_AB"
             else "unknown_" + k): v
            for k, v in counts["unknown"].items()},
    }
    return report


if __name__ == "__main__":
    argv = sys.argv[1:]
    synthetic = "--synthetic-fixture" in argv
    registries_arg = {}
    cli_as_of = None
    args = []
    i = 0
    while i < len(argv):
        if argv[i] in ("--source-registry", "--authorization-registry") \
                and i + 1 < len(argv):
            with open(argv[i + 1], encoding="utf-8") as f:
                registries_arg[argv[i]] = json.load(f)
            i += 2
        elif argv[i] == "--as-of-date" and i + 1 < len(argv):
            # fix16: 注入统一 UTC 基准日 (严格 YYYY-MM-DD).
            cli_as_of = argv[i + 1]
            i += 2
        elif argv[i].startswith("--as-of-date="):
            cli_as_of = argv[i].split("=", 1)[1]
            i += 1
        elif argv[i] == "--synthetic-fixture":
            i += 1
        else:
            args.append(argv[i])
            i += 1
    if len(args) >= 2 and args[0] == "--db":
        print(json.dumps(check_db(args[1], synthetic_fixture=synthetic,
                                  as_of_date=cli_as_of),
                         ensure_ascii=False, indent=2))
    else:
        with open(args[0], encoding="utf-8") as f:
            data = json.load(f)
        def _registry_value(value, *keys):
            if isinstance(value, dict):
                for key in keys:
                    if key in value:
                        return value[key]
            return value
        print(json.dumps(check(
            data, synthetic_fixture=synthetic, as_of_date=cli_as_of,
            source_registry=_registry_value(
                registries_arg.get("--source-registry"),
                "source_registry", "sources"),
            authorization_registry=_registry_value(
                registries_arg.get("--authorization-registry"),
                "authorization_registry", "authorizations")),
            ensure_ascii=False, indent=2))
