#!/usr/bin/env python3
"""S05-A A/B/C/D gates, evidence, GitHub/HF license, download records.
All resources are test-constructed fixtures in a temp SQLite file."""
import hashlib, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from _harness import check, expect_raises, finish, file_registry
from discovery import evaluate_license

ALL_SCOPES = ["browse","download_save","audio_extraction","transcription",
 "manual_annotation","ai_training","commercial_use","public_display",
 "redistribution"]

SPEAKER_SCOPES = ["personal_info_processing","ai_training",
 "audio_extraction","transcription","commercial_use","public_display",
 "redistribution","browse"]

def approved_evidence(reg, rid, kind, submitter="registrar",
                      grantor_type=None, grantor_label=None,
                      covered_scopes=None):
    # S05-A.1: authorization evidence declares grantor + covered
    # scopes so the binding can be validated.
    ev = reg.submit_evidence(rid, kind, submitter,
                             data=f"fixture-{kind}-{rid}".encode(),
                             grantor_type=grantor_type,
                             grantor_label=grantor_label,
                             covered_scopes=covered_scopes)
    reg.review_evidence(ev["id"], "reviewer1", "approved")
    return ev["id"]

def authorize_all(reg, rid, valid_until=None):
    ids = {}
    # S05-A.1: speaker grants each split scope explicitly (personal
    # information alone no longer suffices for gate D).
    for gt, scopes in (("creator", ALL_SCOPES),
                       ("speaker", SPEAKER_SCOPES),
                       ("third_party", [])):
        ev = approved_evidence(reg, rid, f"auth_{gt}", grantor_type=gt,
                               grantor_label=f"{gt}-fixture",
                               covered_scopes=scopes)
        ids[gt] = reg.record_authorization(
            rid, gt, f"{gt}-fixture", scopes, "registrar", evidence_id=ev,
            valid_until=valid_until,
            withdrawal_conditions="fixture withdrawal terms",
            status="granted" if gt != "third_party" else "not_applicable")
    return ids

def main():
    reg = file_registry("gates")
    def t01():
        r = reg.register_resource(url="https://example.org/gate/1",
            channel_id="douyin", title="仅公开链接")
        expect_raises(lambda: reg.transition_gate(r["id"], "B", "registrar"),
                      "missing_creator_authorization_check")
        expect_raises(lambda: reg.transition_gate(r["id"], "D", "registrar"),
                      "sequential")
        expect_raises(lambda: reg.assert_training_allowed(r["id"]),
                      "training_forbidden")
        assert reg.get_resource(r["id"])["gate_state"] == "A"
        return "public link alone stays A, training forbidden"
    check("01_public_link_cannot_enter_BCD_or_training", t01)

    def t02():
        r = reg.register_resource(url="https://example.org/gate/2",
            channel_id="bilibili", title="创作者授权不能代替说话人",
            data_origin="synthetic_fixture")
        ev = approved_evidence(reg, r["id"], "auth_creator",
            grantor_type="creator", grantor_label="creator",
            covered_scopes=ALL_SCOPES + ["personal_info_processing"])
        reg.record_authorization(r["id"], "creator", "creator",
            ALL_SCOPES + ["personal_info_processing"], "registrar",
            evidence_id=ev)
        reasons = reg.gate_blockers(r["id"], "B")
        assert any("speaker_personal_info_consent_missing" in x
                   for x in reasons), reasons
        return "creator consent != speaker personal-info consent"
    check("02_creator_authorization_not_speaker_consent", t02)

    state = {}
    def t03():
        r = reg.register_resource(url="https://example.org/gate/3",
            channel_id="authorized_personal", title="完整门禁夹具",
            data_origin="synthetic_fixture",
            candidate_province="江西省", candidate_dialect_point="南昌候选点",
            file_bytes=b"fixture-audio", legal_acquisition_basis="fixture_auth")
        state["rid"] = r["id"]
        state["auth"] = authorize_all(reg, r["id"])
        assert reg.transition_gate(r["id"], "B", "registrar") == "B"
        expect_raises(lambda: reg.transition_gate(r["id"], "C", "registrar"),
                      "missing_approved_authenticity_review")
        reg.confirm_region(r["id"], "reviewer1", "江西省", city="南昌市",
                           dialect_point="南昌候选点")
        reg.mark_authenticity(r["id"], "reviewer1", "synthetic_fixture")
        expect_raises(lambda: reg.mark_authenticity(
            r["id"], "reviewer1", "verified_real"),
            "synthetic_fixture_cannot_become_verified_real")
        reg.record_review(r["id"], "speaker", "reviewer1", "approved")
        reg.record_review(r["id"], "speech_content", "reviewer1", "approved")
        assert reg.transition_gate(r["id"], "C", "registrar") == "C"
        expect_raises(lambda: reg.transition_gate(r["id"], "D", "registrar"),
                      "data_quality")
        reg.record_review(r["id"], "data_quality", "reviewer1", "approved")
        assert reg.transition_gate(r["id"], "D", "registrar") == "D"
        assert not reg.is_production_trainable(r["id"]), "fixture not trainable"
        s = reg.stats()
        assert s["trainable_data"] == 0 and s["authorized_resources"] == 0
        assert s["synthetic_fixture_resources_excluded"] >= 1
        return "A->B->C->D mechanism; fixture excluded from production"
    check("03_full_gate_progression_fixture_isolated", t03)

    def t04():
        rid = state["rid"]
        assert reg.withdraw_authorization(state["auth"]["speaker"],
            "registrar", "fixture withdrawal") == "A"
        assert reg.get_resource(rid)["gate_state"] == "A"
        expect_raises(lambda: reg.assert_training_allowed(rid),
                      "training_forbidden")
        return "withdrawal downgrades to A"
    check("04_withdrawal_downgrades_gate", t04)

    def t05():
        r = reg.register_resource(url="https://example.org/gate/5",
            channel_id="authorized_personal", title="到期夹具",
            data_origin="synthetic_fixture")
        authorize_all(reg, r["id"], valid_until="2020-01-01")
        reasons = reg.gate_blockers(r["id"], "B")
        assert reasons, "expired authorization must block B"
        reg2 = file_registry("gates-expiry")
        r2 = reg2.register_resource(url="https://example.org/gate/6",
            channel_id="authorized_personal", title="到期降级",
            data_origin="synthetic_fixture")
        authorize_all(reg2, r2["id"], valid_until="2999-01-01")
        reg2.transition_gate(r2["id"], "B", "registrar")
        # simulate expiry by moving valid_until into the past
        reg2.conn.execute("UPDATE authorizations SET valid_until='2020-01-01'")
        reg2.conn.commit()
        assert reg2.expire_authorizations(today="2026-01-01") == [r2["id"]]
        assert reg2.get_resource(r2["id"])["gate_state"] == "A"
        return "expiry blocks and downgrades"
    check("05_expiry_blocks_and_downgrades", t05)

    def t06():
        r = reg.register_resource(url="https://example.org/ev/1",
            channel_id="github", title="证据夹具", data_origin="synthetic_fixture")
        ev = reg.submit_evidence(r["id"], "license_text", "registrar",
            claimed_sha256="a"*64)
        assert ev["review_status"] == "pending_unverified"
        expect_raises(lambda: reg.review_evidence(ev["id"], "reviewer1",
                      "approved"), "hash_only_evidence_cannot_be_approved")
        expect_raises(lambda: reg.submit_evidence(r["id"], "x", "registrar",
                      data=b"real-bytes", claimed_sha256="b"*64),
                      "sha256_mismatch_recomputed")
        ev2 = reg.submit_evidence(r["id"], "x", "registrar", data=b"real-bytes")
        assert ev2["sha256"] == hashlib.sha256(b"real-bytes").hexdigest()
        expect_raises(lambda: reg.review_evidence(ev2["id"], "registrar",
                      "approved"), "self_review")
        reg.review_evidence(ev2["id"], "reviewer1", "approved")
        return "bytes recomputed; hash-only rejected; no self-review"
    check("06_evidence_audit_hash_only_and_self_review", t06)

    def t07():
        assert evaluate_license("MIT")["ai_training_allowed"]
        assert evaluate_license("CC0")["commercial_allowed"]
        assert not evaluate_license("CC-BY-NC-4.0")["commercial_allowed"]
        assert evaluate_license("CC-BY-NC-4.0")["ai_training_allowed"]
        for lic in ("none","unknown","custom",""):
            e = evaluate_license(lic)
            assert not e["download_allowed_by_license"], lic
            assert not e["ai_training_allowed"], lic
        assert not evaluate_license("CC-BY-ND-4.0")["ai_training_allowed"]
        assert evaluate_license("MIT")["speaker_consent_separately_required"]
        return "license rules incl no-license default reserved"
    check("07_license_rule_matrix", t07)

    def github_resource(name, lic, gated=False, accepted=False,
                        channel="github"):
        r = reg.register_resource(url=f"https://example.org/{channel}/{name}",
            channel_id=channel, title=f"{name}夹具",
            data_origin="synthetic_fixture")
        chk = reg.submit_license_check(r["id"], f"fixture/{name}", lic,
            "registrar", license_bytes=f"LICENSE {lic} fixture".encode(),
            gated=gated, gated_terms_accepted=accepted)
        return r["id"], chk

    def t08():
        rid, chk = github_resource("mit-repo", "MIT")
        expect_raises(lambda: reg.review_license_check(
            chk["id"], "reviewer1", "approved"),
            "license_evidence_not_independently_approved")
        reg.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        expect_raises(lambda: reg.review_license_check(
            chk["id"], "registrar", "approved"), "self_review")
        reg.review_license_check(chk["id"], "reviewer1", "approved")
        blob = b"fixture-dataset-bytes"
        dl = reg.register_download_record(rid, file_bytes=blob,
            download_basis="MIT license fixture", recorded_by="registrar")
        assert dl["file_sha256"] == hashlib.sha256(blob).hexdigest()
        assert dl["license_snapshot_sha256"] == chk["license_snapshot_sha256"]
        assert reg.get_resource(rid)["file_sha256"] == dl["file_sha256"]
        return "GitHub MIT + reviewed evidence -> lawful download SHA record"
    check("08_github_permissive_license_download_sha", t08)

    def t09():
        rid, chk = github_resource("nolicense-repo", "none")
        reg.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        reg.review_license_check(chk["id"], "reviewer1", "approved",
                                 conditions_acknowledged=True)
        expect_raises(lambda: reg.register_download_record(rid,
            file_bytes=b"x", download_basis="none", recorded_by="registrar"),
            "license_forbids_download")
        expect_raises(lambda: reg.assert_training_allowed(rid),
                      "training_forbidden")
        return "no license: download/training rejected + audited"
    check("09_github_no_license_rejected", t09)

    def t10():
        rid, chk = github_resource("nc-repo", "CC-BY-NC-4.0")
        assert chk["manual_review_required"]
        reg.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        expect_raises(lambda: reg.review_license_check(
            chk["id"], "reviewer1", "approved"),
            "manual_review_conditions_must_be_acknowledged")
        reg.review_license_check(chk["id"], "reviewer1", "approved",
                                 conditions_acknowledged=True)
        expect_raises(lambda: reg.assert_commercial_use_allowed(rid),
                      "commercial_use_not_authorized")
        expect_raises(lambda: reg.register_download_record(rid,
            file_bytes=b"x", download_basis="nc", recorded_by="registrar",
            intended_use="commercial"), "license_forbids_commercial")
        dl = reg.register_download_record(rid, file_bytes=b"nc-fixture",
            download_basis="CC-BY-NC noncommercial fixture",
            recorded_by="registrar", intended_use="ai_training")
        assert dl["file_size_bytes"] == len(b"nc-fixture")
        return "NC: commercial rejected, noncommercial training record ok"
    check("10_nc_license_rejects_commercial", t10)

    def t11():
        r = reg.register_resource(url="https://example.org/hf/gated",
            channel_id="huggingface_datasets", title="HF gated夹具",
            data_origin="synthetic_fixture")
        chk = reg.submit_license_check(r["id"], "fixture/hf-gated",
            "CC-BY-4.0", "registrar",
            license_bytes=b"dataset card fixture", gated=True,
            gated_terms_accepted=False)
        reg.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        reg.review_license_check(chk["id"], "reviewer1", "approved")
        expect_raises(lambda: reg.register_download_record(r["id"],
            file_bytes=b"x", download_basis="hf", recorded_by="registrar"),
            "gated_dataset_terms_not_accepted")
        rid2, chk2 = github_resource("hf-nolicense", "unknown",
                                     channel="huggingface_datasets")
        reg.review_evidence(chk2["evidence_id"], "reviewer1", "approved")
        reg.review_license_check(chk2["id"], "reviewer1", "approved",
                                 conditions_acknowledged=True)
        expect_raises(lambda: reg.register_download_record(rid2,
            file_bytes=b"x", download_basis="hf", recorded_by="registrar"),
            "license_forbids_download")
        return "HF gated/no-license rejected"
    check("11_hf_gated_and_no_license_rejected", t11)

    def t12():
        rid, chk = github_resource("hf-ccby", "CC-BY-4.0",
                                   channel="huggingface_datasets")
        reg.review_evidence(chk["evidence_id"], "reviewer1", "approved")
        reg.review_license_check(chk["id"], "reviewer1", "approved")
        blob = b"hf-fixture-bytes"
        dl = reg.register_download_record(rid, file_bytes=blob,
            download_basis="HF CC-BY dataset card fixture",
            recorded_by="registrar")
        assert dl["file_sha256"] == hashlib.sha256(blob).hexdigest()
        # S05-A.1: license does not prove speaker authority.
        expect_raises(lambda: reg.assert_commercial_use_allowed(rid),
                      "speaker_commercial_use_not_authorized")
        ev = approved_evidence(reg, rid, "auth_speaker",
            grantor_type="speaker", grantor_label="speaker-fixture",
            covered_scopes=["commercial_use"])
        reg.record_authorization(rid, "speaker", "speaker-fixture",
            ["commercial_use"], "registrar", evidence_id=ev)
        assert reg.assert_commercial_use_allowed(rid)
        return "HF explicit license + speaker commercial auth -> ok"
    check("12_hf_explicit_license_download_sha", t12)

    def t13():
        r = reg.register_resource(url="https://example.org/dl/unauth",
            channel_id="douyin", title="未授权下载夹具",
            data_origin="synthetic_fixture")
        expect_raises(lambda: reg.register_download_record(r["id"],
            file_bytes=b"x", download_basis="none", recorded_by="registrar"),
            "no_approved_license_check_or_download_authorization")
        actions = [row[0] for row in reg.conn.execute(
            "SELECT action FROM audit_log WHERE resource_id=?", (r["id"],))]
        assert "download_record_rejected_unauthorized" in actions
        assert reg.verify_audit_chain()
        return "unauthorized download rejected + audit chain valid"
    check("13_unauthorized_download_rejected_audited", t13)
    return finish("gates_licenses")

if __name__ == "__main__":
    sys.exit(main())
