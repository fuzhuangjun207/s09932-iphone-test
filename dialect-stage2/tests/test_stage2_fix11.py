#!/usr/bin/env python3
# S04 第二阶段 fix11: P1-1 目录清理完整所有权 + P1-2 混合数据统计隔离.
#
# 全部测试构造数据: 合成记录、来源链完整的"真实口径"测试记录
# (仅验证统计逻辑, 不是真实方言覆盖)、未知来源记录. 真实方言
# 数据采集仍为 0. harness 自身遵守完整所有权: 禁止无条件递归
# 删除, 所有临时资源经 OwnedResources 完整清单逐项清理.
# 用法: python3 tests/test_stage2_fix11.py [json_path]
import datetime, json, os, subprocess, sys, tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from _deployment_guard import OwnedResources, scan_tree
from _operator_init import operator_init as _operator_init_impl
from trusted_connection import connect as trusted_connect
from dialect_quality_check import check, check_db

JSON_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
    ROOT, "evidence", "stage2_fix11_results.json")
results, blocked_list, evidence = [], [], {}


def check_(name, cond, detail=""):
    results.append({"name": name, "pass": bool(cond),
                    "detail": str(detail)[:800]})
    print(("PASS" if cond else "FAIL"), name, str(detail)[:300], flush=True)


def blocked_(name, reason):
    blocked_list.append({"name": name, "reason": reason})
    print("BLOCKED", name, reason, flush=True)


def dispose(path):
    """登记最终状态后按完整清单清理 (断言后处置自有测试资源)."""
    if not os.path.lexists(path):
        return
    owned = OwnedResources()
    owned.register(path)
    rep = owned.cleanup()
    assert not rep["refused"], rep


# ===== A. 静态检查 =====
guard_src = open(os.path.join(ROOT, "tests", "_deployment_guard.py"),
                 encoding="utf-8").read()
fix9_src = open(os.path.join(ROOT, "tests", "test_stage2_fix9.py"),
                encoding="utf-8").read()
fix10_src = open(os.path.join(ROOT, "tests", "test_stage2_fix10.py"),
                 encoding="utf-8").read()
qc_src = open(os.path.join(ROOT, "tools", "dialect_quality_check.py"),
              encoding="utf-8").read()
check_("A1 守卫无递归删除且含完整清单/fd/O_NOFOLLOW/seal",
       "rmtree" not in guard_src and "shutil" not in guard_src
       and all(k in guard_src for k in (
           "scan_tree", "diff_entries", "O_NOFOLLOW", "dir_fd",
           "register_identity", "def seal", "link_target", "sha256")))
check_("A2 fix9/fix10 harness 无无条件递归删除且用完整所有权",
       "shutil.rmtree" not in fix9_src
       and "shutil.rmtree" not in fix10_src
       and "owned.seal" in fix9_src
       and "simulated_owned.cleanup" in fix10_src)
check_("A3 质量检查无整库合成清零逻辑且逐条分类",
       "is_synthetic = bool" not in qc_src
       and "_classify_db_record" in qc_src
       and "_classify_json_record" in qc_src
       and "unknown_coverage" in qc_src)

# ===== B. 目录清理完整所有权 (破坏性) =====
tmp = tempfile.mkdtemp(prefix="fix11-guard-")


def make_tree(name):
    d = os.path.join(tmp, name)
    os.makedirs(os.path.join(d, "sub", "deep"))
    with open(os.path.join(d, "f.txt"), "w") as fh:
        fh.write("owned-content")
    with open(os.path.join(d, "sub", "g.txt"), "w") as fh:
        fh.write("nested-content")
    with open(os.path.join(d, "sub", "deep", "h.txt"), "w") as fh:
        fh.write("deep-content")
    os.symlink("f.txt", os.path.join(d, "link"))
    os.mkfifo(os.path.join(d, "pipe"))
    return d


def refused_case(name, mutate):
    d = make_tree(name.replace(" ", "-"))
    owned = OwnedResources()
    record = owned.register(d)
    mutate(d)
    before = scan_tree(d)
    rep = owned.cleanup()
    after = scan_tree(d) if os.path.lexists(d) else None
    check_(name, rep["refused"] == [d] and before == after
           and rep["details"][d]["diffs"], rep["details"].get(d))
    evidence[name] = {"refused": rep["refused"],
                      "diffs": rep["details"][d]["diffs"]}
    dispose(d)
    return rep


# B1 完全无变化才允许按清单逐项清理 (含符号链接/fifo/嵌套)
d = make_tree("unchanged")
owned = OwnedResources()
record = owned.register(d)
entries = record["entries"]
check_("B1a 清单记录每层条目完整字段",
       {e["relpath"] for e in entries}
       == {".", "f.txt", "sub", "sub/g.txt", "sub/deep",
           "sub/deep/h.txt", "link", "pipe"}
       and all(all(k in e for k in ("relpath", "type", "dev", "ino",
                                    "uid", "gid", "mode"))
               for e in entries)
       and next(e for e in entries if e["relpath"] == "f.txt")["sha256"]
       and next(e for e in entries
                if e["relpath"] == "link")["link_target"] == "f.txt"
       and next(e for e in entries
                if e["relpath"] == "pipe")["type"] == "other:fifo",
       entries)
rep = owned.cleanup()
check_("B1b 无变化目录按清单逆序逐项清理",
       not os.path.lexists(d) and not rep["refused"]
       and rep["details"][d]["deleted_entries"][-1] == "."
       and rep["details"][d]["deleted_entries"][0] == "sub/deep/h.txt",
       rep)


def _add_file(d):
    with open(os.path.join(d, "unrelated.txt"), "w") as fh:
        fh.write("not-ours")


refused_case("B2 注册后额外无关文件拒绝且全保留", _add_file)


def _add_nested(d):
    os.makedirs(os.path.join(d, "sub", "extra"))
    with open(os.path.join(d, "sub", "extra", "x"), "w") as fh:
        fh.write("x")


refused_case("B3 新增嵌套目录文件拒绝且全保留", _add_nested)


def _modify(d):
    with open(os.path.join(d, "f.txt"), "w") as fh:
        fh.write("owned-contenX")   # 同长度内容变化


refused_case("B4 修改原文件内容拒绝且全保留", _modify)


def _replace_file(d):
    os.rename(os.path.join(d, "f.txt"), os.path.join(d, "f.orig"))
    with open(os.path.join(d, "f.txt"), "w") as fh:
        fh.write("owned-content")
    os.remove(os.path.join(d, "f.orig"))


refused_case("B5 替换文件 inode 拒绝且全保留", _replace_file)


def _replace_dir(d):
    os.rename(os.path.join(d, "sub"), os.path.join(d, "sub-orig"))
    os.makedirs(os.path.join(d, "sub", "deep"))
    with open(os.path.join(d, "sub", "g.txt"), "w") as fh:
        fh.write("nested-content")
    with open(os.path.join(d, "sub", "deep", "h.txt"), "w") as fh:
        fh.write("deep-content")
    # 清除原目录使结构表面一致, 仅 inode 不同
    dispose(os.path.join(d, "sub-orig"))


refused_case("B6 替换目录 inode 拒绝且全保留", _replace_dir)


def _add_symlink(d):
    os.symlink("/etc/passwd", os.path.join(d, "evil-link"))


refused_case("B7 添加符号链接拒绝且全保留", _add_symlink)


def _file_to_symlink(d):
    os.remove(os.path.join(d, "sub", "g.txt"))
    os.symlink("../f.txt", os.path.join(d, "sub", "g.txt"))


refused_case("B8 文件被符号链接替换拒绝且全保留", _file_to_symlink)


def _chmod_file(d):
    os.chmod(os.path.join(d, "f.txt"), 0o777)


refused_case("B9 改文件权限拒绝且全保留", _chmod_file)


def _chmod_dir(d):
    os.chmod(os.path.join(d, "sub"), 0o777)


refused_case("B10 改目录权限拒绝且全保留", _chmod_dir)

if os.geteuid() == 0:
    def _chown(d):
        os.chown(os.path.join(d, "f.txt"), 65534, 65534)
    refused_case("B11 改属主拒绝且全保留", _chown)
else:
    blocked_("B11 改属主拒绝且全保留", "requires root to chown")


def _delete_file(d):
    os.remove(os.path.join(d, "sub", "deep", "h.txt"))


refused_case("B12 文件缺失拒绝且余项全保留", _delete_file)


def _rename_file(d):
    os.rename(os.path.join(d, "f.txt"), os.path.join(d, "renamed.txt"))


refused_case("B13 结构变化(改名)拒绝且全保留", _rename_file)


def _relink(d):
    os.remove(os.path.join(d, "link"))
    os.symlink("sub/g.txt", os.path.join(d, "link"))


refused_case("B14 符号链接目标变化拒绝且全保留", _relink)

# B15 seal 允许集外无关文件: 封存被拒, 清理整目录拒绝
d = os.path.join(tmp, "seal-extra")
os.makedirs(d)
with open(os.path.join(d, "dialect.sqlite"), "w") as fh:
    fh.write("db")
owned = OwnedResources()
owned.register_identity(d)
with open(os.path.join(d, "unrelated.txt"), "w") as fh:
    fh.write("not-ours")
owned.seal(d, allowed_relpaths={"dialect.sqlite",
                                "dialect.sqlite-journal"})
before = scan_tree(d)
rep = owned.cleanup()
check_("B15 seal 允许集外文件封存被拒且清理拒绝全保留",
       rep["refused"] == [d] and scan_tree(d) == before, rep)
dispose(d)

# B16 未封存目录清理拒绝
d = make_tree("unsealed")
owned = OwnedResources()
owned.register_identity(d)
before = scan_tree(d)
rep = owned.cleanup()
check_("B16 未封存清单清理拒绝且全保留",
       rep["refused"] == [d] and scan_tree(d) == before, rep)
dispose(d)

# B17 seal 子集 (DB 目录形态) 封存后可清理
d = os.path.join(tmp, "seal-ok")
os.makedirs(d)
owned = OwnedResources()
owned.register_identity(d)
with open(os.path.join(d, "dialect.sqlite"), "w") as fh:
    fh.write("db-content")
with open(os.path.join(d, "dialect.sqlite-journal"), "w") as fh:
    fh.write("journal")
owned.seal(d, allowed_relpaths={"dialect.sqlite",
                                "dialect.sqlite-journal"})
rep = owned.cleanup()
check_("B17 seal 允许集内封存后按清单清理",
       not os.path.lexists(d) and not rep["refused"], rep)

# B18 检查-删除竞态/清理失败: 删除根前外部放入文件, 必须停删保留
class RacingOwned(OwnedResources):
    def _delete_entry(self, record, entry):
        if entry["relpath"] == ".":
            with open(os.path.join(record["path"], "raced.txt"),
                      "w") as fh:
                fh.write("external")
        return super()._delete_entry(record, entry)


d = make_tree("race")
owned = RacingOwned()
owned.register(d)
rep = owned.cleanup()
check_("B18 竞态放入文件时停删并报告 refused 且外部文件保留",
       rep["refused"] == [d]
       and os.path.isfile(os.path.join(d, "raced.txt"))
       and rep["details"][d]["remaining_entries"] == ["."], rep)
dispose(d)

# B19 异常退出: 子进程登记后异常退出不清理, 目录完好保留
d = make_tree("abnormal-exit")
before = scan_tree(d)
child = subprocess.run(
    [sys.executable, "-c",
     "import os,sys; sys.path.insert(0,%r);"
     "from _deployment_guard import OwnedResources;"
     "o=OwnedResources(); o.register(%r); os._exit(3)"
     % (os.path.dirname(os.path.abspath(__file__)), d)],
    capture_output=True, text=True)
check_("B19 异常退出不删目录且内容完好",
       child.returncode == 3 and scan_tree(d) == before, child.returncode)
dispose(d)

# B20 多资源: 受影响目录整拒, 另一已验证资源正常清理
d1, d2 = make_tree("multi-refused"), make_tree("multi-ok")
owned = OwnedResources()
owned.register(d1)
owned.register(d2)
_add_file(d1)
rep = owned.cleanup()
check_("B20 受影响目录整拒且其他已验证资源清理",
       rep["refused"] == [d1] and os.path.isdir(d1)
       and not os.path.lexists(d2), rep["paths"])
dispose(d1)

# B21 文件根/符号链接根变化拒绝
f = os.path.join(tmp, "root-file")
with open(f, "w") as fh:
    fh.write("ours")
owned = OwnedResources()
owned.register(f)
with open(f, "w") as fh:
    fh.write("tampered")
rep = owned.cleanup()
check_("B21a 文件根内容变化拒绝保留",
       rep["refused"] == [f] and open(f).read() == "tampered", rep)
dispose(f)
link = os.path.join(tmp, "root-link")
os.symlink("target-a", link)
owned = OwnedResources()
owned.register(link)
os.remove(link)
os.symlink("target-b", link)
rep = owned.cleanup()
check_("B21b 符号链接根目标变化拒绝保留",
       rep["refused"] == [link] and os.readlink(link) == "target-b", rep)
dispose(link)

# ===== C. 混合数据统计隔离 (DB) =====
TODAY = datetime.date.today()
PAST = (TODAY - datetime.timedelta(days=365)).isoformat()
FUTURE = (TODAY + datetime.timedelta(days=365)).isoformat()
NOW = TODAY.isoformat()
db_tmp = tempfile.mkdtemp(prefix="fix11-db-")


def add_record(db, kind):
    """测试构造记录: synthetic / real(真实口径) / unknown, 来源互异."""
    spec = {
        "synthetic": dict(
            admin="SYN-ADM", ver="synthetic", point="P-SYN",
            pname="合成测试点甲", src="SRC-SYN", lic="Synthetic-License",
            proof="synthetic-proof", cls="CLS-SYN", cname="合成分类",
            cred="unverified", crev="pending", sp="SP-SYN", cons="K-SYN",
            doc="synthetic-doc", auth="AUTH-SYN", rights="confirmed",
            origin="speaker_field"),
        "real": dict(
            admin="361123", ver="test-constructed-provenance-v1",
            point="P-REAL", pname="混合测试点乙", src="SRC-REAL",
            lic="Test-Constructed-License-1.0",
            proof="test-constructed-proof-ref", cls="CLS-REAL",
            cname="测试构造分类", cred="sourced", crev="approved",
            sp="SP-REAL", cons="K-REAL",
            doc="test-constructed-consent-ref", auth="AUTH-REAL",
            rights="confirmed", origin="speaker_field"),
        "unknown": dict(
            admin="UNK-ADM", ver="unknown-test-version", point="P-UNK",
            pname="混合测试点丙", src="SRC-UNK", lic=None, proof=None,
            cls="CLS-UNK", cname="未知分类", cred="unverified",
            crev="pending", sp=None, cons=None, doc=None,
            auth="AUTH-UNK", rights="unknown", origin="public_dataset"),
    }[kind]
    # fix12: 区划来源链完整登记 (与语料同源时亦须显式 source_id).
    db.execute("INSERT INTO admin_division(code,name,level,data_version,"
               "source_id) VALUES(?,?,?,?,?)",
               (spec["admin"], spec["pname"] + "区划", "county",
                spec["ver"], spec["src"]))
    db.execute("INSERT INTO dialect_classification"
               "(class_id,level,name,source_id,credibility,review_status)"
               " VALUES(?,?,?,?,?,?)",
               (spec["cls"], "local_variant", spec["cname"], spec["src"],
                spec["cred"], spec["crev"]))
    db.execute("INSERT INTO data_source(source_id,name,source_type,license,"
               "commercial_use,redistribution,authorization_proof,"
               "rights_status,review_status) VALUES(?,?,?,?,?,?,?,?,?)",
               (spec["src"], spec["pname"] + "来源",
                "field_collection" if spec["sp"] else "public_dataset",
                spec["lic"], "allowed", "allowed", spec["proof"],
                spec["rights"],
                "approved" if kind == "real" else "pending_review"))
    if kind == "unknown":
        db.execute("INSERT INTO source_authorization(auth_id,source_id,"
                   "license_name,proof_ref,scope_text,status,review_status,"
                   "valid_from,valid_to) VALUES(?,?,?,?,?,?,?,?,?)",
                   (spec["auth"], spec["src"], "Unknown-License",
                    "unknown-proof", "unknown", "pending",
                    "pending_review", PAST, FUTURE))
    else:
        db.execute("INSERT INTO source_authorization(auth_id,source_id,"
                   "license_name,proof_ref,scope_text,scope_audio,"
                   "scope_commercial,scope_ai_training,scope_redistribution,"
                   "status,review_status,valid_from,valid_to)"
                   " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (spec["auth"], spec["src"], spec["lic"], spec["proof"],
                    "allowed", "allowed", "allowed", "allowed", "allowed",
                    "granted", "approved", PAST, FUTURE))
    db.execute("INSERT INTO dialect_point(point_id,admin_code,class_id,"
               "point_name,granularity,survey_status,source_id)"
               " VALUES(?,?,?,?,?,?,?)",
               (spec["point"], spec["admin"], spec["cls"], spec["pname"],
                "township", "collected", spec["src"]))
    if spec["sp"]:
        db.execute("INSERT INTO speaker(speaker_id,point_id,age_band,"
                   "consent_id) VALUES(?,?,?,?)",
                   (spec["sp"], spec["point"], "45-59", spec["cons"]))
        db.execute("INSERT INTO consent_record(consent_id,speaker_id,"
                   "signed_at,scope_text,scope_audio,scope_commercial,"
                   "scope_ai_training,scope_redistribution,document_ref)"
                   " VALUES(?,?,?,?,?,?,?,?,?)",
                   (spec["cons"], spec["sp"], NOW, 1, 1, 1, 1, 1,
                    spec["doc"]))
    rid = "R-" + kind.upper()
    db.execute("INSERT INTO corpus_record(record_id,record_type,point_id,"
               "admin_code,class_id,mandarin_text,dialect_text,"
               "corpus_origin,speaker_id,consent_id,collected_at,source_id,"
               "source_authorization_id,authenticity_grade,"
               "authorization_status,verification_status,created_at,"
               "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
               (rid, "word", spec["point"], spec["admin"], spec["cls"],
                "测试词" + kind, "表达" + kind, spec["origin"], spec["sp"],
                spec["cons"], NOW if spec["sp"] else None, spec["src"],
                spec["auth"],
                "C" if kind == "unknown" else "B",
                "pending" if kind == "unknown" else "granted",
                "unverified", NOW, NOW))
    if kind == "real":
        db.execute("INSERT INTO verification_record VALUES"
                   "('V-REAL','R-REAL','local_user','VERIFIER-T','correct',"
                   "'test-constructed verification',?)", (NOW,))
        db.execute("UPDATE corpus_record SET authenticity_grade='A',"
                   "verification_status='locally_verified',"
                   "version=version+1 WHERE record_id='R-REAL'")
    if spec["sp"]:
        db.execute("INSERT INTO audio_file(audio_id,record_id,speaker_id,"
                   "file_ref,sha256,quality_status,consent_id)"
                   " VALUES(?,?,?,?,?,?,?)",
                   ("AU-" + kind.upper(), rid, spec["sp"],
                    "synthetic://au" if kind == "synthetic"
                    else "test-constructed://au", "0" * 64, "pass",
                    spec["cons"]))
    db.commit()


def build_db(name, kinds):
    path = os.path.join(db_tmp, name + ".sqlite")
    _operator_init_impl(ROOT, path)
    db = trusted_connect(path)
    db.execute("UPDATE session_context SET actor='tester',"
               "basis='fix11 mixed classification test' WHERE id=1")
    db.commit()
    for kind in kinds:
        add_record(db, kind)
    db.close()
    return path


mixed_db = build_db("mixed", ["synthetic", "real", "unknown"])
rep = check_db(mixed_db, synthetic_fixture=True)
evidence["mixed_db_declared"] = rep
check_("C1 混合库分类计数合成/真实/未知各1且可追溯",
       rep["classification_counts"]
       == {"real": 1, "synthetic": 1, "unknown": 1}
       and rep["mixed_data"] is True
       and rep["classification"]["R-SYNTHETIC"]["class"] == "synthetic"
       and rep["classification"]["R-REAL"]["class"] == "real"
       and rep["classification"]["R-UNKNOWN"]["class"] == "unknown"
       and rep["source_counts_by_classification"]["real"]
       == {"SRC-REAL": 1}
       and rep["point_classification"]["P-REAL"] == ["real"]
       and rep["point_classification"]["P-SYN"] == ["synthetic"]
       and rep["point_classification"]["P-UNK"] == ["unknown"],
       rep["classification_counts"])
check_("C2 混合库真实统计不被合成清零",
       rep["real_dialect_data"] == 1
       and rep["counts_records_vs_points"]["real_AB"]
       == {"records": 1, "points": 1}
       and rep["counts_records_vs_points"]["verified_A"]
       == {"records": 1, "points": 1}
       and rep["counts_records_vs_points"]["audio"]
       == {"records": 1, "points": 1}
       and rep["counts_records_vs_points"]["training"]["records"] == 1
       and rep["counts_records_vs_points"]["export"]["records"] == 1
       and rep["counts_records_vs_points"]["commercial"]["records"] == 1
       and rep["coverage_summary_points"]["real_corpus_points_AB"] == 1
       and rep["coverage_summary_points"]["total_points"] == 1,
       rep["counts_records_vs_points"])
check_("C3 合成只计合成不混入真实/核验/录音/训练/导出",
       rep["synthetic_fixture_counts_records_vs_points"]
       ["synthetic_grade_AB"] == {"records": 1, "points": 1}
       and rep["synthetic_fixture_counts_records_vs_points"]
       ["synthetic_training"]["records"] == 1
       and rep["synthetic_fixture_coverage_summary_points"]
       ["synthetic_total_points"] == 1
       and rep["synthetic_fixture_records"] == 1, rep["classification"])
check_("C4 未知不误计真实也不冒充合成",
       rep["unknown_records"] == 1
       and rep["unknown_counts_records_vs_points"]["unknown_grade_AB"]
       == {"records": 0, "points": 0}
       and rep["unknown_coverage_summary_points"]["unknown_total_points"]
       == 1
       and "R-UNKNOWN" in rep["issues"].get("unknown_provenance", []),
       rep["unknown_counts_records_vs_points"])
rep_undeclared = check_db(mixed_db)
check_("C5 混合库未声明时真实仍计真实",
       rep_undeclared["real_dialect_data"] == 1
       and rep_undeclared["synthetic_fixture"] is True
       and rep_undeclared["synthetic_fixture_declared"] is False)

pure_synth = check_db(build_db("pure-synthetic", ["synthetic"]),
                      synthetic_fixture=True)
evidence["pure_synthetic"] = pure_synth
check_("C6 纯合成真实为0合成计1",
       pure_synth["real_dialect_data"] == 0
       and pure_synth["classification_counts"]
       == {"real": 0, "synthetic": 1, "unknown": 0}
       and all(v == 0 for v in
               pure_synth["coverage_summary_points"].values()))
pure_real_path = build_db("pure-real", ["real"])
pure_real = check_db(pure_real_path)
evidence["pure_real"] = pure_real
check_("C7 纯真实口径计1且非合成夹具",
       pure_real["real_dialect_data"] == 1
       and pure_real["synthetic_fixture"] is False
       and pure_real["classification_counts"]
       == {"real": 1, "synthetic": 0, "unknown": 0})
pure_real_declared = check_db(pure_real_path, synthetic_fixture=True)
check_("C8 --synthetic-fixture 声明不能掩盖真实口径数据",
       pure_real_declared["real_dialect_data"] == 1
       and pure_real_declared["synthetic_fixture_declared"] is True
       and pure_real_declared["contains_synthetic_fixture"] is False)
pure_unknown = check_db(build_db("pure-unknown", ["unknown"]))
evidence["pure_unknown"] = pure_unknown
check_("C9 纯未知真实/合成均为0未知计1",
       pure_unknown["real_dialect_data"] == 0
       and pure_unknown["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 1}
       and pure_unknown["synthetic_fixture"] is False)

# CLI 混合库声明合成仍保留真实
cli = subprocess.run(
    [sys.executable, os.path.join(ROOT, "tools",
                                  "dialect_quality_check.py"),
     "--db", mixed_db, "--synthetic-fixture"],
    capture_output=True, text=True, timeout=120)
cli_rep = json.loads(cli.stdout) if cli.returncode == 0 else {}
check_("C10 CLI 混合库 --synthetic-fixture 真实不被清零",
       cli_rep.get("real_dialect_data") == 1
       and cli_rep.get("classification_counts")
       == {"real": 1, "synthetic": 1, "unknown": 1}, cli.returncode)

# ===== D. JSON 逐条分类四类回归 =====

# fix13: JSON 自填 ID/granted 不构成证明; 历史真实口径夹具补齐独立
# 来源+授权注册表实体 (测试构造), 原断言条数/点数/覆盖强度不变.
def _fix13_registries(chains):
    sources = [{"source_id": sid, "name": "测试构造来源" + sid,
                "source_type": "public_dataset",
                "license": "Test-Constructed-License-1.0",
                "authorization_proof": proof,
                "rights_status": rights, "revoked_at": None,
                "expires_at": None, "review_status_text": "approved",
                "pending_text": 0}
               for sid, auth, proof, rights in chains]
    auths = [{"authorization_id": auth, "source_id": sid,
              "status": "granted", "review_status_text": "approved",
              "scope_text": "allowed", "valid_from": "2020-01-01",
              "valid_to": "2099-12-31", "revoked_at": None,
              "pending_text": 0}
             for sid, auth, proof, rights in chains]
    return sources, auths

real_json = {"record_id": "j-real", "point_id": "JP-R",
             "admin_code": "361123", "class_id": "CLS-JR",
             "mandarin_text": "甲", "dialect_text": "表达甲",
             "authenticity_grade": "B", "verification_status": "unverified",
             "authorization_status": "granted", "version": 1,
             "source_id": "SRC-JR", "source_authorization_id": "AUTH-JR",
             "source_license": "Test-Constructed-License-1.0",
             "source_rights_status": "confirmed",
             "auth_scope_text": "allowed", "corpus_origin": "public_dataset",
             "point_source_id": "SRC-POINT-JR", "point_source_license": "Test-Constructed-License-1.0", "point_source_proof": "test-constructed-point-proof", "point_source_rights_status": "confirmed", "point_source_authorization_id": "AUTH-POINT-JR", "point_authorization_status": "granted", "point_auth_scope_text": "allowed", "admin_source_id": "SRC-ADMIN-JR", "admin_source_license": "Test-Constructed-License-1.0", "admin_source_proof": "test-constructed-admin-proof", "admin_source_rights_status": "confirmed", "admin_source_authorization_id": "AUTH-ADMIN-JR", "admin_authorization_status": "granted", "admin_auth_scope_text": "allowed", "class_source_id": "SRC-CLASS-JR", "class_source_license": "Test-Constructed-License-1.0", "class_source_proof": "test-constructed-class-proof", "class_source_rights_status": "confirmed", "class_source_authorization_id": "AUTH-CLASS-JR", "class_authorization_status": "granted", "class_auth_scope_text": "allowed"}
synth_json = dict(real_json, record_id="j-synth", point_id="JP-S",
                  mandarin_text="乙", dialect_text="表达乙",
                  source_id="SRC-JS", source_authorization_id="AUTH-JS",
                  source_license="Synthetic-License")
unknown_json = {"record_id": "j-unk", "point_id": "JP-U",
                "mandarin_text": "丙", "dialect_text": "表达丙",
                "authenticity_grade": "B",
                "verification_status": "unverified",
                "authorization_status": "granted", "version": 1,
                "source_id": "SRC-JU"}
_src_reg, _auth_reg = _fix13_registries([
    ("SRC-JR", "AUTH-JR", "test-constructed-corpus-proof", "confirmed"),
    ("SRC-POINT-JR", "AUTH-POINT-JR", "test-constructed-point-proof", "confirmed"),
    ("SRC-ADMIN-JR", "AUTH-ADMIN-JR", "test-constructed-admin-proof", "confirmed"),
    ("SRC-CLASS-JR", "AUTH-CLASS-JR", "test-constructed-class-proof", "confirmed")])
mixed_json = check([synth_json, real_json, unknown_json],
                   synthetic_fixture=True, source_registry=_src_reg,
                   authorization_registry=_auth_reg)
evidence["mixed_json"] = mixed_json
check_("D1 JSON 混合逐条隔离真实不被清零未知不误计",
       mixed_json["classification_counts"]
       == {"real": 1, "synthetic": 1, "unknown": 1}
       and mixed_json["real_dialect_data"] == 1
       and mixed_json["real_coverage_records_AB_only"] == 1
       and mixed_json["synthetic_fixture_coverage"]
       ["synthetic_real_coverage_records_AB_only"] == 1
       and mixed_json["unknown_coverage"]
       ["unknown_real_coverage_records_AB_only"] == 1
       and mixed_json["mixed_data"] is True,
       mixed_json["classification_counts"])
check_("D2 JSON 纯合成声明计合成真实0",
       check([{"record_id": "s", "point_id": "SP", "mandarin_text": "甲",
               "dialect_text": "表达", "authenticity_grade": "B",
               "verification_status": "unverified",
               "authorization_status": "granted", "version": 1}],
             synthetic_fixture=True)["classification_counts"]
       == {"real": 0, "synthetic": 1, "unknown": 0})
check_("D3 JSON 纯真实口径计真实",
       check([real_json], source_registry=_src_reg,
             authorization_registry=_auth_reg)["real_dialect_data"] == 1
       and check([real_json], synthetic_fixture=True,
                 source_registry=_src_reg,
                 authorization_registry=_auth_reg)
       ["real_dialect_data"] == 1)
check_("D4 JSON 纯未知不计真实",
       check([unknown_json])["classification_counts"]
       == {"real": 0, "synthetic": 0, "unknown": 1}
       and check([unknown_json])["real_dialect_data"] == 0)

dispose(db_tmp)
dispose(tmp)

passed = sum(1 for x in results if x["pass"])
failed = len(results) - passed
os.makedirs(os.path.dirname(JSON_PATH), exist_ok=True)
with open(JSON_PATH, "w", encoding="utf-8") as f:
    json.dump({"total": len(results), "passed": passed, "failed": failed,
               "blocked": len(blocked_list), "blocked_items": blocked_list,
               "note": "test-constructed records only; real-provenance "
                       "records verify statistics logic and are not real "
                       "dialect coverage; real dialect data collected = 0",
               "real_dialect_data_collected": 0,
               "evidence": evidence, "results": results},
              f, ensure_ascii=False, indent=1)
print(f"\n{passed}/{len(results)} PASS failed={failed} "
      f"blocked={len(blocked_list)} json={JSON_PATH}")
sys.exit(2 if blocked_list else (0 if failed == 0 else 1))
