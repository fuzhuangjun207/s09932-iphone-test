"""S05-A candidate-resource registry (standalone SQLite, NOT schema v7).

Discovery + metadata management only. No downloading of platform content,
no contacting anyone, no payment, no training. A lawful-download *record*
may be registered only after license + authorization gates pass, with the
file SHA256 computed from actual bytes supplied by the caller (tests use
locally constructed fixture bytes, labelled as fixtures).

Gate states (S04 V2.4 A/B/C/D spirit, re-implemented for discovery):
 A discovered candidate (public link alone can never leave A)
 B necessary authorization itemized & verified: creator, speaker
   (personal-information consent separate), third-party rights
 C authenticity / dialect point / speaker / speech content verified
 D training permission + data quality + complete source evidence
Withdrawal or expiry downgrades to A and revokes trainability.
Evidence: actual bytes re-hashed, or trusted controlled-store read;
hash-only claims stay pending and can never approve. No self-review.

S05-A.1 remediation:
1. Authorization evidence binding: record_authorization() requires an
   existing, independently approved evidence file belonging to THIS
   resource, whose grantor type/label match the authorization and
   whose declared covered scopes cover every requested scope.  One
   evidence file binds to at most one authorization, so creator
   evidence cannot impersonate speaker/third-party evidence (or vice
   versa) and an unrelated file cannot be recycled across rights
   holders.  Gate B re-validates every binding (legacy/tampered rows
   cannot sneak through); missing evidence can never enter B.
2. Speaker permissions are split per scope (personal information,
   AI training, audio extraction, transcription, commercial use,
   public display, redistribution) and checked against the SPEAKER's
   own authorization only: creator != speaker, personal-information
   consent != voice AI-training consent, and a license never
   substitutes speaker consent.  Voice cloning / synthetic timbre /
   external voice generation are separate speaker-only purpose
   scopes, never implied by ai_training.  Missing speaker scope
   blocks gate D (conservative production gate).
3. Cross-validation distinguishes metadata_consistent from
   speech_verified: without real speech comparisons (transcript /
   lexical / phonetic annotation / versioned audio-feature) bound to
   specific resources, original sources and independence basis, plus
   independent human review, the conclusion can only be
   metadata_consistent.  Synthetic fixture comparisons are labelled
   and never count as real.
4. Independent-source statistics distinguish confirmed_distinct /
   confirmed_same / unknown_identity / possible_repost /
   same_creator / same_speaker.  Unknown identity never counts as a
   confirmed independent source; reposts across platforms count as
   one original source; the same creator across platforms is not
   automatically two independent sources.
5. Licenses are evaluated per use (download/transcription/
   annotation/training/commercial/redistribution); NC/SA/ND/custom/
   third-party-voice conditions require acknowledged manual review,
   and a license never proves uploader authority over speakers.

S05-A.2 remediation:
6. Creator identity: unknown / claimed (self-declared display name,
   NOT independently verified) / confirmed (only with a real,
   approved identity-evidence record bound to this resource and an
   independent identity review).  A bare identity_basis string never
   confirms identity, and claimed is never counted as a confirmed
   independent source: claimed+claimed and claimed+confirmed cannot
   be judged confirmed_distinct from display names.  Identity
   revocation (or identity-evidence revocation) recomputes
   independent-source statistics and downgrades dependent
   cross-validation conclusions.
7. Speech comparisons bind evidence per side: resource A must have
   its own approved evidence of the matching type and resource B
   likewise (transcript comparison needs transcript evidence,
   initial/final/tone comparison needs phonetic-annotation evidence,
   audio-feature comparison needs a real lawful audio-feature source
   with extractor version).  Synthetic-fixture evidence can never
   support real speech verification; missing either side rejects the
   real comparison / speech_verified.  Each side's evidence id,
   SHA256, resource id, source link, content version and the
   comparison method version are snapshotted.  Evidence withdrawal
   invalidates dependent comparisons and downgrades conclusions.
8. Reviewer identity limitation: reviewer/submitted_by are plain
   strings for isolated testing only.  This is NOT production-grade
   trusted identity authentication and must not be presented as
   such; see REVIEWER_IDENTITY_LIMITATION / 09_S05A2_REMEDIATION.md
   for the production requirements (authenticated accounts, role
   permissions, independent review, operation logs, account
   revocation, permission audit).  No real account system is built.
"""
import hashlib, json, pathlib, sqlite3, time, uuid
from .channels import load_channels
from .compliance import check_access_method, ComplianceError
from .dedup import (normalize_url, title_fingerprint, url_fingerprint,
                    dedup_fingerprint, file_sha256)
from .licenses import evaluate_license, normalize_license, normalize_use
from .cross_validation import run_speech_comparison, SPEECH_COMPARISON_TYPES

UNKNOWN = "unknown"
AUTH_SCOPES = ["browse","download_save","audio_extraction","transcription",
 "manual_annotation","ai_training","commercial_use","public_display",
 "redistribution","personal_info_processing",
 # Separate voice-purpose authorizations (speaker only, never implied
 # by ai_training or personal_info_processing):
 "voice_cloning","synthetic_voice_timbre","external_voice_generation"]
GRANTOR_TYPES = ("creator","speaker","third_party")
# Speaker scopes checked separately; ALL are required for gate D.
SPEAKER_D_SCOPES = ("personal_info_processing","ai_training",
 "audio_extraction","transcription","commercial_use","public_display",
 "redistribution")
VOICE_PURPOSE_SCOPES = ("voice_cloning","synthetic_voice_timbre",
 "external_voice_generation")
# S05-A.2 identity states: claimed = self-declared, unverified.
CREATOR_IDENTITY_STATUSES = ("unknown", "claimed", "confirmed")
IDENTITY_EVIDENCE_KINDS = ("creator_identity", "identity_verification",
 "official_account_verification", "institution_identity",
 "creator_identity_verification")
# Speech-comparison evidence kinds required per comparison type.
SPEECH_EVIDENCE_KINDS = {
 "transcript": ("speech_transcript", "transcript", "transcription",
                "speech_transcription"),
 "lexical": ("lexical_annotation", "lexical_correspondence",
             "vocabulary_annotation"),
 "phonetic_annotation": ("phonetic_annotation",
                         "initial_final_tone_annotation",
                         "speech_annotation"),
 "audio_feature": ("audio_feature", "audio_features",
                   "acoustic_feature"),
}
REVIEWER_IDENTITY_LIMITATION = {
 "scope": "isolated_test_only",
 "production_grade_trusted_identity": False,
 "limitation": ("reviewer/submitted_by are plain strings; string "
   "equality self-review checks are spoofable and are NOT real "
   "identity authentication; must not be presented as "
   "production-grade trusted identity"),
 "production_requirements": [
   "authenticated accounts (OIDC/SSO, MFA, verified identity proofing)",
   "role-based permissions with least privilege per review type",
   "independent review enforced by authenticated account id and "
   "separation of duties, not display-name strings",
   "immutable operation logs binding account, action, evidence and time",
   "account revocation and session/token revocation taking effect "
   "immediately on pending and past approvals (re-review)",
   "periodic permission audit and reviewer-authority re-certification",
 ],
}
# Evidence kinds that may support an authorization, per grantor type.
def _evidence_grantor_type(kind, declared=None):
    if declared:
        return declared
    k = str(kind or "").strip().lower()
    for gt in GRANTOR_TYPES:
        if k in (f"auth_{gt}", f"{gt}_authorization",
                 f"authorization_{gt}", f"{gt}_consent"):
            return gt
    return None

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(
 id TEXT PRIMARY KEY, category TEXT, platform_name TEXT, official_entry TEXT,
 public_search_method TEXT, manual_login_required TEXT,
 legal_download_or_license_channel TEXT, applicable_permissions TEXT,
 usage_restrictions TEXT, source_verification_method TEXT,
 public_visibility_note TEXT);
CREATE TABLE IF NOT EXISTS regions(
 id TEXT PRIMARY KEY, name TEXT, level TEXT, parent_id TEXT, path TEXT,
 province TEXT, city TEXT, county TEXT, township TEXT, sample INTEGER);
CREATE TABLE IF NOT EXISTS search_tasks(
 task_id TEXT PRIMARY KEY, region_id TEXT, region_path TEXT,
 region_level TEXT, keywords TEXT, query_text TEXT, channel_id TEXT,
 phase INTEGER, priority_score INTEGER, status TEXT DEFAULT 'pending',
 searched_by TEXT, searched_at TEXT, result_note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS resources(
 id TEXT PRIMARY KEY, original_url TEXT NOT NULL, normalized_url TEXT NOT NULL,
 url_fingerprint TEXT, title TEXT, title_fingerprint TEXT,
 channel_id TEXT NOT NULL, creator_name TEXT, creator_region TEXT,
 published_at TEXT, discovered_at TEXT, content_type TEXT,
 candidate_province TEXT, candidate_city TEXT, candidate_county TEXT,
 candidate_township TEXT, candidate_dialect_point TEXT,
 region_basis TEXT, region_confidence TEXT, region_status TEXT,
 speaker_info TEXT, speaker_credibility TEXT,
 has_audio TEXT, has_video TEXT, has_subtitles TEXT,
 multi_speaker_possible TEXT, background_music_or_film TEXT,
 source_evidence TEXT, authorization_status TEXT, gate_state TEXT,
 authenticity_status TEXT, verification_status TEXT, data_origin TEXT,
 dedup_fingerprint TEXT, file_sha256 TEXT, legal_acquisition_basis TEXT,
 access_method TEXT, submitted_by TEXT, created_at TEXT, updated_at TEXT,
 creator_identity_status TEXT DEFAULT 'unknown', original_source_ref TEXT,
 repost_of_resource_id TEXT, identity_basis TEXT,
 identity_evidence_id TEXT, identity_reviewer TEXT,
 identity_reviewed_at TEXT, identity_revoked_at TEXT,
 identity_revocation_reason TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS idx_res_norm_url ON resources(normalized_url);
CREATE TABLE IF NOT EXISTS resource_speakers(
 id TEXT PRIMARY KEY, resource_id TEXT, speaker_label TEXT,
 speaker_region TEXT, credibility TEXT, relation_to_creator TEXT,
 personal_info_consent_status TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS authorizations(
 id TEXT PRIMARY KEY, resource_id TEXT, grantor_type TEXT, grantor_label TEXT,
 scopes TEXT, status TEXT, valid_from TEXT, valid_until TEXT,
 withdrawal_conditions TEXT, evidence_id TEXT, recorded_by TEXT,
 created_at TEXT, withdrawn_at TEXT, withdrawal_reason TEXT);
CREATE TABLE IF NOT EXISTS evidence_files(
 id TEXT PRIMARY KEY, resource_id TEXT, kind TEXT, sha256 TEXT,
 size_bytes INTEGER, storage_ref TEXT, submitted_by TEXT,
 verification_method TEXT, review_status TEXT, reviewer TEXT,
 created_at TEXT, reviewed_at TEXT, review_note TEXT,
 grantor_type TEXT, grantor_label TEXT, covered_scopes TEXT,
 source_url TEXT, content_version TEXT,
 data_origin TEXT DEFAULT 'production_candidate',
 extractor_version TEXT);
CREATE TABLE IF NOT EXISTS reviews(
 id TEXT PRIMARY KEY, resource_id TEXT, review_type TEXT, reviewer TEXT,
 decision TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS license_checks(
 id TEXT PRIMARY KEY, resource_id TEXT, repository_ref TEXT,
 license_type TEXT, license_evidence_id TEXT, license_snapshot_sha256 TEXT,
 commercial_allowed INTEGER, redistribution_allowed INTEGER,
 ai_training_allowed INTEGER, attribution_required INTEGER,
 speaker_consent_separately_required INTEGER, conclusion TEXT,
 submitted_by TEXT, reviewer TEXT, review_status TEXT, created_at TEXT,
 gated INTEGER DEFAULT 0, gated_terms_accepted INTEGER DEFAULT 0,
 permissions_json TEXT, manual_review_required INTEGER DEFAULT 0,
 manual_review_reasons TEXT, contains_third_party_voice INTEGER DEFAULT 0,
 conditions_acknowledged INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS download_records(
 id TEXT PRIMARY KEY, resource_id TEXT, original_url TEXT,
 downloaded_at TEXT, file_size_bytes INTEGER, file_sha256 TEXT,
 license_snapshot_sha256 TEXT, download_basis TEXT, data_origin TEXT,
 recorded_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS duplicate_candidates(
 id TEXT PRIMARY KEY, resource_id TEXT, other_resource_id TEXT,
 reason TEXT, detail TEXT, status TEXT DEFAULT 'pending_review',
 created_at TEXT);
CREATE TABLE IF NOT EXISTS cross_validations(
 id TEXT PRIMARY KEY, subject_type TEXT, subject_label TEXT,
 resource_ids TEXT, independence TEXT, independent_source_count INTEGER,
 consistency TEXT, conflicts TEXT, conclusion TEXT, basis TEXT,
 submitted_by TEXT, reviewer TEXT, status TEXT, created_at TEXT,
 reviewed_at TEXT, metadata_consistency TEXT, speech_consistency TEXT,
 verification_level TEXT, confidence REAL, evidence_sources TEXT,
 source_analysis TEXT);
CREATE TABLE IF NOT EXISTS cross_validation_items(
 id TEXT PRIMARY KEY, cross_validation_id TEXT, resource_id TEXT,
 original_source_ref TEXT, independence_basis TEXT,
 identity_status TEXT, is_original INTEGER, repost_of_resource_id TEXT,
 created_at TEXT);
CREATE TABLE IF NOT EXISTS speech_comparisons(
 id TEXT PRIMARY KEY, cross_validation_id TEXT, comparison_type TEXT,
 resource_a_id TEXT, resource_b_id TEXT, original_source_a TEXT,
 original_source_b TEXT, independence_basis TEXT, evidence_ids TEXT,
 result TEXT, similarity REAL, confidence REAL, method TEXT,
 evidence_source TEXT, data_origin TEXT, submitted_by TEXT,
 created_at TEXT, evidence_a_ids TEXT, evidence_b_ids TEXT,
 evidence_binding TEXT, method_version TEXT,
 status TEXT DEFAULT 'pending_review', invalidated_at TEXT,
 invalidation_reason TEXT);
CREATE TABLE IF NOT EXISTS identity_reviews(
 id TEXT PRIMARY KEY, resource_id TEXT, evidence_id TEXT,
 reviewer TEXT, decision TEXT, note TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
 seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT,
 resource_id TEXT, detail TEXT, prev_hash TEXT, entry_hash TEXT);
"""

class GateError(ValueError):
    def __init__(self, reasons):
        self.reasons = list(reasons)
        super().__init__(";".join(self.reasons))
class DuplicateError(ValueError):
    def __init__(self, existing_id, reason):
        self.existing_id, self.reason = existing_id, reason
        super().__init__(f"duplicate:{reason}:{existing_id}")

def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
def _id(prefix):
    return prefix + "-" + uuid.uuid4().hex[:20]

class Registry:
    def __init__(self, db_path=":memory:"):
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self._migrate_columns()
        for c in load_channels():
            self.conn.execute(
                "INSERT OR IGNORE INTO channels VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                tuple(c[k] for k in ("id","category","platform_name",
                 "official_entry","public_search_method","manual_login_required",
                 "legal_download_or_license_channel","applicable_permissions",
                 "usage_restrictions","source_verification_method",
                 "public_visibility_note")))
        self.conn.commit()

    def _migrate_columns(self):
        """Add S05-A.1 columns to pre-existing registry DBs in place."""
        wanted = {
            "resources": [("creator_identity_status",
                           "TEXT DEFAULT 'unknown'"),
                          ("original_source_ref", "TEXT"),
                          ("repost_of_resource_id", "TEXT"),
                          ("identity_basis", "TEXT"),
                          ("identity_evidence_id", "TEXT"),
                          ("identity_reviewer", "TEXT"),
                          ("identity_reviewed_at", "TEXT"),
                          ("identity_revoked_at", "TEXT"),
                          ("identity_revocation_reason", "TEXT")],
            "evidence_files": [("grantor_type", "TEXT"),
                               ("grantor_label", "TEXT"),
                               ("covered_scopes", "TEXT"),
                               ("source_url", "TEXT"),
                               ("content_version", "TEXT"),
                               ("data_origin",
                                "TEXT DEFAULT 'production_candidate'"),
                               ("extractor_version", "TEXT")],
            "license_checks": [("permissions_json", "TEXT"),
                               ("manual_review_required",
                                "INTEGER DEFAULT 0"),
                               ("manual_review_reasons", "TEXT"),
                               ("contains_third_party_voice",
                                "INTEGER DEFAULT 0"),
                               ("conditions_acknowledged",
                                "INTEGER DEFAULT 0")],
            "cross_validations": [("metadata_consistency", "TEXT"),
                                  ("speech_consistency", "TEXT"),
                                  ("verification_level", "TEXT"),
                                  ("confidence", "REAL"),
                                  ("evidence_sources", "TEXT"),
                                  ("source_analysis", "TEXT")],
            "speech_comparisons": [("evidence_a_ids", "TEXT"),
                                   ("evidence_b_ids", "TEXT"),
                                   ("evidence_binding", "TEXT"),
                                   ("method_version", "TEXT"),
                                   ("status",
                                    "TEXT DEFAULT 'pending_review'"),
                                   ("invalidated_at", "TEXT"),
                                   ("invalidation_reason", "TEXT")],
        }
        for table, cols in wanted.items():
            existing = {r[1] for r in self.conn.execute(
                f"PRAGMA table_info({table})")}
            for name, decl in cols:
                if name not in existing:
                    self.conn.execute(
                        f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
        self.conn.commit()

    # ---------- audit (hash-chained) ----------
    def _audit(self, actor, action, resource_id, detail):
        row = self.conn.execute(
            "SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row[0] if row else "GENESIS"
        ts = _now()
        payload = "|".join([prev, ts, str(actor), action, str(resource_id),
                            json.dumps(detail, ensure_ascii=False, sort_keys=True)])
        entry = hashlib.sha256(payload.encode()).hexdigest()
        self.conn.execute(
            "INSERT INTO audit_log(ts,actor,action,resource_id,detail,prev_hash,entry_hash)"
            " VALUES (?,?,?,?,?,?,?)",
            (ts, actor, action, resource_id,
             json.dumps(detail, ensure_ascii=False), prev, entry))
        self.conn.commit()
        return entry

    def verify_audit_chain(self):
        prev = "GENESIS"
        for r in self.conn.execute("SELECT * FROM audit_log ORDER BY seq"):
            payload = "|".join([prev, r["ts"], str(r["actor"]), r["action"],
                                str(r["resource_id"]),
                                json.dumps(json.loads(r["detail"]),
                                           ensure_ascii=False, sort_keys=True)])
            if hashlib.sha256(payload.encode()).hexdigest() != r["entry_hash"]:
                return False
            if r["prev_hash"] != prev:
                return False
            prev = r["entry_hash"]
        return True

    # ---------- search tasks ----------
    def save_search_plan(self, tasks, actor="system"):
        n = 0
        for t in tasks:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO search_tasks(task_id,region_id,region_path,"
                "region_level,keywords,query_text,channel_id,phase,priority_score,"
                "status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (t["task_id"], t["region_id"], t["region_path"], t["region_level"],
                 json.dumps(t["keywords"], ensure_ascii=False), t["query_text"],
                 t["channel_id"], t["phase"], t["priority_score"], "pending", _now()))
            n += cur.rowcount
        self.conn.commit()
        self._audit(actor, "search_plan_saved", None, {"tasks_inserted": n})
        return n

    def record_search(self, task_id, searched_by, outcome, note=""):
        if outcome not in ("searched_no_result","searched_found_candidate",
                           "searched_inconclusive"):
            raise ValueError(f"invalid_search_outcome:{outcome}")
        cur = self.conn.execute(
            "UPDATE search_tasks SET status=?,searched_by=?,searched_at=?,"
            "result_note=? WHERE task_id=?",
            (outcome, searched_by, _now(), note, task_id))
        self.conn.commit()
        if cur.rowcount == 0:
            raise ValueError(f"search_task_not_found:{task_id}")
        self._audit(searched_by, "search_recorded", None,
                    {"task_id": task_id, "outcome": outcome})

    # ---------- resources ----------
    def register_resource(self, *, url, channel_id, title=UNKNOWN,
            creator_name=UNKNOWN, creator_region=UNKNOWN, published_at=UNKNOWN,
            content_type=UNKNOWN, candidate_province=UNKNOWN,
            candidate_city=UNKNOWN, candidate_county=UNKNOWN,
            candidate_township=UNKNOWN, candidate_dialect_point=UNKNOWN,
            region_basis=UNKNOWN, region_confidence=UNKNOWN,
            speaker_info=UNKNOWN, speaker_credibility=UNKNOWN,
            has_audio=UNKNOWN, has_video=UNKNOWN, has_subtitles=UNKNOWN,
            multi_speaker_possible=UNKNOWN, background_music_or_film=UNKNOWN,
            source_evidence=UNKNOWN, data_origin="production_candidate",
            access_method="manual_public_page_registration",
            file_bytes=None, legal_acquisition_basis=None,
            submitted_by="registrar", on_duplicate="reject",
            creator_identity_status=None, original_source_ref=None,
            repost_of_resource_id=None, identity_basis="",
            identity_evidence_id=None):
        check_access_method(access_method)
        if channel_id not in {c["id"] for c in load_channels()}:
            raise ValueError(f"unknown_channel:{channel_id}")
        if data_origin not in ("production_candidate","synthetic_fixture"):
            raise ValueError(f"invalid_data_origin:{data_origin}")
        if creator_identity_status is None:
            # A known display name is only a *claimed* identity until
            # independently confirmed; no name means unknown identity.
            creator_identity_status = ("claimed"
                if creator_name and creator_name != UNKNOWN else "unknown")
        if creator_identity_status not in CREATOR_IDENTITY_STATUSES:
            raise ValueError(
                f"invalid_creator_identity_status:{creator_identity_status}")
        if creator_identity_status == "confirmed" or identity_evidence_id:
            # S05-A.2: confirmed identity requires a real, approved
            # identity-evidence record belonging to THIS resource plus
            # independent identity review (confirm_creator_identity).
            # It can never be self-declared at registration, and a bare
            # identity_basis string is not verification.  A known
            # display name alone is only "claimed" (待核验).
            raise GateError([
                "confirmed_identity_cannot_be_self_declared_"
                "identity_basis_string_alone_is_not_verification_"
                "use_confirm_creator_identity_with_approved_"
                "identity_evidence_record"])
        normalized = normalize_url(url)
        fsha = None
        if file_bytes is not None:
            if not legal_acquisition_basis:
                raise ComplianceError(
                    "file_sha256_requires_legal_acquisition_basis")
            fsha = file_sha256(file_bytes)
        existing = self.conn.execute(
            "SELECT id FROM resources WHERE normalized_url=?",
            (normalized,)).fetchone()
        if existing:
            self._audit(submitted_by, "duplicate_url_rejected", existing[0],
                        {"normalized_url": normalized})
            if on_duplicate == "link":
                return {"id": existing[0], "duplicate": True,
                        "reason": "normalized_url"}
            raise DuplicateError(existing[0], "normalized_url")
        rid = _id("res")
        region_status = ("unknown" if candidate_province == UNKNOWN
                         and candidate_dialect_point == UNKNOWN else "candidate")
        authenticity = ("synthetic_fixture" if data_origin=="synthetic_fixture"
                        else "unknown")
        now = _now()
        self.conn.execute(
            "INSERT INTO resources(id,original_url,normalized_url,"
            "url_fingerprint,title,title_fingerprint,channel_id,creator_name,"
            "creator_region,published_at,discovered_at,content_type,"
            "candidate_province,candidate_city,candidate_county,"
            "candidate_township,candidate_dialect_point,region_basis,"
            "region_confidence,region_status,speaker_info,speaker_credibility,"
            "has_audio,has_video,has_subtitles,multi_speaker_possible,"
            "background_music_or_film,source_evidence,authorization_status,"
            "gate_state,authenticity_status,verification_status,data_origin,"
            "dedup_fingerprint,file_sha256,legal_acquisition_basis,"
            "access_method,submitted_by,created_at,updated_at,"
            "creator_identity_status,original_source_ref,"
            "repost_of_resource_id,identity_basis,identity_evidence_id,"
            "identity_reviewer,identity_reviewed_at,identity_revoked_at,"
            "identity_revocation_reason) VALUES ("
            + ",".join("?"*49) + ")",
            (rid, url, normalized, url_fingerprint(normalized), title,
             title_fingerprint(title), channel_id, creator_name, creator_region,
             published_at, now, content_type, candidate_province, candidate_city,
             candidate_county, candidate_township, candidate_dialect_point,
             region_basis, region_confidence, region_status, speaker_info,
             speaker_credibility, has_audio, has_video, has_subtitles,
             multi_speaker_possible, background_music_or_film, source_evidence,
             "none", "A", authenticity, "unverified", data_origin,
             dedup_fingerprint(normalized, title, creator_name), fsha,
             legal_acquisition_basis, access_method, submitted_by, now, now,
             creator_identity_status, original_source_ref,
             repost_of_resource_id, identity_basis, None, None, None,
             None, None))
        self.conn.commit()
        self._audit(submitted_by, "resource_registered", rid,
                    {"channel_id": channel_id, "gate_state": "A",
                     "data_origin": data_origin})
        dups = self._scan_duplicates_for(rid)
        return {"id": rid, "duplicate": False, "duplicate_candidates": dups,
                "gate_state": "A", "normalized_url": normalized}

    def get_resource(self, rid):
        row = self.conn.execute("SELECT * FROM resources WHERE id=?",
                                (rid,)).fetchone()
        if row is None:
            raise ValueError(f"resource_not_found:{rid}")
        return dict(row)

    def add_speaker(self, rid, speaker_label=UNKNOWN, speaker_region=UNKNOWN,
                    credibility=UNKNOWN, relation_to_creator=UNKNOWN,
                    personal_info_consent_status="unknown", notes=""):
        self.get_resource(rid)
        sid = _id("spk")
        self.conn.execute("INSERT INTO resource_speakers VALUES (?,?,?,?,?,?,?,?)",
            (sid, rid, speaker_label, speaker_region, credibility,
             relation_to_creator, personal_info_consent_status, notes))
        self.conn.commit()
        self._audit("registrar", "speaker_added", rid,
                    {"speaker_id": sid, "speaker_region": speaker_region})
        return sid

    def speakers(self, rid):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM resource_speakers WHERE resource_id=?", (rid,))]

    # ---------- duplicates / conflicts ----------
    def _scan_duplicates_for(self, rid):
        me = self.get_resource(rid)
        found = []
        others = [dict(r) for r in self.conn.execute(
            "SELECT * FROM resources WHERE id!=?", (rid,))]
        my_speakers = {s["speaker_label"] for s in self.speakers(rid)
                       if s["speaker_label"] != UNKNOWN}
        for o in others:
            reasons = []
            if (me["title_fingerprint"] != UNKNOWN
                    and me["title_fingerprint"] == o["title_fingerprint"]):
                reasons.append("same_title_fingerprint_repost_clue")
            if me["file_sha256"] and me["file_sha256"] == o["file_sha256"]:
                reasons.append("same_file_sha256")
            other_speakers = {s["speaker_label"] for s in self.speakers(o["id"])
                              if s["speaker_label"] != UNKNOWN}
            if my_speakers & other_speakers:
                reasons.append("same_speaker_across_resources")
                if (me["candidate_province"] != UNKNOWN
                        and o["candidate_province"] != UNKNOWN
                        and me["candidate_province"] != o["candidate_province"]):
                    reasons.append("speaker_region_conflict")
            if (me["title_fingerprint"] != UNKNOWN
                    and me["title_fingerprint"] == o["title_fingerprint"]
                    and me["candidate_dialect_point"] != UNKNOWN
                    and o["candidate_dialect_point"] != UNKNOWN
                    and me["candidate_dialect_point"]
                        != o["candidate_dialect_point"]):
                reasons.append("dialect_point_conflict")
            for reason in reasons:
                cid = _id("dup")
                self.conn.execute(
                    "INSERT INTO duplicate_candidates(id,resource_id,"
                    "other_resource_id,reason,detail,created_at)"
                    " VALUES (?,?,?,?,?,?)",
                    (cid, rid, o["id"], reason,
                     f"{me['channel_id']} vs {o['channel_id']}", _now()))
                found.append({"candidate_id": cid, "other_id": o["id"],
                              "reason": reason})
        self.conn.commit()
        return found

    def duplicate_candidates(self, status="pending_review"):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM duplicate_candidates WHERE status=?", (status,))]

    def region_conflicts(self):
        out = []
        for r in self.conn.execute("SELECT * FROM resources"):
            r = dict(r)
            for s in self.speakers(r["id"]):
                if (s["speaker_region"] != UNKNOWN
                        and r["candidate_province"] != UNKNOWN
                        and s["speaker_region"] != r["candidate_province"]):
                    out.append({"resource_id": r["id"],
                                "type": "speaker_vs_candidate_region",
                                "speaker_region": s["speaker_region"],
                                "candidate_province": r["candidate_province"]})
                if (r["creator_region"] != UNKNOWN
                        and s["speaker_region"] != UNKNOWN
                        and r["creator_region"] != s["speaker_region"]):
                    out.append({"resource_id": r["id"],
                                "type": "creator_region_differs_from_speaker",
                                "creator_region": r["creator_region"],
                                "speaker_region": s["speaker_region"],
                                "note": "创作者所在地不得代替说话人所在地"})
        return out

    # ---------- evidence ----------
    def submit_evidence(self, rid, kind, submitted_by, data=None,
                        claimed_sha256=None, storage_ref=None,
                        trusted_store_root=None, grantor_type=None,
                        grantor_label=None, covered_scopes=None,
                        source_url=None, content_version=None,
                        data_origin="production_candidate",
                        extractor_version=None):
        res = self.get_resource(rid)
        if data_origin not in ("production_candidate",
                               "synthetic_fixture"):
            raise ValueError(f"invalid_data_origin:{data_origin}")
        if res["data_origin"] == "synthetic_fixture":
            data_origin = "synthetic_fixture"
        # S05-A.1: authorization evidence must declare whose rights it
        # covers and which scopes; undeclared/unrelated evidence can
        # never support an authorization (see _validate_evidence_binding).
        ev_grantor_type = _evidence_grantor_type(kind, grantor_type)
        if grantor_type is not None and grantor_type not in GRANTOR_TYPES:
            raise ValueError(f"invalid_evidence_grantor_type:{grantor_type}")
        if covered_scopes is not None:
            bad = set(covered_scopes) - set(AUTH_SCOPES)
            if bad:
                raise ValueError(f"unknown_covered_scopes:{sorted(bad)}")
        eid = _id("ev")
        if data is not None:
            actual = file_sha256(data)
            if claimed_sha256 and claimed_sha256 != actual:
                self._audit(submitted_by, "evidence_hash_mismatch_rejected",
                            rid, {"claimed": claimed_sha256, "actual": actual})
                raise ValueError("evidence_sha256_mismatch_recomputed_from_bytes")
            method, sha, size, status = "bytes_recomputed", actual, len(data), "pending_review"
        elif storage_ref and trusted_store_root:
            root = pathlib.Path(trusted_store_root).resolve()
            path = (root / storage_ref).resolve()
            if root not in path.parents and path != root:
                raise ComplianceError("storage_ref_outside_trusted_store")
            blob = path.read_bytes()
            actual = file_sha256(blob)
            if claimed_sha256 and claimed_sha256 != actual:
                raise ValueError("evidence_sha256_mismatch_recomputed_from_store")
            method, sha, size, status = "trusted_store_recomputed", actual, len(blob), "pending_review"
        elif claimed_sha256:
            method, sha, size, status = "hash_only_claim", claimed_sha256, None, "pending_unverified"
        else:
            raise ValueError("evidence_requires_bytes_or_trusted_store_or_claim")
        self.conn.execute(
            "INSERT INTO evidence_files(id,resource_id,kind,sha256,size_bytes,"
            "storage_ref,submitted_by,verification_method,review_status,"
            "reviewer,created_at,reviewed_at,review_note,grantor_type,"
            "grantor_label,covered_scopes,source_url,content_version,"
            "data_origin,extractor_version) VALUES ("
            + ",".join("?"*20) + ")",
            (eid, rid, kind, sha, size, storage_ref, submitted_by, method,
             status, None, _now(), None, "", ev_grantor_type, grantor_label,
             json.dumps(sorted(covered_scopes))
             if covered_scopes is not None else None,
             source_url, content_version, data_origin, extractor_version))
        self.conn.commit()
        self._audit(submitted_by, "evidence_submitted", rid,
                    {"evidence_id": eid, "method": method, "status": status})
        return {"id": eid, "sha256": sha, "review_status": status,
                "verification_method": method,
                "grantor_type": ev_grantor_type,
                "grantor_label": grantor_label,
                "covered_scopes": (sorted(covered_scopes)
                                   if covered_scopes is not None else None),
                "source_url": source_url,
                "content_version": content_version,
                "data_origin": data_origin,
                "extractor_version": extractor_version}

    def review_evidence(self, evidence_id, reviewer, decision, note=""):
        row = self.conn.execute("SELECT * FROM evidence_files WHERE id=?",
                                (evidence_id,)).fetchone()
        if row is None:
            raise ValueError(f"evidence_not_found:{evidence_id}")
        row = dict(row)
        if decision not in ("approved","rejected","revoked"):
            raise ValueError(f"invalid_decision:{decision}")
        if reviewer == row["submitted_by"]:
            self._audit(reviewer, "evidence_self_review_rejected",
                        row["resource_id"], {"evidence_id": evidence_id})
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        if decision == "approved" and row["verification_method"] == "hash_only_claim":
            self._audit(reviewer, "evidence_hash_only_approval_rejected",
                        row["resource_id"], {"evidence_id": evidence_id})
            raise GateError(["hash_only_evidence_cannot_be_approved_bytes_required"])
        self.conn.execute(
            "UPDATE evidence_files SET review_status=?,reviewer=?,reviewed_at=?,"
            "review_note=? WHERE id=?",
            (decision, reviewer, _now(), note, evidence_id))
        self.conn.commit()
        self._audit(reviewer, "evidence_reviewed", row["resource_id"],
                    {"evidence_id": evidence_id, "decision": decision})
        if decision in ("rejected", "revoked"):
            # S05-A.2: withdrawn/invalidated evidence downgrades every
            # dependent conclusion (identity, speech comparison,
            # cross-validation, authorization gate).
            self._on_evidence_invalidated(
                evidence_id, reviewer,
                note or f"evidence_{decision}")
        return decision

    def revoke_evidence(self, evidence_id, actor, reason=""):
        """Withdraw/invalidate evidence and cascade downgrades."""
        return self.review_evidence(evidence_id, actor, "revoked",
                                    reason or "evidence_revoked")

    def get_evidence(self, evidence_id):
        row = self.conn.execute(
            "SELECT * FROM evidence_files WHERE id=?",
            (evidence_id,)).fetchone()
        if row is None:
            raise ValueError(f"evidence_not_found:{evidence_id}")
        return dict(row)

    def _approved_evidence_ids(self, rid):
        return {r[0] for r in self.conn.execute(
            "SELECT id FROM evidence_files WHERE resource_id=? "
            "AND review_status='approved'", (rid,))}

    # ---------- creator identity (S05-A.2) ----------
    def _identity_evidence_valid(self, res):
        """True only with a real approved identity-evidence record
        bound to this resource.  A bare identity_basis string, a
        missing/other-resource/unapproved/wrong-kind/synthetic
        evidence record, or a revoked identity never counts."""
        eid = res.get("identity_evidence_id")
        if not eid or res.get("identity_revoked_at"):
            return False
        row = self.conn.execute(
            "SELECT * FROM evidence_files WHERE id=?", (eid,)).fetchone()
        if row is None:
            return False
        ev = dict(row)
        if ev["resource_id"] != res["id"]:
            return False
        if ev["kind"] not in IDENTITY_EVIDENCE_KINDS:
            return False
        if ev["review_status"] != "approved":
            return False
        if ev["verification_method"] == "hash_only_claim":
            return False
        if res.get("data_origin") == "production_candidate" and \
                (ev.get("data_origin") == "synthetic_fixture"):
            return False
        reviewer = res.get("identity_reviewer")
        if not reviewer or reviewer in (ev["submitted_by"],
                                        res.get("submitted_by"),
                                        res.get("creator_name")):
            return False
        if not ev.get("reviewer") or ev["reviewer"] in (
                ev["submitted_by"], res.get("creator_name")):
            return False
        return True

    def effective_identity_status(self, res):
        """confirmed only with valid bound identity evidence;
        otherwise a known display name is claimed (待核验) and no
        name is unknown.  Legacy rows claiming confirmed with only
        a string basis are downgraded to claimed here."""
        if res.get("creator_identity_status") == "confirmed" and \
                self._identity_evidence_valid(res):
            return "confirmed"
        name = (res.get("creator_name") or UNKNOWN).strip()
        if name and name.lower() != UNKNOWN:
            return "claimed"
        return "unknown"

    def confirm_creator_identity(self, rid, evidence_id, reviewer,
                                 basis=""):
        """Confirm creator identity from a real evidence record.
        identity_basis is a note only; the evidence record is the
        verification.  Reviewer must be independent of the evidence
        submitter, the resource submitter and the creator."""
        res = self.get_resource(rid)
        reasons = []
        row = self.conn.execute(
            "SELECT * FROM evidence_files WHERE id=?",
            (evidence_id,)).fetchone() if evidence_id else None
        if row is None:
            reasons.append(
                f"identity_evidence_not_found:{evidence_id}_"
                "identity_basis_string_alone_is_not_verification")
            ev = {}
        else:
            ev = dict(row)
            if ev["resource_id"] != rid:
                reasons.append("identity_evidence_belongs_to_other_resource")
            if ev["kind"] not in IDENTITY_EVIDENCE_KINDS:
                reasons.append("identity_evidence_kind_mismatch:"
                               + str(ev["kind"]))
            if ev["review_status"] != "approved":
                reasons.append("identity_evidence_not_independently_approved:"
                               + str(ev["review_status"]))
            if ev["verification_method"] == "hash_only_claim":
                reasons.append("identity_evidence_hash_only_cannot_confirm")
            if res["data_origin"] == "production_candidate" and \
                    ev.get("data_origin") == "synthetic_fixture":
                reasons.append(
                    "synthetic_fixture_identity_evidence_cannot_confirm_real")
            if not ev.get("reviewer") or ev["reviewer"] in (
                    ev["submitted_by"], res["creator_name"]):
                reasons.append("identity_evidence_reviewer_not_independent")
        if not reviewer or reviewer in (ev.get("submitted_by"),
                                        res["submitted_by"],
                                        res["creator_name"]):
            reasons.append("identity_reviewer_not_independent_"
                           "self_review_forbidden")
        if not res["creator_name"] or res["creator_name"] == UNKNOWN:
            reasons.append("cannot_confirm_unknown_creator_name")
        if reasons:
            self._audit(reviewer, "creator_identity_confirm_rejected", rid,
                        {"evidence_id": evidence_id, "reasons": reasons})
            raise GateError(reasons)
        self.conn.execute(
            "UPDATE resources SET creator_identity_status='confirmed',"
            "identity_evidence_id=?,identity_reviewer=?,"
            "identity_reviewed_at=?,identity_revoked_at=NULL,"
            "identity_revocation_reason=NULL,identity_basis=?,"
            "updated_at=? WHERE id=?",
            (evidence_id, reviewer, _now(),
             basis or res.get("identity_basis") or "", _now(), rid))
        self.conn.execute(
            "INSERT INTO identity_reviews VALUES (?,?,?,?,?,?,?)",
            (_id("idr"), rid, evidence_id, reviewer, "confirmed",
             basis, _now()))
        self.conn.commit()
        self._audit(reviewer, "creator_identity_confirmed", rid,
                    {"evidence_id": evidence_id,
                     "evidence_sha256": ev.get("sha256")})
        self._refresh_cross_validations_for_resource(rid, reviewer)
        return {"resource_id": rid, "creator_identity_status": "confirmed",
                "identity_evidence_id": evidence_id,
                "identity_reviewer": reviewer}

    def revoke_creator_identity(self, rid, actor, reason="",
                                downgrade_to=None):
        """Revoke identity confirmation; statistics and dependent
        cross-validation conclusions are recomputed/downgraded."""
        res = self.get_resource(rid)
        if downgrade_to is None:
            downgrade_to = ("claimed" if res["creator_name"]
                            and res["creator_name"] != UNKNOWN
                            else "unknown")
        if downgrade_to not in ("claimed", "unknown"):
            raise ValueError(f"invalid_identity_downgrade:{downgrade_to}")
        self.conn.execute(
            "UPDATE resources SET creator_identity_status=?,"
            "identity_revoked_at=?,identity_revocation_reason=?,"
            "updated_at=? WHERE id=?",
            (downgrade_to, _now(), reason or "identity_review_revoked",
             _now(), rid))
        self.conn.execute(
            "INSERT INTO identity_reviews VALUES (?,?,?,?,?,?,?)",
            (_id("idr"), rid, res.get("identity_evidence_id"), actor,
             "revoked", reason, _now()))
        self.conn.commit()
        self._audit(actor, "creator_identity_revoked", rid,
                    {"downgrade_to": downgrade_to, "reason": reason})
        refreshed = self._refresh_cross_validations_for_resource(rid, actor)
        return {"resource_id": rid,
                "creator_identity_status": downgrade_to,
                "effective_identity_status": self.effective_identity_status(
                    self.get_resource(rid)),
                "refreshed_cross_validations": refreshed}

    # ---------- authorization ----------
    def _validate_evidence_binding(self, rid, grantor_type, grantor_label,
                                   scopes, recorded_by, evidence_id,
                                   exclude_authorization_id=None):
        """S05-A.1 evidence binding. Returns list of rejection reasons
        (empty = binding valid). Checks, in order: evidence exists,
        belongs to this resource, independently approved (reviewer is
        neither submitter, recorder nor grantor), evidence grantor
        type matches authorization grantor type (creator evidence
        cannot impersonate speaker/third-party and vice versa),
        grantor label matches when declared, declared covered scopes
        cover every requested scope, and the same evidence is not
        already bound to another authorization."""
        reasons = []
        if not evidence_id:
            return ["authorization_evidence_missing_cannot_enter_B"]
        row = self.conn.execute(
            "SELECT * FROM evidence_files WHERE id=?",
            (evidence_id,)).fetchone()
        if row is None:
            return [f"authorization_evidence_not_found:{evidence_id}"]
        ev = dict(row)
        if ev["resource_id"] != rid:
            reasons.append("authorization_evidence_belongs_to_other_resource")
        if ev["review_status"] != "approved":
            reasons.append("authorization_evidence_not_independently_approved:"
                           + str(ev["review_status"]))
        reviewer = ev.get("reviewer")
        if not reviewer or reviewer in (ev["submitted_by"], recorded_by,
                                        grantor_label):
            reasons.append("authorization_evidence_reviewer_not_independent")
        ev_type = _evidence_grantor_type(ev["kind"], ev.get("grantor_type"))
        if ev_type is None:
            reasons.append("authorization_evidence_type_unrelated_or_undeclared:"
                           + str(ev["kind"]))
        elif ev_type != grantor_type:
            reasons.append(
                f"authorization_evidence_grantor_type_mismatch:"
                f"evidence_is_{ev_type}_not_{grantor_type}")
        ev_label = ev.get("grantor_label")
        if ev_label and grantor_label and \
                str(ev_label).strip().lower() != str(grantor_label).strip().lower():
            reasons.append("authorization_evidence_grantor_label_mismatch:"
                           f"{ev_label}!={grantor_label}")
        covered_raw = ev.get("covered_scopes")
        if covered_raw is None:
            reasons.append("authorization_evidence_covered_scopes_undeclared")
        else:
            try:
                covered = set(json.loads(covered_raw))
            except Exception:
                covered = set()
                reasons.append("authorization_evidence_covered_scopes_corrupt")
            missing = sorted(set(scopes) - covered)
            if missing:
                reasons.append("authorization_evidence_scope_not_covered:"
                               + ",".join(missing))
        bound = self.conn.execute(
            "SELECT id,grantor_type FROM authorizations WHERE evidence_id=?",
            (evidence_id,)).fetchall()
        for b in bound:
            if exclude_authorization_id and b[0] == exclude_authorization_id:
                continue
            reasons.append(
                "authorization_evidence_already_bound_to_another_authorization:"
                f"{b[0]}:{b[1]}_evidence_cannot_impersonate_multiple_rights_holders")
        return reasons

    def record_authorization(self, rid, grantor_type, grantor_label, scopes,
                             recorded_by, evidence_id=None, valid_from=None,
                             valid_until=None, withdrawal_conditions="",
                             status="granted"):
        self.get_resource(rid)
        if grantor_type not in GRANTOR_TYPES:
            raise ValueError(f"invalid_grantor_type:{grantor_type}")
        scopes = list(scopes or [])
        bad = set(scopes) - set(AUTH_SCOPES)
        if bad:
            raise ValueError(f"unknown_auth_scopes:{sorted(bad)}")
        if status not in ("granted","pending","not_applicable","withdrawn"):
            raise ValueError(f"invalid_auth_status:{status}")
        # Voice-purpose scopes are the speaker's alone: a creator or
        # third party cannot grant voice cloning / synthetic timbre /
        # external voice generation for someone else's voice.
        voice = sorted(set(scopes) & set(VOICE_PURPOSE_SCOPES))
        if voice and grantor_type != "speaker":
            self._audit(recorded_by, "authorization_rejected_voice_purpose",
                        rid, {"grantor_type": grantor_type, "scopes": voice})
            raise GateError([
                "voice_purpose_authorization_speaker_only:"
                + ",".join(voice)
                + f":grantor_is_{grantor_type}"])
        if status in ("granted", "not_applicable"):
            if not grantor_label or grantor_label == UNKNOWN:
                raise GateError([
                    f"{grantor_type}_authorization_grantor_label_unknown"])
            reasons = self._validate_evidence_binding(
                rid, grantor_type, grantor_label, scopes, recorded_by,
                evidence_id)
            if reasons:
                self._audit(recorded_by, "authorization_rejected_evidence_binding",
                            rid, {"grantor_type": grantor_type,
                                  "evidence_id": evidence_id,
                                  "reasons": reasons})
                raise GateError(reasons)
        elif evidence_id:
            # Even a pending record may not point at bogus evidence.
            row = self.conn.execute(
                "SELECT resource_id FROM evidence_files WHERE id=?",
                (evidence_id,)).fetchone()
            if row is None:
                raise GateError(
                    [f"authorization_evidence_not_found:{evidence_id}"])
            if row[0] != rid:
                raise GateError(
                    ["authorization_evidence_belongs_to_other_resource"])
        aid = _id("auth")
        self.conn.execute(
            "INSERT INTO authorizations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, rid, grantor_type, grantor_label,
             json.dumps(sorted(scopes)), status, valid_from, valid_until,
             withdrawal_conditions, evidence_id, recorded_by, _now(), None, None))
        self.conn.commit()
        self._audit(recorded_by, "authorization_recorded", rid,
                    {"authorization_id": aid, "grantor_type": grantor_type,
                     "scopes": sorted(scopes), "status": status,
                     "evidence_id": evidence_id})
        return aid

    def authorizations(self, rid):
        out = []
        for r in self.conn.execute(
                "SELECT * FROM authorizations WHERE resource_id=?", (rid,)):
            d = dict(r); d["scopes"] = json.loads(d["scopes"]); out.append(d)
        return out

    def _active_authorizations(self, rid, today=None):
        today = today or time.strftime("%Y-%m-%d", time.gmtime())
        active = []
        for a in self.authorizations(rid):
            if a["status"] not in ("granted","not_applicable"):
                continue
            if a["valid_until"] and a["valid_until"] < today:
                continue
            if a["valid_from"] and a["valid_from"] > today:
                continue
            active.append(a)
        return active

    def _authorization_binding_valid(self, a):
        """Re-validate a stored authorization's evidence binding.
        Legacy or directly-inserted rows without a valid binding
        never count as granted (defense in depth)."""
        if a["status"] == "not_applicable":
            return not self._validate_evidence_binding(
                a["resource_id"], a["grantor_type"], a["grantor_label"],
                a["scopes"], a["recorded_by"], a["evidence_id"],
                exclude_authorization_id=a["id"])
        if a["status"] != "granted":
            return False
        return not self._validate_evidence_binding(
            a["resource_id"], a["grantor_type"], a["grantor_label"],
            a["scopes"], a["recorded_by"], a["evidence_id"],
            exclude_authorization_id=a["id"])

    def _scope_granted(self, rid, scope, grantor_type=None):
        return any(scope in a["scopes"] and a["status"] == "granted"
                   and self._authorization_binding_valid(a)
                   for a in self._active_authorizations(rid)
                   if grantor_type is None or a["grantor_type"] == grantor_type)

    def speaker_scope_status(self, rid):
        """Per-scope speaker authorization status (S05-A.1 split).
        Each scope is judged only on the speaker's own validly-bound
        authorization; creator authorization and licenses are
        reported separately and never substitute."""
        return {scope: self._scope_granted(rid, scope,
                                           grantor_type="speaker")
                for scope in SPEAKER_D_SCOPES + VOICE_PURPOSE_SCOPES}

    def assert_speaker_scope_allowed(self, rid, scope, actor="system"):
        if scope not in SPEAKER_D_SCOPES + VOICE_PURPOSE_SCOPES:
            raise ValueError(f"not_a_speaker_scope:{scope}")
        if self._scope_granted(rid, scope, grantor_type="speaker"):
            return True
        self._audit(actor, "speaker_scope_rejected", rid, {"scope": scope})
        raise GateError([
            f"speaker_{scope}_not_authorized_creator_or_license_cannot_substitute"])

    def assert_voice_purpose_allowed(self, rid, purpose, actor="system"):
        """Voice cloning / synthetic timbre / external voice
        generation each need their own explicit speaker purpose
        authorization; ai_training does not imply any of them."""
        if purpose not in VOICE_PURPOSE_SCOPES:
            raise ValueError(f"not_a_voice_purpose:{purpose}")
        if self._scope_granted(rid, purpose, grantor_type="speaker"):
            return True
        self._audit(actor, "voice_purpose_rejected", rid,
                    {"purpose": purpose})
        raise GateError([
            f"speaker_{purpose}_purpose_not_authorized_"
            "ai_training_does_not_imply_voice_purpose"])

    # ---------- reviews / gates ----------
    def record_review(self, rid, review_type, reviewer, decision, note=""):
        res = self.get_resource(rid)
        if reviewer == res["submitted_by"]:
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        if decision not in ("approved","rejected"):
            raise ValueError(f"invalid_decision:{decision}")
        vid = _id("rev")
        self.conn.execute("INSERT INTO reviews VALUES (?,?,?,?,?,?,?)",
                          (vid, rid, review_type, reviewer, decision, note, _now()))
        self.conn.commit()
        self._audit(reviewer, "review_recorded", rid,
                    {"review_type": review_type, "decision": decision})
        return vid

    def _has_approved_review(self, rid, review_type):
        return self.conn.execute(
            "SELECT COUNT(*) FROM reviews WHERE resource_id=? AND review_type=? "
            "AND decision='approved'", (rid, review_type)).fetchone()[0] > 0

    def gate_blockers(self, rid, target):
        res = self.get_resource(rid)
        reasons = []
        order = {"A":0,"B":1,"C":2,"D":3}
        if target not in order:
            return [f"invalid_gate_state:{target}"]
        if order[target] != order[res["gate_state"]] + 1:
            reasons.append(f"gate_transition_must_be_sequential:"
                           f"{res['gate_state']}->{target}")
        approved_ev = self._approved_evidence_ids(rid)
        if target == "B":
            active = self._active_authorizations(rid)
            for gt in GRANTOR_TYPES:
                rows = [a for a in active if a["grantor_type"] == gt]
                if not rows:
                    reasons.append(f"missing_{gt}_authorization_check")
                    continue
                # Re-validate the full evidence binding, not merely
                # "some approved evidence id is attached".
                if not any(self._authorization_binding_valid(a)
                           for a in rows):
                    detail = []
                    for a in rows:
                        detail += self._validate_evidence_binding(
                            rid, gt, a["grantor_label"], a["scopes"],
                            a["recorded_by"], a["evidence_id"],
                            exclude_authorization_id=a["id"])
                    reasons.append(
                        f"{gt}_authorization_evidence_binding_invalid:"
                        + ";".join(sorted(set(detail))))
            if not self._scope_granted(rid, "personal_info_processing",
                                       grantor_type="speaker"):
                reasons.append("speaker_personal_info_consent_missing_"
                               "creator_authorization_cannot_substitute")
            if not self._scope_granted(rid, "browse", grantor_type="creator") \
               and not self._license_allows(rid, "download_save"):
                reasons.append("creator_authorization_or_license_missing")
        elif target == "C":
            for rt in ("authenticity","dialect_point","speaker","speech_content"):
                if not self._has_approved_review(rid, rt):
                    reasons.append(f"missing_approved_{rt}_review")
            if res["region_status"] != "confirmed":
                reasons.append("region_not_confirmed_by_manual_review")
            if res["authenticity_status"] not in ("verified_real",
                                                  "synthetic_fixture"):
                reasons.append("authenticity_not_verified")
        elif target == "D":
            # Underlying-work rights: creator authorization OR a
            # per-use license permission, judged scope by scope.
            for scope in ("download_save","audio_extraction","transcription",
                          "manual_annotation","ai_training"):
                if not (self._scope_granted(rid, scope,
                                            grantor_type="creator")
                        or self._scope_granted(rid, scope,
                                               grantor_type="third_party")
                        or self._license_allows(rid, scope)):
                    reasons.append(
                        f"missing_creator_or_license_scope:{scope}")
            # Speaker rights: EACH scope separately, speaker's own
            # authorization only.  Personal-information consent does
            # not imply voice AI-training consent; creator consent
            # and licenses never substitute.  Any missing speaker
            # scope blocks D.
            for scope in SPEAKER_D_SCOPES:
                if not self._scope_granted(rid, scope,
                                           grantor_type="speaker"):
                    reasons.append(
                        f"speaker_{scope}_not_authorized_cannot_enter_D")
            if not self._has_approved_review(rid, "data_quality"):
                reasons.append("missing_approved_data_quality_review")
            if not approved_ev:
                reasons.append("missing_approved_source_evidence")
            if not res["file_sha256"] or not res["legal_acquisition_basis"]:
                reasons.append("legally_obtained_file_sha256_missing")
        return reasons

    def _approved_license_check(self, rid):
        row = self.conn.execute(
            "SELECT * FROM license_checks WHERE resource_id=? "
            "AND review_status='approved' ORDER BY created_at DESC LIMIT 1",
            (rid,)).fetchone()
        return dict(row) if row is not None else None

    def _license_allows(self, rid, scope):
        """Per-use license permission.  Each use is judged on its own
        entry in the license permission table -- download/transcription/
        annotation are NOT mapped onto ai_training.  Speaker-only
        uses are never granted by a license."""
        row = self._approved_license_check(rid)
        if row is None:
            return False
        use = normalize_use(scope)
        lic = row["license_type"]
        if lic in ("none","unknown","custom"):
            return False
        if row.get("gated") and not row.get("gated_terms_accepted"):
            return False
        if row.get("manual_review_required") and \
                not row.get("conditions_acknowledged"):
            return False
        result = evaluate_license(
            lic, use if use in ("download_save","transcription",
                                "manual_annotation","audio_extraction",
                                "ai_training","commercial_use",
                                "public_display","redistribution",
                                "personal_info_processing",
                                "voice_cloning","synthetic_voice_timbre",
                                "external_voice_generation")
            else "ai_training",
            contains_third_party_voice=bool(
                row.get("contains_third_party_voice")))
        if use not in result["permissions"]:
            return False
        return bool(result["permissions"][use])

    def confirm_region(self, rid, reviewer, province, city=UNKNOWN,
                       county=UNKNOWN, township=UNKNOWN,
                       dialect_point=UNKNOWN, basis="manual_review"):
        res = self.get_resource(rid)
        if reviewer == res["submitted_by"]:
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        if province == UNKNOWN or dialect_point == UNKNOWN:
            raise GateError(["cannot_confirm_unknown_region_or_dialect_point"])
        self.conn.execute(
            "UPDATE resources SET candidate_province=?,candidate_city=?,"
            "candidate_county=?,candidate_township=?,"
            "candidate_dialect_point=?,region_basis=?,region_status='confirmed',"
            "updated_at=? WHERE id=?",
            (province, city, county, township, dialect_point, basis, _now(), rid))
        self.conn.commit()
        self.record_review(rid, "dialect_point", reviewer, "approved",
                           f"region confirmed: {province}/{dialect_point}")
        self._audit(reviewer, "region_confirmed", rid,
                    {"province": province, "dialect_point": dialect_point})

    def mark_authenticity(self, rid, reviewer, authenticity):
        res = self.get_resource(rid)
        if reviewer == res["submitted_by"]:
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        if res["data_origin"] == "synthetic_fixture" \
                and authenticity == "verified_real":
            raise GateError(["synthetic_fixture_cannot_become_verified_real"])
        if authenticity not in ("verified_real","synthetic_fixture"):
            raise ValueError(f"invalid_authenticity:{authenticity}")
        self.conn.execute(
            "UPDATE resources SET authenticity_status=?,updated_at=? WHERE id=?",
            (authenticity, _now(), rid))
        self.conn.commit()
        self.record_review(rid, "authenticity", reviewer, "approved", authenticity)

    def transition_gate(self, rid, target, actor):
        reasons = self.gate_blockers(rid, target)
        if reasons:
            self._audit(actor, "gate_transition_rejected", rid,
                        {"target": target, "reasons": reasons})
            raise GateError(reasons)
        self.conn.execute(
            "UPDATE resources SET gate_state=?,authorization_status=?,"
            "verification_status=?,updated_at=? WHERE id=?",
            (target, "granted" if target in "BCD" else "none",
             "verified" if target in "CD" else "unverified", _now(), rid))
        self.conn.commit()
        self._audit(actor, "gate_transition", rid, {"target": target})
        return target

    def withdraw_authorization(self, authorization_id, actor, reason):
        row = self.conn.execute("SELECT * FROM authorizations WHERE id=?",
                                (authorization_id,)).fetchone()
        if row is None:
            raise ValueError(f"authorization_not_found:{authorization_id}")
        rid = row["resource_id"]
        self.conn.execute(
            "UPDATE authorizations SET status='withdrawn',withdrawn_at=?,"
            "withdrawal_reason=? WHERE id=?", (_now(), reason, authorization_id))
        self.conn.execute(
            "UPDATE resources SET gate_state='A',authorization_status='withdrawn',"
            "verification_status='unverified',updated_at=? WHERE id=?",
            (_now(), rid))
        self.conn.commit()
        self._audit(actor, "authorization_withdrawn_gate_downgraded_to_A", rid,
                    {"authorization_id": authorization_id, "reason": reason})
        return "A"

    def expire_authorizations(self, today=None, actor="system"):
        today = today or time.strftime("%Y-%m-%d", time.gmtime())
        downgraded = []
        for a in self.conn.execute(
                "SELECT * FROM authorizations WHERE status='granted' "
                "AND valid_until IS NOT NULL AND valid_until<?", (today,)):
            rid = a["resource_id"]
            self.conn.execute(
                "UPDATE resources SET gate_state='A',"
                "authorization_status='expired',updated_at=? WHERE id=? "
                "AND gate_state!='A'", (_now(), rid))
            downgraded.append(rid)
        self.conn.commit()
        if downgraded:
            self._audit(actor, "authorization_expired_gate_downgraded", None,
                        {"resources": sorted(set(downgraded))})
        return sorted(set(downgraded))

    def is_production_trainable(self, rid):
        res = self.get_resource(rid)
        # Speaker AI-training authorization is explicit and separate:
        # personal-information consent alone, creator consent, or a
        # license never make a resource trainable.
        return (res["gate_state"] == "D"
                and res["data_origin"] == "production_candidate"
                and res["authenticity_status"] == "verified_real"
                and (self._scope_granted(rid, "ai_training",
                                         grantor_type="creator")
                     or self._license_allows(rid, "ai_training"))
                and all(self._scope_granted(rid, scope,
                                            grantor_type="speaker")
                        for scope in SPEAKER_D_SCOPES))

    def assert_training_allowed(self, rid, actor="system"):
        if not self.is_production_trainable(rid):
            res = self.get_resource(rid)
            self._audit(actor, "training_rejected_unauthorized", rid,
                        {"gate_state": res["gate_state"],
                         "data_origin": res["data_origin"]})
            raise GateError(["training_forbidden_until_gate_D_with_training_"
                             "permission_and_speaker_consent"])
        return True

    # ---------- license checks & lawful download records ----------
    def submit_license_check(self, rid, repository_ref, license_type,
                             submitted_by, license_bytes=None,
                             claimed_license_sha256=None, gated=False,
                             gated_terms_accepted=False,
                             contains_third_party_voice=False):
        self.get_resource(rid)
        ev = self.submit_evidence(rid, "license_text", submitted_by,
                                  data=license_bytes,
                                  claimed_sha256=claimed_license_sha256)
        result = evaluate_license(
            license_type,
            contains_third_party_voice=contains_third_party_voice)
        cid = _id("lic")
        self.conn.execute(
            "INSERT INTO license_checks(id,resource_id,repository_ref,"
            "license_type,license_evidence_id,license_snapshot_sha256,"
            "commercial_allowed,redistribution_allowed,ai_training_allowed,"
            "attribution_required,speaker_consent_separately_required,"
            "conclusion,submitted_by,reviewer,review_status,created_at,"
            "gated,gated_terms_accepted,permissions_json,"
            "manual_review_required,manual_review_reasons,"
            "contains_third_party_voice,conditions_acknowledged) "
            "VALUES (" + ",".join("?"*23) + ")",
            (cid, rid, repository_ref, normalize_license(license_type),
             ev["id"], ev["sha256"], int(result["commercial_allowed"]),
             int(result["redistribution_allowed"]),
             int(result["ai_training_allowed"]),
             int(result["attribution_required"]), 1,
             json.dumps(result, ensure_ascii=False), submitted_by, None,
             "pending_review", _now(), int(gated),
             int(gated_terms_accepted),
             json.dumps(result["permissions"], ensure_ascii=False),
             int(result["manual_review_required"]),
             json.dumps(result["manual_review_reasons"],
                        ensure_ascii=False),
             int(contains_third_party_voice), 0))
        self.conn.commit()
        self._audit(submitted_by, "license_check_submitted", rid,
                    {"license_check_id": cid, "license": result["license"],
                     "manual_review_required":
                         result["manual_review_required"],
                     "manual_review_reasons":
                         result["manual_review_reasons"]})
        return {"id": cid, "evidence_id": ev["id"],
                "license_snapshot_sha256": ev["sha256"], **result}

    def review_license_check(self, check_id, reviewer, decision,
                             conditions_acknowledged=False):
        row = self.conn.execute("SELECT * FROM license_checks WHERE id=?",
                                (check_id,)).fetchone()
        if row is None:
            raise ValueError(f"license_check_not_found:{check_id}")
        row = dict(row)
        if reviewer == row["submitted_by"]:
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        if decision == "approved":
            ev = self.conn.execute(
                "SELECT review_status FROM evidence_files WHERE id=?",
                (row["license_evidence_id"],)).fetchone()
            if not ev or ev[0] != "approved":
                raise GateError(["license_evidence_not_independently_approved_"
                                 "hash_only_or_pending_cannot_pass"])
            # NC/SA/ND/custom/third-party-voice conditions must be
            # explicitly acknowledged by the human reviewer; a bare
            # approval click does not clear them.
            if row.get("manual_review_required") and \
                    not conditions_acknowledged:
                self._audit(reviewer,
                            "license_manual_review_conditions_unacknowledged",
                            row["resource_id"],
                            {"license_check_id": check_id,
                             "reasons": row.get("manual_review_reasons")})
                raise GateError([
                    "license_manual_review_conditions_must_be_acknowledged:"
                    + str(row.get("manual_review_reasons"))])
        self.conn.execute(
            "UPDATE license_checks SET review_status=?,reviewer=?,"
            "conditions_acknowledged=? WHERE id=?",
            (decision, reviewer,
             int(bool(conditions_acknowledged)
                 or bool(row.get("conditions_acknowledged"))), check_id))
        self.conn.commit()
        self._audit(reviewer, "license_check_reviewed", row["resource_id"],
                    {"license_check_id": check_id, "decision": decision,
                     "conditions_acknowledged":
                         bool(conditions_acknowledged)})
        return decision

    def register_download_record(self, rid, *, file_bytes, download_basis,
                                 recorded_by, downloaded_at=None,
                                 intended_use="ai_training"):
        """Register a lawful-download record. Caller supplies bytes already
        lawfully obtained (tests: local fixtures). This never downloads.
        Download/save and the intended use are judged per use; a
        license permitting download does not thereby permit
        transcription/annotation/training/commercial use, and never
        proves speaker authority."""
        res = self.get_resource(rid)
        reasons = []
        lic = self._approved_license_check(rid)
        scope_ok = self._scope_granted(rid, "download_save",
                                       grantor_type="creator")
        use = normalize_use(intended_use)
        if lic is not None:
            ev = evaluate_license(
                lic["license_type"], intended_use,
                contains_third_party_voice=bool(
                    lic.get("contains_third_party_voice")))
            if not ev["permissions"]["download_save"]:
                reasons.append(f"license_forbids_download:{lic['license_type']}")
            if not ev["intended_use_allowed"]:
                reasons.append(f"license_forbids_{intended_use}:{lic['license_type']}")
            if lic.get("gated") and not lic.get("gated_terms_accepted"):
                reasons.append("gated_dataset_terms_not_accepted_no_download")
            if lic.get("manual_review_required") and \
                    not lic.get("conditions_acknowledged"):
                reasons.append("license_manual_review_conditions_unacknowledged")
            if lic.get("contains_third_party_voice") and \
                    use in SPEAKER_D_SCOPES and \
                    not self._scope_granted(rid, use,
                                            grantor_type="speaker"):
                reasons.append(
                    f"third_party_voice_speaker_{use}_not_authorized_"
                    "license_does_not_prove_uploader_authority")
            snapshot = lic["license_snapshot_sha256"]
        elif scope_ok:
            snapshot = None
        else:
            reasons.append("no_approved_license_check_or_download_authorization")
            snapshot = None
        if reasons:
            self._audit(recorded_by, "download_record_rejected_unauthorized",
                        rid, {"reasons": reasons})
            raise GateError(reasons)
        fsha = file_sha256(file_bytes)
        did = _id("dl")
        self.conn.execute(
            "INSERT INTO download_records VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (did, rid, res["original_url"], downloaded_at or _now(),
             len(file_bytes), fsha, snapshot, download_basis,
             res["data_origin"], recorded_by, _now()))
        self.conn.execute(
            "UPDATE resources SET file_sha256=?,legal_acquisition_basis=?,"
            "updated_at=? WHERE id=?", (fsha, download_basis, _now(), rid))
        self.conn.commit()
        self._audit(recorded_by, "lawful_download_record_registered", rid,
                    {"download_id": did, "file_sha256": fsha,
                     "basis": download_basis, "intended_use": intended_use})
        return {"id": did, "file_sha256": fsha,
                "file_size_bytes": len(file_bytes),
                "license_snapshot_sha256": snapshot}

    def assert_commercial_use_allowed(self, rid, actor="system"):
        # Commercial use needs BOTH underlying-work rights (creator
        # or per-use license; NC fails) AND the speaker's own
        # commercial_use authorization.  A license does not prove
        # the uploader could authorize every speaker's voice.
        underlying = (self._scope_granted(rid, "commercial_use",
                                          grantor_type="creator")
                      or self._license_allows(rid, "commercial_use"))
        speaker = self._scope_granted(rid, "commercial_use",
                                      grantor_type="speaker")
        if underlying and speaker:
            return True
        reasons = []
        if not underlying:
            reasons.append("commercial_use_not_authorized_nc_or_missing_scope")
        if not speaker:
            reasons.append("speaker_commercial_use_not_authorized_"
                           "license_cannot_substitute")
        self._audit(actor, "commercial_use_rejected", rid,
                    {"reasons": reasons})
        raise GateError(reasons)

    def assert_use_allowed(self, rid, use, actor="system"):
        """Per-use check combining underlying-work rights and, for
        speaker scopes, the speaker's own authorization."""
        use = normalize_use(use)
        if use in VOICE_PURPOSE_SCOPES:
            return self.assert_voice_purpose_allowed(rid, use, actor)
        if use == "commercial_use":
            return self.assert_commercial_use_allowed(rid, actor)
        underlying = (self._scope_granted(rid, use, grantor_type="creator")
                      or self._license_allows(rid, use))
        if use in SPEAKER_D_SCOPES:
            speaker = self._scope_granted(rid, use, grantor_type="speaker")
            if underlying and speaker:
                return True
            reasons = []
            if not underlying:
                reasons.append(f"creator_or_license_{use}_not_authorized")
            if not speaker:
                reasons.append(f"speaker_{use}_not_authorized")
            self._audit(actor, "use_rejected", rid,
                        {"use": use, "reasons": reasons})
            raise GateError(reasons)
        if underlying:
            return True
        self._audit(actor, "use_rejected", rid, {"use": use})
        raise GateError([f"{use}_not_authorized"])


    # ---------- cross-platform validation & independent sources ----------
    def _production_resources(self):
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM resources WHERE data_origin='production_candidate'")]

    def _groups(self, resources, independent=False):
        """Union-find grouping for dedup. Same title fingerprint or
        same file SHA256 merges (repost/same content); independent
        grouping additionally merges same creator name, same speaker
        label, same original source ref and explicit repost links.
        NOTE: group count alone is NOT the confirmed independent
        source count -- see independent_source_analysis()."""
        parent = {r["id"]: r["id"] for r in resources}
        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]; x = parent[x]
            return x
        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb: parent[rb] = ra
        by_key = {}
        ids = {r["id"] for r in resources}
        for r in resources:
            keys = []
            if r["title_fingerprint"] != UNKNOWN:
                keys.append(("title", r["title_fingerprint"]))
            if r["file_sha256"]:
                keys.append(("file", r["file_sha256"]))
            if r.get("original_source_ref"):
                keys.append(("origin", r["original_source_ref"]))
            if independent:
                if r["creator_name"] != UNKNOWN:
                    keys.append(("creator",
                                 r["creator_name"].strip().lower()))
                for s in self.speakers(r["id"]):
                    if s["speaker_label"] != UNKNOWN:
                        keys.append(("speaker",
                                     s["speaker_label"].strip().lower()))
            for k in keys:
                if k in by_key: union(r["id"], by_key[k])
                else: by_key[k] = r["id"]
            if r.get("repost_of_resource_id") in ids:
                union(r["id"], r["repost_of_resource_id"])
        groups = {}
        for r in resources:
            groups.setdefault(find(r["id"]), []).append(r["id"])
        return list(groups.values())

    def _pair_relationship(self, a, b):
        """Classify one pair into exactly one category.

        S05-A.2: confirmed_distinct requires BOTH sides to have
        effectively confirmed identity (valid bound identity
        evidence).  claimed+claimed, claimed+confirmed and
        unknown+claimed are unknown_identity (待核验) -- display
        names alone never confirm distinctness."""
        if a.get("repost_of_resource_id") == b["id"] or \
                b.get("repost_of_resource_id") == a["id"]:
            return "confirmed_same"
        if a.get("original_source_ref") and \
                a["original_source_ref"] == b.get("original_source_ref"):
            return "confirmed_same"
        if a["file_sha256"] and a["file_sha256"] == b["file_sha256"]:
            return "confirmed_same"
        speakers_a = {s["speaker_label"].strip().lower()
                      for s in self.speakers(a["id"])
                      if s["speaker_label"] != UNKNOWN}
        speakers_b = {s["speaker_label"].strip().lower()
                      for s in self.speakers(b["id"])
                      if s["speaker_label"] != UNKNOWN}
        if speakers_a & speakers_b:
            return "same_speaker"
        if a["title_fingerprint"] != UNKNOWN and \
                a["title_fingerprint"] == b["title_fingerprint"]:
            return "possible_repost"
        creator_a = (a["creator_name"] or UNKNOWN).strip().lower()
        creator_b = (b["creator_name"] or UNKNOWN).strip().lower()
        if creator_a != UNKNOWN and creator_a == creator_b:
            # Same display name across platforms: one claimed/confirmed
            # creator at most, never automatically two sources.
            return "same_creator"
        eff_a = self.effective_identity_status(a)
        eff_b = self.effective_identity_status(b)
        if eff_a != "confirmed" or eff_b != "confirmed":
            return "unknown_identity"
        if a.get("identity_evidence_id") and \
                a["identity_evidence_id"] == b.get("identity_evidence_id"):
            # Same identity evidence cannot prove two distinct people.
            return "unknown_identity"
        return "confirmed_distinct"

    def independent_source_analysis(self, resources):
        """Independent-source statistics (S05-A.2 claimed fix).

        Only groups containing an effectively confirmed identity
        (creator_identity_status=confirmed WITH valid bound identity
        evidence) count toward confirmed_independent_source_count.
        claimed groups are pending verification
        (claimed_identity_group_count) and unknown groups stay
        unknown; neither counts as confirmed.  Reposts of one
        original across platforms count once; same creator/speaker
        across platforms counts once."""
        resources = list(resources)
        by_id = {r["id"]: r for r in resources}
        pair_counts = {k: 0 for k in (
            "confirmed_distinct", "confirmed_same", "unknown_identity",
            "possible_repost", "same_creator", "same_speaker")}
        pairs = []
        for i in range(len(resources)):
            for j in range(i + 1, len(resources)):
                rel = self._pair_relationship(resources[i], resources[j])
                pair_counts[rel] += 1
                pairs.append({
                    "resource_a": resources[i]["id"],
                    "resource_b": resources[j]["id"],
                    "relationship": rel,
                    "identity_status_a": self.effective_identity_status(
                        resources[i]),
                    "identity_status_b": self.effective_identity_status(
                        resources[j])})
        groups = self._groups(resources, independent=True)
        confirmed_groups = claimed_groups = unknown_groups = 0
        group_detail = []
        for g in groups:
            members = [by_id[x] for x in g]
            eff = [self.effective_identity_status(m) for m in members]
            if "confirmed" in eff:
                confirmed_groups += 1
                classification = "confirmed_original_source"
                group_identity = "confirmed"
            elif "claimed" in eff:
                claimed_groups += 1
                classification = "claimed_identity_pending_verification_not_counted"
                group_identity = "claimed"
            else:
                unknown_groups += 1
                classification = "unknown_identity_not_counted"
                group_identity = "unknown"
            group_detail.append({"resource_ids": g,
                                 "classification": classification,
                                 "identity_status": group_identity})
        pending = claimed_groups + unknown_groups
        return {
            "resource_count": len(resources),
            "group_count": len(groups),
            "confirmed_independent_source_count": confirmed_groups,
            "claimed_identity_group_count": claimed_groups,
            "unknown_identity_group_count": unknown_groups,
            "pending_identity_verification_group_count": pending,
            "unconfirmed_identity_group_count": pending,
            "pair_relationship_counts": pair_counts,
            "pairs": pairs,
            "groups": group_detail,
            "note": ("only effectively confirmed identity (valid bound "
                     "identity evidence) counts as a confirmed "
                     "independent source; claimed is self-declared "
                     "and pending verification, never confirmed; "
                     "unknown identity is not a confirmed independent "
                     "source; reposts count as one original source; "
                     "same creator/speaker across platforms is not "
                     "automatically two independent sources"),
        }

    @staticmethod
    def _independence_label(analysis):
        indep_count = analysis["confirmed_independent_source_count"]
        pair_rels = {p["relationship"] for p in analysis["pairs"]}
        if pair_rels & {"confirmed_same", "possible_repost"}:
            return "repost_or_same_content_not_independent"
        if "same_creator" in pair_rels and indep_count < 2:
            return "same_creator_multi_platform_not_independent"
        if "same_speaker" in pair_rels and indep_count < 2:
            return "same_speaker_not_independent"
        if indep_count >= 2:
            return "independent_sources"
        if analysis.get("claimed_identity_group_count"):
            return ("claimed_identity_pending_verification_"
                    "not_confirmed_independent")
        return "unknown_identity_not_confirmed_independent"

    @staticmethod
    def _analysis_summary(analysis):
        return {k: analysis[k] for k in (
            "confirmed_independent_source_count",
            "claimed_identity_group_count",
            "unknown_identity_group_count",
            "pending_identity_verification_group_count",
            "pair_relationship_counts", "group_count")}

    def create_cross_validation(self, resource_ids, subject_type,
                                subject_label, submitted_by, basis="",
                                items=None):
        """Create a cross-validation.  Metadata consistency and
        speech consistency are tracked separately; creation alone
        concludes nothing (conclusion stays unknown until review).
        ``items`` optionally binds each resource to its original
        source + independence basis:
        [{"resource_id":..., "original_source_ref":...,
          "independence_basis":..., "identity_status":...,
          "is_original":bool, "repost_of_resource_id":...}]"""
        if subject_type not in ("dialect_point","speaker","content"):
            raise ValueError(f"invalid_subject_type:{subject_type}")
        if len(resource_ids) < 2:
            raise ValueError("cross_validation_needs_at_least_2_resources")
        resources = [self.get_resource(r) for r in resource_ids]
        analysis = self.independent_source_analysis(resources)
        indep_count = analysis["confirmed_independent_source_count"]
        independence = self._independence_label(analysis)
        def known(field):
            return sorted({r[field] for r in resources
                           if r[field] != UNKNOWN})
        consistency = {"provinces": known("candidate_province"),
                       "dialect_points": known("candidate_dialect_point"),
                       "channels": sorted({r["channel_id"]
                                           for r in resources}),
                       "creators": known("creator_name")}
        conflicts = []
        if len(consistency["provinces"]) > 1:
            conflicts.append("province_conflict:"
                             + "/".join(consistency["provinces"]))
        if len(consistency["dialect_points"]) > 1:
            conflicts.append("dialect_point_conflict:"
                             + "/".join(consistency["dialect_points"]))
        speaker_regions = sorted({s["speaker_region"] for r in resources
            for s in self.speakers(r["id"])
            if s["speaker_region"] != UNKNOWN})
        consistency["speaker_regions"] = speaker_regions
        if len(speaker_regions) > 1:
            conflicts.append("speaker_region_conflict:"
                             + "/".join(speaker_regions))
        metadata_consistency = {
            "status": "conflict" if conflicts else "consistent",
            "basis": "claimed metadata only; not speech evidence",
            "detail": consistency}
        speech_consistency = {
            "status": "not_assessed_no_speech_evidence",
            "comparisons": [],
            "note": ("without real speech comparisons the highest "
                     "possible conclusion is metadata_consistent")}
        cid = _id("xval")
        self.conn.execute(
            "INSERT INTO cross_validations(id,subject_type,subject_label,"
            "resource_ids,independence,independent_source_count,consistency,"
            "conflicts,conclusion,basis,submitted_by,reviewer,status,"
            "created_at,reviewed_at,metadata_consistency,speech_consistency,"
            "verification_level,confidence,evidence_sources,source_analysis)"
            " VALUES (" + ",".join("?"*21) + ")",
            (cid, subject_type, subject_label, json.dumps(resource_ids),
             independence, indep_count,
             json.dumps(consistency, ensure_ascii=False),
             json.dumps(conflicts, ensure_ascii=False), UNKNOWN, basis,
             submitted_by, None, "pending_review", _now(), None,
             json.dumps(metadata_consistency, ensure_ascii=False),
             json.dumps(speech_consistency, ensure_ascii=False),
             "unverified", None, json.dumps([]),
             json.dumps(self._analysis_summary(analysis),
                        ensure_ascii=False)))
        item_by_resource = {it.get("resource_id"): it
                            for it in (items or [])}
        for r in resources:
            it = item_by_resource.get(r["id"], {})
            self.conn.execute(
                "INSERT INTO cross_validation_items VALUES "
                "(?,?,?,?,?,?,?,?,?)",
                (_id("xvi"), cid, r["id"],
                 it.get("original_source_ref")
                 or r.get("original_source_ref"),
                 it.get("independence_basis", ""),
                 # Effective status only: a caller-supplied
                 # "confirmed" item label cannot upgrade claimed.
                 self.effective_identity_status(r),
                 1 if it.get("is_original") else 0,
                 it.get("repost_of_resource_id")
                 or r.get("repost_of_resource_id"), _now()))
        self.conn.commit()
        self._audit(submitted_by, "cross_validation_created", None,
                    {"cross_validation_id": cid,
                     "independence": independence,
                     "independent_source_count": indep_count,
                     "conflicts": conflicts,
                     "pair_relationship_counts":
                         analysis["pair_relationship_counts"]})
        return {"id": cid, "independence": independence,
                "independent_source_count": indep_count,
                "source_analysis": analysis,
                "consistency": consistency, "conflicts": conflicts,
                "metadata_consistency": metadata_consistency,
                "speech_consistency": speech_consistency,
                "verification_level": "unverified",
                "conclusion": UNKNOWN, "status": "pending_review"}

    def get_cross_validation(self, cid):
        row = self.conn.execute(
            "SELECT * FROM cross_validations WHERE id=?", (cid,)).fetchone()
        if row is None:
            raise ValueError(f"cross_validation_not_found:{cid}")
        d = dict(row)
        for field in ("resource_ids", "consistency", "conflicts",
                      "metadata_consistency", "speech_consistency",
                      "evidence_sources", "source_analysis"):
            if d.get(field):
                try:
                    d[field] = json.loads(d[field])
                except Exception:
                    pass
        d["items"] = [dict(r) for r in self.conn.execute(
            "SELECT * FROM cross_validation_items "
            "WHERE cross_validation_id=?", (cid,))]
        d["speech_comparisons"] = self.speech_comparisons(cid)
        return d

    def speech_comparisons(self, cid):
        out = []
        for r in self.conn.execute(
                "SELECT * FROM speech_comparisons "
                "WHERE cross_validation_id=?", (cid,)):
            d = dict(r)
            d["result"] = json.loads(d["result"]) if d["result"] else {}
            d["evidence_ids"] = json.loads(d["evidence_ids"] or "[]")
            for field in ("evidence_a_ids", "evidence_b_ids"):
                d[field] = json.loads(d.get(field) or "[]")
            d["evidence_binding"] = json.loads(
                d["evidence_binding"]) if d.get("evidence_binding") else {}
            out.append(d)
        return out

    def _validate_speech_evidence_side(self, side, resource, evidence_ids,
                                       comparison_type):
        """Validate ONE side's evidence.  Returns (reasons, snapshot).
        Evidence must exist, belong to THIS side's resource, be
        independently approved, match the comparison type, not be a
        synthetic fixture, and (audio_feature) carry a real extractor
        version.  The other side's evidence can never substitute."""
        reasons, snapshot = [], []
        if not evidence_ids:
            return ([f"speech_comparison_evidence_missing_for_resource_"
                     f"{side}:{resource['id']}_both_sides_required"], [])
        allowed = SPEECH_EVIDENCE_KINDS[comparison_type]
        for eid in evidence_ids:
            row = self.conn.execute(
                "SELECT * FROM evidence_files WHERE id=?",
                (eid,)).fetchone()
            if row is None:
                reasons.append(
                    f"speech_comparison_evidence_not_found_resource_"
                    f"{side}:{eid}")
                continue
            ev = dict(row)
            if ev["resource_id"] != resource["id"]:
                reasons.append(
                    f"speech_comparison_evidence_belongs_to_other_"
                    f"resource_{side}:{eid}:evidence_resource="
                    f"{ev['resource_id']}_expected={resource['id']}_"
                    "other_side_evidence_cannot_substitute")
                continue
            if ev["review_status"] != "approved":
                reasons.append(
                    f"speech_comparison_evidence_not_approved_resource_"
                    f"{side}:{eid}:{ev['review_status']}")
            if ev["verification_method"] == "hash_only_claim":
                reasons.append(
                    f"speech_comparison_evidence_hash_only_resource_"
                    f"{side}:{eid}")
            if ev["kind"] not in allowed:
                reasons.append(
                    f"speech_comparison_evidence_type_mismatch_resource_"
                    f"{side}:{eid}:kind={ev['kind']}_required_one_of="
                    + ",".join(allowed))
            if ev.get("data_origin") == "synthetic_fixture" or \
                    "synthetic_fixture" in str(ev["kind"]):
                reasons.append(
                    f"synthetic_fixture_evidence_cannot_support_real_"
                    f"speech_verification_resource_{side}:{eid}")
            if comparison_type == "audio_feature" and \
                    not ev.get("extractor_version"):
                reasons.append(
                    f"audio_feature_extractor_version_missing_resource_"
                    f"{side}:{eid}_real_lawful_audio_feature_source_"
                    "and_extractor_version_required")
            snapshot.append({
                "evidence_id": eid, "sha256": ev["sha256"],
                "resource_id": ev["resource_id"], "kind": ev["kind"],
                "source_url": ev.get("source_url")
                    or resource["original_url"],
                "content_version": ev.get("content_version")
                    or ev["sha256"],
                "data_origin": ev.get("data_origin")
                    or "production_candidate",
                "extractor_version": ev.get("extractor_version")})
        return reasons, snapshot

    def _validate_speech_comparison_binding(self, comp):
        """Re-validate a stored comparison's per-side binding against
        current evidence state (withdrawal/rejection invalidates)."""
        if comp.get("status") == "invalidated":
            return [f"speech_comparison_invalidated:{comp['id']}"]
        if comp["data_origin"] != "production_candidate":
            return ["speech_comparison_synthetic_fixture_not_real"]
        try:
            res_a = self.get_resource(comp["resource_a_id"])
            res_b = self.get_resource(comp["resource_b_id"])
        except ValueError:
            return ["speech_comparison_resource_missing"]
        if res_a["data_origin"] != "production_candidate" or \
                res_b["data_origin"] != "production_candidate":
            return ["speech_comparison_resource_synthetic_fixture_not_real"]
        a_ids = comp.get("evidence_a_ids") or []
        b_ids = comp.get("evidence_b_ids") or []
        if not a_ids and not b_ids and comp.get("evidence_ids"):
            # Legacy rows: split the flat list by owning resource;
            # a one-sided legacy binding still fails below.
            for eid in comp["evidence_ids"]:
                row = self.conn.execute(
                    "SELECT resource_id FROM evidence_files WHERE id=?",
                    (eid,)).fetchone()
                if row and row[0] == comp["resource_a_id"]:
                    a_ids.append(eid)
                elif row and row[0] == comp["resource_b_id"]:
                    b_ids.append(eid)
                else:
                    return [f"speech_comparison_evidence_belongs_to_"
                            f"other_resource:{eid}"]
        reasons_a, _ = self._validate_speech_evidence_side(
            "a", res_a, a_ids, comp["comparison_type"])
        reasons_b, _ = self._validate_speech_evidence_side(
            "b", res_b, b_ids, comp["comparison_type"])
        return reasons_a + reasons_b

    def add_speech_comparison(self, cid, comparison_type, resource_a_id,
                              resource_b_id, submitted_by, left=None,
                              right=None, evidence_ids=None,
                              evidence_a_ids=None, evidence_b_ids=None,
                              original_source_a=None,
                              original_source_b=None,
                              independence_basis="",
                              evidence_source="",
                              data_origin="production_candidate"):
        """Bind one speech comparison to resource_a AND resource_b,
        each with its OWN approved evidence of the matching type
        (S05-A.2).  A real (production_candidate) comparison missing
        either side, using the other side's / a third resource's
        evidence, with mismatched type, synthetic-fixture evidence,
        or audio features without extractor version is REJECTED.
        Both sides valid -> stored pending_review.  Hand-constructed
        test audio/text must use data_origin='synthetic_fixture',
        is labelled, and never counts as real / speech_verified."""
        if comparison_type not in SPEECH_COMPARISON_TYPES:
            raise ValueError(
                f"unknown_speech_comparison_type:{comparison_type}")
        if data_origin not in ("production_candidate",
                               "synthetic_fixture"):
            raise ValueError(f"invalid_data_origin:{data_origin}")
        xv = self.get_cross_validation(cid)
        member_ids = xv["resource_ids"]
        for rid in (resource_a_id, resource_b_id):
            if rid not in member_ids:
                raise GateError([
                    f"speech_comparison_resource_not_in_cross_validation:{rid}"])
        if resource_a_id == resource_b_id:
            raise GateError(["speech_comparison_needs_two_distinct_resources"])
        res_a = self.get_resource(resource_a_id)
        res_b = self.get_resource(resource_b_id)
        if res_a["data_origin"] == "synthetic_fixture" or \
                res_b["data_origin"] == "synthetic_fixture":
            data_origin = "synthetic_fixture"
        a_ids = list(evidence_a_ids or [])
        b_ids = list(evidence_b_ids or [])
        legacy_reasons = []
        for eid in list(evidence_ids or []):
            row = self.conn.execute(
                "SELECT resource_id FROM evidence_files WHERE id=?",
                (eid,)).fetchone()
            if row is None:
                legacy_reasons.append(
                    f"speech_comparison_evidence_not_found:{eid}")
            elif row[0] == resource_a_id:
                if eid not in a_ids:
                    a_ids.append(eid)
            elif row[0] == resource_b_id:
                if eid not in b_ids:
                    b_ids.append(eid)
            else:
                legacy_reasons.append(
                    f"speech_comparison_evidence_belongs_to_other_"
                    f"resource:{eid}:evidence_resource={row[0]}")
        result = run_speech_comparison(comparison_type, left, right)
        binding = {"comparison_type": comparison_type,
                   "comparison_method_version": result.get("method"),
                   "resource_a": {"resource_id": resource_a_id,
                                  "evidence": []},
                   "resource_b": {"resource_id": resource_b_id,
                                  "evidence": []}}
        if data_origin == "production_candidate":
            reasons_a, snap_a = self._validate_speech_evidence_side(
                "a", res_a, a_ids, comparison_type)
            reasons_b, snap_b = self._validate_speech_evidence_side(
                "b", res_b, b_ids, comparison_type)
            reasons = legacy_reasons + reasons_a + reasons_b
            if set(a_ids) & set(b_ids):
                reasons.append(
                    "speech_comparison_same_evidence_for_both_sides_"
                    "rejected")
            if reasons:
                self._audit(submitted_by,
                            "speech_comparison_rejected_evidence_binding",
                            None, {"cross_validation_id": cid,
                                   "comparison_type": comparison_type,
                                   "resource_a_id": resource_a_id,
                                   "resource_b_id": resource_b_id,
                                   "reasons": reasons})
                raise GateError(reasons)
            binding["resource_a"]["evidence"] = snap_a
            binding["resource_b"]["evidence"] = snap_b
        else:
            # Fixture comparisons: snapshot whatever was supplied,
            # labelled synthetic; never real evidence.
            for side, res, ids in (("resource_a", res_a, a_ids),
                                   ("resource_b", res_b, b_ids)):
                _, snap = self._validate_speech_evidence_side(
                    side[-1], res, ids, comparison_type) if ids else ([], [])
                binding[side]["evidence"] = snap
        all_ids = a_ids + [e for e in b_ids if e not in a_ids]
        sid = _id("spc")
        self.conn.execute(
            "INSERT INTO speech_comparisons(id,cross_validation_id,"
            "comparison_type,resource_a_id,resource_b_id,"
            "original_source_a,original_source_b,independence_basis,"
            "evidence_ids,result,similarity,confidence,method,"
            "evidence_source,data_origin,submitted_by,created_at,"
            "evidence_a_ids,evidence_b_ids,evidence_binding,"
            "method_version,status) VALUES ("
            + ",".join("?"*22) + ")",
            (sid, cid, comparison_type, resource_a_id, resource_b_id,
             original_source_a or res_a.get("original_source_ref"),
             original_source_b or res_b.get("original_source_ref"),
             independence_basis, json.dumps(all_ids),
             json.dumps(result, ensure_ascii=False),
             result.get("similarity"), result.get("confidence"),
             result.get("method"), evidence_source, data_origin,
             submitted_by, _now(), json.dumps(a_ids), json.dumps(b_ids),
             json.dumps(binding, ensure_ascii=False),
             result.get("method"), "pending_review"))
        self.conn.commit()
        self._refresh_speech_consistency(cid)
        self._audit(submitted_by, "speech_comparison_added", None,
                    {"cross_validation_id": cid, "comparison_id": sid,
                     "comparison_type": comparison_type,
                     "confidence": result.get("confidence"),
                     "data_origin": data_origin,
                     "evidence_a_ids": a_ids, "evidence_b_ids": b_ids})
        return {"id": sid, "comparison_type": comparison_type,
                "resource_a_id": resource_a_id,
                "resource_b_id": resource_b_id, "result": result,
                "confidence": result.get("confidence"),
                "evidence_ids": all_ids, "evidence_a_ids": a_ids,
                "evidence_b_ids": b_ids, "evidence_binding": binding,
                "method_version": result.get("method"),
                "status": "pending_review",
                "evidence_source": evidence_source,
                "data_origin": data_origin}

    def _refresh_speech_consistency(self, cid):
        comps = self.speech_comparisons(cid)
        real = [c for c in comps
                if c["data_origin"] == "production_candidate"
                and c["result"].get("status") == "compared"
                and not self._validate_speech_comparison_binding(c)]
        fixture = [c for c in comps
                   if c["data_origin"] == "synthetic_fixture"]
        if real:
            status = "speech_evidence_present_pending_review"
        elif fixture:
            status = "synthetic_fixture_only_not_real_speech_evidence"
        else:
            status = "not_assessed_no_speech_evidence"
        speech = {"status": status,
                  "real_comparison_count": len(real),
                  "synthetic_fixture_comparison_count": len(fixture),
                  "comparisons": [
                      {"id": c["id"], "type": c["comparison_type"],
                       "resource_a_id": c["resource_a_id"],
                       "resource_b_id": c["resource_b_id"],
                       "confidence": c["confidence"],
                       "method": c["method"],
                       "method_version": c.get("method_version")
                           or c["method"],
                       "evidence_a_ids": c.get("evidence_a_ids") or [],
                       "evidence_b_ids": c.get("evidence_b_ids") or [],
                       "evidence_binding": c.get("evidence_binding") or {},
                       "status": c.get("status") or "pending_review",
                       "evidence_source": c["evidence_source"],
                       "data_origin": c["data_origin"]}
                      for c in comps]}
        self.conn.execute(
            "UPDATE cross_validations SET speech_consistency=? WHERE id=?",
            (json.dumps(speech, ensure_ascii=False), cid))
        self.conn.commit()
        return speech

    def _speech_verified_blockers(self, xv):
        """Reasons speech_verified cannot be concluded, recomputed
        from CURRENT identity/evidence state.  Requires >=2
        effectively confirmed independent original sources, no
        conflicts, and at least one real comparison whose BOTH
        sides currently have valid approved matching evidence,
        distinct original sources, independence basis and
        confidence >= 0.6.  One-sided evidence never qualifies."""
        reasons = []
        if xv["conflicts"]:
            reasons.append("unresolved_conflicts_keep_unknown_pending_review:"
                           + ";".join(xv["conflicts"]))
        resources = [self.get_resource(x) for x in xv["resource_ids"]]
        analysis = self.independent_source_analysis(resources)
        if analysis["confirmed_independent_source_count"] < 2:
            reasons.append(
                "fewer_than_2_confirmed_independent_original_sources_"
                "claimed_or_unknown_identity_not_counted")
        items = {it["resource_id"]: it for it in xv["items"]}
        qualifying = []
        for c in xv["speech_comparisons"]:
            if c["data_origin"] != "production_candidate":
                continue
            if c["result"].get("status") != "compared":
                continue
            if (c["confidence"] or 0) < 0.6:
                continue
            src_a = c["original_source_a"] or \
                (items.get(c["resource_a_id"]) or {}).get(
                    "original_source_ref")
            src_b = c["original_source_b"] or \
                (items.get(c["resource_b_id"]) or {}).get(
                    "original_source_ref")
            if not src_a or not src_b or src_a == src_b:
                continue
            basis = c["independence_basis"] or \
                (items.get(c["resource_a_id"]) or {}).get(
                    "independence_basis")
            if not basis or basis == UNKNOWN:
                continue
            if self._validate_speech_comparison_binding(c):
                continue
            qualifying.append(c)
        if not qualifying:
            reasons.append(
                "no_qualifying_real_speech_evidence_both_sides_"
                "required_only_metadata_consistent_possible")
        return reasons, qualifying

    def _refresh_cross_validation(self, cid, actor="system"):
        """Recompute source analysis + speech consistency from current
        state; downgrade a confirmed conclusion that no longer holds
        (identity/evidence revocation) to unknown/pending_review."""
        row = self.conn.execute(
            "SELECT * FROM cross_validations WHERE id=?",
            (cid,)).fetchone()
        if row is None:
            return None
        xv = self.get_cross_validation(cid)
        resources = [self.get_resource(x) for x in xv["resource_ids"]]
        analysis = self.independent_source_analysis(resources)
        indep = analysis["confirmed_independent_source_count"]
        independence = self._independence_label(analysis)
        conclusion = xv["conclusion"]
        status = xv["status"]
        level = xv["verification_level"]
        confidence = xv["confidence"]
        downgraded = False
        if conclusion == "speech_verified":
            blockers, _ = self._speech_verified_blockers(xv)
            if blockers:
                conclusion, status, level, confidence = \
                    UNKNOWN, "pending_review", "unverified", None
                downgraded = True
        elif conclusion == "metadata_consistent":
            if indep < 2 or xv["conflicts"]:
                conclusion, status, level, confidence = \
                    UNKNOWN, "pending_review", "unverified", None
                downgraded = True
        self.conn.execute(
            "UPDATE cross_validations SET independence=?,"
            "independent_source_count=?,source_analysis=?,conclusion=?,"
            "status=?,verification_level=?,confidence=? WHERE id=?",
            (independence, indep,
             json.dumps(self._analysis_summary(analysis),
                        ensure_ascii=False),
             conclusion, status, level, confidence, cid))
        self.conn.commit()
        self._refresh_speech_consistency(cid)
        if downgraded:
            self._audit(actor, "cross_validation_conclusion_downgraded",
                        None, {"cross_validation_id": cid,
                               "independent_source_count": indep,
                               "independence": independence})
        return {"id": cid, "independence": independence,
                "independent_source_count": indep,
                "conclusion": conclusion, "status": status,
                "verification_level": level, "downgraded": downgraded,
                "source_analysis": analysis}

    def _refresh_cross_validations_for_resource(self, rid, actor="system"):
        out = []
        for row in self.conn.execute(
                "SELECT id,resource_ids FROM cross_validations"):
            try:
                ids = json.loads(row[1] or "[]")
            except Exception:
                ids = []
            if rid in ids:
                out.append(self._refresh_cross_validation(row[0], actor))
        return out

    def _on_evidence_invalidated(self, evidence_id, actor, reason):
        """Cascade: identity evidence -> identity downgrade; speech
        evidence -> comparison invalidation; authorization evidence
        -> gate downgrade; then refresh dependent cross-validations."""
        ev_row = self.conn.execute(
            "SELECT * FROM evidence_files WHERE id=?",
            (evidence_id,)).fetchone()
        if ev_row is None:
            return
        ev = dict(ev_row)
        rid = ev["resource_id"]
        # Identity dependent on this evidence.
        res = self.get_resource(rid)
        if res.get("identity_evidence_id") == evidence_id and \
                res.get("creator_identity_status") == "confirmed":
            downgrade = ("claimed" if res["creator_name"]
                         and res["creator_name"] != UNKNOWN else "unknown")
            self.conn.execute(
                "UPDATE resources SET creator_identity_status=?,"
                "identity_revoked_at=?,identity_revocation_reason=?,"
                "updated_at=? WHERE id=?",
                (downgrade, _now(), reason, _now(), rid))
            self.conn.execute(
                "INSERT INTO identity_reviews VALUES (?,?,?,?,?,?,?)",
                (_id("idr"), rid, evidence_id, actor, "revoked",
                 reason, _now()))
            self.conn.commit()
            self._audit(actor, "creator_identity_downgraded_evidence_"
                        "invalidated", rid,
                        {"evidence_id": evidence_id,
                         "downgrade_to": downgrade, "reason": reason})
        # Speech comparisons using this evidence on either side.
        affected_xvals = set()
        for comp in self.conn.execute(
                "SELECT * FROM speech_comparisons").fetchall():
            comp = dict(comp)
            ids = set()
            for field in ("evidence_ids", "evidence_a_ids",
                          "evidence_b_ids"):
                try:
                    ids |= set(json.loads(comp.get(field) or "[]"))
                except Exception:
                    pass
            if evidence_id in ids and \
                    comp.get("status") != "invalidated":
                self.conn.execute(
                    "UPDATE speech_comparisons SET status='invalidated',"
                    "invalidated_at=?,invalidation_reason=? WHERE id=?",
                    (_now(), reason, comp["id"]))
                affected_xvals.add(comp["cross_validation_id"])
                self._audit(actor, "speech_comparison_invalidated_"
                            "evidence_withdrawn", None,
                            {"comparison_id": comp["id"],
                             "evidence_id": evidence_id,
                             "reason": reason})
        self.conn.commit()
        # Authorization bound to this evidence: gate downgrade to A.
        if self.conn.execute(
                "SELECT COUNT(*) FROM authorizations WHERE evidence_id=?",
                (evidence_id,)).fetchone()[0]:
            self.conn.execute(
                "UPDATE resources SET gate_state='A',"
                "authorization_status='withdrawn',"
                "verification_status='unverified',updated_at=? "
                "WHERE id=? AND gate_state!='A'", (_now(), rid))
            self.conn.commit()
            self._audit(actor, "gate_downgraded_evidence_invalidated",
                        rid, {"evidence_id": evidence_id,
                              "reason": reason})
        for cid in affected_xvals:
            self._refresh_cross_validation(cid, actor)
        self._refresh_cross_validations_for_resource(rid, actor)


    def review_cross_validation(self, cid, reviewer, decision, basis=""):
        row = self.conn.execute(
            "SELECT * FROM cross_validations WHERE id=?", (cid,)).fetchone()
        if row is None:
            raise ValueError(f"cross_validation_not_found:{cid}")
        row = dict(row)
        if reviewer == row["submitted_by"]:
            raise GateError(["self_review_forbidden_independent_reviewer_required"])
        # Recompute from current identity/evidence state: a stale
        # stored count (e.g. identity since revoked) never confirms.
        self._refresh_cross_validation(cid, reviewer)
        row = dict(self.conn.execute(
            "SELECT * FROM cross_validations WHERE id=?",
            (cid,)).fetchone())
        xv = self.get_cross_validation(cid)
        conflicts = xv["conflicts"]
        confidence = None
        evidence_sources = []
        if decision == "confirm_consistent":
            # Legacy decision name: confirms METADATA consistency
            # only, unless speech evidence also qualifies.
            if conflicts:
                self._audit(reviewer, "cross_validation_confirm_rejected_conflict",
                            None, {"cross_validation_id": cid,
                                   "conflicts": conflicts})
                raise GateError(["unresolved_conflicts_keep_unknown_pending_review:"
                                 + ";".join(conflicts)])
            if row["independent_source_count"] < 2:
                raise GateError(["repost_or_same_creator_cannot_confirm_as_"
                                 "multi_source_corroboration_"
                                 "unknown_identity_not_counted_"
                                 "claimed_identity_not_confirmed"])
            blockers, qualifying = self._speech_verified_blockers(xv)
            if not blockers:
                conclusion = "speech_verified"
                verification_level = "speech_verified"
                confidence = min(c["confidence"] for c in qualifying)
                evidence_sources = [
                    {"comparison_id": c["id"], "type": c["comparison_type"],
                     "method": c["method"], "confidence": c["confidence"],
                     "evidence_ids": c["evidence_ids"],
                     "evidence_a_ids": c.get("evidence_a_ids") or [],
                     "evidence_b_ids": c.get("evidence_b_ids") or [],
                     "evidence_binding": c.get("evidence_binding") or {},
                     "method_version": c.get("method_version")
                         or c["method"],
                     "evidence_source": c["evidence_source"]}
                    for c in qualifying]
            else:
                # No real speech evidence: metadata only, explicitly.
                conclusion = "metadata_consistent"
                verification_level = "metadata_consistent"
            status = "confirmed"
        elif decision == "confirm_speech_verified":
            blockers, qualifying = self._speech_verified_blockers(xv)
            if blockers:
                self._audit(reviewer,
                            "cross_validation_speech_verified_rejected",
                            None, {"cross_validation_id": cid,
                                   "reasons": blockers})
                raise GateError(blockers)
            conclusion = "speech_verified"
            verification_level = "speech_verified"
            status = "confirmed"
            confidence = min(c["confidence"] for c in qualifying)
            evidence_sources = [
                {"comparison_id": c["id"], "type": c["comparison_type"],
                 "method": c["method"], "confidence": c["confidence"],
                 "evidence_ids": c["evidence_ids"],
                 "evidence_a_ids": c.get("evidence_a_ids") or [],
                 "evidence_b_ids": c.get("evidence_b_ids") or [],
                 "evidence_binding": c.get("evidence_binding") or {},
                 "method_version": c.get("method_version") or c["method"],
                 "evidence_source": c["evidence_source"]}
                for c in qualifying]
        elif decision == "conflict_unresolved":
            conclusion, status = UNKNOWN, "pending_review"
            verification_level = "unverified"
        else:
            raise ValueError(f"invalid_decision:{decision}")
        self.conn.execute(
            "UPDATE cross_validations SET conclusion=?,status=?,reviewer=?,"
            "basis=?,reviewed_at=?,verification_level=?,confidence=?,"
            "evidence_sources=? WHERE id=?",
            (conclusion, status, reviewer, basis or row["basis"], _now(),
             verification_level, confidence,
             json.dumps(evidence_sources, ensure_ascii=False), cid))
        self.conn.commit()
        self._audit(reviewer, "cross_validation_reviewed", None,
                    {"cross_validation_id": cid, "decision": decision,
                     "conclusion": conclusion,
                     "verification_level": verification_level,
                     "confidence": confidence})
        return {"id": cid, "conclusion": conclusion, "status": status,
                "verification_level": verification_level,
                "confidence": confidence,
                "evidence_sources": evidence_sources,
                "reviewer": reviewer}

    def dialect_point_stats(self):
        resources = self._production_resources()
        points = {}
        unknown_region = 0
        for r in resources:
            if r["candidate_province"] == UNKNOWN \
                    and r["candidate_dialect_point"] == UNKNOWN:
                unknown_region += 1
            point = r["candidate_dialect_point"]
            entry = points.setdefault(point, {
                "candidate_links": 0, "authorized": 0, "verified": 0,
                "trainable": 0, "_resources": []})
            entry["candidate_links"] += 1
            entry["_resources"].append(r)
            if r["gate_state"] in "BCD": entry["authorized"] += 1
            if r["gate_state"] in "CD" \
                    and r["authenticity_status"] == "verified_real":
                entry["verified"] += 1
            if self.is_production_trainable(r["id"]): entry["trainable"] += 1
        for entry in points.values():
            analysis = self.independent_source_analysis(
                entry.pop("_resources"))
            entry["independent_sources"] = \
                analysis["confirmed_independent_source_count"]
            entry["source_analysis"] = self._analysis_summary(analysis)
        jx = [r for r in resources if r["candidate_province"] == "江西省"]
        jx_analysis = self.independent_source_analysis(jx)
        return {"by_candidate_dialect_point": points,
                "unknown_region_count": unknown_region,
                "jiangxi_gan_sample": {
                    "candidate_links": len(jx),
                    "independent_sources":
                        jx_analysis["confirmed_independent_source_count"],
                    "source_analysis": self._analysis_summary(
                        jx_analysis),
                    "authorized": sum(1 for r in jx if r["gate_state"] in "BCD"),
                    "verified": sum(1 for r in jx if r["gate_state"] in "CD"
                                    and r["authenticity_status"]=="verified_real"),
                    "trainable": sum(1 for r in jx
                                     if self.is_production_trainable(r["id"]))},
                "note": "unverified candidate points never count as real "
                        "dialect points; unknown identity never counts "
                        "as a confirmed independent source"}


    # ---------- pending review & stats ----------
    def pending_reviews(self):
        return {
            "gate_A_candidates": [r[0] for r in self.conn.execute(
                "SELECT id FROM resources WHERE gate_state='A'")],
            "pending_evidence": [r[0] for r in self.conn.execute(
                "SELECT id FROM evidence_files WHERE review_status LIKE 'pending%'")],
            "pending_license_checks": [r[0] for r in self.conn.execute(
                "SELECT id FROM license_checks WHERE review_status='pending_review'")],
            "pending_duplicates": [d["id"] for d in self.duplicate_candidates()],
        }

    def stats(self):
        def count(sql, args=()):
            return self.conn.execute(sql, args).fetchone()[0]
        prod = "data_origin='production_candidate'"
        by_channel = {c["id"]: 0 for c in load_channels()}
        for r in self.conn.execute(
                f"SELECT channel_id,COUNT(*) FROM resources WHERE {prod} "
                "GROUP BY channel_id"):
            by_channel[r[0]] = r[1]
        return {
            "search_tasks_generated": count("SELECT COUNT(*) FROM search_tasks"),
            "candidate_resource_links": count(
                f"SELECT COUNT(*) FROM resources WHERE {prod}"),
            "candidate_links_by_channel": by_channel,
            "discovered": count(f"SELECT COUNT(*) FROM resources WHERE {prod}"),
            "authorized_resources": count(
                f"SELECT COUNT(*) FROM resources WHERE {prod} "
                "AND gate_state IN ('B','C','D')"),
            "verified_real_dialect_resources": count(
                f"SELECT COUNT(*) FROM resources WHERE {prod} "
                "AND gate_state IN ('C','D') "
                "AND authenticity_status='verified_real'"),
            "trainable_data": sum(1 for r in self.conn.execute(
                f"SELECT id FROM resources WHERE {prod}")
                if self.is_production_trainable(r[0])),
            "real_dialect_points": count(
                f"SELECT COUNT(DISTINCT candidate_dialect_point) FROM resources "
                f"WHERE {prod} AND region_status='confirmed' "
                "AND authenticity_status='verified_real' "
                "AND candidate_dialect_point!='unknown'"),
            "deduped_resource_count": len(self._groups(
                self._production_resources())),
            # Confirmed independent sources only: unknown identity,
            # reposts and same creator/speaker never inflate this.
            "independent_source_count": self.independent_source_analysis(
                self._production_resources()
            )["confirmed_independent_source_count"],
            "independent_source_analysis": {
                **self._analysis_summary(self.independent_source_analysis(
                    self._production_resources())),
                "resource_count": len(self._production_resources())},
            "reviewer_identity_limitation": REVIEWER_IDENTITY_LIMITATION,
            "dialect_point_stats": self.dialect_point_stats(),
            "synthetic_fixture_resources_excluded": count(
                "SELECT COUNT(*) FROM resources "
                "WHERE data_origin='synthetic_fixture'"),
            "note": "candidate links are not real dialect data; fixtures excluded",
        }

def production_stats():
    """Production registry is empty in S05-A: all real counts are 0.
    Search-plan generation counts are reported separately by the plan
    generator and are not candidate/real data."""
    reg = Registry(":memory:")
    s = reg.stats()
    s["search_tasks_generated"] = 0
    s["note"] = ("production: candidate/authorized/verified/trainable/"
                 "real dialect points = 0; generated search-plan task "
                 "count reported separately, never as data")
    return s
