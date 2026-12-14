#!/usr/bin/env python3
"""S05-A.2 independent-review remediation tests.

Covers: (1) claimed identity never counted as confirmed (only
effectively confirmed identity with bound identity evidence counts;
claimed+claimed / claimed+confirmed / unknown+claimed cannot be
confirmed_distinct; identity_basis string alone is not verification;
identity revocation recomputes/downgrades), (2) per-side speech
comparison evidence binding (A and B each need own approved matching
evidence; type mismatch / other-side / same-evidence / synthetic
evidence rejected; withdrawal downgrades), (3) reviewer-string
identity limitation (isolated test only, not production trusted
identity).  All fixtures hand-constructed in isolated temp DBs;
production real data remains 0.  No platform content downloaded."""
import pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery import REVIEWER_IDENTITY_LIMITATION, production_stats

_counter = [0]


def uniq(prefix):
    _counter[0] += 1
    return f"{prefix}-{_counter[0]}"


def resource(reg, creator="unknown", title=None, channel="douyin", **kw):
    kw.setdefault("candidate_province", "江西省")
    kw.setdefault("candidate_dialect_point", "吉安候选点")
    return reg.register_resource(
        url=f"https://example.org/s05a2/{uniq('r')}", channel_id=channel,
        title=title or uniq("标题"), creator_name=creator, **kw)["id"]


def approved_ev(reg, rid, kind, data=None, **kw):
    kw.setdefault("source_url", f"https://example.org/ev/{uniq('s')}")
    kw.setdefault("content_version", "fixture-v1")
    ev = reg.submit_evidence(rid, kind, "registrar",
                             data=data or f"ev-{uniq('b')}".encode(), **kw)
    reg.review_evidence(ev["id"], "reviewer1", "approved")
    return ev["id"]


def confirm_identity(reg, rid):
    ev = approved_ev(reg, rid, "creator_identity")
    reg.confirm_creator_identity(rid, ev, "reviewer2", "fixture basis")
    return ev


def two_confirmed(reg):
    a = resource(reg, "来源甲台", channel="local_broadcast_tv",
                 original_source_ref="origin-a")
    b = resource(reg, "来源乙大学", channel="universities_research",
                 original_source_ref="origin-b")
    confirm_identity(reg, a)
    confirm_identity(reg, b)
    xv = reg.create_cross_validation(
        [a, b], "dialect_point", "吉安候选点", "registrar",
        items=[{"resource_id": a, "original_source_ref": "origin-a",
                "independence_basis": "separate broadcaster archive"},
               {"resource_id": b, "original_source_ref": "origin-b",
                "independence_basis": "separate university survey"}])
    return a, b, xv


def transcript_ev(reg, rid):
    return approved_ev(reg, rid, "speech_transcript")


def main():
    # ---- 1. claimed identity ----
    def t01():
        reg = file_registry("s05a2-claimed-claimed")
        a = resource(reg, "创作者甲", channel="douyin")
        b = resource(reg, "创作者乙", channel="bilibili")
        assert reg.effective_identity_status(reg.get_resource(a)) == "claimed"
        an = reg.independent_source_analysis(
            [reg.get_resource(a), reg.get_resource(b)])
        assert an["confirmed_independent_source_count"] == 0, an
        assert an["claimed_identity_group_count"] == 2
        assert an["pending_identity_verification_group_count"] == 2
        assert an["pair_relationship_counts"]["confirmed_distinct"] == 0
        assert an["pair_relationship_counts"]["unknown_identity"] == 1
        xv = reg.create_cross_validation([a, b], "dialect_point",
                                         "吉安候选点", "registrar")
        assert xv["independent_source_count"] == 0
        assert "claimed_identity_pending_verification" in xv["independence"]
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "claimed_identity_not_confirmed")
        assert reg.stats()["independent_source_count"] == 0
        return "two claimed creators != two confirmed independent sources"
    check("01_two_claimed_not_confirmed_independent", t01)

    def t02():
        reg = file_registry("s05a2-claimed-confirmed")
        a = resource(reg, "已核验甲台", channel="local_broadcast_tv")
        b = resource(reg, "自声明乙", channel="bilibili")
        confirm_identity(reg, a)
        an = reg.independent_source_analysis(
            [reg.get_resource(a), reg.get_resource(b)])
        # Only the confirmed side counts; pair is not distinct.
        assert an["confirmed_independent_source_count"] == 1, an
        assert an["claimed_identity_group_count"] == 1
        assert an["pair_relationship_counts"]["confirmed_distinct"] == 0
        assert an["pair_relationship_counts"]["unknown_identity"] == 1
        xv = reg.create_cross_validation([a, b], "dialect_point",
                                         "吉安候选点", "registrar")
        assert xv["independent_source_count"] == 1
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "cannot_confirm_as_multi_source")
        return "claimed+confirmed not auto-confirmed distinct"
    check("02_claimed_plus_confirmed_not_distinct", t02)

    def t03():
        reg = file_registry("s05a2-confirmed-confirmed")
        a, b, xv = two_confirmed(reg)
        an = reg.independent_source_analysis(
            [reg.get_resource(a), reg.get_resource(b)])
        assert an["confirmed_independent_source_count"] == 2, an
        assert an["pair_relationship_counts"]["confirmed_distinct"] == 1
        assert xv["independent_source_count"] == 2
        assert xv["independence"] == "independent_sources"
        out = reg.review_cross_validation(xv["id"], "reviewer1",
                                          "confirm_consistent")
        assert out["conclusion"] == "metadata_consistent"
        return "confirmed+confirmed with valid identity evidence allowed"
    check("03_confirmed_plus_confirmed_allowed", t03)

    def t04():
        reg = file_registry("s05a2-unknown-claimed")
        a = resource(reg, "unknown", channel="douyin")
        b = resource(reg, "自声明丙", channel="bilibili")
        an = reg.independent_source_analysis(
            [reg.get_resource(a), reg.get_resource(b)])
        assert an["confirmed_independent_source_count"] == 0, an
        assert an["unknown_identity_group_count"] == 1
        assert an["claimed_identity_group_count"] == 1
        assert an["pair_relationship_counts"]["unknown_identity"] == 1
        return "unknown+claimed not confirmed independent"
    check("04_unknown_plus_claimed_not_confirmed", t04)

    def t05():
        reg = file_registry("s05a2-basis-string")
        # Self-declared confirmed at registration is rejected even
        # with a basis string.
        expect_raises(lambda: resource(
            reg, "自称已核验", creator_identity_status="confirmed",
            identity_basis="trust me string"),
            "identity_basis_string_alone_is_not_verification")
        a = resource(reg, "待核验甲")
        b = resource(reg, "待核验乙", channel="bilibili")
        # Nonexistent / wrong-kind / other-resource / pending /
        # synthetic identity evidence all rejected.
        expect_raises(lambda: reg.confirm_creator_identity(
            a, "ev-nope", "reviewer2"), "identity_evidence_not_found")
        wrong = approved_ev(reg, a, "license_text")
        expect_raises(lambda: reg.confirm_creator_identity(
            a, wrong, "reviewer2"), "identity_evidence_kind_mismatch")
        other = approved_ev(reg, b, "creator_identity")
        expect_raises(lambda: reg.confirm_creator_identity(
            a, other, "reviewer2"), "belongs_to_other_resource")
        pending = reg.submit_evidence(a, "creator_identity", "registrar",
                                      data=b"pending-id")
        expect_raises(lambda: reg.confirm_creator_identity(
            a, pending["id"], "reviewer2"), "not_independently_approved")
        synth = approved_ev(reg, a, "creator_identity",
                            data_origin="synthetic_fixture")
        expect_raises(lambda: reg.confirm_creator_identity(
            a, synth, "reviewer2"), "synthetic_fixture_identity_evidence")
        # Non-independent identity reviewer rejected.
        good = approved_ev(reg, a, "creator_identity")
        expect_raises(lambda: reg.confirm_creator_identity(
            a, good, "registrar"), "identity_reviewer_not_independent")
        assert reg.effective_identity_status(reg.get_resource(a)) == "claimed"
        # Legacy/direct row: confirmed + string only -> claimed.
        reg.conn.execute(
            "UPDATE resources SET creator_identity_status='confirmed',"
            "identity_basis='legacy string only',identity_evidence_id=NULL "
            "WHERE id=?", (a,))
        reg.conn.commit()
        assert reg.effective_identity_status(reg.get_resource(a)) == "claimed"
        an = reg.independent_source_analysis([reg.get_resource(a)])
        assert an["confirmed_independent_source_count"] == 0
        assert an["claimed_identity_group_count"] == 1
        return "identity_basis string alone never verifies identity"
    check("05_identity_basis_string_alone_rejected", t05)

    def t06():
        reg = file_registry("s05a2-identity-revoke")
        a, b, xv = two_confirmed(reg)
        out = reg.review_cross_validation(xv["id"], "reviewer1",
                                          "confirm_consistent")
        assert out["conclusion"] == "metadata_consistent"
        assert reg.stats()["independent_source_count"] == 2
        # Revoke one identity review: stats + conclusion downgrade.
        reg.revoke_creator_identity(a, "reviewer9", "fixture revocation")
        assert reg.effective_identity_status(reg.get_resource(a)) == "claimed"
        assert reg.stats()["independent_source_count"] == 1
        got = reg.get_cross_validation(xv["id"])
        assert got["independent_source_count"] == 1, got
        assert got["conclusion"] == "unknown" and got["status"] == "pending_review"
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_consistent"),
            "claimed_identity_not_confirmed")
        # Revoking the identity *evidence* of the other side also
        # downgrades it to claimed.
        ev_b = reg.get_resource(b)["identity_evidence_id"]
        reg.revoke_evidence(ev_b, "reviewer9", "fixture evidence withdrawn")
        assert reg.effective_identity_status(reg.get_resource(b)) == "claimed"
        assert reg.stats()["independent_source_count"] == 0
        assert reg.stats()["independent_source_analysis"][
            "claimed_identity_group_count"] == 2
        return "identity/evidence revocation recomputes and downgrades"
    check("06_identity_revocation_downgrades_stats", t06)

    # ---- 2. per-side speech evidence binding ----
    def speech_setup(name):
        reg = file_registry(name)
        a, b, xv = two_confirmed(reg)
        return reg, a, b, xv

    def t07():
        reg, a, b, xv = speech_setup("s05a2-speech-a-only")
        ev_a = transcript_ev(reg, a)
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], independence_basis="separate"),
            "speech_comparison_evidence_missing_for_resource_b")
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        return "A has evidence, B none: rejected"
    check("07_speech_a_only_rejected", t07)

    def t08():
        reg, a, b, xv = speech_setup("s05a2-speech-b-only")
        ev_b = transcript_ev(reg, b)
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_b_ids=[ev_b], independence_basis="separate"),
            "speech_comparison_evidence_missing_for_resource_a")
        # Legacy flat evidence_ids with only B side also rejected.
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_ids=[ev_b], independence_basis="separate"),
            "speech_comparison_evidence_missing_for_resource_a")
        return "B has evidence, A none: rejected"
    check("08_speech_b_only_rejected", t08)

    def t09():
        reg, a, b, xv = speech_setup("s05a2-speech-none")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            independence_basis="separate"),
            "speech_comparison_evidence_missing_for_resource_a")
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        return "neither side has evidence: rejected"
    check("09_speech_neither_side_rejected", t09)

    def t10():
        reg, a, b, xv = speech_setup("s05a2-speech-both")
        ev_a, ev_b = transcript_ev(reg, a), transcript_ev(reg, b)
        comp = reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], evidence_b_ids=[ev_b],
            independence_basis="separate archives")
        assert comp["status"] == "pending_review"
        binding = comp["evidence_binding"]
        assert binding["comparison_method_version"] == \
            "transcript-similarity/v1"
        for side, rid, eid in (("resource_a", a, ev_a),
                               ("resource_b", b, ev_b)):
            snap = binding[side]["evidence"][0]
            assert snap["evidence_id"] == eid
            assert snap["resource_id"] == rid
            assert len(snap["sha256"]) == 64
            assert snap["source_url"] and snap["content_version"]
        stored = reg.speech_comparisons(xv["id"])[0]
        assert stored["evidence_a_ids"] == [ev_a]
        assert stored["evidence_b_ids"] == [ev_b]
        assert stored["method_version"] == "transcript-similarity/v1"
        out = reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified")
        assert out["conclusion"] == "speech_verified"
        src = out["evidence_sources"][0]
        assert src["evidence_a_ids"] == [ev_a]
        assert src["evidence_b_ids"] == [ev_b]
        assert src["evidence_binding"]["resource_b"]["evidence"]
        return "both sides own valid evidence: pending review, then verified"
    check("10_speech_both_sides_valid_pending_review", t10)

    def t11():
        reg, a, b, xv = speech_setup("s05a2-speech-cross")
        ev_a, ev_b = transcript_ev(reg, a), transcript_ev(reg, b)
        # A uses B's evidence.
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_b], evidence_b_ids=[ev_b],
            independence_basis="separate"),
            "belongs_to_other_resource_a")
        # Third resource's evidence cannot substitute either side.
        c = resource(reg, "第三方", channel="kuaishou")
        ev_c = transcript_ev(reg, c)
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], evidence_b_ids=[ev_c],
            independence_basis="separate"),
            "belongs_to_other_resource_b")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="x", right="x", evidence_ids=[ev_a, ev_c],
            independence_basis="separate"),
            "belongs_to_other_resource")
        return "other-side/third-resource evidence cannot substitute"
    check("11_speech_other_side_evidence_rejected", t11)

    def t12():
        reg, a, b, xv = speech_setup("s05a2-speech-same-ev")
        ev_a = transcript_ev(reg, a)
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], evidence_b_ids=[ev_a],
            independence_basis="separate"),
            "belongs_to_other_resource_b")
        return "same resource evidence for both sides rejected"
    check("12_speech_same_evidence_both_sides_rejected", t12)

    def t13():
        reg, a, b, xv = speech_setup("s05a2-speech-types")
        # Transcript comparison with phonetic evidence: mismatch.
        ph_a = approved_ev(reg, a, "phonetic_annotation")
        ph_b = approved_ev(reg, b, "phonetic_annotation")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ph_a], evidence_b_ids=[ph_b],
            independence_basis="separate"), "evidence_type_mismatch")
        # Phonetic (声母/韵母/声调) with transcript evidence: mismatch;
        # with annotation evidence both sides: allowed.
        tr_a, tr_b = transcript_ev(reg, a), transcript_ev(reg, b)
        ann = [{"initial": "tɕ", "final": "ia", "tone": "55"}]
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "phonetic_annotation", a, b, "registrar",
            left=ann, right=ann, evidence_a_ids=[tr_a],
            evidence_b_ids=[tr_b], independence_basis="separate"),
            "evidence_type_mismatch")
        comp = reg.add_speech_comparison(
            xv["id"], "phonetic_annotation", a, b, "registrar",
            left=ann, right=ann, evidence_a_ids=[ph_a],
            evidence_b_ids=[ph_b], independence_basis="separate")
        assert comp["status"] == "pending_review"
        # Lexical needs lexical evidence.
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "lexical", a, b, "registrar",
            left={"吃饭": "恰饭"}, right={"吃饭": "恰饭"},
            evidence_a_ids=[tr_a], evidence_b_ids=[tr_b],
            independence_basis="separate"), "evidence_type_mismatch")
        # Audio feature without extractor version: rejected; with
        # real-source extractor version on both sides: pending.
        af_a = approved_ev(reg, a, "audio_feature")
        af_b = approved_ev(reg, b, "audio_feature")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "audio_feature", a, b, "registrar",
            left=[1.0, 0.0], right=[1.0, 0.0],
            evidence_a_ids=[af_a], evidence_b_ids=[af_b],
            independence_basis="separate"),
            "audio_feature_extractor_version_missing")
        af_a2 = approved_ev(reg, a, "audio_feature",
                            extractor_version="fixture-extractor/v1")
        af_b2 = approved_ev(reg, b, "audio_feature",
                            extractor_version="fixture-extractor/v1")
        comp2 = reg.add_speech_comparison(
            xv["id"], "audio_feature", a, b, "registrar",
            left=[1.0, 0.0], right=[1.0, 0.0],
            evidence_a_ids=[af_a2], evidence_b_ids=[af_b2],
            independence_basis="separate")
        assert comp2["evidence_binding"]["resource_a"]["evidence"][0][
            "extractor_version"] == "fixture-extractor/v1"
        # Pending (unapproved) evidence on one side: rejected.
        pend = reg.submit_evidence(b, "speech_transcript", "registrar",
                                   data=b"pending-transcript")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[tr_a], evidence_b_ids=[pend["id"]],
            independence_basis="separate"), "evidence_not_approved")
        return "type matching incl phonetic/audio-feature extractor"
    check("13_speech_evidence_type_mismatch_rejected", t13)

    def t14():
        reg, a, b, xv = speech_setup("s05a2-speech-withdraw")
        ev_a, ev_b = transcript_ev(reg, a), transcript_ev(reg, b)
        comp = reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], evidence_b_ids=[ev_b],
            independence_basis="separate archives")
        out = reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified")
        assert out["conclusion"] == "speech_verified"
        # Withdraw B-side evidence: comparison invalidated,
        # conclusion downgraded, re-verification rejected.
        reg.revoke_evidence(ev_b, "reviewer9", "fixture withdrawn")
        stored = reg.speech_comparisons(xv["id"])[0]
        assert stored["id"] == comp["id"]
        assert stored["status"] == "invalidated", stored
        got = reg.get_cross_validation(xv["id"])
        assert got["conclusion"] == "unknown", got
        assert got["status"] == "pending_review"
        assert got["verification_level"] == "unverified"
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        return "evidence withdrawal invalidates + downgrades conclusion"
    check("14_speech_evidence_withdrawal_downgrades", t14)

    def t15():
        reg, a, b, xv = speech_setup("s05a2-speech-synthetic")
        ev_a = transcript_ev(reg, a)
        synth_b = approved_ev(reg, b, "speech_transcript",
                              data_origin="synthetic_fixture")
        expect_raises(lambda: reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="吉安方言文本一致", right="吉安方言文本一致",
            evidence_a_ids=[ev_a], evidence_b_ids=[synth_b],
            independence_basis="separate"),
            "synthetic_fixture_evidence_cannot_support_real")
        # Synthetic-fixture comparison is labelled and cannot verify.
        reg.add_speech_comparison(
            xv["id"], "transcript", a, b, "registrar",
            left="人工构造文本", right="人工构造文本",
            evidence_source="synthetic fixture",
            data_origin="synthetic_fixture")
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        return "synthetic evidence cannot impersonate real speech evidence"
    check("15_synthetic_evidence_not_real_speech", t15)

    def t16():
        # Legacy/direct one-sided comparison row cannot speech-verify
        # (blockers re-validate per-side binding).
        reg, a, b, xv = speech_setup("s05a2-speech-legacy")
        ev_a = transcript_ev(reg, a)
        import json as _json
        reg.conn.execute(
            "INSERT INTO speech_comparisons(id,cross_validation_id,"
            "comparison_type,resource_a_id,resource_b_id,"
            "original_source_a,original_source_b,independence_basis,"
            "evidence_ids,result,similarity,confidence,method,"
            "evidence_source,data_origin,submitted_by,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("spc-legacy", xv["id"], "transcript", a, b, "origin-a",
             "origin-b", "separate", _json.dumps([ev_a]),
             _json.dumps({"status": "compared", "confidence": 1.0}),
             1.0, 1.0, "transcript-similarity/v1", "legacy",
             "production_candidate", "registrar",
             "2026-01-01T00:00:00Z"))
        reg.conn.commit()
        expect_raises(lambda: reg.review_cross_validation(
            xv["id"], "reviewer1", "confirm_speech_verified"),
            "only_metadata_consistent_possible")
        return "legacy one-sided comparison cannot speech-verify"
    check("16_legacy_one_sided_comparison_blocked", t16)

    # ---- 3. reviewer identity limitation + production zero ----
    def t17():
        lim = REVIEWER_IDENTITY_LIMITATION
        assert lim["scope"] == "isolated_test_only"
        assert lim["production_grade_trusted_identity"] is False
        joined = " ".join(lim["production_requirements"]).lower()
        for needle in ("authenticated accounts", "role-based",
                       "independent review", "operation logs",
                       "account revocation", "permission audit"):
            assert needle in joined, needle
        reg = file_registry("s05a2-reviewer-limit")
        assert reg.stats()["reviewer_identity_limitation"] == lim
        doc = (pathlib.Path(__file__).parent.parent
               / "09_S05A2_REMEDIATION.md").read_text(encoding="utf-8")
        for needle in ("隔离测试", "不得宣传", "认证账号", "角色权限",
                       "独立审核", "操作日志", "账号撤销", "权限审计"):
            assert needle in doc, needle
        return "reviewer string = isolated test only, production reqs listed"
    check("17_reviewer_identity_limitation_marked", t17)

    def t18():
        s = production_stats()
        for k in ("candidate_resource_links", "authorized_resources",
                  "verified_real_dialect_resources", "trainable_data",
                  "real_dialect_points", "independent_source_count"):
            assert s[k] == 0, (k, s[k])
        assert s["independent_source_analysis"][
            "confirmed_independent_source_count"] == 0
        assert s["independent_source_analysis"][
            "claimed_identity_group_count"] == 0
        return "production real data still 0, fixtures excluded"
    check("18_production_stats_zero", t18)

    return finish("s05a2_remediation")


if __name__ == "__main__":
    sys.exit(main())
