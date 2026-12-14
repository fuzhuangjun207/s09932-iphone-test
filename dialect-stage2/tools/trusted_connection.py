#!/usr/bin/env python3
"""可信数据库连接 (S04 第二阶段 fix6/fix7).

信任边界
--------
SQLite 没有数据库用户/权限系统。本模块是应用访问方言数据库的唯一受支持入口:
宿主进程通过 connect() 打开连接, 注册宿主函数 dialect_trusted_connection()
并在任何调用方可执行 SQL 之前安装 connection authorizer (fix7: 运行时
connect 不接受 schema_sql/任意初始化 SQL, 打开即锁定并校验库已由运维
运维初始化服务 tools/init_service.py (独立运维账号, peer UID 校验) 完整初始化, 未初始化/部分初始化/
版本不符一律 fail-closed 拒绝且不创建文件)。authorizer 在语句准备
阶段区分:
  * 普通外部 SQL (trigger_or_view_name is None): 调用方只能执行业务操作;
  * 触发器内部写入 (trigger_or_view_name 非空): schema 触发器维护审计日志、
    复审队列身份、pending/逐用途周期/逐用途状态与 session 内部标志。
普通外部 SQL 因此不能:
  * UPDATE session_context.internal_audit_write / scratch_cycle, 不能增删
    session_context 行 (内部标志不再可由普通 SQL 直接设置);
  * 直接 INSERT/UPDATE/DELETE audit_log / record_version_log;
  * 直接修改 authorization_review_queue 身份字段或删除队列行;
  * 直接修改 data_source / source_authorization 的 pending_cycle* 与
    review_status_<purpose> (pending_<purpose> 清除仍走 schema clear guard);
  * UPDATE/DELETE review_approval 凭证;
  * 执行 DDL (CREATE/DROP/ALTER 表/视图/触发器/索引)、ATTACH/DETACH、
    危险 PRAGMA (如 writable_schema), 不能拆掉守卫触发器。

schema 侧 fail-closed: session 内部字段守卫触发器引用宿主函数
dialect_trusted_connection(); 未经本模块打开的连接没有该函数, 触碰内部
字段的语句直接报错, 不能先把 internal_audit_write 置 1 再绕过其他守卫。

失效处理: authorizer 拒绝返回 SQLITE_DENY, Python 侧抛
sqlite3.DatabaseError('not authorized'), 语句不执行、事务不部分提交。

边界声明: 拥有数据库文件写权限、能以任意进程/工具直接打开文件或替换
本模块代码的人属于特权人员, 触发器与 authorizer 都不能防其篡改; 生产环境
须以文件权限、最小权限服务账号、审计外送/WORM 存储兜底。本机制防的是
"普通应用调用方通过受支持连接提交原始 SQL 伪造内部权限"。
"""
import os
import sqlite3

_PURPOSES = ("text", "audio", "commercial", "ai_training", "redistribution")
_PROTECTED_ENTITY_COLUMNS = frozenset(
    ["pending_cycle"] +
    [f"pending_cycle_{p}" for p in _PURPOSES] +
    [f"review_status_{p}" for p in _PURPOSES])
_QUEUE_IDENTITY_COLUMNS = frozenset([
    "review_id", "source_id", "auth_id", "reason", "affected_scopes",
    "cycle_id", "created_at", "created_by", "created_basis"])
_DDL_ACTIONS = frozenset([
    sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_VIEW, sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TEMP_INDEX,
    sqlite3.SQLITE_DROP_TABLE, sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_VIEW, sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TEMP_INDEX,
    sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_REINDEX, sqlite3.SQLITE_ANALYZE])
_DANGEROUS_PRAGMAS = frozenset([
    "writable_schema", "schema_version", "user_version", "application_id",
    "encoding", "legacy_file_format", "journal_mode", "synchronous",
    "locking_mode", "temp_store", "mmap_size", "page_size", "auto_vacuum",
    "incremental_vacuum", "optimize", "shrink_memory", "wal_checkpoint"])


def _authorizer(action, arg1, arg2, db_name, trigger_or_view):
    # 触发器/视图内部访问: 放行 (schema 触发器维护内部状态与审计)。
    if trigger_or_view is not None:
        return sqlite3.SQLITE_OK
    table = (arg1 or "").lower()
    column = (arg2 or "").lower()
    if action in _DDL_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA:
        if table in _DANGEROUS_PRAGMAS:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_INSERT:
        if table in ("session_context", "audit_log", "record_version_log",
                     "schema_version"):
            return sqlite3.SQLITE_DENY
    elif action == sqlite3.SQLITE_DELETE:
        if table in ("session_context", "audit_log", "record_version_log",
                     "schema_version", "authorization_review_queue",
                     "review_approval"):
            return sqlite3.SQLITE_DENY
    elif action == sqlite3.SQLITE_UPDATE:
        if table == "session_context" and column in (
                "id", "internal_audit_write", "scratch_cycle"):
            return sqlite3.SQLITE_DENY
        if table in ("audit_log", "record_version_log", "schema_version",
                     "review_approval"):
            return sqlite3.SQLITE_DENY
        if table == "authorization_review_queue" and \
                column in _QUEUE_IDENTITY_COLUMNS:
            return sqlite3.SQLITE_DENY
        if table in ("data_source", "source_authorization") and \
                column in _PROTECTED_ENTITY_COLUMNS:
            return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK



EXPECTED_SCHEMA_VERSION = 7
EXPECTED_TABLES = frozenset([
    "schema_version", "session_context", "admin_division",
    "dialect_classification", "dialect_point", "data_source",
    "source_authorization", "speaker", "consent_record", "corpus_record",
    "audio_file", "verification_record", "record_version_log", "audit_log",
    "authorization_review_queue", "review_approval", "data_deletion_log",
    "dataset_membership", "backup_restore_log"])
EXPECTED_TRIGGER_COUNT = 88
EXPECTED_VIEW_COUNT = 14
_CRITICAL_TRIGGERS = frozenset([
    "trg_session_internal_guard", "trg_audit_no_direct_insert",
    "trg_vlog_no_direct_insert"])


def _validate_initialized(db, path):
    """校验已完整初始化; 不符抛 RuntimeError (调用方关闭连接)。"""
    try:
        version = db.execute(
            "SELECT MAX(version) FROM schema_version").fetchone()[0]
        tables = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        triggers = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
        views = db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='view'"
        ).fetchone()[0]
        session = db.execute(
            "SELECT COUNT(*) FROM session_context WHERE id=1").fetchone()[0]
    except sqlite3.Error as e:
        raise RuntimeError(
            f"database is not initialized (fail-closed): {path}: {e}") from e
    problems = []
    if version != EXPECTED_SCHEMA_VERSION:
        problems.append(f"schema_version={version}")
    if not EXPECTED_TABLES <= tables:
        problems.append(f"missing tables={sorted(EXPECTED_TABLES - tables)}")
    if len(triggers) != EXPECTED_TRIGGER_COUNT or \
            not _CRITICAL_TRIGGERS <= triggers:
        problems.append(f"trigger count={len(triggers)}")
    if views != EXPECTED_VIEW_COUNT:
        problems.append(f"view count={views}")
    if session != 1:
        problems.append("session_context row missing")
    if problems:
        raise RuntimeError(
            "database is not fully initialized (fail-closed): "
            f"{path}: " + "; ".join(problems))


def connect(path):
    """打开运行时可信连接 (fix7: 无初始化窗口)。

    不接受 schema_sql 或任何初始化参数 (传入即 TypeError); 文件不存在
    时直接拒绝且不创建空文件; authorizer 在返回连接前、任何调用方
    SQL 执行前安装; 随后校验库已完整初始化, 未初始化/部分初始化/
    版本不符关闭连接并抛错, 不得作为业务库使用。建库只能走运维
    入口 tools/init_database.py (独立部署环境, 固定 schema+哈希校验,
    原子落位, 不返回连接)。
    """
    if not path or path == ":memory:" or str(path).startswith("file:"):
        raise ValueError(
            "runtime connect requires an initialized database file path; "
            "in-memory/URI databases are not supported (fail-closed)")
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"database does not exist (runtime connect never creates or "
            f"initializes one): {path}")
    db = sqlite3.connect(path)
    try:
        db.create_function("dialect_trusted_connection", 0, lambda: 1)
        # 宿主在返回连接前设置 (调用方 SQL 尚不可执行): PERSIST 使
        # 运维预创建的 journal 文件可复用, 运行时无需 DB 目录写权限
        # 即可写事务 (目录 0710 运维:运行时组, 运行时不能建/删文件).
        db.execute("PRAGMA journal_mode=PERSIST")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA recursive_triggers=OFF")
        db.set_authorizer(_authorizer)  # 锁定后才校验/返回给调用方
        _validate_initialized(db, path)
    except BaseException:
        db.close()
        raise
    return db
