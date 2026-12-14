#!/usr/bin/env python3
"""S04 V2.3 evidence-file mandatory verification tests (blocker 1).

All fixtures are test-constructed and labelled; real dialect data = 0.
For each of the five review interfaces: hash-only / no file / caller
supplied read-result / wrong bytes are rejected and the item stays
pending_review; actual bytes (recomputed SHA256) or a trusted
deployment-injected controlled-store read approve, recording the
actually verified hash."""
import hashlib, importlib.util, json, math, os, pathlib, random, struct, sys
import tempfile, wave
from datetime import datetime, timedelta, timezone

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from resource_registry_v24 import Registry, GateDenied, PERMISSIONS, production_stats

RESULTS = []
TD = tempfile.mkdtemp(prefix="s04v24-evidence-")
REVIEWERS = {
    "authorization_reviewer": "auth-reviewer-test",
    "source_reviewer": "source-reviewer-test",
    "verifier_qualification_reviewer": "verifier-reviewer-test",
    "qc_reviewer": "qc-reviewer-test",
    "third_party_reviewer": "tp-reviewer-test",
    "identity_reviewer": "identity-reviewer-test",
}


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


def B(label):
    return ("TEST-FIXTURE-EVIDENCE-" + label).encode()


def H(label):
    return hashlib.sha256(B(label)).hexdigest()


class FixtureStore:
    """Deployment-injected trusted controlled evidence store (test fixture)."""
    def __init__(self):
        self.records = {}

    def put(self, locator, content, reviewer, basis, ref, version="ev-v1",
            read_at=None, ok=True, actual=None, declared_content=None):
        self.records[locator] = {
            "locator": locator, "ok": ok,
            "actual_sha256": actual or hashlib.sha256(content).hexdigest(),
            "version": version,
            "read_at": read_at or datetime.now(timezone.utc).isoformat(),
            "reviewer": reviewer, "basis": basis, "evidence_ref": ref,
            "content": content if declared_content is None else declared_content,
        }

    def read(self, locator):
        if locator not in self.records:
            raise KeyError(f"controlled object not found: {locator}")
        return dict(self.records[locator])


def make_registry(name, store=None):
    reg = Registry(os.path.join(TD, name + ".db"),
                   bootstrap_admins=["admin-test"], evidence_store=store,
                   evidence_store_id="fixture-controlled-store" if store else None)
    for role, actor in REVIEWERS.items():
        reg.grant_reviewer_role(actor, role, granted_by="admin-test",
                                basis="test fixture reviewer appointment",
                                evidence_ref=f"evidence://test/role/{role}",
                                evidence_sha256=H("role-" + role))
    return reg


def make_resource(reg, url):
    r = reg.register_resource(url, "douyin", title="测试条目",
                              creator_name="creatorA", data_class="real",
                              actor="operator-test", is_test_fixture=True,
                              candidate_point="测试候选点", region_basis="测试依据")
    rid = r["id"]
    creator = reg.add_holder(rid, "creator", "creatorA", "account owner",
                             actor="operator-test")
    speaker = reg.add_holder(rid, "speaker", "speakerB", "actual speaker",
                             actor="operator-test")
    return rid, creator, speaker


def submit_auth(reg, rid, holder, perm, label):
    return reg.grant(rid, holder, perm, scope=f"{perm}:test-scope",
                     evidence_ref=f"evidence://test/{label}",
                     evidence_file_sha256=H(label),
                     valid_from="2026-01-01", valid_to="2099-12-31",
                     revoke_condition="written revocation (test)",
                     actor="operator-test")["authorization_id"]


def auth_status(reg, auth_id):
    return reg.db.execute("SELECT evidence_status,reviewed_evidence_sha256 "
                          "FROM authorization WHERE id=?", (auth_id,)).fetchone()


def clear_tp(reg, rid, label=None):
    label = label or ("tp-" + rid)
    reg.declare_third_party(
        rid, "none_confirmed", basis="逐帧检查无第三方内容(测试)",
        evidence_ref="evidence://test/tp", actor="operator-test",
        check_material_ref="evidence://test/tp-material",
        check_material_sha256=H(label),
        check_method="full_duration_check", check_scope="entire_resource")
    assert reg.review_third_party(
        rid, reviewer=REVIEWERS["third_party_reviewer"], basis="material checked",
        check_material_bytes=B(label)) == "none_confirmed"


def drive_to_b_with_audio(reg, url):
    rid, creator, speaker = make_resource(reg, url)
    clear_tp(reg, rid)
    for holder in (creator, speaker):
        for perm in PERMISSIONS:
            label = f"auth-{holder}-{perm}"
            aid = submit_auth(reg, rid, holder, perm, label)
            reg.review_authorization(aid, reviewer=REVIEWERS["authorization_reviewer"],
                                     basis="checked", evidence_bytes=B(label))
    assert reg.transition(rid, "B_authorized", actor="operator-test") == "B_authorized"
    orig = reg.download_video(rid, actor="operator-test", payload={
        "content_bytes": ("fixture-original-" + url).encode(),
        "version_label": "fixture-original-v1"})
    # synthetic harmonic signal, NOT a real voice
    rnd, frames, phase = random.Random(3), [], 0.0
    for i in range(32000):
        t = i / 16000
        f0 = 115 + 25 * math.sin(2 * math.pi * 0.7 * t)
        phase += 2 * math.pi * f0 / 16000
        env = 0.25 + 0.75 * (0.5 + 0.5 * math.sin(2 * math.pi * 2.3 * t)) ** 2
        v = (0.55 * math.sin(phase) + 0.30 * math.sin(2 * phase + 0.4)
             + 0.22 * math.sin(3 * phase + 1.1)) * env * 9000 + rnd.uniform(-250, 250)
        frames.append(struct.pack("<h", max(-30000, min(30000, int(v)))))
    path = os.path.join(TD, "voice-like-v23.wav")
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"".join(frames))
    raw = pathlib.Path(path).read_bytes()
    audio = reg.extract_audio(rid, actor="operator-test",
                              payload={"content_bytes": raw,
                                       "version_label": "fixture-audio-v1"})
    qc = reg.audio_qc_wav(rid, path, actor="operator-test",
                          derived_id=audio["derived_id"],
                          expected_sha256=audio["sha256"])
    assert qc["passed"], qc
    return rid, creator, speaker, orig, audio, qc


def main():
    reg = make_registry("main")

    def t01():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/v23/auth")
        aid = submit_auth(reg, rid, creator, "transcribe", "auth01")
        rev, basis = REVIEWERS["authorization_reviewer"], "evidence checked"
        msgs = [
            denied(lambda: reg.review_authorization(aid, reviewer=rev, basis=basis),
                   "file_required"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, basis=basis, reviewed_evidence_sha256=H("auth01")),
                "file_required"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, basis=basis, evidence_bytes=H("auth01")),
                "actual_file_bytes"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, basis=basis, evidence_bytes=b""),
                "file_empty"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, basis=basis,
                evidence_read_result={"ok": True, "actual_sha256": H("auth01")}),
                "caller_supplied_read_result_not_trusted"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, basis=basis, evidence_bytes=B("wrong")),
                "hash_mismatch"),
            denied(lambda: reg.review_authorization(
                aid, reviewer=rev, decision="reject", basis=basis),
                "file_required"),
        ]
        assert auth_status(reg, aid)["evidence_status"] == "pending_review"
        epoch0 = reg._resource(rid)["auth_epoch"]
        out = reg.review_authorization(aid, reviewer=rev, basis=basis,
                                       evidence_bytes=B("auth01"))
        row = auth_status(reg, aid)
        assert out["evidence_status"] == "valid"
        assert row["reviewed_evidence_sha256"] == H("auth01") == \
            hashlib.sha256(B("auth01")).hexdigest()
        assert out["verified_evidence_sha256"] == H("auth01")
        assert reg._resource(rid)["auth_epoch"] > epoch0
        hist = reg.evidence_verification_history(aid)
        assert any(h["outcome"] == "rejected" for h in hist)
        assert hist[-1]["outcome"] == "verified" and \
            hist[-1]["method"] == "direct_bytes" and \
            hist[-1]["verified_sha256"] == H("auth01")
        return f"{len(msgs)} hash-only/no-file/forged/wrong rejected pending; bytes approve, history={len(hist)}"
    check("01_authorization_evidence_file_mandatory", t01)

    def t02():
        store = FixtureStore()
        reg2 = make_registry("store", store=store)
        rid, creator, speaker = make_resource(reg2, "https://example.invalid/v23/store")
        aid = submit_auth(reg2, rid, creator, "transcribe", "auth-store")
        rev, basis = REVIEWERS["authorization_reviewer"], "store evidence checked"
        # locator on a registry WITHOUT injected store is untrusted
        rid0, c0, s0 = make_resource(reg, "https://example.invalid/v23/nostore")
        aid0 = submit_auth(reg, rid0, c0, "transcribe", "auth-nostore")
        denied(lambda: reg.review_authorization(
            aid0, reviewer=rev, basis=basis, evidence_locator="vault://ev/1"),
            "controlled_store_not_configured")
        assert auth_status(reg, aid0)["evidence_status"] == "pending_review"
        store.put("vault://ev/auth-store", B("auth-store"), rev, basis,
                  "evidence://test/auth-store", version="ev-v3")
        out = reg2.review_authorization(aid, reviewer=rev, basis=basis,
                                        evidence_locator="vault://ev/auth-store",
                                        evidence_version="ev-v3")
        assert out["evidence_status"] == "valid"
        ver = out["evidence_verification"]
        assert ver["method"] == "controlled_store" and ver["locator"] == "vault://ev/auth-store"
        assert ver["evidence_version"] == "ev-v3" and ver["read_at"] and \
            ver["store_id"] == "fixture-controlled-store"
        hist = reg2.evidence_verification_history(aid)
        assert hist[-1]["locator"] == "vault://ev/auth-store" and \
            hist[-1]["evidence_version"] == "ev-v3" and hist[-1]["read_at"]
        return "trusted store read (locator/version/read_at/reviewer/basis/ref) approves; no-store locator rejected"
    check("02_authorization_controlled_store_read", t02)

    def t03():
        store = FixtureStore()
        reg3 = make_registry("store-bad", store=store)
        rid, creator, speaker = make_resource(reg3, "https://example.invalid/v23/store-bad")
        rev, basis = REVIEWERS["authorization_reviewer"], "store checked"
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        cases = [
            ("reviewer", dict(reviewer="someone-else")),
            ("basis", dict(basis="other basis")),
            ("version", dict(version="ev-v9")),
            ("read_at", dict(read_at=future)),
            ("ok", dict(ok=False)),
            ("ref", dict(ref="evidence://test/other")),
            ("actual", dict(actual=H("other-file"))),
            ("content", dict(declared_content=B("tampered-content"))),
        ]
        for i, (name, override) in enumerate(cases):
            label = f"store-bad-{name}"
            holder = creator if i % 2 == 0 else speaker
            perm = PERMISSIONS[i // 2]
            aid = submit_auth(reg3, rid, holder, perm, label)
            kw = dict(reviewer=rev, basis=basis, ref=f"evidence://test/{label}",
                      version="ev-v1")
            kw.update(override)
            store.put(f"vault://ev/{label}", B(label), **kw)
            denied(lambda aid=aid, label=label: reg3.review_authorization(
                aid, reviewer=rev, basis=basis,
                evidence_locator=f"vault://ev/{label}", evidence_version="ev-v1"),
                "controlled_store_read_rejected" if name != "actual" else "hash_mismatch")
            assert auth_status(reg3, aid)["evidence_status"] == "pending_review", name
        # missing locator object
        aid = submit_auth(reg3, rid, creator, "ai_training", "store-missing")
        denied(lambda: reg3.review_authorization(
            aid, reviewer=rev, basis=basis, evidence_locator="vault://ev/absent"),
            "controlled_store_read_failed")
        assert auth_status(reg3, aid)["evidence_status"] == "pending_review"
        return f"{len(cases)} store metadata/content mismatches + missing object rejected pending"
    check("03_controlled_store_counterexamples", t03)

    def t04():
        rid, creator, speaker, orig, audio, qc = drive_to_b_with_audio(
            reg, "https://example.invalid/v23/source")
        src = reg.submit_source_evidence(
            rid, source_type="rights_holder_provided",
            original_resource_ref="original://test/" + rid,
            acquisition_method="rights holder provided (test)",
            authorization_evidence_ref="evidence://test/auth-bundle",
            file_sha256=orig["sha256"], evidence_ref="evidence://test/source-ev",
            evidence_sha256=H("source-ev"), registered_by="operator-test",
            file_version_label="fixture-original-v1",
            derived_id=orig["derived_id"], is_test_fixture=True)
        sid, rev = src["source_evidence_id"], REVIEWERS["source_reviewer"]
        denied(lambda: reg.review_source_evidence(sid, reviewer=rev, basis="checked"),
               "file_required")
        denied(lambda: reg.review_source_evidence(
            sid, reviewer=rev, basis="checked", evidence_bytes=B("wrong")),
            "hash_mismatch")
        denied(lambda: reg.review_source_evidence(
            sid, reviewer=rev, decision="reject", basis="checked"), "file_required")
        row = reg.db.execute("SELECT status,reviewed_evidence_sha256 FROM "
                             "source_evidence WHERE id=?", (sid,)).fetchone()
        assert row["status"] == "pending_review" and row["reviewed_evidence_sha256"] is None
        assert reg._resource(rid)["data_class"] == "unknown"
        out = reg.review_source_evidence(sid, reviewer=rev, basis="checked",
                                         evidence_bytes=B("source-ev"))
        row = reg.db.execute("SELECT status,reviewed_evidence_sha256,"
                             "reviewed_file_sha256 FROM source_evidence WHERE id=?",
                             (sid,)).fetchone()
        assert out["data_class"] == "real" and row["status"] == "approved"
        assert row["reviewed_evidence_sha256"] == H("source-ev")
        assert row["reviewed_file_sha256"] == orig["sha256"]
        assert reg.data_class_history(rid)
        return "source: no-file/wrong/reject-without-file pending+unknown; bytes approve real with verified hash"
    check("04_source_evidence_file_mandatory", t04)

    def t05():
        v = reg.register_verifier_identity(
            verifier_ref="verifier-v23", display_name="测试核验人",
            identity_basis="identity checked (test)",
            qualification_basis="native speaker (test)",
            qualification_evidence_ref="evidence://test/qual",
            qualification_evidence_sha256=H("qual-ev"),
            dialect_point_scope="测试候选点", submitted_by="operator-test")
        vid, rev = v["verifier_identity_id"], REVIEWERS["verifier_qualification_reviewer"]
        denied(lambda: reg.review_verifier_qualification(vid, reviewer=rev, basis="checked"),
               "file_required")
        denied(lambda: reg.review_verifier_qualification(
            vid, reviewer=rev, basis="checked", evidence_bytes=H("qual-ev")),
            "actual_file_bytes")
        denied(lambda: reg.review_verifier_qualification(
            vid, reviewer=rev, basis="checked", evidence_bytes=B("wrong")),
            "hash_mismatch")
        row = reg.db.execute("SELECT qualification_status,reviewed_evidence_sha256 "
                             "FROM verifier_identity WHERE id=?", (vid,)).fetchone()
        assert row["qualification_status"] == "pending_review"
        assert row["reviewed_evidence_sha256"] is None
        out = reg.review_verifier_qualification(vid, reviewer=rev, basis="checked",
                                                evidence_bytes=B("qual-ev"))
        assert out["qualification_status"] == "approved"
        assert out["verified_evidence_sha256"] == H("qual-ev")
        return "verifier qualification: hash-only/no-file/wrong pending; bytes approve"
    check("05_verifier_qualification_evidence_file_mandatory", t05)

    def t06():
        rid, creator, speaker, orig, audio, qc = drive_to_b_with_audio(
            reg, "https://example.invalid/v23/qc")
        rev = REVIEWERS["qc_reviewer"]
        kw = dict(voice_presence="present", multi_speaker="single_confirmed",
                  background_music="absent_confirmed", noise="acceptable_confirmed",
                  basis="human listened (test)", evidence_ref="evidence://test/qc-ev",
                  evidence_sha256=H("qc-ev"))
        denied(lambda: reg.review_audio_qc(qc["qc_id"], reviewer=rev, **kw),
               "file_required")
        denied(lambda: reg.review_audio_qc(qc["qc_id"], reviewer=rev,
                                           evidence_bytes=B("wrong"), **kw),
               "hash_mismatch")
        denied(lambda: reg.review_audio_qc(
            qc["qc_id"], reviewer=rev,
            evidence_read_result={"ok": True, "actual_sha256": H("qc-ev")}, **kw),
            "caller_supplied_read_result_not_trusted")
        row = reg.db.execute("SELECT human_review_status,"
                             "human_review_evidence_sha256 FROM qc_result WHERE id=?",
                             (qc["qc_id"],)).fetchone()
        assert row["human_review_status"] == "pending_review"
        assert row["human_review_evidence_sha256"] is None
        out = reg.review_audio_qc(qc["qc_id"], reviewer=rev,
                                  evidence_bytes=B("qc-ev"), **kw)
        row = reg.db.execute("SELECT human_review_status,"
                             "human_review_evidence_sha256 FROM qc_result WHERE id=?",
                             (qc["qc_id"],)).fetchone()
        assert out["human_review_status"] == "approved"
        assert row["human_review_evidence_sha256"] == H("qc-ev")
        return "audio QC: hash-only/wrong/forged-read pending; bytes approve with verified hash"
    check("06_audio_qc_evidence_file_mandatory", t06)

    def t07():
        rid, creator, speaker = make_resource(reg, "https://example.invalid/v23/tp")
        reg.declare_third_party(
            rid, "none_confirmed", basis="逐帧检查(测试)",
            evidence_ref="evidence://test/tp7", actor="operator-test",
            check_material_ref="evidence://test/tp7-material",
            check_material_sha256=H("tp7-material"),
            check_method="full_duration_check", check_scope="entire_resource")
        rev = REVIEWERS["third_party_reviewer"]
        denied(lambda: reg.review_third_party(rid, reviewer=rev, basis="checked"),
               "file_required")
        denied(lambda: reg.review_third_party(
            rid, reviewer=rev, basis="checked", check_material_bytes=B("wrong")),
            "hash_mismatch")
        denied(lambda: reg.review_third_party(
            rid, reviewer=rev, decision="reject", basis="checked"), "file_required")
        row = reg._resource(rid)
        assert row["third_party_status"] == "pending_review"
        assert row["third_party_claim_status"] == "pending_review"
        assert row["third_party_reviewed_evidence_sha256"] is None
        assert reg.review_third_party(
            rid, reviewer=rev, basis="checked",
            check_material_bytes=B("tp7-material")) == "none_confirmed"
        row = reg._resource(rid)
        assert row["third_party_reviewed_evidence_sha256"] == H("tp7-material")
        # gate recheck: tampering the verified hash blocks again
        for holder in (creator, speaker):
            for perm in PERMISSIONS:
                label = f"tp7-auth-{holder}-{perm}"
                aid = submit_auth(reg, rid, holder, perm, label)
                reg.review_authorization(
                    aid, reviewer=REVIEWERS["authorization_reviewer"],
                    basis="checked", evidence_bytes=B(label))
        assert reg.gate(rid, "transcribe", actor="operator-test")["allowed"]
        reg.db.execute("UPDATE resource SET third_party_reviewed_evidence_sha256=? "
                       "WHERE id=?", (H("tampered"), rid)); reg.db.commit()
        gate = reg.gate(rid, "transcribe", actor="operator-test")
        assert not gate["allowed"] and any(
            "third_party_none_confirmed_evidence_not_verified" in x
            for x in gate["reasons"]), gate
        return "third-party: no-file/wrong pending; bytes approve; tampered verified hash re-blocks gate"
    check("07_third_party_evidence_file_mandatory", t07)

    def t08():
        # Independence/authority retained even with correct bytes (all five).
        rid, creator, speaker = make_resource(reg, "https://example.invalid/v23/indep")
        aid = submit_auth(reg, rid, creator, "transcribe", "indep-auth")
        reg.grant_reviewer_role("operator-test", "authorization_reviewer",
                                granted_by="admin-test", basis="test",
                                evidence_ref="e", evidence_sha256=H("op-auth-role"))
        denied(lambda: reg.review_authorization(
            aid, reviewer="operator-test", basis="self",
            evidence_bytes=B("indep-auth")), "independent_from_submitter")
        denied(lambda: reg.review_authorization(
            aid, reviewer="nobody", basis="x", evidence_bytes=B("indep-auth")),
            "reviewer_lacks_authority")
        assert auth_status(reg, aid)["evidence_status"] == "pending_review"
        return "self-review / no-authority still rejected with correct bytes; pending retained"
    check("08_reviewer_authority_independence_retained", t08)

    def t09():
        # Pre-V2.3 DB (created by V2.2 module, approvals without file check)
        # opened by V2.3: approvals downgraded to pending, re-review works.
        spec = importlib.util.spec_from_file_location(
            "v22_registry", pathlib.Path(__file__).parent.parent.parent
            / "v22" / "resource_registry_v22.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        path = os.path.join(TD, "legacy-v22.db")
        old = mod.Registry(path, bootstrap_admins=["admin-test"])
        for role, actor in REVIEWERS.items():
            old.grant_reviewer_role(actor, role, granted_by="admin-test",
                                    basis="test", evidence_ref="e",
                                    evidence_sha256=H("role-" + role))
        r = old.register_resource("https://example.invalid/v23/legacy", "douyin",
                                  title="legacy", creator_name="creatorA",
                                  actor="operator-test", is_test_fixture=True)
        rid = r["id"]
        creator = old.add_holder(rid, "creator", "creatorA", actor="operator-test")
        old.declare_third_party(
            rid, "none_confirmed", basis="checked", evidence_ref="e",
            actor="operator-test", check_material_ref="evidence://test/legacy-tp",
            check_material_sha256=H("legacy-tp"), check_method="m", check_scope="s")
        assert old.review_third_party(
            rid, reviewer=REVIEWERS["third_party_reviewer"], basis="checked"
        ) == "none_confirmed"  # V2.2: no bytes needed (the blocker)
        out = old.grant(rid, creator, "transcribe", scope="transcribe:s",
                        evidence_ref="evidence://test/legacy-auth",
                        evidence_file_sha256=H("legacy-auth"),
                        valid_from="2026-01-01", valid_to="2099-12-31",
                        revoke_condition="r", actor="operator-test")
        old.review_authorization(out["authorization_id"],
                                 reviewer=REVIEWERS["authorization_reviewer"],
                                 basis="checked")  # V2.2 hash-copy approval
        old.db.close()
        new = Registry(path, bootstrap_admins=["admin-test"])
        assert auth_status(new, out["authorization_id"])["evidence_status"] == \
            "pending_review"
        row = new._resource(rid)
        assert row["third_party_status"] == "pending_review"
        assert row["third_party_claim_status"] == "pending_review"
        # re-review with actual bytes restores approval
        assert new.review_third_party(
            rid, reviewer=REVIEWERS["third_party_reviewer"], basis="rechecked",
            check_material_bytes=B("legacy-tp")) == "none_confirmed"
        res = new.review_authorization(
            out["authorization_id"], reviewer=REVIEWERS["authorization_reviewer"],
            basis="rechecked", evidence_bytes=B("legacy-auth"))
        assert res["evidence_status"] == "valid"
        return "V2.2 approvals downgraded to pending on V2.3 open; byte re-review restores"
    check("09_legacy_v22_approvals_downgraded_fail_closed", t09)

    def t10():
        p = production_stats()
        assert p["production_discovered"] == p["production_authorized"] == \
            p["production_verified"] == p["production_trainable"] == \
            p["production_real_corpus"] == p["production_real_dialect_points"] == 0
        assert p["registry_schema_version"] == "v24-revision-1"
        return "production all zero; standalone v24-revision-1 (not schema v7)"
    check("10_production_stats_zero", t10)

    out = {"suite": "v23_evidence", "total": len(RESULTS),
           "passed": sum(1 for r in RESULTS if r["result"] == "PASS"),
           "failed": sum(1 for r in RESULTS if r["result"] == "FAIL"),
           "blocked": sum(1 for r in RESULTS if r["result"] == "BLOCKED"),
           "results": RESULTS, "production_stats": production_stats(),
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
