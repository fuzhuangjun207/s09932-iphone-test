#!/usr/bin/env python3
"""V2.1 revision tests (V2.2 regression copy, assertions unchanged, run against untouched V2.1-revision module). Every required scenario is an independent check with
its own PASS/FAIL/BLOCKED result and failure reason. All fixtures are
test-constructed (example.invalid / synthetic bytes); nothing here is real
dialect data and nothing counts toward real coverage."""
import json, math, os, pathlib, sqlite3, struct, sys, tempfile, wave

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent.parent))  # v21-revision/ (old module, untouched)
from resource_registry_v21r import (Registry, GateDenied, PERMISSIONS, OPERATIONS,
                                    production_stats, migrate_v21_db)

RESULTS = []


def check(name, fn):
    try:
        detail = fn()
        RESULTS.append({"name": name, "result": "PASS", "detail": str(detail or "")})
        print(f"PASS {name} {detail or ''}")
    except Exception as e:
        RESULTS.append({"name": name, "result": "FAIL",
                        "failure_reason": f"{type(e).__name__}: {e}"})
        print(f"FAIL {name}: {type(e).__name__}: {e}")


def denied(fn, needle=None):
    try:
        fn()
    except GateDenied as e:
        if needle and not any(needle in r for r in e.reasons):
            raise AssertionError(f"denied but reasons {e.reasons} lack {needle!r}")
        return ";".join(e.reasons)
    except (PermissionError, ValueError) as e:
        if needle and needle not in str(e):
            raise AssertionError(f"raised {e} lacks {needle!r}")
        return str(e)
    raise AssertionError("expected denial, operation succeeded")


def grant_all(reg, rid, holder, perms=PERMISSIONS, valid_from="2026-01-01", valid_to="2099-12-31"):
    for p in perms:
        reg.grant(rid, holder, p, scope=f"test-scope:{p}",
                  evidence_ref=f"evidence://test/{holder}/{p}",
                  valid_from=valid_from, valid_to=valid_to,
                  revoke_condition="holder may revoke in writing", actor="tester")


def make_resource(reg, url, data_class="unknown", title="测试方言条目", **kw):
    r = reg.register_resource(url, "douyin", title=title, creator_name="creatorA",
                              data_class=data_class, actor="tester", **kw)
    rid = r["id"]
    creator = reg.add_holder(rid, "creator", "creatorA", "account owner", actor="tester")
    speaker = reg.add_holder(rid, "speaker", "speakerB", "actual speaker", actor="tester")
    return rid, creator, speaker


def clear_third_party(reg, rid):
    reg.declare_third_party(rid, "none_confirmed", basis="人工逐帧检查无BGM/影视片段/他人声音",
                            evidence_ref="evidence://test/third-party-check", actor="reviewer")


def wav_file(td):
    p = os.path.join(td, "tone.wav")
    with wave.open(p, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000)))
                               for i in range(16000)))
    return p


def fully_ready(reg, url, data_class="real", td=None):
    """Resource driven A->B->C (and D-ready) with test-constructed fixtures."""
    rid, creator, speaker = make_resource(
        reg, url, data_class=data_class, candidate_point="测试候选点",
        region_basis="测试构造依据", province="江西", city="上饶", county="玉山")
    clear_third_party(reg, rid)
    grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
    assert reg.transition(rid, "B_authorized", actor="tester", reason="core grants") == "B_authorized"
    reg.add_verification(rid, "native-verifier-test", True, "测试候选点", "吴语",
                         ipa_done=True, tone_done=True, mandarin_gloss_done=True, actor="tester")
    qc = reg.audio_qc_wav(rid, wav_file(td), actor="tester")
    assert qc["passed"], qc
    assert reg.transition(rid, "C_verified", actor="tester", reason="verified") == "C_verified"
    return rid, creator, speaker


def main():
    td = tempfile.mkdtemp(prefix="s04v21r-")
    db_path = os.path.join(td, "registry.db")  # real SQLite file database
    reg = Registry(db_path)

    check("01_channels_11_and_extension",
          lambda: (_ for _ in ()).throw(AssertionError("channels!=11"))
          if len(reg.channels()) != 11 else
          (reg.register_channel("county_archive", "县档案馆公开资料", "archive",
                                "公开目录+机构授权核验", actor="tester"),
           f"channels={len(reg.channels())} after extension")[1])

    def t_search_plan():
        plan = reg.search_plan("江西", "上饶", "玉山", "某乡镇", "玉山话")
        assert len(plan) == 12 and all(not p["fetches_content"] for p in plan)
        assert all("玉山话" in p["query"] and "玉山" in p["query"] for p in plan)
        return f"plan_entries={len(plan)} fetches=False"
    check("02_search_plan_by_admin_levels_lawful_only", t_search_plan)

    def t_creator_only():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/creator-only")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator)
        out = [denied(lambda op=op: reg.perform_operation(rid, op, actor="tester"), "speaker")
               for op in ("extract_audio", "save_audio", "transcribe", "annotate",
                          "export_training_set", "export_commercial_data",
                          "public_display", "redistribute")]
        # bare video download is the only creator-only permission
        assert reg.download_video(rid, actor="tester", payload={"content_bytes": b"v"})["derived_id"]
        return "speaker-missing denied for 8 voice/content ops; video_download allowed"
    check("03_creator_grant_does_not_substitute_speaker", t_creator_only)

    def t_speaker_expired():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/expired")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator)
        grant_all(reg, rid, speaker, valid_from="2019-01-01", valid_to="2020-01-01")
        return denied(lambda: reg.transcribe(rid, actor="tester"), "expired")
    check("04_speaker_authorization_expired_denied", t_speaker_expired)

    def t_download_no_extract():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/dl-only")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator, perms=["video_download"])
        grant_all(reg, rid, speaker, perms=["video_download"])
        assert reg.download_video(rid, actor="tester", payload={"content_bytes": b"x"})
        return denied(lambda: reg.extract_audio(rid, actor="tester"), "audio_extract")
    check("05_download_grant_is_not_audio_extract_grant", t_download_no_extract)

    def t_transcribe_no_training():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/transcribe-only")
        clear_third_party(reg, rid)
        for h in (creator, speaker):
            grant_all(reg, rid, h, perms=["transcribe"])
        assert reg.transcribe(rid, actor="tester", payload={"content_bytes": b"t"})
        return denied(lambda: reg.perform_operation(rid, "export_training_set", actor="tester"),
                      "ai_training")
    check("06_transcribe_grant_is_not_ai_training_grant", t_transcribe_no_training)

    def t_public_no_training():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/public",
                                             visibility="public")
        clear_third_party(reg, rid)
        return denied(lambda: reg.perform_operation(rid, "export_training_set", actor="tester"),
                      "ai_training") + " (public visibility is not authorization)"
    check("07_public_video_without_training_grant_denied", t_public_no_training)

    def t_third_party_unknown():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/tp-unknown")
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        # third_party_status still pending_review by default
        return denied(lambda: reg.download_video(rid, actor="tester"),
                      "third_party_status_pending_review")
    check("08_third_party_unknown_enters_pending_review_not_assumed_absent", t_third_party_unknown)

    def t_bgm_unclear():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/bgm")
        reg.declare_third_party(rid, "present", basis="含背景音乐", actor="reviewer")
        bgm = reg.add_holder(rid, "third_party_content", "bgm-owner", "background music",
                             subtype="background_music", actor="tester")
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        r1 = denied(lambda: reg.transcribe(rid, actor="tester"), "third_party_content")
        grant_all(reg, rid, bgm, perms=["transcribe"])
        assert reg.transcribe(rid, actor="tester", payload={"content_bytes": b"t"})
        return r1 + " -> allowed after BGM holder grants transcribe"
    check("09_third_party_bgm_rights_unclear_blocks_then_clears", t_bgm_unclear)

    def t_grant_completeness():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/grant-fields")
        msgs = []
        for kw, needle in [
                (dict(evidence_ref="e", valid_from="2026-01-01", valid_to="2099-01-01",
                      revoke_condition="r"), "scope"),
                (dict(scope="s", valid_from="2026-01-01", valid_to="2099-01-01",
                      revoke_condition="r"), "evidence_ref"),
                (dict(scope="s", evidence_ref="e", revoke_condition="r"), "valid_from"),
                (dict(scope="s", evidence_ref="e", valid_from="2026-01-01",
                      valid_to="2099-01-01"), "revoke_condition")]:
            msgs.append(denied(lambda kw=kw: reg.grant(rid, creator, "transcribe", **kw), needle))
        msgs.append(denied(lambda: reg.grant(
            rid, creator, "transcribe", scope="s", evidence_ref="e",
            evidence_status="invalid", valid_from="2026-01-01", valid_to="2099-01-01",
            revoke_condition="r"), "evidence_status"))
        return "missing scope/evidence/validity/revoke-condition/invalid-evidence all rejected"
    check("10_grant_requires_subject_scope_evidence_validity_revoke_condition",
          t_grant_completeness)

    def t_all_ops_gate():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/all-ops")
        clear_third_party(reg, rid)
        denied_ops = [op for op in OPERATIONS
                      if denied(lambda op=op: reg.perform_operation(rid, op, actor="tester"))]
        assert len(denied_ops) == 9, denied_ops
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        allowed = []
        for op in OPERATIONS:
            if op == "export_training_set":
                continue  # additionally requires state D; covered separately
            out = reg.perform_operation(rid, op, actor="tester",
                                        payload={"content_bytes": b"fixture"})
            allowed.append(op)
        assert len(allowed) == 8
        audit = reg.audit_trail(rid)
        assert any(a["decision"] == "deny" for a in audit)
        assert any(a["decision"] == "allow" and a["evidence_versions"] not in ("{}", None)
                   for a in audit)
        return f"9/9 ops denied without grants; 8/8 non-D ops allowed with grants; audit={len(audit)}"
    check("11_all_nine_operation_entries_go_through_gate", t_all_ops_gate)

    def t_bypass_underlying():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/bypass")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        r1 = denied(lambda: reg._process_operation(None, rid, "transcribe", "tester"),
                    "direct_call_forbidden")
        r2 = denied(lambda: reg._process_operation("forged-token", rid, "transcribe", "tester"),
                    "direct_call_forbidden")
        return r1 + " | " + r2
    check("12_direct_underlying_processor_call_bypassing_gate_denied", t_bypass_underlying)

    def t_direct_state_update():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/state-bypass")
        try:
            reg.db.execute("UPDATE resource SET state='D_trainable' WHERE id=?", (rid,))
            reg.db.commit()
        except sqlite3.IntegrityError as e:
            reg.db.rollback()
            assert "state machine" in str(e)
            return f"sqlite trigger aborted direct UPDATE: {e}"
        raise AssertionError("direct state UPDATE succeeded")
    check("13_direct_db_state_field_update_bypassing_state_machine_blocked",
          t_direct_state_update)

    def t_no_skip():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/skip")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        msgs = [denied(lambda t=t: reg.transition(rid, t, actor="tester"), "no_auto_or_skip")
                for t in ("C_verified", "D_trainable")]
        assert reg.transition(rid, "B_authorized", actor="tester") == "B_authorized"
        msgs.append(denied(lambda: reg.transition(rid, "D_trainable", actor="tester"),
                           "no_auto_or_skip"))
        hist = reg.state_history(rid)
        assert hist and hist[-1]["from_state"] == "A_discovered" \
            and hist[-1]["to_state"] == "B_authorized" and hist[-1]["actor"] == "tester"
        return "A->C, A->D, B->D denied; A->B recorded with actor/time/reason"
    check("14_state_machine_no_auto_upgrade_no_skip", t_no_skip)

    def t_training_no_native():
        rid, creator, speaker = make_resource(
            reg, "https://example.invalid/no-native", data_class="real",
            candidate_point="测试候选点", region_basis="测试依据")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        assert reg.transition(rid, "B_authorized", actor="tester") == "B_authorized"
        return denied(lambda: reg.transition(rid, "C_verified", actor="tester"),
                      "native_speaker_verification_incomplete")
    check("15_full_training_grant_but_no_native_verification_blocks_C", t_training_no_native)

    def t_synthetic_unknown_d():
        msgs = []
        for dc in ("synthetic", "unknown"):
            rid, creator, speaker = fully_ready(
                reg, f"https://example.invalid/{dc}-d", data_class=dc, td=td)
            msgs.append(denied(lambda rid=rid: reg.transition(rid, "D_trainable", actor="tester"),
                               "can_never_enter_D"))
        return " | ".join(msgs)
    check("16_synthetic_and_unknown_can_never_enter_D", t_synthetic_unknown_d)

    def t_real_d_and_export():
        rid, creator, speaker = fully_ready(reg, "https://example.invalid/real-d",
                                            data_class="real", td=td)
        assert reg.transition(rid, "D_trainable", actor="tester", reason="all gates") == "D_trainable"
        ds = reg.export_training_set([rid], actor="tester", version_label="test-dataset-v1")
        model = reg.register_model_training(ds["dataset_id"], "test-model-v1",
                                            actor="tester", deployed=True)
        kinds = {d["kind"] for d in reg.derived_artifacts(rid)}
        assert {"training_dataset_version", "model_training_version"} <= kinds, kinds
        return f"D reached by test-constructed real-class fixture only; dataset={ds['dataset_id']}"
    check("17_real_class_full_chain_reaches_D_dataset_and_model_recorded", t_real_d_and_export)

    def t_revoke_cascade():
        rid, creator, speaker = fully_ready(reg, "https://example.invalid/revoke",
                                            data_class="real", td=td)
        reg.transition(rid, "D_trainable", actor="tester")
        for op, payload in [("download_video", {"content_bytes": b"v"}),
                            ("extract_audio", {"content_bytes": b"a"}),
                            ("transcribe", {"content_bytes": b"t"}),
                            ("annotate", {"content_bytes": b"i", "kind": "ipa_annotation"}),
                            ("annotate", {"content_bytes": b"tone", "kind": "tone_annotation"}),
                            ("annotate", {"content_bytes": b"g", "kind": "mandarin_gloss"})]:
            reg.perform_operation(rid, op, actor="tester", payload=payload)
        ds = reg.export_training_set([rid], actor="tester", version_label="test-dataset-revoke")
        model = reg.register_model_training(ds["dataset_id"], "test-model-revoke",
                                            actor="tester", deployed=True)
        pending_job = reg.create_job(rid, "redistribute", actor="tester")
        report = reg.revoke(rid, creator, "ai_training", actor="tester",
                            reason="creator withdrew training authorization (test)")
        state = reg.db.execute("SELECT state,frozen FROM resource WHERE id=?", (rid,)).fetchone()
        assert state["state"] == "A_discovered" and state["frozen"] == 1
        assert pending_job in report["frozen_jobs"]
        kinds = {d["kind"] for d in report["derived_artifacts_marked"]}
        assert {"original_resource", "original_audio", "transcript", "ipa_annotation",
                "tone_annotation", "mandarin_gloss", "training_dataset_version",
                "model_training_version"} <= kinds, kinds
        assert report["datasets_affected"] and \
            "excluded" in report["datasets_affected"][0]["action"]
        assert report["model_impact"] and \
            report["model_impact"][0]["handling_status"] == \
            "requires_takedown_pending_assessment"
        assert len(report["cleanup_records"]) >= 8
        mem = reg.db.execute("SELECT status FROM dataset_membership WHERE dataset_id=?",
                             (ds["dataset_id"],)).fetchone()["status"]
        assert mem == "excluded_withdrawn", mem
        # continued use / export / training all forbidden after withdrawal
        denied(lambda: reg.export_training_set([rid], actor="tester"))
        denied(lambda: reg.transcribe(rid, actor="tester"), "frozen")
        return (f"frozen_jobs={len(report['frozen_jobs'])} derived_marked="
                f"{len(report['derived_artifacts_marked'])} cleanup="
                f"{len(report['cleanup_records'])} model_handling="
                f"{report['model_impact'][0]['handling_status']}")
    check("18_creator_revoke_full_withdrawal_cascade_and_model_impact", t_revoke_cascade)

    def t_old_job_after_revoke():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/old-job")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        job = reg.create_job(rid, "transcribe", actor="tester")
        reg.revoke(rid, speaker, "transcribe", actor="tester", reason="speaker withdrew (test)")
        msg = denied(lambda: reg.run_job(job, actor="tester"))
        status = reg.db.execute("SELECT status FROM job WHERE id=?", (job,)).fetchone()["status"]
        assert status == "frozen", status
        return msg
    check("19_old_job_cannot_continue_after_revocation", t_old_job_after_revoke)

    def t_auth_change_invalidates_job():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/epoch")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        job = reg.create_job(rid, "transcribe", actor="tester")
        # re-grant with new evidence version (authorization changed)
        reg.grant(rid, speaker, "transcribe", scope="test-scope-v2",
                  evidence_ref="evidence://test/speaker/transcribe-v2",
                  valid_from="2026-01-01", valid_to="2099-12-31",
                  revoke_condition="written revocation", actor="tester")
        return denied(lambda: reg.run_job(job, actor="tester"),
                      "authorization_changed_since_job_created")
    check("20_authorization_change_invalidates_pending_job", t_auth_change_invalidates_job)

    def t_duplicates():
        a = reg.register_resource("https://example.invalid/dup/1?utm_source=x", "douyin",
                                  title="重复标题条目", content_sha256="a" * 64, actor="tester")
        b = reg.register_resource("https://example.invalid/dup/1", "douyin",
                                  title="重复标题条目", actor="tester")
        assert b["duplicate"] and b["reason"] == "normalized_url"
        c = reg.register_resource("https://example.invalid/dup/2", "bilibili",
                                  title="另一标题", content_sha256="a" * 64, actor="tester")
        d = reg.register_resource("https://example.invalid/dup/3", "kuaishou",
                                  title="重复标题条目", actor="tester")
        reasons = {r["reason"] for r in reg.db.execute("SELECT reason FROM duplicate_link")}
        assert "same_content_sha256" in reasons, reasons
        assert "same_title_fingerprint_suspect_repost" in reasons, reasons
        return f"url_dup + sha256_dup + title_fingerprint_repost_suspect; links={sorted(reasons)}"
    check("21_duplicate_url_duplicate_file_suspect_repost", t_duplicates)

    def t_correction_basis():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/correct")
        msg = denied(lambda: reg.correct_classification(rid, candidate_point="某点",
                                                        actor="reviewer"), "region_basis")
        reg.correct_classification(rid, candidate_point="某点", dialect_category="吴语",
                                   region_basis="母语者访谈记录(测试)", actor="reviewer")
        return msg
    check("22_manual_correction_requires_basis", t_correction_basis)

    def t_illegal_search_and_download():
        msgs = [denied(lambda: reg.search_plan("江西", method="bulk_download")),
                denied(lambda: reg.validate_search_entry("https://example.invalid/x",
                                                        method="scrape")),
                denied(lambda: reg.validate_search_entry("ftp://example.invalid/x")),
                denied(lambda: reg.request_download("https://example.invalid/never-registered",
                                                    actor="tester"),
                       "unregistered_resource_download_refused")]
        rid, creator, speaker = make_resource(reg, "https://example.invalid/no-dl-grant")
        clear_third_party(reg, rid)
        msgs.append(denied(lambda: reg.request_download(
            "https://example.invalid/no-dl-grant", actor="tester")))
        return "illegal method/entry + unregistered download + unauthorized download all refused"
    check("23_illegal_search_entry_and_unauthorized_download_refused",
          t_illegal_search_and_download)

    def t_unknown_not_guessed():
        r = reg.register_resource("https://example.invalid/unknown-point", "douyin",
                                  title="未知来源", actor="tester")
        assert r["classification_status"] == "unknown"
        assert r["third_party_status"] == "pending_review"
        return "candidate point/category stay unknown; third-party pending_review"
    check("24_unknown_classification_never_guessed", t_unknown_not_guessed)

    def t_same_name_creator_speaker():
        r = reg.register_resource("https://example.invalid/same-name", "douyin",
                                  title="同名", actor="tester")
        reg.add_holder(r["id"], "creator", "personX", "account owner", actor="tester")
        msg = denied(lambda: reg.add_holder(r["id"], "speaker", "personX", "",
                                            actor="tester"), "same_person_verified")
        reg.add_holder(r["id"], "speaker", "personX",
                       "same_person_verified:identity evidence on file (test)", actor="tester")
        return msg
    check("25_same_name_creator_speaker_requires_same_person_verification",
          t_same_name_creator_speaker)

    def t_stats_separation():
        s = reg.stats()
        assert set(s["by_state"]) == {"A_discovered", "B_authorized", "C_verified",
                                      "D_trainable"}
        assert set(s["by_data_class"]) == {"real", "synthetic", "unknown"}
        p = production_stats()
        assert p["production_discovered"] == p["production_authorized"] == \
            p["production_verified"] == p["production_trainable"] == \
            p["production_real_corpus"] == p["production_real_dialect_points"] == 0
        return f"fixture_db_stats={s['by_state']}/{s['by_data_class']}; production all zero"
    check("26_four_state_and_real_synthetic_unknown_stats_separate_production_zero",
          t_stats_separation)

    def t_audit_binding():
        rows = [a for a in reg.audit_trail() if a["decision"] in ("allow", "deny")]
        assert rows and all(a["actor"] for a in rows)
        gated = [a for a in rows if a["permission"]]
        assert gated and any(a["holder_ids"] not in ("[]", None) for a in gated)
        assert any(a["evidence_versions"] not in ("{}", None) for a in gated)
        return f"audit_rows={len(rows)} gated_rows={len(gated)} bound to resource/holder/permission/evidence_version/actor"
    check("27_audit_log_binds_resource_holder_permission_evidence_version_actor",
          t_audit_binding)


    def t_migration():
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "v21_original", pathlib.Path(__file__).parent.parent.parent.parent / "v21" / "resource_registry.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        src = os.path.join(td, "v21.db"); dst = os.path.join(td, "v21r.db")
        old = mod.Registry(src)
        r = old.register_resource("https://example.invalid/migrate", "douyin", title="迁移条目")
        c = old.add_holder(r["id"], "creator", "creatorA")
        old.grant(r["id"], c, "download_save", evidence_ref="e", valid_to="2099-12-31")
        old.db.close()
        out_m = migrate_v21_db(src, dst)
        new = Registry(dst)
        row = new.db.execute("SELECT state,third_party_status FROM resource").fetchone()
        auth = new.db.execute("SELECT permission,status FROM authorization").fetchone()
        assert row["state"] == "A_discovered" and row["third_party_status"] == "pending_review"
        assert auth["permission"] == "video_download" and auth["status"] == "pending", dict(auth)
        return f"migrated={out_m['migrated']}; restart A/pending_review; old grant pending"
    check("28_v21_db_migration_conservative_no_auto_upgrade", t_migration)

    def t_institution():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/institution")
        clear_third_party(reg, rid)
        inst = reg.add_holder(rid, "institution", "某广播电视台(测试)", "programme owner", actor="tester")
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        msg = denied(lambda: reg.transcribe(rid, actor="tester"), "institution")
        grant_all(reg, rid, inst, perms=["transcribe"])
        assert reg.transcribe(rid, actor="tester", payload={"content_bytes": b"t"})
        return msg
    check("29_registered_institution_holder_must_also_grant", t_institution)

    out = {"suite": "v21_revision", "database": "real SQLite file (temp)",
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS,
           "production_stats": production_stats(),
           "note": "all fixtures test-constructed example.invalid; real discovered/"
                   "authorized/verified/trainable/corpus/points = 0"}
    print(json.dumps({k: out[k] for k in ("total", "passed", "failed", "blocked")},
                     ensure_ascii=False))
    return out


if __name__ == "__main__":
    result = main()
    result["run_id"] = os.environ.get("S04_RUN_ID", "standalone")
    result["commit_sha"] = os.environ.get("S04_COMMIT_SHA", "standalone")
    out_path = os.environ.get("S04_RESULT_JSON")
    if out_path:
        pathlib.Path(out_path).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    sys.exit(1 if result["failed"] else 0)
