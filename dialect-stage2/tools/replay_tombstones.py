#!/usr/bin/env python3
"""备份恢复墓碑重放 (S04 第二阶段整改).

规则: 恢复任何备份后, 开放读取前必须先重放全部墓碑(撤回/撤销清单),
防止已撤回数据在旧备份中复活。重放后 tombstone_violations 必须为空,
并写入 backup_restore_log 留痕; 有违规时退出码非 0, 不得开放读取.

用法:
  导出墓碑:  python3 replay_tombstones.py export <主库.sqlite> <tombstones.json>
  重放墓碑:  python3 replay_tombstones.py replay <恢复库.sqlite> <tombstones.json> <操作者> [依据]
也可 import: export_tombstones(db_path) / replay_tombstones(db_path, tombstones, actor, basis)
墓碑来源: data_deletion_log + 已撤回同意/语料/音频 + 已撤销来源/授权(主库当前状态).
"""
import json, os, sqlite3, sys, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from trusted_connection import connect as trusted_connect


def export_tombstones(db_path):
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    out = []
    seen = set()

    def add(entity_type, entity_id, reason, requested_at):
        key = (entity_type, entity_id)
        if entity_id and key not in seen:
            seen.add(key)
            out.append({"entity_type": entity_type, "entity_id": entity_id,
                        "reason": reason, "requested_at": requested_at})

    for et, ei, reason, req in db.execute(
            "SELECT entity_type, entity_id, reason, requested_at FROM data_deletion_log"):
        add(et, ei, reason, req)
    for cid, at in db.execute(
            "SELECT consent_id, withdrawn_at FROM consent_record WHERE withdrawn_at IS NOT NULL"):
        add("consent_record", cid, "consent_withdrawn", at)
    for rid, in db.execute("SELECT record_id FROM corpus_record WHERE withdrawn=1"):
        add("corpus_record", rid, "consent_withdrawn", None)
    for aid, in db.execute("SELECT audio_id FROM audio_file WHERE withdrawn=1"):
        add("audio_file", aid, "consent_withdrawn", None)
    for sid, at in db.execute(
            "SELECT source_id, revoked_at FROM data_source WHERE revoked_at IS NOT NULL"):
        add("data_source", sid, "source_revoked", at)
    for aid, at in db.execute(
            "SELECT auth_id, revoked_at FROM source_authorization WHERE status='revoked'"):
        add("source_authorization", aid, "source_revoked", at)
    db.close()
    return out


def replay_tombstones(db_path, tombstones, actor, basis="backup restore tombstone replay"):
    db = trusted_connect(db_path)  # fix6: 写连接必须可信连接
    db.execute("UPDATE session_context SET actor=?, basis=? WHERE id=1", (actor, basis))
    applied = 0
    for t in tombstones:
        et, ei = t["entity_type"], t["entity_id"]
        req = t.get("requested_at") or "1970-01-01"
        # 先把墓碑本身补进恢复库(已存在则跳过), 再施加撤回/撤销
        exists = db.execute(
            "SELECT 1 FROM data_deletion_log WHERE entity_type=? AND entity_id=?",
            (et, ei)).fetchone()
        if not exists and et in ("corpus_record", "audio_file", "speaker",
                                 "consent_record", "data_source", "source_authorization"):
            db.execute(
                "INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) "
                "VALUES(?,?,?,?,?,'pending')",
                ("DEL-" + uuid.uuid4().hex[:16], et, ei, t.get("reason") or "other", req))
        if et == "consent_record":
            cur = db.execute(
                "UPDATE consent_record SET withdrawn_at=COALESCE(withdrawn_at,?) WHERE consent_id=?",
                (req, ei))
        elif et == "corpus_record":
            cur = db.execute(
                "UPDATE corpus_record SET withdrawn=1, authorization_status='withdrawn', "
                "version=version+1 WHERE record_id=? AND withdrawn=0", (ei,))
        elif et == "audio_file":
            cur = db.execute(
                "UPDATE audio_file SET withdrawn=1, deletion_status='withdrawal_pending_delete' "
                "WHERE audio_id=? AND deletion_status='active'", (ei,))
        elif et == "data_source":
            cur = db.execute(
                "UPDATE data_source SET revoked_at=COALESCE(revoked_at,?), rights_status='revoked' "
                "WHERE source_id=?", (req, ei))
        elif et == "source_authorization":
            cur = db.execute(
                "UPDATE source_authorization SET status='revoked', revoked_at=COALESCE(revoked_at,?) "
                "WHERE auth_id=? AND status<>'revoked'", (req, ei))
        elif et == "speaker":
            # 发音人墓碑完整传播: 全部同意撤回 + 全部语料/音频退出 + 逐实体墓碑
            for (cid,) in db.execute("SELECT consent_id FROM consent_record WHERE speaker_id=?", (ei,)):
                if not db.execute("SELECT 1 FROM data_deletion_log WHERE entity_type='consent_record' AND entity_id=?", (cid,)).fetchone():
                    db.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) VALUES(?,?,?,?,?,'pending')",
                               ("DEL-" + uuid.uuid4().hex[:16], "consent_record", cid, t.get("reason") or "other", req))
            for (rid,) in db.execute("SELECT record_id FROM corpus_record WHERE speaker_id=?", (ei,)):
                if not db.execute("SELECT 1 FROM data_deletion_log WHERE entity_type='corpus_record' AND entity_id=?", (rid,)).fetchone():
                    db.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) VALUES(?,?,?,?,?,'pending')",
                               ("DEL-" + uuid.uuid4().hex[:16], "corpus_record", rid, t.get("reason") or "other", req))
            for (aid,) in db.execute("SELECT audio_id FROM audio_file WHERE speaker_id=?", (ei,)):
                if not db.execute("SELECT 1 FROM data_deletion_log WHERE entity_type='audio_file' AND entity_id=?", (aid,)).fetchone():
                    db.execute("INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status) VALUES(?,?,?,?,?,'pending')",
                               ("DEL-" + uuid.uuid4().hex[:16], "audio_file", aid, t.get("reason") or "other", req))
            n = 0
            n += db.execute("UPDATE consent_record SET withdrawn_at=COALESCE(withdrawn_at,?) WHERE speaker_id=?", (req, ei)).rowcount
            n += db.execute("UPDATE corpus_record SET withdrawn=1, authorization_status='withdrawn', version=version+1 WHERE speaker_id=? AND withdrawn=0", (ei,)).rowcount
            n += db.execute("UPDATE audio_file SET withdrawn=1, deletion_status='withdrawal_pending_delete' WHERE speaker_id=? AND deletion_status='active'", (ei,)).rowcount
            class C: rowcount = n
            cur = C()
        else:
            cur = db.execute("SELECT 0")
        applied += max(cur.rowcount, 0)
    # 同意撤回传播: 只传播到绑定该 consent_id 的语料/音频(精确绑定, 不借用同发音人其他同意)
    db.execute(
        "UPDATE corpus_record SET withdrawn=1, authorization_status='withdrawn', version=version+1 "
        "WHERE withdrawn=0 AND consent_id IN (SELECT consent_id FROM consent_record "
        "WHERE withdrawn_at IS NOT NULL)")
    db.execute(
        "UPDATE audio_file SET withdrawn=1, deletion_status='withdrawal_pending_delete' "
        "WHERE deletion_status='active' AND consent_id IN (SELECT consent_id FROM consent_record "
        "WHERE withdrawn_at IS NOT NULL)")
    violations = db.execute("SELECT COUNT(*) FROM tombstone_violations").fetchone()[0]
    usable_left = db.execute(
        "SELECT (SELECT COUNT(*) FROM usable_text_corpus c JOIN data_deletion_log t "
        "        ON (t.entity_type='corpus_record' AND t.entity_id=c.record_id) "
        "        OR (t.entity_type='speaker' AND t.entity_id=c.speaker_id) "
        "        OR (t.entity_type='consent_record' AND t.entity_id=c.consent_id)) + "
        "       (SELECT COUNT(*) FROM usable_commercial_corpus c JOIN data_deletion_log t "
        "        ON t.entity_type='speaker' AND t.entity_id=c.speaker_id) + "
        "       (SELECT COUNT(*) FROM usable_training_corpus c JOIN data_deletion_log t "
        "        ON t.entity_type='speaker' AND t.entity_id=c.speaker_id) + "
        "       (SELECT COUNT(*) FROM usable_export_corpus c JOIN data_deletion_log t "
        "        ON t.entity_type='speaker' AND t.entity_id=c.speaker_id) + "
        "       (SELECT COUNT(*) FROM usable_audio a JOIN data_deletion_log t "
        "        ON (t.entity_type='audio_file' AND t.entity_id=a.audio_id) "
        "        OR (t.entity_type='speaker' AND t.entity_id=a.speaker_id))").fetchone()[0]
    db.execute(
        "INSERT INTO backup_restore_log(restore_id,backup_ref,tombstones_replayed,"
        "violations_after_replay,performed_by,basis) VALUES(?,?,?,?,?,?)",
        ("RST-" + uuid.uuid4().hex[:16], db_path, len(tombstones),
         violations + usable_left, actor, basis))
    db.commit()
    db.close()
    return {"tombstones": len(tombstones), "applied_updates": applied,
            "violations_after_replay": violations, "usable_tombstoned_left": usable_left}


if __name__ == "__main__":
    if len(sys.argv) >= 4 and sys.argv[1] == "export":
        data = export_tombstones(sys.argv[2])
        with open(sys.argv[3], "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print(json.dumps({"exported": len(data), "file": sys.argv[3]}, ensure_ascii=False))
    elif len(sys.argv) >= 5 and sys.argv[1] == "replay":
        with open(sys.argv[3], encoding="utf-8") as f:
            data = json.load(f)
        result = replay_tombstones(sys.argv[2], data, sys.argv[4],
                                   sys.argv[5] if len(sys.argv) > 5 else "backup restore tombstone replay")
        print(json.dumps(result, ensure_ascii=False, indent=2))
        sys.exit(0 if result["violations_after_replay"] == 0
                 and result["usable_tombstoned_left"] == 0 else 1)
    else:
        print(__doc__)
        sys.exit(2)
