"""测试建库辅助 (fix8): 以测试进程身份 (运维身份) 启动 init_service
daemon (socket 目录 0700, peer UID 校验), 再经客户端 CLI 初始化.
生产环境 daemon 由 systemd 以独立运维账号运行; 测试中 daemon 与
客户端同为测试进程 UID, peer 校验真实执行. 环境变量仅定位 socket.
"""
import json, os, subprocess, sys, tempfile, time

def operator_init(root, path):
    path = os.path.abspath(path)
    sock_dir = tempfile.mkdtemp(prefix="dialect-init-sock-")
    os.chmod(sock_dir, 0o700)
    sock = os.path.join(sock_dir, "init.sock")
    daemon = subprocess.Popen(
        [sys.executable, os.path.join(root, "tools", "init_service.py"),
         "serve", "--socket", sock, "--db-dir", os.path.dirname(path)],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        line = daemon.stdout.readline()
        ready = json.loads(line)
        assert ready.get("ready") and ready.get("operator_uid") == os.geteuid(), ready
        env = dict(os.environ, DIALECT_DB_INIT_SOCKET=sock)
        env.pop("DIALECT_DB_INIT_AUTHORIZED", None)
        subprocess.run(
            [sys.executable, os.path.join(root, "tools", "init_database.py"), path],
            check=True, env=env, capture_output=True, text=True)
    finally:
        daemon.terminate()
        try:
            daemon.wait(timeout=5)
        except subprocess.TimeoutExpired:
            daemon.kill(); daemon.wait()
        if os.path.exists(sock):
            os.remove(sock)
        os.rmdir(sock_dir)
