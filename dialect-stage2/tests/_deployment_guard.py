#!/usr/bin/env python3
# S04 第二阶段 fix10/fix11: 真实 systemd 部署测试的防误删守卫.
#
# fix10: 入口只读 preflight, 专用一次性 VM 授权标记, 既有部署一律
# BLOCKED, 清理只针对本次创建资源.
# fix11 P1-1 目录清理完整所有权: 注册目录时递归记录完整目录树
# (每层目录/普通文件/符号链接/其他类型: 相对路径/类型/dev/inode/
# uid/gid/权限, 普通文件加 SHA256+size, 符号链接记链接目标, 其他
# 类型记 rdev). 清理前重新扫描与清单逐项比较; 新增/缺失/内容变化/
# 权限/属主/inode 变化/符号链接替换/结构变化任一发生, 拒绝清理
# 整个受影响目录, 不得部分递归删除、不得忽略异常. 确认归属后
# 逐项按清单逆序 (深层优先) 删除, 全程目录 fd + O_NOFOLLOW,
# 每项删除前在父目录 fd 下复核身份, 不得仅凭顶层 inode 递归删除.
# 无法证明归属者保留并列入 refused.
#
# 生命周期: 目录须在内容最终确定后 register() 封存完整清单.
# 创建后内容还会合法变化的目录 (如 systemd StateDirectory 内的
# 数据库) 先 register_identity() 记录顶层身份, 内容最终确定后
# seal(path, allowed_relpaths=...) 校验顶层 inode 未变且实际条目
# 是允许集的子集才封存清单; 未封存或封存被拒者清理一律拒绝保留,
# 封存不得把无关文件洗白为自有资源.
import hashlib, os, stat, subprocess

UNIT_NAME = "dialect-init.service"
UNIT_PATH = "/etc/systemd/system/dialect-init.service"
WANTS_PATH = ("/etc/systemd/system/multi-user.target.wants/"
              "dialect-init.service")
DB_DIR = "/var/lib/dialect"
OPERATOR_DIR = "/opt/dialect-operator"
RUNTIME_DIR = "/opt/dialect-runtime"
RUN_DIR = "/run/dialect-operator"
FIXED_PATHS = (UNIT_PATH, WANTS_PATH, DB_DIR, OPERATOR_DIR,
               RUNTIME_DIR, RUN_DIR)
PARENT_PATHS = ("/etc/systemd/system", "/var/lib", "/opt", "/run")

AUTH_ENV = "DIALECT_STAGE2_DISPOSABLE_VM"
AUTH_ENV_VALUE = "I-UNDERSTAND-THIS-IS-A-DISPOSABLE-VM"
MARKER_PATH = "/etc/dialect-stage2-disposable-vm"
MARKER_TOKEN = "dialect-stage2-disposable-vm"

_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)


def sha256_file(path):
    h = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | _O_CLOEXEC)
    try:
        while True:
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            h.update(chunk)
    finally:
        os.close(fd)
    return h.hexdigest()


def _entry_type(mode):
    if stat.S_ISDIR(mode):
        return "dir"
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISFIFO(mode):
        return "other:fifo"
    if stat.S_ISSOCK(mode):
        return "other:socket"
    if stat.S_ISCHR(mode):
        return "other:char-device"
    if stat.S_ISBLK(mode):
        return "other:block-device"
    return "other:unknown"


def _hash_fd(fd):
    h = hashlib.sha256()
    os.lseek(fd, 0, os.SEEK_SET)
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        h.update(chunk)
    return h.hexdigest()


def _entry_from_stat(relpath, st):
    return {"relpath": relpath, "type": _entry_type(st.st_mode),
            "dev": st.st_dev, "ino": st.st_ino,
            "uid": st.st_uid, "gid": st.st_gid,
            "mode": oct(stat.S_IMODE(st.st_mode))}


def scan_tree(path):
    """递归扫描完整目录树 (目录 fd + O_NOFOLLOW, 不跟随符号链接).

    返回条目列表, 根条目 relpath='.', 其余为相对路径, 按 relpath
    排序. 任一层无法扫描/哈希/读链接目标即抛异常 (fail-closed),
    调用方不得忽略.
    """
    root_st = os.lstat(path)
    root = _entry_from_stat(".", root_st)
    if root["type"] == "file":
        root["size"] = root_st.st_size
        root["sha256"] = sha256_file(path)
        return [root]
    if root["type"] == "symlink":
        root["link_target"] = os.readlink(path)
        return [root]
    if root["type"] != "dir":
        root["rdev"] = root_st.st_rdev
        return [root]
    entries = [root]
    root_fd = os.open(path, os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW
                      | _O_CLOEXEC)
    try:
        fst = os.fstat(root_fd)
        if (fst.st_dev, fst.st_ino) != (root_st.st_dev, root_st.st_ino):
            raise OSError(f"directory replaced during scan: {path}")
        _scan_dir(root_fd, "", entries)
    finally:
        os.close(root_fd)
    entries.sort(key=lambda e: e["relpath"])
    return entries


def _scan_dir(dir_fd, prefix, entries):
    for name in sorted(os.listdir(dir_fd)):
        rel = f"{prefix}{name}"
        st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        entry = _entry_from_stat(rel, st)
        if entry["type"] == "dir":
            entries.append(entry)
            child_fd = os.open(name, os.O_RDONLY | _O_DIRECTORY
                               | _O_NOFOLLOW | _O_CLOEXEC, dir_fd=dir_fd)
            try:
                fst = os.fstat(child_fd)
                if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
                    raise OSError(f"directory replaced during scan: {rel}")
                _scan_dir(child_fd, rel + "/", entries)
            finally:
                os.close(child_fd)
        elif entry["type"] == "file":
            fd = os.open(name, os.O_RDONLY | _O_NOFOLLOW | _O_CLOEXEC,
                         dir_fd=dir_fd)
            try:
                fst = os.fstat(fd)
                if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino) \
                        or not stat.S_ISREG(fst.st_mode):
                    raise OSError(f"file replaced during scan: {rel}")
                entry["size"] = fst.st_size
                entry["sha256"] = _hash_fd(fd)
            finally:
                os.close(fd)
            entries.append(entry)
        elif entry["type"] == "symlink":
            entry["link_target"] = os.readlink(name, dir_fd=dir_fd)
            entries.append(entry)
        else:
            entry["rdev"] = st.st_rdev
            entries.append(entry)


def diff_entries(expected, actual):
    """逐项比较清单; 返回差异列表 (空表示完全一致)."""
    diffs = []
    exp = {e["relpath"]: e for e in expected}
    act = {e["relpath"]: e for e in actual}
    for rel in sorted(set(act) - set(exp)):
        diffs.append({"relpath": rel, "change": "added",
                      "actual_type": act[rel]["type"]})
    for rel in sorted(set(exp) - set(act)):
        diffs.append({"relpath": rel, "change": "missing",
                      "expected_type": exp[rel]["type"]})
    for rel in sorted(set(exp) & set(act)):
        e, a = exp[rel], act[rel]
        for field in ("type", "dev", "ino", "uid", "gid", "mode",
                      "size", "sha256", "link_target", "rdev"):
            if e.get(field) != a.get(field):
                diffs.append({"relpath": rel, "change": "changed",
                              "field": field,
                              "expected": e.get(field),
                              "actual": a.get(field)})
    return diffs


def snapshot_path(path):
    """只读快照: 存在性 + 完整目录树清单 (fix11 递归)."""
    if not os.path.lexists(path):
        return {"path": path, "exists": False}
    st = os.lstat(path)
    info = {"path": path, "exists": True, "dev": st.st_dev,
            "ino": st.st_ino, "uid": st.st_uid, "gid": st.st_gid,
            "mode": oct(stat.S_IMODE(st.st_mode)),
            "is_symlink": stat.S_ISLNK(st.st_mode),
            "is_dir": stat.S_ISDIR(st.st_mode),
            "is_file": stat.S_ISREG(st.st_mode)}
    try:
        info["entries"] = scan_tree(path)
    except Exception as exc:  # 快照失败如实记录, 不掩盖
        info["scan_error"] = f"{type(exc).__name__}: {exc}"
    return info


def snapshot_fixed_paths():
    return {p: snapshot_path(p) for p in FIXED_PATHS}


def unit_load_state():
    """只读查询 systemd 是否已知该 unit; 查询失败按未知处理并报告."""
    try:
        r = subprocess.run(
            ["systemctl", "show", UNIT_NAME,
             "-p", "LoadState", "-p", "ActiveState", "-p", "UnitFileState"],
            capture_output=True, text=True, timeout=30)
        fields = {}
        for line in r.stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                fields[k] = v
        return {"returncode": r.returncode, "fields": fields,
                "stderr": r.stderr.strip()[-200:]}
    except Exception as exc:  # 查询本身失败: fail-closed
        return {"returncode": None, "fields": {}, "stderr": str(exc)}


def check_authorization(env=None, marker_path=MARKER_PATH):
    """显式授权: 环境标记精确匹配 + root 所有的标记文件含令牌."""
    env = os.environ if env is None else env
    reasons = []
    if env.get(AUTH_ENV) != AUTH_ENV_VALUE:
        reasons.append(f"missing explicit authorization env {AUTH_ENV}")
    if not os.path.lexists(marker_path):
        reasons.append(f"missing disposable-VM marker file {marker_path}")
    else:
        st = os.lstat(marker_path)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
            reasons.append("disposable-VM marker is not a regular file")
        elif st.st_uid != 0:
            reasons.append("disposable-VM marker is not owned by root")
        elif stat.S_IMODE(st.st_mode) & 0o022:
            reasons.append("disposable-VM marker is group/world writable")
        else:
            with open(marker_path, encoding="utf-8", errors="replace") as f:
                if MARKER_TOKEN not in f.read():
                    reasons.append("disposable-VM marker token mismatch")
    return reasons


def preflight(env=None, marker_path=MARKER_PATH):
    """只读前置检查. 返回 (ok, reasons, snapshot).

    ok=False 时调用方必须立即 BLOCKED 退出, 不得停止服务、删除
    文件、覆盖数据库或 daemon-reload.
    """
    reasons = check_authorization(env, marker_path)
    for parent in PARENT_PATHS:
        if os.path.islink(parent) or not os.path.isdir(parent):
            reasons.append(f"parent path unsafe or missing: {parent}")
    snapshot = snapshot_fixed_paths()
    for path, info in snapshot.items():
        if info["exists"]:
            reasons.append(f"existing deployment path present: {path}")
    load = unit_load_state()
    snapshot["_unit_load_state"] = load
    load_state = load["fields"].get("LoadState")
    if load["returncode"] != 0 or load_state is None:
        reasons.append("cannot verify systemd unit load state "
                       "(fail-closed)")
    elif load_state != "not-found":
        reasons.append(f"systemd already knows {UNIT_NAME}: "
                       f"LoadState={load_state} "
                       f"ActiveState={load['fields'].get('ActiveState')}")
    return (not reasons), reasons, snapshot


class OwnedResources:
    """本次测试创建资源的完整所有权清单; 清理前逐项证明所有权.

    register(path): 内容最终确定后调用, 递归封存完整目录树清单.
    register_identity(path): 创建后立即记录顶层身份, 待 seal().
    seal(path, allowed_relpaths): 内容最终确定后封存; 顶层 inode
      必须与创建时一致, 实际条目必须是允许集子集, 否则封存被拒,
      清理时整目录拒绝保留 (无关文件不得被洗白).
    cleanup(): 只删除复核完全通过的资源, 逐项逆序 fd 安全删除;
      不符者整目录保留并报告 refused + 逐项差异, 绝不递归删除.
    """

    def __init__(self):
        self.records = []
        self.service_started = False
        self.unit_record = None

    def _find(self, path):
        for record in self.records:
            if record["path"] == path:
                return record
        return None

    def register(self, path):
        if self._find(path) is not None:
            raise ValueError(f"already registered: {path}")
        entries = scan_tree(path)
        root = next(e for e in entries if e["relpath"] == ".")
        record = {"path": path, "dev": root["dev"], "ino": root["ino"],
                  "uid": root["uid"], "gid": root["gid"],
                  "mode": root["mode"],
                  "is_dir": root["type"] == "dir",
                  "type": root["type"],
                  "sha256": root.get("sha256"),
                  "entries": entries, "sealed": True,
                  "seal_refused": None}
        self.records.append(record)
        if path == UNIT_PATH:
            self.unit_record = record
        return record

    def register_identity(self, path):
        if self._find(path) is not None:
            raise ValueError(f"already registered: {path}")
        st = os.lstat(path)
        record = {"path": path, "dev": st.st_dev, "ino": st.st_ino,
                  "uid": st.st_uid, "gid": st.st_gid,
                  "mode": oct(stat.S_IMODE(st.st_mode)),
                  "is_dir": stat.S_ISDIR(st.st_mode),
                  "type": _entry_type(st.st_mode),
                  "sha256": None, "entries": None, "sealed": False,
                  "seal_refused": None}
        self.records.append(record)
        if path == UNIT_PATH:
            self.unit_record = record
        return record

    def seal(self, path, allowed_relpaths=None):
        record = self._find(path)
        if record is None:
            raise ValueError(f"seal without register_identity: {path}")
        if record["sealed"]:
            return record
        try:
            entries = scan_tree(path)
        except Exception as exc:
            record["seal_refused"] = (
                f"seal-scan-failed:{type(exc).__name__}:{exc}")
            return record
        root = next(e for e in entries if e["relpath"] == ".")
        if (root["dev"], root["ino"]) != (record["dev"], record["ino"]):
            record["seal_refused"] = (
                "seal-refused:inode-mismatch-not-owned-by-this-test")
            return record
        if root["type"] != record["type"]:
            record["seal_refused"] = (
                "seal-refused:type-changed-not-owned-by-this-test")
            return record
        if allowed_relpaths is not None:
            allowed = set(allowed_relpaths) | {"."}
            actual = {e["relpath"] for e in entries}
            extra = sorted(actual - allowed)
            if extra:
                record["seal_refused"] = (
                    "seal-refused:unexpected-entries-not-owned:"
                    + ",".join(extra))
                record["seal_extra_entries"] = extra
                return record
        record.update({"uid": root["uid"], "gid": root["gid"],
                       "mode": root["mode"], "entries": entries,
                       "sha256": root.get("sha256"), "sealed": True,
                       "seal_refused": None})
        return record

    def _verify(self, record):
        """返回 (verdict, diffs). verdict: verified/already-absent/refused:*"""
        path = record["path"]
        if record.get("seal_refused"):
            return f"refused:{record['seal_refused']}", [
                {"relpath": ".", "change": "seal-refused",
                 "detail": record["seal_refused"]}]
        if not record.get("sealed") or record.get("entries") is None:
            return ("refused:unsealed-manifest-incomplete-"
                    "ownership-not-proven"), [
                {"relpath": ".", "change": "unsealed"}]
        if not os.path.lexists(path):
            return "already-absent", []
        try:
            actual = scan_tree(path)
        except Exception as exc:
            return (f"refused:scan-failed:{type(exc).__name__}:{exc}",
                    [{"relpath": ".", "change": "scan-failed",
                      "detail": str(exc)}])
        diffs = diff_entries(record["entries"], actual)
        if not diffs:
            return "verified", []
        root_diffs = [d for d in diffs if d["relpath"] == "."]
        if any(d.get("field") in ("dev", "ino") for d in root_diffs):
            verdict = "refused:inode-mismatch-not-owned-by-this-test"
        elif any(d.get("field") == "sha256" for d in diffs):
            verdict = "refused:content-mismatch-not-owned-by-this-test"
        elif any(d.get("field") == "type" for d in diffs):
            verdict = "refused:type-changed-not-owned-by-this-test"
        else:
            verdict = "refused:tree-mismatch-not-owned-by-this-test"
        return verdict, diffs

    def _open_parent(self, record, relpath):
        """打开 relpath 父目录 fd 并复核沿途每层目录身份.

        relpath='.' 表示根自身, 返回 (根父目录fd, 根目录名).
        其余返回 (父目录fd, 条目名). 调用方负责关闭 fd.
        """
        entries = {e["relpath"]: e for e in record["entries"]}
        root_path = record["path"].rstrip("/") or "/"
        parent_path, root_name = os.path.split(root_path)
        if not root_name:
            raise OSError(f"refusing to delete filesystem root: {root_path}")
        fd = os.open(parent_path or "/",
                     os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC)
        try:
            if relpath == ".":
                return fd, root_name
            # 进入根目录并复核根身份
            root_fd = os.open(root_name,
                              os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW
                              | _O_CLOEXEC, dir_fd=fd)
            os.close(fd)
            fd = root_fd
            fst = os.fstat(fd)
            root = entries["."]
            if (fst.st_dev, fst.st_ino) != (root["dev"], root["ino"]):
                raise OSError("root directory replaced during cleanup")
            parts = relpath.split("/")
            for i, part in enumerate(parts[:-1]):
                sub_rel = "/".join(parts[:i + 1])
                child = os.open(part, os.O_RDONLY | _O_DIRECTORY
                                | _O_NOFOLLOW | _O_CLOEXEC, dir_fd=fd)
                os.close(fd)
                fd = child
                fst = os.fstat(fd)
                exp = entries[sub_rel]
                if (fst.st_dev, fst.st_ino) != (exp["dev"], exp["ino"]) \
                        or fst.st_uid != exp["uid"] \
                        or fst.st_gid != exp["gid"] \
                        or oct(stat.S_IMODE(fst.st_mode)) != exp["mode"]:
                    raise OSError(
                        f"parent directory changed during cleanup: {sub_rel}")
            return fd, parts[-1]
        except Exception:
            os.close(fd)
            raise

    def _delete_entry(self, record, entry):
        """在父目录 fd 下复核身份后删除单个条目 (防检查-删除竞态)."""
        parent_fd, name = self._open_parent(record, entry["relpath"])
        try:
            st = os.stat(name, dir_fd=parent_fd, follow_symlinks=False)
            now = _entry_from_stat(entry["relpath"], st)
            if entry["type"] == "symlink":
                now["link_target"] = os.readlink(name, dir_fd=parent_fd)
            if entry["type"].startswith("other:"):
                now["rdev"] = st.st_rdev
            if entry["type"] == "file":
                fd = os.open(name, os.O_RDONLY | _O_NOFOLLOW | _O_CLOEXEC,
                             dir_fd=parent_fd)
                try:
                    fst = os.fstat(fd)
                    if (fst.st_dev, fst.st_ino) != (st.st_dev, st.st_ino):
                        raise OSError("file replaced during cleanup: "
                                      + entry["relpath"])
                    now["size"] = fst.st_size
                    now["sha256"] = _hash_fd(fd)
                finally:
                    os.close(fd)
            diffs = diff_entries([entry], [now])
            if diffs:
                raise OSError(f"entry changed during cleanup: "
                              f"{entry['relpath']}: {diffs}")
            if entry["type"] == "dir":
                os.rmdir(name, dir_fd=parent_fd)
            else:
                os.unlink(name, dir_fd=parent_fd)
        finally:
            os.close(parent_fd)

    def cleanup(self, run=None):
        """只清理本次创建且完整复核通过的资源; 返回逐项报告."""
        run = run or (lambda cmd: subprocess.run(
            cmd, capture_output=True, text=True, timeout=120))
        report = {"service_stop": "not-started-by-this-test",
                  "daemon_reload": "skipped", "paths": {}, "details": {}}
        if self.service_started:
            verdict, diffs = (self._verify(self.unit_record)
                              if self.unit_record is not None
                              else ("refused:no-unit-record", []))
            if verdict == "verified":
                r = run(["systemctl", "stop", UNIT_NAME])
                report["service_stop"] = f"stopped rc={r.returncode}"
                if r.returncode != 0:
                    report["details"]["service-stop"] = {
                        "verdict": report["service_stop"],
                        "stderr": getattr(r, "stderr", "")[-300:]}
            else:
                report["service_stop"] = (
                    "refused:unit-file-not-owned-by-this-test")
                report["details"]["service-stop"] = {
                    "verdict": verdict, "diffs": diffs}
        unit_removed = False
        for record in reversed(self.records):
            path = record["path"]
            verdict, diffs = self._verify(record)
            if verdict == "already-absent":
                report["paths"][path] = verdict
                continue
            if verdict != "verified":
                # 整目录拒绝: 不删除其中任何条目.
                report["paths"][path] = verdict
                report["details"][path] = {"verdict": verdict,
                                           "diffs": diffs}
                continue
            # 逐项逆序删除: 深层优先, 根最后; 任一项竞态变化即停,
            # 剩余条目保留并报告, 不继续递归删除.
            ordered = sorted(
                record["entries"],
                key=lambda e: (e["relpath"].count("/"), e["relpath"]),
                reverse=True)
            deleted = []
            try:
                for entry in ordered:
                    self._delete_entry(record, entry)
                    deleted.append(entry["relpath"])
            except Exception as exc:
                report["paths"][path] = (
                    f"refused:cleanup-failed:{type(exc).__name__}:{exc}")
                report["details"][path] = {
                    "verdict": report["paths"][path],
                    "deleted_before_failure": deleted,
                    "remaining_entries": [
                        e["relpath"] for e in ordered
                        if e["relpath"] not in deleted]}
                continue
            report["paths"][path] = "removed-owned-resource"
            report["details"][path] = {"deleted_entries": deleted}
            if path == UNIT_PATH:
                unit_removed = True
        if unit_removed:
            r = run(["systemctl", "daemon-reload"])
            report["daemon_reload"] = f"done rc={r.returncode}"
        report["refused"] = [p for p, v in report["paths"].items()
                             if v.startswith("refused")]
        if report["service_stop"].startswith("refused"):
            report["refused"].append("service-stop")
        elif self.service_started and \
                not report["service_stop"].startswith("stopped rc=0"):
            report["refused"].append("service-stop")
        return report
