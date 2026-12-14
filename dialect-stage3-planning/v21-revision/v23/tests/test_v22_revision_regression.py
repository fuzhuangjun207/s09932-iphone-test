#!/usr/bin/env python3
"""S04 V2.2 regression tests replayed against V2.3 module (evidence bytes now mandatory; assertions otherwise unchanged). All fixtures are test-constructed and explicitly labelled
is_test_fixture; nothing here is real dialect data, a real voice, or real
coverage. Production statistics remain zero."""
import hashlib, json, math, os, pathlib, random, sqlite3, struct, sys, tempfile, wave

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from resource_registry_v23 import (Registry, GateDenied, PERMISSIONS, OPERATIONS,
                                   production_stats, migrate_v21r_db)

RESULTS = []
TD = tempfile.mkdtemp(prefix="s04v23-v22reg-")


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


def H(label):
    return hashlib.sha256(("TEST-FIXTURE-" + label).encode()).hexdigest()


def B(label):
    """Actual evidence file bytes whose SHA256 is H(label) (V2.3 mandatory)."""
    return ("TEST-FIXTURE-" + label).encode()


REVIEWERS = {
    "authorization_reviewer": "auth-reviewer-test",
    "source_reviewer": "source-reviewer-test",
    "verifier_qualification_reviewer": "verifier-reviewer-test",
    "qc_reviewer": "qc-reviewer-test",
    "third_party_reviewer": "tp-reviewer-test",
    "identity_reviewer": "identity-reviewer-test",
}


def make_registry(name="reg"):
    reg = Registry(os.path.join(TD, name + ".db"), bootstrap_admins=["admin-test"])
    for role, actor in REVIEWERS.items():
        reg.grant_reviewer_role(actor, role, granted_by="admin-test",
                                basis="test fixture reviewer appointment",
                                evidence_ref=f"evidence://test/role/{role}",
                                evidence_sha256=H("role-" + role))
    return reg


def grant_all(reg, rid, holder, perms=PERMISSIONS, approve=True,
              valid_from="2026-01-01", valid_to="2099-12-31", submitter="operator-test"):
    ids = {}
    for p in perms:
        out = reg.grant(rid, holder, p, scope=f"{p}:test-fixture-scope",
                        evidence_ref=f"evidence://test/{holder}/{p}",
                        evidence_file_sha256=H(f"auth-evidence-{holder}-{p}"),
                        valid_from=valid_from, valid_to=valid_to,
                        revoke_condition="holder may revoke in writing (test)",
                        actor=submitter)
        ids[p] = out["authorization_id"]
        assert out["evidence_status"] == "pending_review"
        if approve:
            reg.review_authorization(out["authorization_id"],
                                     reviewer=REVIEWERS["authorization_reviewer"],
                                     basis="test fixture evidence checked",
                                     evidence_bytes=B(f"auth-evidence-{holder}-{p}"))
    return ids


def clear_third_party(reg, rid, approve=True, submitter="operator-test"):
    out = reg.declare_third_party(
        rid, "none_confirmed", basis="人工逐帧逐秒检查无BGM/影视片段/他人声音(测试夹具)",
        evidence_ref="evidence://test/third-party-check", actor=submitter,
        check_material_ref="evidence://test/third-party-check-material",
        check_material_sha256=H("tp-check-material-" + rid),
        check_method="full_duration_frame_and_audio_check",
        check_scope="entire_resource_duration")
    assert out == "pending_review", out
    if approve:
        assert reg.review_third_party(
            rid, reviewer=REVIEWERS["third_party_reviewer"],
            basis="check material reviewed (test)",
            check_material_bytes=B("tp-check-material-" + rid)) == "none_confirmed"
    return out


def make_resource(reg, url, data_class="unknown", title="测试方言条目", **kw):
    kw.setdefault("is_test_fixture", True)
    r = reg.register_resource(url, "douyin", title=title, creator_name="creatorA",
                              data_class=data_class, actor="operator-test", **kw)
    rid = r["id"]
    creator = reg.add_holder(rid, "creator", "creatorA", "account owner",
                             actor="operator-test")
    speaker = reg.add_holder(rid, "speaker", "speakerB", "actual speaker",
                             actor="operator-test")
    return rid, creator, speaker, r


def voice_like_wav_bytes(seed=1, seconds=2.0, rate=16000):
    """Synthetic harmonic/formant-like signal (NOT a real voice)."""
    rnd = random.Random(seed)
    frames = []
    phase = 0.0
    for i in range(int(rate * seconds)):
        t = i / rate
        f0 = 115 + 25 * math.sin(2 * math.pi * 0.7 * t + seed)
        phase += 2 * math.pi * f0 / rate
        env = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(2 * math.pi * 2.3 * t)) ** 2
        v = (0.55 * math.sin(phase) + 0.30 * math.sin(2 * phase + 0.4)
             + 0.22 * math.sin(3 * phase + 1.1) + 0.14 * math.sin(5 * phase)
             + 0.08 * math.sin(8 * phase + 0.7))
        v = v * env * 9000 + rnd.uniform(-250, 250)
        frames.append(struct.pack("<h", max(-30000, min(30000, int(v)))))
    path = os.path.join(TD, f"voice-like-{seed}-{abs(hash((seed, seconds)))%99999}.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(frames))
    return path, pathlib.Path(path).read_bytes()


def sine_wav_bytes(freq=440, seconds=2.0, rate=16000):
    path = os.path.join(TD, f"sine-{freq}.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"".join(struct.pack(
            "<h", int(8000 * math.sin(2 * math.pi * freq * i / rate)))
            for i in range(int(rate * seconds))))
    return path, pathlib.Path(path).read_bytes()


def silence_wav_bytes(seconds=2.0, rate=16000):
    path = os.path.join(TD, "silence.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds))
    return path, pathlib.Path(path).read_bytes()


def drive_to_b(reg, url, data_class="real", **kw):
    rid, creator, speaker, r = make_resource(
        reg, url, data_class=data_class, candidate_point="测试候选点",
        region_basis="测试构造依据", province="江西", city="上饶", county="玉山", **kw)
    clear_third_party(reg, rid)
    grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
    assert reg.transition(rid, "B_authorized", actor="operator-test") == "B_authorized"
    orig = reg.download_video(rid, actor="operator-test",
                              payload={"content_bytes": ("fixture-original-" + url).encode(),
                                       "version_label": "fixture-original-v1"})
    return rid, creator, speaker, orig


def add_audio_and_qc(reg, rid, seed=1, human_approve=True):
    path, raw = voice_like_wav_bytes(seed=seed)
    audio = reg.extract_audio(rid, actor="operator-test",
                              payload={"content_bytes": raw,
                                       "version_label": f"fixture-audio-v{seed}"})
    qc = reg.audio_qc_wav(rid, path, actor="operator-test",
                          derived_id=audio["derived_id"],
                          expected_sha256=audio["sha256"])
    assert qc["passed"], qc
    if human_approve:
        reg.review_audio_qc(qc["qc_id"], reviewer=REVIEWERS["qc_reviewer"],
                            voice_presence="present",
                            multi_speaker="single_confirmed",
                            background_music="absent_confirmed",
                            noise="acceptable_confirmed",
                            basis="human listened, single voice no BGM (test fixture)",
                            evidence_ref="evidence://test/qc-review",
                            evidence_sha256=H("qc-review-" + qc["qc_id"]),
                            evidence_bytes=B("qc-review-" + qc["qc_id"]))
    return audio, qc, path


def add_verifier_and_verification(reg, rid, audio, approve_qualification=True,
                                  scope="测试候选点", point="测试候选点"):
    v = reg.register_verifier_identity(
        verifier_ref="verifier-test-" + rid[-6:] + "-" + hashlib.sha256(os.urandom(8)).hexdigest()[:8], display_name="测试核验人",
        identity_basis="identity document checked (test fixture)",
        qualification_basis="born and raised at dialect point (test fixture)",
        qualification_evidence_ref="evidence://test/verifier-qualification",
        qualification_evidence_sha256=H("verifier-qual-" + rid),
        dialect_point_scope=scope, submitted_by="operator-test")
    if approve_qualification:
        reg.review_verifier_qualification(
            v["verifier_identity_id"], reviewer=REVIEWERS["verifier_qualification_reviewer"],
            basis="qualification evidence checked (test)",
            evidence_bytes=B("verifier-qual-" + rid))
    vid = reg.add_verification(
        rid, v["verifier_identity_id"], confirmed_point=point, confirmed_category="吴语",
        ipa_done=True, tone_done=True, mandarin_gloss_done=True,
        material_ref="evidence://test/verification-material",
        material_sha256=H("verification-material-" + rid),
        verification_scope="full audio IPA/tone/gloss", dialect_point=point,
        audio_derived_id=audio["derived_id"], audio_sha256=audio["sha256"],
        verification_time="2026-12-14T00:00:00+00:00", actor="operator-test")
    return v, vid


def add_source(reg, rid, orig, approve=True, file_sha256=None, registered_by="operator-test"):
    src = reg.submit_source_evidence(
        rid, source_type="rights_holder_provided",
        original_resource_ref="original://test/" + rid,
        acquisition_method="rights holder provided local file (test fixture)",
        authorization_evidence_ref="evidence://test/authorization-bundle",
        file_sha256=file_sha256 or orig["sha256"],
        evidence_ref="evidence://test/source-evidence",
        evidence_sha256=H("source-evidence-" + rid),
        registered_by=registered_by, file_version_label="fixture-original-v1",
        derived_id=orig["derived_id"], is_test_fixture=True)
    if approve:
        reg.review_source_evidence(src["source_evidence_id"],
                                   reviewer=REVIEWERS["source_reviewer"],
                                   basis="source evidence and file hash checked (test)",
                                   evidence_bytes=B("source-evidence-" + rid))
    return src


def fully_ready(reg, url, data_class="real", seed=1, source_approve=True,
                qualifier_approve=True, qc_human=True, to_c=True):
    rid, creator, speaker, orig = drive_to_b(reg, url, data_class=data_class)
    audio, qc, _ = add_audio_and_qc(reg, rid, seed=seed, human_approve=qc_human)
    v, vid = add_verifier_and_verification(reg, rid, audio,
                                           approve_qualification=qualifier_approve)
    src = None
    if data_class == "real":
        src = add_source(reg, rid, orig, approve=source_approve)
    if to_c:
        assert reg.transition(rid, "C_verified", actor="operator-test") == "C_verified"
    return {"rid": rid, "creator": creator, "speaker": speaker, "orig": orig,
            "audio": audio, "qc": qc, "verifier": v, "verification_id": vid,
            "source": src}


def main():
    reg = make_registry("main")

    def t01():
        r = reg.register_resource("https://example.invalid/v22/real-claim", "douyin",
                                  title="real claim", data_class="real",
                                  actor="operator-test", is_test_fixture=True)
        assert r["claimed_data_class"] == "real" and r["data_class"] == "unknown"
        assert r["data_class_status"] == "pending_review"
        row = reg.db.execute("SELECT data_class,claimed_data_class FROM resource WHERE id=?",
                             (r["id"],)).fetchone()
        assert row["data_class"] == "unknown"
        return "register data_class=real -> claimed only, effective unknown/pending_review"
    check("01_real_self_declaration_not_effective", t01)

    def t02():
        x = fully_ready(reg, "https://example.invalid/v22/real-unreviewed",
                        seed=2, source_approve=False)
        return denied(lambda: reg.transition(x["rid"], "D_trainable",
                                             actor="operator-test"), "can_never_enter_D")
    check("02_real_unreviewed_source_cannot_enter_D", t02)

    def t03():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/source-hash")
        src = add_source(reg, rid, orig, approve=False, file_sha256=H("wrong-file"))
        msg = denied(lambda: reg.review_source_evidence(
            src["source_evidence_id"], reviewer=REVIEWERS["source_reviewer"],
            basis="check", evidence_bytes=B("source-evidence-" + rid)),
            "source_file_sha256_mismatch")
        assert reg._resource(rid)["data_class"] == "unknown"
        return msg
    check("03_source_file_hash_mismatch_cannot_approve_or_D", t03)

    def t04():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/source-reviewers")
        src = add_source(reg, rid, orig, approve=False)
        m1 = denied(lambda: reg.review_source_evidence(
            src["source_evidence_id"], reviewer="random-person", basis="x"),
            "reviewer_lacks_authority")
        m2 = denied(lambda: reg.review_source_evidence(
            src["source_evidence_id"], reviewer="operator-test", basis="x"),
            "reviewer_lacks_authority")
        # submitter who also holds role still cannot self-review
        reg.grant_reviewer_role("operator-test", "source_reviewer",
                                granted_by="admin-test", basis="test",
                                evidence_ref="evidence://test/role/op-source",
                                evidence_sha256=H("op-source"))
        m3 = denied(lambda: reg.review_source_evidence(
            src["source_evidence_id"], reviewer="operator-test", basis="x"),
            "independent_from_submitter")
        out = reg.review_source_evidence(src["source_evidence_id"],
                                         reviewer=REVIEWERS["source_reviewer"],
                                         basis="checked (test)",
                                         evidence_bytes=B("source-evidence-" + rid))
        assert out["data_class"] == "real"
        hist = reg.data_class_history(rid)
        assert any(h["new_class"] == "real" and h["reviewer"] == REVIEWERS["source_reviewer"]
                   for h in hist)
        return f"{m1} | {m3} | approved with history rows={len(hist)}"
    check("04_source_review_authority_independence_and_history", t04)

    def t05():
        msgs = []
        for dc, seed in [("synthetic", 5), ("unknown", 6)]:
            x = fully_ready(reg, f"https://example.invalid/v22/{dc}-d",
                            data_class=dc, seed=seed)
            msgs.append(denied(lambda x=x: reg.transition(
                x["rid"], "D_trainable", actor="operator-test"), "can_never_enter_D"))
        return " | ".join(msgs)
    check("05_synthetic_and_unknown_never_enter_D", t05)

    def t06():
        x = fully_ready(reg, "https://example.invalid/v22/fixture-d", seed=7)
        assert reg.transition(x["rid"], "D_trainable", actor="operator-test") == "D_trainable"
        s = reg.stats()
        assert s["fixture_trainable_D"] >= 1 and s["real_corpus_trainable"] == 0
        assert s["approved_real"] == 0 and s["test_fixtures"] >= 1
        ds = reg.export_training_set([x["rid"]], actor="operator-test",
                                     version_label="test-fixture-dataset-v22")
        model = reg.register_model_training(ds["dataset_id"], "test-fixture-model-v22",
                                            actor="operator-test", deployed=True)
        return (f"fixture D/export/model recorded; real_corpus_trainable=0 "
                f"fixture_D={s['fixture_trainable_D']}")
    check("06_test_fixture_labelled_not_counted_as_real_corpus", t06)

    def t07():
        x = fully_ready(reg, "https://example.invalid/v22/qual-unreviewed", seed=8,
                        qualifier_approve=False, to_c=False)
        return denied(lambda: reg.transition(x["rid"], "C_verified",
                                             actor="operator-test"),
                      "verifier_qualification_not_approved")
    check("07_verifier_qualification_unreviewed_cannot_enter_C", t07)

    def t08():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/verifier-forged")
        audio, qc, _ = add_audio_and_qc(reg, rid, seed=9)
        m1 = denied(lambda: reg.add_verification(
            rid, "verifier_forged", confirmed_point="测试候选点",
            material_ref="e", material_sha256=H("m"), verification_scope="s",
            dialect_point="测试候选点", audio_derived_id=audio["derived_id"],
            audio_sha256=audio["sha256"], verification_time="2026-12-14T00:00:00+00:00",
            actor="operator-test"), "verifier_identity_not_found")
        v = reg.register_verifier_identity(
            verifier_ref="verifier-empty-mat", display_name="x",
            identity_basis="b", qualification_basis="b",
            qualification_evidence_ref="e", qualification_evidence_sha256=H("q"),
            dialect_point_scope="测试候选点", submitted_by="operator-test")
        m2 = denied(lambda: reg.add_verification(
            rid, v["verifier_identity_id"], confirmed_point="测试候选点",
            material_ref="", material_sha256="", verification_scope="",
            dialect_point="测试候选点", audio_derived_id=audio["derived_id"],
            audio_sha256=audio["sha256"], verification_time="2026-12-14T00:00:00+00:00",
            actor="operator-test"), "material_ref")
        m3 = denied(lambda: reg.register_verifier_identity(
            verifier_ref="verifier-noqual", display_name="x", identity_basis="",
            qualification_basis="", qualification_evidence_ref="",
            qualification_evidence_sha256="not-a-hash", dialect_point_scope="",
            submitted_by="operator-test"))
        return f"{m1} | empty material rejected | empty qualification rejected"
    check("08_forged_verifier_empty_material_empty_qualification_rejected", t08)

    def t09():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/verifier-wrong-audio")
        audio, qc, _ = add_audio_and_qc(reg, rid, seed=10)
        v = reg.register_verifier_identity(
            verifier_ref="verifier-wrong-audio", display_name="x", identity_basis="b",
            qualification_basis="b", qualification_evidence_ref="e",
            qualification_evidence_sha256=H("q9"), dialect_point_scope="测试候选点",
            submitted_by="operator-test")
        reg.review_verifier_qualification(
            v["verifier_identity_id"],
            reviewer=REVIEWERS["verifier_qualification_reviewer"], basis="checked",
            evidence_bytes=B("q9"))
        return denied(lambda: reg.add_verification(
            rid, v["verifier_identity_id"], confirmed_point="测试候选点",
            ipa_done=True, tone_done=True, mandarin_gloss_done=True,
            material_ref="e", material_sha256=H("m9"), verification_scope="full",
            dialect_point="测试候选点", audio_derived_id="derived_wrong",
            audio_sha256=H("wrong-audio"), verification_time="2026-12-14T00:00:00+00:00",
            actor="operator-test"), "verification_audio_version_mismatch")
    check("09_verification_bound_to_wrong_audio_rejected", t09)

    def t10():
        # qualification scope mismatch: verifier qualified for another point
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/qual-scope")
        audio, qc, _ = add_audio_and_qc(reg, rid, seed=11)
        add_verifier_and_verification(reg, rid, audio, scope="其他方言点")
        msg = denied(lambda: reg.transition(rid, "C_verified", actor="operator-test"),
                     "scope_mismatch")
        # reviewer authority / independence
        v2 = reg.register_verifier_identity(
            verifier_ref="verifier-scope2", display_name="x", identity_basis="b",
            qualification_basis="b", qualification_evidence_ref="e",
            qualification_evidence_sha256=H("q10"), dialect_point_scope="测试候选点",
            submitted_by="operator-test")
        denied(lambda: reg.review_verifier_qualification(
            v2["verifier_identity_id"], reviewer="nobody", basis="x"),
            "reviewer_lacks_authority")
        return msg
    check("10_verifier_qualification_scope_and_reviewer_authority", t10)

    def t11():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/sine-qc")
        path, raw = sine_wav_bytes()
        audio = reg.extract_audio(rid, actor="operator-test",
                                  payload={"content_bytes": raw})
        qc = reg.audio_qc_wav(rid, path, actor="operator-test",
                              derived_id=audio["derived_id"])
        assert not qc["passed"] and any("pure_tone" in r for r in qc["automated_reasons"]), qc
        msg = denied(lambda: reg.review_audio_qc(
            qc["qc_id"], reviewer=REVIEWERS["qc_reviewer"], voice_presence="present",
            multi_speaker="single_confirmed", background_music="absent_confirmed",
            noise="acceptable_confirmed", basis="try override",
            evidence_ref="e", evidence_sha256=H("qc-override"),
            evidence_bytes=B("qc-override")),
            "automated_failed_cannot_human_approve")
        return f"dominant={qc['dominant_energy_ratio']:.3f} {qc['automated_reasons']} | {msg}"
    check("11_pure_sine_fails_qc_and_human_cannot_override", t11)

    def t12():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/silence-qc")
        path, raw = silence_wav_bytes()
        audio = reg.extract_audio(rid, actor="operator-test",
                                  payload={"content_bytes": raw})
        qc = reg.audio_qc_wav(rid, path, actor="operator-test",
                              derived_id=audio["derived_id"])
        assert not qc["passed"]
        return str(qc["automated_reasons"])
    check("12_silence_fails_qc", t12)

    def t13():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/unrelated-wav")
        audio, qc, path = add_audio_and_qc(reg, rid, seed=13, human_approve=False)
        other_path, _ = voice_like_wav_bytes(seed=99)
        m1 = denied(lambda: reg.audio_qc_wav(
            rid, other_path, actor="operator-test", derived_id=audio["derived_id"]),
            "qc_audio_sha256_mismatch")
        m2 = denied(lambda: reg.audio_qc_wav(
            rid, path, actor="operator-test", derived_id="derived_wrong"),
            "qc_derived_id_mismatch")
        m3 = denied(lambda: reg.audio_qc_wav(
            rid, path, actor="operator-test", derived_id=audio["derived_id"],
            expected_sha256=H("expected-wrong")), "expected_sha256_mismatch")
        hist = reg.qc_history(rid)
        assert any(h["status"] == "rejected_binding" for h in hist)
        return "unrelated WAV / wrong derived / wrong expected SHA all denied, attempts recorded"
    check("13_unrelated_wav_wrong_derived_wrong_sha_qc_denied", t13)

    def t14():
        x = fully_ready(reg, "https://example.invalid/v22/qc-unknown", seed=14,
                        qc_human=False, to_c=False)
        msg = denied(lambda: reg.transition(x["rid"], "C_verified",
                                            actor="operator-test"),
                     "human_review_not_approved")
        for kw, needle in [
                (dict(voice_presence="unknown", multi_speaker="single_confirmed",
                      background_music="absent_confirmed", noise="acceptable_confirmed"),
                 "voice_presence_not_confirmed"),
                (dict(voice_presence="present", multi_speaker="unknown",
                      background_music="absent_confirmed", noise="acceptable_confirmed"),
                 "multi_speaker_unresolved"),
                (dict(voice_presence="present", multi_speaker="multiple",
                      background_music="absent_confirmed", noise="acceptable_confirmed"),
                 "multi_speaker_unresolved"),
                (dict(voice_presence="present", multi_speaker="single_confirmed",
                      background_music="unknown", noise="acceptable_confirmed"),
                 "background_music_unresolved"),
                (dict(voice_presence="present", multi_speaker="single_confirmed",
                      background_music="present", noise="acceptable_confirmed"),
                 "background_music_unresolved"),
                (dict(voice_presence="present", multi_speaker="single_confirmed",
                      background_music="absent_confirmed", noise="unknown"),
                 "noise_unresolved"),
                (dict(voice_presence="present", multi_speaker="single_confirmed",
                      background_music="absent_confirmed", noise="excessive"),
                 "noise_unresolved")]:
            denied(lambda kw=kw: reg.review_audio_qc(
                x["qc"]["qc_id"], reviewer=REVIEWERS["qc_reviewer"], basis="check",
                evidence_ref="e", evidence_sha256=H("qc14"),
                evidence_bytes=B("qc14"), **kw), needle)
        # still cannot C after unresolved reviews; then proper approval clears
        denied(lambda: reg.transition(x["rid"], "C_verified", actor="operator-test"))
        reg.review_audio_qc(x["qc"]["qc_id"], reviewer=REVIEWERS["qc_reviewer"],
                            voice_presence="present", multi_speaker="single_confirmed",
                            background_music="absent_confirmed",
                            noise="acceptable_confirmed", basis="all confirmed (test)",
                            evidence_ref="e", evidence_sha256=H("qc14-ok"),
                            evidence_bytes=B("qc14-ok"))
        assert reg.transition(x["rid"], "C_verified", actor="operator-test") == "C_verified"
        return msg + "; unknown/multiple/BGM/noise unresolved all blocked, then approved"
    check("14_multi_bgm_noise_voice_unknown_cannot_enter_C_or_D", t14)

    def t15():
        rid, creator, speaker, orig = drive_to_b(
            reg, "https://example.invalid/v22/qc-self-confirm")
        path, raw = voice_like_wav_bytes(seed=15)
        audio = reg.extract_audio(rid, actor="operator-test",
                                  payload={"content_bytes": raw})
        m1 = denied(lambda: reg.audio_qc_wav(
            rid, path, actor="operator-test", derived_id=audio["derived_id"],
            multi_speaker="single_confirmed"), "cannot be self-confirmed")
        qc = reg.audio_qc_wav(rid, path, actor="operator-test",
                              derived_id=audio["derived_id"])
        m2 = denied(lambda: reg.review_audio_qc(
            qc["qc_id"], reviewer="operator-test", voice_presence="present",
            multi_speaker="single_confirmed", background_music="absent_confirmed",
            noise="acceptable_confirmed", basis="self", evidence_ref="e",
            evidence_sha256=H("qc15")), "reviewer_lacks_authority")
        return f"{m1} | {m2}"
    check("15_qc_self_confirmation_and_unqualified_reviewer_rejected", t15)

    def t16():
        x = fully_ready(reg, "https://example.invalid/v22/audio-change", seed=16,
                        to_c=False)
        old_qc_id = x["qc"]["qc_id"]
        # new authorized audio version
        path2, raw2 = voice_like_wav_bytes(seed=17)
        audio2 = reg.save_audio(x["rid"], actor="operator-test",
                                payload={"content_bytes": raw2})
        hist = reg.qc_history(x["rid"])
        old = [h for h in hist if h["id"] == old_qc_id][0]
        assert old["status"] == "invalidated" and old["invalidated_reason"]
        msg = denied(lambda: reg.transition(x["rid"], "C_verified",
                                            actor="operator-test"))
        assert "stale" in msg or "invalidated" in msg or "mismatch" in msg, msg
        # redo QC + verification bound to new audio, then C passes
        qc2 = reg.audio_qc_wav(x["rid"], path2, actor="operator-test",
                               derived_id=audio2["derived_id"])
        assert qc2["passed"]
        reg.review_audio_qc(qc2["qc_id"], reviewer=REVIEWERS["qc_reviewer"],
                            voice_presence="present", multi_speaker="single_confirmed",
                            background_music="absent_confirmed",
                            noise="acceptable_confirmed", basis="new audio checked",
                            evidence_ref="e", evidence_sha256=H("qc16"),
                            evidence_bytes=B("qc16"))
        add_verifier_and_verification(reg, x["rid"], audio2)
        assert reg.transition(x["rid"], "C_verified", actor="operator-test") == "C_verified"
        return f"old QC invalidated (history kept rows={len(hist)}), stale verification blocked C"
    check("16_audio_change_invalidates_old_qc_and_stale_verification", t16)

    def t17():
        r = reg.register_resource("https://example.invalid/v22/same-name", "douyin",
                                  title="同名", actor="operator-test", is_test_fixture=True)
        reg.add_holder(r["id"], "creator", "personX", "account owner",
                       actor="operator-test")
        bad = ["same_person_verified", "same_person_verified:",
               "same_person_verified:   ", "same_person_verified:basis only",
               "same_person_verified:reviewer=x;basis=y",
               f"same_person_verified:reviewer={REVIEWERS['identity_reviewer']};"
               "evidence_ref=e;basis=y",
               f"same_person_verified:reviewer={REVIEWERS['identity_reviewer']};"
               f"evidence_ref=e;evidence_sha256={H('id-ev')};basis=",
               f"same_person_verified:reviewer=nobody;evidence_ref=e;"
               f"evidence_sha256={H('id-ev')};basis=checked"]
        for rel in bad:
            denied(lambda rel=rel: reg.add_holder(
                r["id"], "speaker", "personX", rel, actor="operator-test"))
        good = (f"same_person_verified:reviewer={REVIEWERS['identity_reviewer']};"
                f"evidence_ref=evidence://test/identity-check;"
                f"evidence_sha256={H('id-ev')};basis=identity documents matched (test)")
        hid = reg.add_holder(r["id"], "speaker", "personX", good, actor="operator-test")
        assert hid
        return f"{len(bad)} invalid same-person relations rejected; strict valid accepted"
    check("17_same_person_strict_nonempty_basis_reviewer_evidence", t17)

    def t18():
        rid, creator, speaker, r = make_resource(
            reg, "https://example.invalid/v22/auth-pending")
        clear_third_party(reg, rid)
        ids = grant_all(reg, rid, creator, approve=False)
        grant_all(reg, rid, speaker, approve=False)
        gate = reg.gate(rid, "transcribe", actor="operator-test")
        assert not gate["allowed"] and any("evidence_pending_review" in x
                                           for x in gate["reasons"]), gate
        m = denied(lambda: reg.grant(
            rid, creator, "transcribe", scope="transcribe:s", evidence_ref="e",
            evidence_status="valid", evidence_file_sha256=H("forge"),
            valid_from="2026-01-01", valid_to="2099-12-31",
            revoke_condition="r", actor="operator-test"), "cannot be self-declared")
        return f"pending evidence gate denied {gate['reasons']} | forged valid rejected"
    check("18_authorization_evidence_default_pending_forged_valid_rejected", t18)

    def t19():
        rid, creator, speaker, r = make_resource(
            reg, "https://example.invalid/v22/auth-review")
        clear_third_party(reg, rid)
        ids = grant_all(reg, rid, creator, approve=False)
        auth_id = ids["transcribe"]
        m1 = denied(lambda: reg.review_authorization(
            auth_id, reviewer="nobody", basis="x"), "reviewer_lacks_authority")
        reg.grant_reviewer_role("operator-test", "authorization_reviewer",
                                granted_by="admin-test", basis="test",
                                evidence_ref="e", evidence_sha256=H("op-auth"))
        m2 = denied(lambda: reg.review_authorization(
            auth_id, reviewer="operator-test", basis="self"),
            "independent_from_submitter")
        out = reg.review_authorization(auth_id,
                                       reviewer=REVIEWERS["authorization_reviewer"],
                                       basis="evidence checked (test)",
                                       evidence_bytes=B(f"auth-evidence-{creator}-transcribe"))
        assert out["evidence_status"] == "valid"
        hist = reg.authorization_history(rid)
        assert any(h["evidence_status"] == "pending_review" for h in hist)
        assert any(h["evidence_status"] == "valid" and
                   h["reviewer"] == REVIEWERS["authorization_reviewer"] for h in hist)
        return f"{m1} | {m2} | approved, history rows={len(hist)}"
    check("19_authorization_review_authority_independence_history", t19)

    def t20():
        rid, creator, speaker, r = make_resource(
            reg, "https://example.invalid/v22/auth-binding")
        clear_third_party(reg, rid)
        # subject binding mismatch at submission
        m1 = denied(lambda: reg.grant(
            rid, creator, "transcribe", scope="transcribe:s", evidence_ref="e",
            evidence_file_sha256=H("a20"), valid_from="2026-01-01",
            valid_to="2099-12-31", revoke_condition="r", actor="operator-test",
            authorization_subject_ref="identity://someone-else"),
            "subject_not_bound")
        # scope mismatch at submission
        m2 = denied(lambda: reg.grant(
            rid, creator, "ai_training", scope="transcribe only", evidence_ref="e",
            evidence_file_sha256=H("a20b"), valid_from="2026-01-01",
            valid_to="2099-12-31", revoke_condition="r", actor="operator-test"),
            "scope_does_not_cover")
        ids_c = grant_all(reg, rid, creator)
        ids_s = grant_all(reg, rid, speaker)
        assert reg.gate(rid, "transcribe", actor="operator-test")["allowed"]
        # tamper evidence file hash after review -> gate hash mismatch
        reg.db.execute("UPDATE authorization SET evidence_file_sha256=? WHERE id=?",
                       (H("tampered"), ids_c["transcribe"]))
        reg.db.commit()
        gate = reg.gate(rid, "transcribe", actor="operator-test")
        assert not gate["allowed"] and any("evidence_hash_mismatch" in x
                                           for x in gate["reasons"]), gate
        # review with wrong presented hash denied
        rid2, c2, s2, _ = make_resource(reg, "https://example.invalid/v22/auth-hash2")
        clear_third_party(reg, rid2)
        ids2 = grant_all(reg, rid2, c2, perms=["transcribe"], approve=False)
        m3 = denied(lambda: reg.review_authorization(
            ids2["transcribe"], reviewer=REVIEWERS["authorization_reviewer"],
            basis="x", reviewed_evidence_sha256=H("wrong-reviewed")),
            "evidence_hash_mismatch")
        m4 = denied(lambda: reg.review_authorization(
            ids2["transcribe"], reviewer=REVIEWERS["authorization_reviewer"],
            basis="x", evidence_bytes=b"not the evidence file"),
            "evidence_hash_mismatch")
        return "subject/scope submission mismatch + tampered hash gate + review hash mismatch denied"
    check("20_authorization_subject_scope_hash_binding", t20)

    def t21():
        rid, creator, speaker, r = make_resource(
            reg, "https://example.invalid/v22/tp-none")
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        m1 = denied(lambda: reg.declare_third_party(
            rid, "none_confirmed", basis="checked", evidence_ref="e",
            actor="operator-test"), "auditable check material")
        out = reg.declare_third_party(
            rid, "none_confirmed", basis="checked", evidence_ref="e",
            actor="operator-test", check_material_ref="evidence://test/tp-mat",
            check_material_sha256=H("tp-mat-21"),
            check_method="full_duration_frame_and_audio_check",
            check_scope="entire_resource_duration")
        assert out == "pending_review"
        gate = reg.gate(rid, "transcribe", actor="operator-test")
        assert not gate["allowed"] and any("pending_review" in x for x in gate["reasons"])
        m2 = denied(lambda: reg.review_third_party(rid, reviewer="nobody", basis="x"),
                    "reviewer_lacks_authority")
        m3 = denied(lambda: reg.review_third_party(
            rid, reviewer=REVIEWERS["third_party_reviewer"], basis="x",
            check_material_bytes=b"wrong material"), "hash_mismatch")
        assert reg.review_third_party(
            rid, reviewer=REVIEWERS["third_party_reviewer"],
            basis="material checked (test)",
            check_material_bytes=B("tp-mat-21")) == "none_confirmed"
        assert reg.gate(rid, "transcribe", actor="operator-test")["allowed"]
        return "bare string rejected; pending claim blocks gate; hash mismatch denied; approved clears"
    check("21_third_party_none_confirmed_requires_reviewable_material", t21)

    def t22():
        rid, creator, speaker, r = make_resource(
            reg, "https://example.invalid/v22/evidence-replace")
        clear_third_party(reg, rid)
        grant_all(reg, rid, creator); grant_all(reg, rid, speaker)
        job = reg.create_job(rid, "transcribe", actor="operator-test")
        gate = reg.gate(rid, "transcribe", actor="operator-test")
        token = reg._issue_token(gate, "transcribe", "operator-test")
        # replace speaker transcribe evidence (new submission, pending)
        reg.grant(rid, speaker, "transcribe", scope="transcribe:new-scope",
                  evidence_ref="evidence://test/replaced",
                  evidence_file_sha256=H("replaced-evidence"),
                  valid_from="2026-01-01", valid_to="2099-12-31",
                  revoke_condition="written revocation", actor="operator-test")
        m1 = denied(lambda: reg._process_operation(token, rid, "transcribe",
                                                   "operator-test"))
        assert "invalidated" in m1 or "authorization_changed" in m1, m1
        m2 = denied(lambda: reg.run_job(job, actor="operator-test"))
        gate2 = reg.gate(rid, "transcribe", actor="operator-test")
        assert not gate2["allowed"] and any("evidence_pending_review" in x
                                            for x in gate2["reasons"])
        hist = reg.authorization_history(rid)
        assert len(hist) >= 20
        return f"old token denied ({m1}); old job denied; replaced evidence pending; history kept"
    check("22_evidence_replacement_invalidates_token_and_job", t22)

    def t23():
        x = fully_ready(reg, "https://example.invalid/v22/source-invalidate", seed=23)
        assert reg.transition(x["rid"], "D_trainable", actor="operator-test") == "D_trainable"
        reg.invalidate_source_evidence(x["source"]["source_evidence_id"],
                                       reviewer=REVIEWERS["source_reviewer"],
                                       basis="evidence withdrawn (test)")
        row = reg._resource(x["rid"])
        assert row["data_class"] == "unknown" and row["data_class_status"] == "pending_review"
        msg = denied(lambda: reg.export_training_set([x["rid"]], actor="operator-test"))
        hist = reg.data_class_history(x["rid"])
        assert any(h["old_class"] == "real" and h["new_class"] == "unknown" for h in hist)
        return f"real downgraded to unknown, export blocked: {msg[:120]}"
    check("23_source_invalidation_downgrades_real_and_blocks_export", t23)

    def t24():
        # direct DB manipulation cannot create real
        r = reg.register_resource("https://example.invalid/v22/db-real", "douyin",
                                  title="db", actor="operator-test", is_test_fixture=True)
        try:
            reg.db.execute("UPDATE resource SET data_class='real' WHERE id=?", (r["id"],))
            reg.db.commit()
            raise AssertionError("direct real UPDATE succeeded")
        except sqlite3.IntegrityError as e:
            reg.db.rollback()
            assert "source evidence" in str(e)
        return "sqlite trigger blocks direct data_class=real"
    check("24_direct_db_real_class_update_blocked", t24)

    def t25():
        # no bootstrap admin -> nobody can approve; non-admin cannot grant roles
        bare = Registry()
        m1 = denied(lambda: bare.grant_reviewer_role(
            "self", "authorization_reviewer", granted_by="self", basis="b",
            evidence_ref="e", evidence_sha256=H("self")), "requires_admin")
        m2 = denied(lambda: reg.grant_reviewer_role(
            "x", "qc_reviewer", granted_by="operator-test", basis="b",
            evidence_ref="e", evidence_sha256=H("x")), "requires_admin")
        return f"{m1} | {m2}"
    check("25_reviewer_roles_cannot_be_self_granted", t25)

    def t26():
        # migration from V2.1-revision DB: real downgraded, evidence pending
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "v21r_old", pathlib.Path(__file__).parent.parent.parent
            / "resource_registry_v21r.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        src = os.path.join(TD, "v21r.db"); dst = os.path.join(TD, "v23-migrated.db")
        old = mod.Registry(src)
        r = old.register_resource("https://example.invalid/migrate-v22", "douyin",
                                  title="迁移", data_class="real")
        c = old.add_holder(r["id"], "creator", "creatorA")
        old.grant(r["id"], c, "transcribe", scope="transcribe:s", evidence_ref="e",
                  valid_from="2026-01-01", valid_to="2099-12-31", revoke_condition="r")
        old.db.close()
        out = migrate_v21r_db(src, dst, bootstrap_admins=["admin-test"])
        new = Registry(dst, bootstrap_admins=["admin-test"])
        row = new.db.execute("SELECT state,third_party_status,data_class,"
                             "claimed_data_class,data_class_status FROM resource").fetchone()
        auth = new.db.execute("SELECT status,evidence_status FROM authorization").fetchone()
        assert row["state"] == "A_discovered" and row["data_class"] == "unknown"
        assert row["claimed_data_class"] == "real"
        assert row["data_class_status"] == "pending_review"
        assert auth["evidence_status"] == "pending_review"
        return f"migrated={out['migrated']} real->unknown/pending evidence pending"
    check("26_migration_from_v21r_conservative", t26)

    def t27():
        # revoke cascade still works in V2.2
        x = fully_ready(reg, "https://example.invalid/v22/revoke", seed=27)
        reg.transition(x["rid"], "D_trainable", actor="operator-test")
        ds = reg.export_training_set([x["rid"]], actor="operator-test",
                                     version_label="test-fixture-revoke-ds")
        reg.register_model_training(ds["dataset_id"], "test-fixture-revoke-model",
                                    actor="operator-test", deployed=True)
        report = reg.revoke(x["rid"], x["speaker"], "ai_training",
                            actor="operator-test", reason="withdrawn (test)")
        row = reg._resource(x["rid"])
        assert row["state"] == "A_discovered" and row["frozen"] == 1
        assert report["model_impact"] and report["cleanup_records"]
        denied(lambda: reg.transcribe(x["rid"], actor="operator-test"), "frozen")
        return f"cascade derived={len(report['derived_artifacts_marked'])} cleanup={len(report['cleanup_records'])}"
    check("27_revoke_cascade_still_enforced", t27)

    def t28():
        p = production_stats()
        assert p["production_discovered"] == p["production_authorized"] == \
            p["production_verified"] == p["production_trainable"] == \
            p["production_real_corpus"] == p["production_real_dialect_points"] == 0
        assert p["registry_schema_version"] == "v23-revision-1"
        return "production all zero, schema v23-revision-1 standalone"
    check("28_production_stats_zero", t28)

    out = {"suite": "v22_revision_regression",
           "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS,
           "production_stats": production_stats(),
           "note": "all fixtures test-constructed and labelled; real data = 0"}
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
    sys.exit(1 if result["failed"] or result["blocked"] else 0)
