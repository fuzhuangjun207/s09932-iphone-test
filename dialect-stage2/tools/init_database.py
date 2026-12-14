#!/usr/bin/env python3
"""方言数据库初始化客户端 (S04 第二阶段 fix8).

本模块不含初始化逻辑/schema, 只是向运维初始化服务
(tools/init_service.py, 独立运维账号运行) 发送 {action, name} 请求.
认证由操作系统完成: socket 目录 0700 + socket 0600 (运维独占) 与
服务端 SO_PEERCRED peer UID 校验 (必须等于运维 UID). 环境变量不
承担认证: 伪造 DIALECT_DB_INIT_AUTHORIZED 或任何环境变量、import
本模块、直接调用函数、运行 CLI, 都不能让运行时账号获得初始化权限.
DIALECT_DB_INIT_SOCKET 仅是 socket 路径定位 (非凭证), 指向伪造
socket 也无法冒充运维服务完成生产目录初始化.

用法 (运维账号): init_database.py [--socket <path>] [--migrate] <db_path>
"""
import json
import os
import socket
import sys

PINNED_SCHEMA_SHA256 = \
    "3469c6fc445d922a04987d88fece7f3c92d8132b8ff53fe1cc5fb2209122b9f4"
DEFAULT_SOCKET = "/run/dialect-operator/init.sock"


def _send(action, name, sock_path):
    req = {"action": action, "name": name}
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(30)
        s.connect(sock_path)  # 运行时账号在此被文件权限拒绝
        s.sendall((json.dumps(req) + "\n").encode("utf-8"))
        raw = b""
        while not raw.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            raw += chunk
    resp = json.loads(raw.decode("utf-8"))
    if not resp.get("ok"):
        raise PermissionError(resp.get("error", "init service denied"))
    return resp["result"]


def _request(action, path, socket_path=None):
    path = os.path.abspath(path)
    sock_path = socket_path or os.environ.get(
        "DIALECT_DB_INIT_SOCKET", DEFAULT_SOCKET)
    # 先经 peer 校验确认服务 db_dir 与请求目录一致, 避免在错误目录建库
    info = _send("info", os.path.basename(path), sock_path)
    if os.path.dirname(os.path.abspath(info["initialized"])) != \
            os.path.dirname(path):
        raise RuntimeError(
            f"init service db_dir mismatch: {info['db_dir']} "
            f"!= requested {os.path.dirname(path)}")
    result = _send(action, os.path.basename(path), sock_path)
    if os.path.dirname(os.path.abspath(result["initialized"])) != \
            os.path.dirname(path):
        raise RuntimeError(
            f"init service db_dir mismatch: {result['initialized']} "
            f"!= requested {path}")
    return result


def initialize_database(path, socket_path=None):
    """请求运维服务初始化; 仅运维 UID 的 peer 连接会被接受."""
    return _request("init", path, socket_path)


def migrate_database(path, socket_path=None):
    """请求运维服务迁移 (当前 fail-closed); 同样须运维 UID."""
    return _request("migrate", path, socket_path)


def main(argv):
    args = argv[1:]
    migrate = False
    socket_path = None
    while args[:1] in (["--migrate"], ["--socket"]):
        if args[0] == "--migrate":
            migrate = True
            args = args[1:]
        else:
            if len(args) < 2:
                print(json.dumps({"error": "--socket requires a path"}),
                      file=sys.stderr)
                return 2
            socket_path = args[1]
            args = args[2:]
    if len(args) != 1 or args[0].startswith("-"):
        print(json.dumps({"error": "usage: init_database.py "
                          "[--socket <path>] [--migrate] <db_path> "
                          "(no schema/SQL options)"}), file=sys.stderr)
        return 2
    try:
        result = migrate_database(args[0], socket_path) if migrate \
            else initialize_database(args[0], socket_path)
    except Exception as e:
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}),
              file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
