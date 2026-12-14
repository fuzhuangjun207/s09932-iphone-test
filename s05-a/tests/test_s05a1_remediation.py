#!/usr/bin/env python3
"""S05-A.1 independent-review remediation tests.

Covers: (1) authorization evidence binding, (2) split speaker
permissions + voice purposes, (3) metadata vs speech cross-validation,
(4) confirmed independent-source statistics, (5) per-use licenses.
All resources/evidence/audio-text are hand-constructed fixtures in
isolated temp DBs, labelled synthetic where applicable; production
real data remains 0.  No platform content is downloaded."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery import evaluate_license
from discovery.registry import SPEAKER_D_SCOPES, VOICE_PURPOSE_SCOPES

CREATOR_SCOPES = ["browse", "download_save", "audio_extraction",
                  "transcription", "manual_annotation", "ai_training",
                  "commercial_use", "public_display", "redistribution"]
_counter = [0]


def uniq(prefix):
    _counter[0] += 1
    return f"{prefix}-{_counter[0]}"


def approved_ev(reg, rid, grantor_type, scopes, label=None,
                submitter="registrar", reviewer="reviewer1"):
    label = label or f"{grantor_type}-fixture"
    ev = reg.submit_evidence(
        rid, f"auth_{grantor_type}", submitter,
        data=f"fixture-{uniq('ev')}".encode(), grantor_type=grantor_type,
        grantor_label=label, covered_scopes=scopes)
    reg.review_evidence(ev["id"], reviewer, "approved")
    return ev["id"]


def make_resource(reg, **kw):
    kw.setdefault("channel_id", "authorized_personal")
    kw.setdefault("data_origin", "synthetic_fixture")
    return reg.register_resource(
        url=f"https://example.org/s05a1/{uniq('r')}",
        title=kw.pop("title", uniq("标题")), **kw)["id"]


def authorize(reg, rid, grantor_type, scopes, label=None,
              status="granted"):
    label = label or f"{grantor_type}-fixture"
    ev = approved_ev(reg, rid, grantor_type, scopes, label)
    return reg.record_authorization(
        rid, grantor_type, label, scopes, "registrar", evidence_id=ev,
        status=status)


def build_to_c(reg, speaker_scopes):
    """Fixture resource advanced A->B->C with given speaker scopes."""
    rid = make_resource(reg, candidate_province="江西省",
                        candidate_dialect_point="南昌候选点",
                        file_bytes=b"fixture-audio",
                        legal_acquisition_basis="fixture_auth")
    authorize(reg, rid, "creator", CREATOR_SCOPES)
    # personal_info_processing is required to enter B at all.
    authorize(reg, rid, "speaker", speaker_scopes)
    authorize(reg, rid, "third_party", [], status="not_applicable")
    assert reg.transition_gate(rid, "B", "registrar") == "B"
    reg.confirm_region(rid, "reviewer1", "江西省", city="南昌市",
                       dialect_point="南昌候选点")
    reg.mark_authenticity(rid, "reviewer1", "synthetic_fixture")
    reg.record_review(rid, "speaker", "reviewer1", "approved")
    reg.record_review(rid, "speech_content", "reviewer1", "approved")
    assert reg.transition_gate(rid, "C", "registrar") == "C"
    reg.record_review(rid, "data_quality", "reviewer1", "approved")
    return rid


def main():
    reg = file_registry("s05a1")

    # ---- 1. evidence binding ----
    def t01():
        rid = make_resource(reg)
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id="ev-does-not-exist"),
            "authorization_evidence_not_found")
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=None), "authorization_evidence_missing")
        return "nonexistent/missing evidence rejected"
    check("01_evidence_nonexistent_or_missing_rejected", t01)

    def t02():
        rid_a, rid_b = make_resource(reg), make_resource(reg)
        ev = approved_ev(reg, rid_a, "creator", ["browse"])
        expect_raises(lambda: reg.record_authorization(
            rid_b, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=ev), "belongs_to_other_resource")
        return "other resource's evidence rejected"
    check("02_evidence_other_resource_rejected", t02)

    def t03():
        rid = make_resource(reg)
        ev_creator = approved_ev(reg, rid, "creator",
                                 ["personal_info_processing"])
        expect_raises(lambda: reg.record_authorization(
            rid, "speaker", "speaker-fixture",
            ["personal_info_processing"], "registrar",
            evidence_id=ev_creator), "grantor_type_mismatch")
        ev_third = approved_ev(reg, rid, "third_party", ["browse"])
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=ev_third), "grantor_type_mismatch")
        ev_speaker = approved_ev(reg, rid, "speaker", ["browse"])
        expect_raises(lambda: reg.record_authorization(
            rid, "third_party", "third_party-fixture", ["browse"],
            "registrar", evidence_id=ev_speaker), "grantor_type_mismatch")
        return "creator!=speaker, third-party!=creator impersonation rejected"
    check("03_evidence_grantor_impersonation_rejected", t03)

    def t04():
        rid = make_resource(reg)
        # Unrelated evidence (license text) cannot support authorization.
        ev = reg.submit_evidence(rid, "license_text", "registrar",
                                 data=b"fixture license")
        reg.review_evidence(ev["id"], "reviewer1", "approved")
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=ev["id"]), "unrelated_or_undeclared")
        # Same evidence cannot be bound twice / impersonate two holders.
        ev2 = approved_ev(reg, rid, "creator", ["browse"])
        reg.record_authorization(rid, "creator", "creator-fixture",
                                 ["browse"], "registrar", evidence_id=ev2)
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=ev2), "already_bound")
        expect_raises(lambda: reg.record_authorization(
            rid, "speaker", "speaker-fixture", ["browse"], "registrar",
            evidence_id=ev2), "already_bound")
        return "unrelated + repeated evidence binding rejected"
    check("04_evidence_unrelated_and_repeated_binding_rejected", t04)

    def t05():
        rid = make_resource(reg)
        ev = approved_ev(reg, rid, "speaker", ["personal_info_processing"])
        expect_raises(lambda: reg.record_authorization(
            rid, "speaker", "speaker-fixture",
            ["personal_info_processing", "ai_training"], "registrar",
            evidence_id=ev), "scope_not_covered:ai_training")
        # Label mismatch also rejected.
        ev2 = approved_ev(reg, rid, "speaker", ["browse"],
                          label="speaker-A")
        expect_raises(lambda: reg.record_authorization(
            rid, "speaker", "speaker-B", ["browse"], "registrar",
            evidence_id=ev2), "grantor_label_mismatch")
        return "evidence scope coverage + label checked"
    check("05_evidence_scope_not_covered_rejected", t05)

    def t06():
        rid = make_resource(reg)
        # Pending (unreviewed) evidence cannot bind.
        ev = reg.submit_evidence(
            rid, "auth_creator", "registrar", data=b"pending-fixture",
            grantor_type="creator", grantor_label="creator-fixture",
            covered_scopes=["browse"])
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "registrar",
            evidence_id=ev["id"]), "not_independently_approved")
        # Reviewer == recorder is not independent.
        ev2 = approved_ev(reg, rid, "creator", ["browse"],
                          submitter="alice", reviewer="bob")
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["browse"], "bob",
            evidence_id=ev2), "reviewer_not_independent")
        return "pending evidence + non-independent reviewer rejected"
    check("06_evidence_pending_or_nonindependent_rejected", t06)

    def t07():
        # Legacy/directly-inserted authorization rows without valid
        # binding cannot enter B (gate re-validates).
        rid = make_resource(reg)
        for gt, scopes in (("creator", '["browse"]'),
                           ("speaker", '["personal_info_processing"]'),
                           ("third_party", '[]')):
            reg.conn.execute(
                "INSERT INTO authorizations VALUES (?,?,?,?,?,?,?,?,?,"
                "?,?,?,?,?)",
                (uniq("auth"), rid, gt, f"{gt}-fixture", scopes,
                 "granted" if gt != "third_party" else "not_applicable",
                 None, None, "", "ev-bogus", "registrar",
                 "2026-01-01T00:00:00Z", None, None))
        reg.conn.commit()
        reasons = reg.gate_blockers(rid, "B")
        assert any("evidence_binding_invalid" in r for r in reasons), reasons
        expect_raises(lambda: reg.transition_gate(rid, "B", "registrar"),
                      "evidence_binding_invalid")
        assert reg.get_resource(rid)["gate_state"] == "A"
        return "missing/bogus evidence cannot enter B"
    check("07_gate_B_revalidates_binding_legacy_rows_blocked", t07)

    # ---- 2. speaker split permissions ----
    def t08():
        # Each missing speaker scope separately blocks D.
        for missing in SPEAKER_D_SCOPES:
            if missing == "personal_info_processing":
                continue  # cannot even enter B; covered in t09
            scopes = [s for s in SPEAKER_D_SCOPES if s != missing]
            rid = build_to_c(reg, scopes)
            reasons = reg.gate_blockers(rid, "D")
            assert any(f"speaker_{missing}_not_authorized" in r
                       for r in reasons), (missing, reasons)
            expect_raises(
                lambda rid=rid: reg.transition_gate(rid, "D", "registrar"),
                f"speaker_{missing}_not_authorized")
        rid = build_to_c(reg, list(SPEAKER_D_SCOPES))
        assert reg.transition_gate(rid, "D", "registrar") == "D"
        return "each speaker scope separately required for D"
    check("08_speaker_each_missing_scope_blocks_D", t08)

    def t09():
        # Personal-information consent != voice AI-training consent;
        # creator ai_training does not substitute.
        rid = build_to_c(reg, ["personal_info_processing"])
        status = reg.speaker_scope_status(rid)
        assert status["personal_info_processing"] is True
        assert status["ai_training"] is False
        reasons = reg.gate_blockers(rid, "D")
        assert any("speaker_ai_training_not_authorized" in r
                   for r in reasons), reasons
        expect_raises(lambda: reg.assert_speaker_scope_allowed(
            rid, "ai_training"), "speaker_ai_training_not_authorized")
        # Without personal-info consent, B itself is blocked even if
        # creator granted everything.
        rid2 = make_resource(reg)
        authorize(reg, rid2, "creator",
                  CREATOR_SCOPES + ["personal_info_processing"])
        authorize(reg, rid2, "third_party", [], status="not_applicable")
        reasons2 = reg.gate_blockers(rid2, "B")
        assert any("speaker_personal_info_consent_missing" in r
                   for r in reasons2), reasons2
        return "personal-info != voice training; creator != speaker"
    check("09_personal_info_not_voice_training_consent", t09)

    def t10():
        rid = build_to_c(reg, list(SPEAKER_D_SCOPES))
        # ai_training does not imply voice purposes.
        for purpose in VOICE_PURPOSE_SCOPES:
            expect_raises(lambda p=purpose:
                          reg.assert_voice_purpose_allowed(rid, p),
                          "purpose_not_authorized")
        # Creator cannot grant voice purposes for the speaker.
        ev = approved_ev(reg, rid, "creator", ["voice_cloning"])
        expect_raises(lambda: reg.record_authorization(
            rid, "creator", "creator-fixture", ["voice_cloning"],
            "registrar", evidence_id=ev), "voice_purpose_authorization_speaker_only")
        # Speaker grants voice_cloning only: other purposes still denied.
        authorize(reg, rid, "speaker", ["voice_cloning"])
        assert reg.assert_voice_purpose_allowed(rid, "voice_cloning")
        expect_raises(lambda: reg.assert_voice_purpose_allowed(
            rid, "synthetic_voice_timbre"), "purpose_not_authorized")
        expect_raises(lambda: reg.assert_voice_purpose_allowed(
            rid, "external_voice_generation"), "purpose_not_authorized")
        return "voice cloning/synthetic timbre/external generation separate"
    check("10_voice_purposes_separate_speaker_only", t10)

    # ---- 4. independent sources ----
    def prod_resource(reg2, title, creator="unknown", channel="douyin",
                      **kw):
        return reg2.register_resource(
            url=f"https://example.org/s05a1/{uniq('p')}", channel_id=channel,
            title=title, creator_name=creator, **kw)["id"]

    def t11():
        reg2 = file_registry("s05a1-sources")
        a = prod_resource(reg2, "未知甲", channel="douyin")
        b = prod_resource(reg2, "未知乙", channel="bilibili")
        xv = reg2.create_cross_validation([a, b], "dialect_point",
                                          "候选点", "registrar")
        assert xv["independent_source_count"] == 0, xv
        assert xv["source_analysis"]["pair_relationship_counts"][
            "unknown_identity"] == 1
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "unknown_identity_not_counted")
        s = reg2.stats()
        assert s["independent_source_count"] == 0
        assert s["independent_source_analysis"][
            "unknown_identity_group_count"] == 2
        return "unknown identity not a confirmed independent source"
    check("11_unknown_identity_not_independent_source", t11)

    def t12():
        reg2 = file_registry("s05a1-same-creator")
        a = prod_resource(reg2, "同名甲作品", creator="同名创作者",
                          channel="douyin")
        b = prod_resource(reg2, "同名乙作品", creator="同名创作者",
                          channel="bilibili")
        xv = reg2.create_cross_validation([a, b], "content", "x",
                                          "registrar")
        assert xv["source_analysis"]["pair_relationship_counts"][
            "same_creator"] == 1
        # S05-A.2: claimed same-name = 1 claimed group, 0 confirmed.
        assert xv["independent_source_count"] == 0, xv
        assert xv["source_analysis"]["claimed_identity_group_count"] == 1
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "cannot_confirm_as_multi_source")
        return "same-name claimed creator = 1 claimed group, 0 confirmed"
    check("12_same_name_creator_not_two_sources", t12)

    def t13():
        reg2 = file_registry("s05a1-same-speaker")
        a = prod_resource(reg2, "说话人甲篇", creator="创作者甲",
                          channel="douyin")
        b = prod_resource(reg2, "说话人乙篇", creator="创作者乙",
                          channel="bilibili")
        reg2.add_speaker(a, speaker_label="同一说话人",
                         speaker_region="江西省")
        reg2.add_speaker(b, speaker_label="同一说话人",
                         speaker_region="江西省")
        xv = reg2.create_cross_validation([a, b], "speaker", "同一说话人",
                                          "registrar")
        assert xv["source_analysis"]["pair_relationship_counts"][
            "same_speaker"] == 1
        # S05-A.2: claimed creators -> 0 confirmed sources.
        assert xv["independent_source_count"] == 0, xv
        return "same speaker claimed = 1 group, 0 confirmed"
    check("13_same_speaker_not_two_sources", t13)

    def t14():
        reg2 = file_registry("s05a1-repost")
        ids = []
        for ch, creator in (("douyin", "搬运甲"), ("bilibili", "搬运乙"),
                            ("kuaishou", "搬运丙")):
            ids.append(prod_resource(
                reg2, "同一搬运视频", creator=creator, channel=ch,
                original_source_ref="original-source-1"))
        xv = reg2.create_cross_validation(ids, "content", "同一搬运视频",
                                          "registrar")
        # S05-A.2: claimed reposters -> 1 group, 0 confirmed.
        assert xv["independent_source_count"] == 0, xv
        assert xv["source_analysis"]["group_count"] == 1
        counts = xv["source_analysis"]["pair_relationship_counts"]
        assert counts["confirmed_same"] == 3, counts
        # Distinct claimed creators are NOT confirmed distinct.
        c = prod_resource(reg2, "独立作品甲", creator="独立甲",
                          channel="local_broadcast_tv")
        d = prod_resource(reg2, "独立作品乙", creator="独立乙",
                          channel="universities_research")
        xv2 = reg2.create_cross_validation([c, d], "dialect_point", "点",
                                           "registrar")
        assert xv2["source_analysis"]["pair_relationship_counts"][
            "unknown_identity"] == 1
        assert xv2["independent_source_count"] == 0
        # After bound identity-evidence confirmation: distinct = 2.
        for rid in (c, d):
            ev = reg2.submit_evidence(rid, "creator_identity",
                "registrar", data=f"identity-{rid}".encode())
            reg2.review_evidence(ev["id"], "reviewer1", "approved")
            reg2.confirm_creator_identity(rid, ev["id"], "reviewer2")
        xv3 = reg2.create_cross_validation([c, d], "dialect_point", "点",
                                           "registrar")
        assert xv3["source_analysis"]["pair_relationship_counts"][
            "confirmed_distinct"] == 1
        assert xv3["independent_source_count"] == 2
        return "repost claimed=0 confirmed; claimed distinct!=confirmed"
    check("14_repost_one_original_and_confirmed_distinct", t14)

    # ---- 3. metadata vs speech cross-validation ----
    def two_sources(reg2, origin_a="origin-a", origin_b="origin-b"):
        # S05-A.2: register claimed, then confirm identity with a
        # real bound identity-evidence record (string basis alone
        # no longer confirms).
        a = prod_resource(reg2, uniq("来源甲"), creator="来源甲台",
                          channel="local_broadcast_tv",
                          candidate_province="江西省",
                          candidate_dialect_point="吉安候选点",
                          original_source_ref=origin_a,
                          identity_basis="fixture identity basis note")
        b = prod_resource(reg2, uniq("来源乙"), creator="来源乙大学",
                          channel="universities_research",
                          candidate_province="江西省",
                          candidate_dialect_point="吉安候选点",
                          original_source_ref=origin_b,
                          identity_basis="fixture identity basis note")
        for rid in (a, b):
            ev = reg2.submit_evidence(rid, "creator_identity",
                "registrar", data=f"identity-{rid}".encode(),
                source_url="https://example.org/identity-fixture",
                content_version="fixture-v1")
            reg2.review_evidence(ev["id"], "reviewer1", "approved")
            reg2.confirm_creator_identity(rid, ev["id"], "reviewer2",
                                          "fixture identity basis")
        return a, b

    def t15():
        reg2 = file_registry("s05a1-meta")
        a, b = two_sources(reg2)
        xv = reg2.create_cross_validation([a, b], "dialect_point",
                                          "吉安候选点", "registrar")
        assert xv["metadata_consistency"]["status"] == "consistent"
        assert xv["speech_consistency"]["status"].startswith(
            "not_assessed")
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        out = reg2.review_cross_validation(xv["id"], "reviewer1",
                                           "confirm_consistent")
        assert out["conclusion"] == "metadata_consistent", out
        assert out["verification_level"] == "metadata_consistent"
        return "no speech evidence -> metadata_consistent only"
    check("15_metadata_only_cannot_speech_verify", t15)

    def t16():
        reg2 = file_registry("s05a1-speech-fixture")
        a, b = two_sources(reg2)
        xv = reg2.create_cross_validation(
            [a, b], "dialect_point", "吉安候选点", "registrar",
            items=[{"resource_id": a, "original_source_ref": "origin-a",
                    "independence_basis": "fixture basis A"},
                   {"resource_id": b, "original_source_ref": "origin-b",
                    "independence_basis": "fixture basis B"}])
        # Hand-constructed test text/audio features, labelled fixture.
        c1 = reg2.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="人工构造测试转写文本甲", right="人工构造测试转写文本甲",
            evidence_source="synthetic fixture text",
            data_origin="synthetic_fixture")
        assert c1["result"]["similarity"] == 1.0
        assert c1["confidence"] == 1.0 and c1["result"]["method"]
        c2 = reg2.add_speech_comparison(
            xv["id"], "lexical", a, b, "registrar",
            left={"吃饭": "恰饭", "回家": "回屋"},
            right={"吃饭": "恰饭", "回家": "回屋"},
            evidence_source="synthetic fixture lexicon",
            data_origin="synthetic_fixture")
        assert c2["result"]["similarity"] == 1.0
        c3 = reg2.add_speech_comparison(
            xv["id"], "phonetic_annotation", a, b, "registrar",
            left=[{"initial": "tɕ", "final": "ia", "tone": "55"}],
            right=[{"声母": "tɕ", "韵母": "ia", "声调": "55"}],
            evidence_source="synthetic fixture annotation",
            data_origin="synthetic_fixture")
        assert c3["result"]["per_dimension"]["tone"]["agreement"] == 1.0
        c4 = reg2.add_speech_comparison(
            xv["id"], "audio_feature", a, b, "registrar",
            left=[1.0, 0.0], right=[1.0, 0.0],
            evidence_source="synthetic fixture feature vector",
            data_origin="synthetic_fixture")
        assert c4["result"]["method"] == "audio-feature-cosine/v1"
        got = reg2.get_cross_validation(xv["id"])
        assert got["speech_consistency"]["status"] == \
            "synthetic_fixture_only_not_real_speech_evidence"
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        out = reg2.review_cross_validation(xv["id"], "reviewer1",
                                           "confirm_consistent")
        assert out["conclusion"] == "metadata_consistent"
        return "fixture speech comparisons labelled, not real evidence"
    check("16_synthetic_speech_fixture_not_real_evidence", t16)

    def t17():
        # Mechanism simulation in an isolated test DB: production-
        # candidate resources + approved evidence + real-format
        # speech comparison + independent review.  This does not
        # create production data (production_stats stays 0).
        reg2 = file_registry("s05a1-speech-real-mechanism")
        a, b = two_sources(reg2)
        xv = reg2.create_cross_validation(
            [a, b], "dialect_point", "吉安候选点", "registrar",
            items=[{"resource_id": a, "original_source_ref": "origin-a",
                    "independence_basis": "separate broadcaster archive"},
                   {"resource_id": b, "original_source_ref": "origin-b",
                    "independence_basis": "separate university survey"}])
        # S05-A.2: BOTH sides need their own approved transcript
        # evidence; A-side evidence alone no longer qualifies.
        ev_a = reg2.submit_evidence(a, "speech_transcript", "registrar",
                                  data=b"fixture transcript bytes A",
                                  source_url="https://example.org/a",
                                  content_version="v1")
        reg2.review_evidence(ev_a["id"], "reviewer1", "approved")
        ev_b = reg2.submit_evidence(b, "speech_transcript", "registrar",
                                  data=b"fixture transcript bytes B",
                                  source_url="https://example.org/b",
                                  content_version="v1")
        reg2.review_evidence(ev_b["id"], "reviewer1", "approved")
        comp = reg2.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言转写示例文本内容一致",
            right="吉安方言转写示例文本内容一致",
            evidence_a_ids=[ev_a["id"]], evidence_b_ids=[ev_b["id"]],
            original_source_a="origin-a", original_source_b="origin-b",
            independence_basis="separate archives, separate speakers",
            evidence_source="approved transcript evidence")
        assert comp["confidence"] >= 0.6
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "registrar", "confirm_speech_verified"),
            "self_review")
        out = reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified",
            "reviewed speech evidence")
        assert out["conclusion"] == "speech_verified", out
        assert out["confidence"] >= 0.6 and out["evidence_sources"]
        return "speech_verified mechanism with evidence+confidence+review"
    check("17_speech_verified_mechanism_isolated_db", t17)

    def t18():
        reg2 = file_registry("s05a1-speech-blockers")
        a, b = two_sources(reg2)
        xv = reg2.create_cross_validation([a, b], "dialect_point",
                                          "吉安候选点", "registrar")
        # S05-A.2: no per-side evidence -> comparison rejected.
        expect_raises(lambda: reg2.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="完全不同的甲文本内容", right="毫无关系的乙文字",
            evidence_source="unapproved claim"),
            "speech_comparison_evidence_missing_for_resource_a")
        # Low similarity + no independence basis (both-side evidence
        # present): still cannot speech-verify.
        ev_ids = {}
        for rid in (a, b):
            ev = reg2.submit_evidence(rid, "speech_transcript",
                "registrar", data=f"transcript-{rid}".encode())
            reg2.review_evidence(ev["id"], "reviewer1", "approved")
            ev_ids[rid] = ev["id"]
        reg2.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="完全不同的甲文本内容", right="毫无关系的乙文字",
            evidence_a_ids=[ev_ids[a]], evidence_b_ids=[ev_ids[b]],
            evidence_source="approved but low similarity")
        expect_raises(lambda: reg2.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        # Comparison bound to a resource outside the xval is rejected.
        c = prod_resource(reg2, "外部资源", creator="外部")
        expect_raises(lambda: reg2.add_speech_comparison(
            xv["id"], "transcript", a, c, "registrar",
            left="x", right="x"), "not_in_cross_validation")
        return "weak/unbound speech evidence cannot verify dialect"
    check("18_weak_speech_evidence_blocked", t18)

    # ---- 5. per-use licenses ----
    def t19():
        nd = evaluate_license("CC-BY-ND-4.0")
        p = nd["permissions"]
        assert p["download_save"] and p["redistribution"]
        assert p["commercial_use"]
        assert not p["transcription"] and not p["manual_annotation"]
        assert not p["ai_training"] and not p["audio_extraction"]
        assert nd["manual_review_required"]
        assert "cc_nd_no_derivatives_condition" in \
            nd["manual_review_reasons"]
        nc = evaluate_license("CC-BY-NC-SA-4.0")
        assert nc["permissions"]["ai_training"]
        assert not nc["permissions"]["commercial_use"]
        assert nc["manual_review_required"]
        sa = evaluate_license("CC-BY-SA-4.0")
        assert sa["manual_review_required"] and \
            sa["permissions"]["commercial_use"]
        custom = evaluate_license("MyCustomTerms-1.0")
        assert custom["license"] == "custom"
        assert not any(custom["permissions"].values())
        assert custom["manual_review_required"]
        mit = evaluate_license("MIT")
        assert all(mit["permissions"].values())
        assert not mit["manual_review_required"]
        assert mit["license_proves_uploader_authority_over_speakers"] \
            is False
        # Speaker-only uses are never granted by a license.
        for use in ("personal_info_processing", "voice_cloning"):
            assert evaluate_license("MIT", use)[
                "intended_use_allowed"] is False
        third = evaluate_license("MIT",
                                 contains_third_party_voice=True)
        assert third["manual_review_required"]
        assert "contains_third_party_voice" in \
            third["manual_review_reasons"]
        return "per-use license matrix ND/NC/SA/custom/third-party"
    check("19_license_per_use_matrix", t19)

    def license_resource(reg2, lic, **kw):
        rid = make_resource(reg2, channel_id="github")
        chk = reg2.submit_license_check(
            rid, "fixture/repo", lic, "registrar",
            license_bytes=f"LICENSE {lic} fixture".encode(), **kw)
        reg2.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        return rid, chk

    def t20():
        reg2 = file_registry("s05a1-license-nd")
        rid, chk = license_resource(reg2, "CC-BY-ND-4.0")
        expect_raises(lambda: reg2.review_license_check(
            chk["id"], "reviewer1", "approved"),
            "manual_review_conditions_must_be_acknowledged")
        reg2.review_license_check(chk["id"], "reviewer1", "approved",
                                  conditions_acknowledged=True)
        # Verbatim download/save allowed; transcription/training not.
        dl = reg2.register_download_record(
            rid, file_bytes=b"nd-fixture", download_basis="ND verbatim",
            recorded_by="registrar", intended_use="download_save")
        assert dl["file_size_bytes"] == len(b"nd-fixture")
        expect_raises(lambda: reg2.register_download_record(
            rid, file_bytes=b"x", download_basis="nd",
            recorded_by="registrar", intended_use="transcription"),
            "license_forbids_transcription")
        expect_raises(lambda: reg2.register_download_record(
            rid, file_bytes=b"x", download_basis="nd",
            recorded_by="registrar", intended_use="ai_training"),
            "license_forbids_ai_training")
        expect_raises(lambda: reg2.assert_use_allowed(rid, "transcription"),
                      "not_authorized")
        return "ND download != transcription/annotation/training"
    check("20_nd_license_per_use_enforced", t20)

    def t21():
        reg2 = file_registry("s05a1-license-third-party")
        rid, chk = license_resource(reg2, "MIT",
                                    contains_third_party_voice=True)
        assert chk["manual_review_required"]
        reg2.review_license_check(chk["id"], "reviewer1", "approved",
                                  conditions_acknowledged=True)
        # MIT + third-party voice: license does not prove speaker
        # authority, so training use is blocked without speaker auth.
        expect_raises(lambda: reg2.register_download_record(
            rid, file_bytes=b"x", download_basis="mit",
            recorded_by="registrar", intended_use="ai_training"),
            "third_party_voice_speaker_ai_training_not_authorized")
        expect_raises(lambda: reg2.assert_use_allowed(rid, "ai_training"),
                      "speaker_ai_training_not_authorized")
        authorize(reg2, rid, "speaker", ["ai_training"])
        assert reg2.assert_use_allowed(rid, "ai_training")
        dl = reg2.register_download_record(
            rid, file_bytes=b"mit-fixture", download_basis="MIT+speaker",
            recorded_by="registrar", intended_use="ai_training")
        assert dl["license_snapshot_sha256"]
        return "license never substitutes speaker voice authorization"
    check("21_third_party_voice_license_not_speaker_authority", t21)

    def t22():
        from discovery import production_stats
        s = production_stats()
        for k in ("candidate_resource_links", "authorized_resources",
                  "verified_real_dialect_resources", "trainable_data",
                  "real_dialect_points", "independent_source_count"):
            assert s[k] == 0, (k, s[k])
        assert s["independent_source_analysis"][
            "confirmed_independent_source_count"] == 0
        return "production real data still 0, fixtures excluded"
    check("22_production_stats_zero", t22)

    return finish("s05a1_remediation")


if __name__ == "__main__":
    sys.exit(main())
