#!/usr/bin/env python3
"""方言数据库运维初始化服务 (S04 第二阶段 fix8).

真实操作系统身份边界 (不再使用环境变量认证):
  * 本服务由 systemd 以独立运维账号 (User=dialect-operator) 启动,
    运行时服务是另一个账号 (dialect-runtime). 部署时本文件与
    schema.sql 位于运维账号独占目录 (0700/0600), 运行时账号无权
    读取/执行初始化代码与 schema;
  * Unix Domain Socket 位于运维独占目录 (0700), socket 文件 0600;
    服务端再用 SO_PEERCRED 校验连接方 UID 必须等于服务自身 euid
    (运维账号), 运行时账号即使伪造环境变量、import 客户端、直连
    socket 或调用 CLI 也无法获得初始化权限;
  * 请求只允许 {"action": "init"|"migrate", "name": "<basename>"},
    不接受 SQL/schema/路径; 目标目录由服务启动参数固定 (运维控制),
    schema 只能是固定文件且 SHA256 钉住校验;
  * 核心初始化函数另行校验: 进程 euid 必须等于本文件 owner (运维
    身份绑定) 且目标目录 owner 必须等于 euid 且不可被组/其他写.
    运行时账号即使拿到代码副本直接调用核心函数, 对生产 DB 目录
    (运维所有, 运行时仅穿越) 也会被拒绝;
  * 初始化在目标目录临时文件上完成并完整校验, 原子 os.link 落位,
    不返回连接; 失败删除临时文件, 不产生部分库. DB 文件落位为
    运维:运行时组 0660 (指定 --runtime-group 时) 或 0600.

边界: 拥有运维账号、数据库文件写权限或能替换宿主程序者是特权
人员, 本机制不宣称防御其篡改; 生产须文件权限+最小权限账号+
审计外送/WORM. 环境变量在本机制中不承担任何认证作用.
"""
import grp
import hashlib
import json
import os
import re
import signal
import socket
import sqlite3
import struct
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trusted_connection import (EXPECTED_SCHEMA_VERSION, EXPECTED_TABLES,
                                EXPECTED_TRIGGER_COUNT, EXPECTED_VIEW_COUNT,
                                connect as runtime_connect)

_SCHEMA_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "schema.sql")
PINNED_SCHEMA_SHA256 = \
    "3469c6fc445d922a04987d88fece7f3c92d8132b8ff53fe1cc5fb2209122b9f4"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def _require_operator_identity(target_path):
    """euid 必须等于运维代码 owner 且目标目录归 euid 所有.

    这是内核提供的进程身份, 无法由环境变量/import/普通 SQL 伪造.
    """
    euid = os.geteuid()
    code_owner = os.stat(os.path.abspath(__file__)).st_uid
    if euid != code_owner:
        raise PermissionError(
            f"operator identity required: euid={euid} != operator code "
            f"owner uid={code_owner}; runtime identity cannot initialize")
    parent = os.path.dirname(os.path.abspath(target_path))
    st = os.stat(parent)
    if st.st_uid != euid:
        raise PermissionError(
            f"target directory owner uid={st.st_uid} != operator "
            f"euid={euid}; refusing to initialize in a directory the "
            "operator identity does not own")
    if st.st_mode & 0o002:
        raise PermissionError(
            "target directory must not be other writable")


def _load_pinned_schema():
    with open(_SCHEMA_PATH, "rb") as f:
        raw = f.read()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != PINNED_SCHEMA_SHA256:
        raise RuntimeError(
            f"bundled schema.sql sha256 mismatch: {digest} != pinned "
            f"{PINNED_SCHEMA_SHA256}; refusing to initialize")
    return raw.decode("utf-8")


def _verify_initialized(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        version = db.execute(
            "SELECT MAX(version) FROM schema_version").fetchone()[0]
        tables = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        triggers = db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='trigger'"
        ).fetchone()[0]
        views = db.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='view'"
        ).fetchone()[0]
        session = db.execute(
            "SELECT internal_audit_write FROM session_context WHERE id=1"
        ).fetchone()
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        fk = db.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        db.close()
    problems = []
    if version != EXPECTED_SCHEMA_VERSION:
        problems.append(f"schema_version={version}")
    if not EXPECTED_TABLES <= tables:
        problems.append(f"missing tables={sorted(EXPECTED_TABLES - tables)}")
    if triggers != EXPECTED_TRIGGER_COUNT:
        problems.append(f"trigger count={triggers}")
    if views != EXPECTED_VIEW_COUNT:
        problems.append(f"view count={views}")
    if session is None or session[0] != 0:
        problems.append(f"session_context={session}")
    if integrity != "ok":
        problems.append(f"integrity_check={integrity}")
    if fk:
        problems.append(f"foreign_key_check={fk}")
    if problems:
        raise RuntimeError("initialized database verification failed: "
                           + "; ".join(problems))
    db = runtime_connect(path)
    db.close()


def _initialize(path, runtime_gid=None):
    """运维核心初始化: 原子创建新库, 不接受任意 SQL, 不返回连接."""
    path = os.path.abspath(path)
    _require_operator_identity(path)
    if os.path.exists(path):
        raise FileExistsError(
            f"refusing to initialize over existing file: {path}")
    journal = path + "-journal"
    if os.path.exists(journal):
        os.remove(journal)  # 无 DB 的孤儿 journal (上次初始化中断)
    parent = os.path.dirname(path)
    schema_sql = _load_pinned_schema()
    fd, tmp = tempfile.mkstemp(prefix=".dialect-init-", dir=parent)
    os.close(fd)
    try:
        db = sqlite3.connect(tmp)
        try:
            db.create_function("dialect_trusted_connection", 0, lambda: 1)
            db.executescript(schema_sql)
            db.commit()
        finally:
            db.close()
        _verify_initialized(tmp)
        if runtime_gid is not None:
            os.chown(tmp, os.geteuid(), runtime_gid)
            os.chmod(tmp, 0o660)
        else:
            os.chmod(tmp, 0o600)
        # 先落位预创建 journal (PERSIST), 再原子落位 DB: 运行时目录
        # 不可写也能写事务, 且不能建/删/替换生产文件.
        jfd = os.open(journal, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(jfd)
        try:
            if runtime_gid is not None:
                os.chown(journal, os.geteuid(), runtime_gid)
                os.chmod(journal, 0o660)
            os.link(tmp, path)
        except BaseException:
            if os.path.exists(journal):
                os.remove(journal)
            raise
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return {"initialized": path, "schema_version": EXPECTED_SCHEMA_VERSION,
            "schema_sha256": PINNED_SCHEMA_SHA256,
            "operator_uid": os.geteuid()}


def _migrate(path):
    """运维迁移 (fail-closed): 当前无捆绑迁移脚本, 一律拒绝."""
    path = os.path.abspath(path)
    _require_operator_identity(path)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"database does not exist: {path}")
    raise RuntimeError(
        "no bundled migration scripts; refusing to migrate "
        f"{path} (file unchanged). Migrations must be added as pinned, "
        "hash-verified operator scripts before use.")


def _peer_uid(conn):
    cred = conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED,
                           struct.calcsize("3i"))
    _pid, uid, _gid = struct.unpack("3i", cred)
    return uid


def serve(socket_path, db_dir, runtime_gid=None):
    """运维初始化服务: 仅接受运维 UID 的 peer 连接."""
    socket_path = os.path.abspath(socket_path)
    db_dir = os.path.abspath(db_dir)
    euid = os.geteuid()
    if os.stat(os.path.abspath(__file__)).st_uid != euid:
        raise PermissionError(
            "init service must run as the operator identity that owns "
            "the operator code")
    sock_dir = os.path.dirname(socket_path)
    st = os.stat(sock_dir)
    if st.st_uid != euid or st.st_mode & 0o077:
        raise PermissionError(
            "socket directory must be operator-owned mode 0700")
    st = os.stat(db_dir)
    if st.st_uid != euid or st.st_mode & 0o002 or \
            (runtime_gid is not None and st.st_gid == runtime_gid
             and st.st_mode & 0o020):
        raise PermissionError(
            "db directory must be operator-owned, not other writable, "
            "and not writable by the runtime group")
    if os.path.exists(socket_path):
        raise FileExistsError(f"socket already exists: {socket_path}")
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    try:
        srv.bind(socket_path)
        os.chmod(socket_path, 0o600)
        srv.listen(8)
        print(json.dumps({"ready": True, "pid": os.getpid(),
                          "operator_uid": euid, "socket": socket_path,
                          "db_dir": db_dir}), flush=True)
        while True:
            conn, _ = srv.accept()
            with conn:
                peer = _peer_uid(conn)
                try:
                    if peer != euid:
                        raise PermissionError(
                            f"peer uid={peer} is not operator uid={euid}; "
                            "initialization denied")
                    raw = b""
                    while not raw.endswith(b"\n") and len(raw) <= 4096:
                        chunk = conn.recv(4096)
                        if not chunk:
                            break
                        raw += chunk
                    req = json.loads(raw.decode("utf-8"))
                    if set(req) != {"action", "name"}:
                        raise ValueError(
                            "request must contain exactly action and name")
                    name = req["name"]
                    if not isinstance(name, str) or not _NAME_RE.match(name) \
                            or ".." in name:
                        raise ValueError("invalid database name")
                    target = os.path.join(db_dir, name)
                    if req["action"] == "info":
                        result = {"initialized": target, "db_dir": db_dir,
                                  "operator_uid": euid}
                    elif req["action"] == "init":
                        result = _initialize(target, runtime_gid)
                    elif req["action"] == "migrate":
                        result = _migrate(target)
                    else:
                        raise ValueError(f"unknown action: {req['action']!r}")
                    result["peer_uid"] = peer
                    resp = {"ok": True, "result": result}
                except Exception as e:
                    resp = {"ok": False,
                            "error": f"{type(e).__name__}: {e}",
                            "peer_uid": peer, "operator_uid": euid}
                    print(json.dumps(resp, ensure_ascii=False),
                          file=sys.stderr, flush=True)
                conn.sendall((json.dumps(resp, ensure_ascii=False)
                              + "\n").encode("utf-8"))
    finally:
        srv.close()
        if os.path.exists(socket_path):
            os.remove(socket_path)


def main(argv):
    args = argv[1:]
    if args[:1] != ["serve"]:
        print(json.dumps({"error": "usage: init_service.py serve "
                          "--socket <path> --db-dir <dir> "
                          "[--runtime-group <group>]"}), file=sys.stderr)
        return 2
    args = args[1:]
    opts = {}
    while args:
        if args[0] in ("--socket", "--db-dir", "--runtime-group") \
                and len(args) >= 2:
            opts[args[0]] = args[1]
            args = args[2:]
        else:
            print(json.dumps({"error": f"unknown option: {args[0]}"}),
                  file=sys.stderr)
            return 2
    if "--socket" not in opts or "--db-dir" not in opts:
        print(json.dumps({"error": "--socket and --db-dir are required"}),
              file=sys.stderr)
        return 2
    runtime_gid = None
    if "--runtime-group" in opts:
        runtime_gid = grp.getgrnam(opts["--runtime-group"]).gr_gid
    try:
        serve(opts["--socket"], opts["--db-dir"], runtime_gid)
    except Exception as e:
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}),
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
