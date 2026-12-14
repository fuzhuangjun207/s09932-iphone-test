#!/usr/bin/env python3
"""S04 stage-3 V2.4 revision (V2.3 mechanisms retained verbatim in behaviour): nationwide internet multi-channel dialect
resource registry with enforced authorization gates, A-D state machine and
withdrawal / derived-data tracing.

Hard boundaries (enforced in code, not just documented):
- No network fetching/downloading of platform content is implemented at all.
  ``download_video`` only records an authorized intake of a file/bytes the
  rights holder has already provided locally; it never opens a URL.
- No contacting creators/speakers/institutions, no sending applications,
  no purchasing, no collecting real voices, no training on unauthorized
  content. ``export_training_set`` only assembles a dataset *version record*
  from resources already in state D; it does not train a model.
- Standalone planning SQLite database. It does NOT read or modify the
  stage-2 schema v7, gh-pages (v76) or deploy-candidate-v79.
- Default deny: every operation entry point goes through ``gate()`` and a
  single-use gate token; the underlying processor refuses direct calls.
"""
import hashlib, json, re, secrets, sqlite3, struct, sys, unicodedata, uuid, wave
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse, parse_qsl, urlencode

REGISTRY_SCHEMA_VERSION = "v24-revision-1"  # standalone; NOT stage-2 schema v7
REVIEWER_ROLES = ["admin","authorization_reviewer","source_reviewer",
                  "verifier_qualification_reviewer","qc_reviewer",
                  "third_party_reviewer","identity_reviewer"]
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_TYPES = ["rights_holder_provided","platform_authorized_intake","institution_archive",
                "government_public","university_research","broadcast_archive","other_documented"]

CHANNELS = [
    ("douyin", "抖音", "short_video", "平台公开搜索/创作者授权入口；不得绕登录/付费/反爬"),
    ("kuaishou", "快手", "short_video", "同上"),
    ("bilibili", "B站", "video", "公开目录/UP主授权；字幕权利单独核"),
    ("wechat_channels", "微信视频号", "short_video", "仅权利人提供或公开授权入口；不绕访问控制"),
    ("xiaohongshu", "小红书", "short_video", "公开搜索/创作者授权"),
    ("local_forum_site", "地方论坛/地方网站", "web", "公开页面登记；转载须追原始权利人"),
    ("podcast_audio", "播客及音频平台", "audio", "RSS/公开目录；主播与嘉宾分别授权"),
    ("local_broadcast_tv", "地方广播电视台", "broadcast", "机构书面授权；节目与嘉宾权利分开"),
    ("university_research", "高校/研究机构公开资源", "research", "公开目录+机构许可证核验"),
    ("government_culture", "政府公开文化资料", "government", "公开资料+使用条款/授权核验"),
    ("rights_holder_provided", "权利人授权提供", "provided", "权利人主动提供并签授权"),
]

# Nine separately-grantable permissions. Downloading a video file, extracting
# audio and saving the speaker's voice are three different permissions; a
# video-download grant is never interpreted as an audio-extraction grant.
PERMISSIONS = [
    "video_download",    # 视频文件下载
    "audio_extract",     # 音频提取
    "audio_save",        # 音频保存（保存发音人声音）
    "transcribe",        # 转写
    "annotate",          # 标注（IPA/声调/普通话释义等）
    "ai_training",       # AI 训练
    "commercial_use",    # 商业使用
    "public_display",    # 公开展示
    "redistribution",    # 再分发
]

# Every operation entry point and the permission it requires.
OPERATIONS = {
    "download_video": "video_download",
    "extract_audio": "audio_extract",
    "save_audio": "audio_save",
    "transcribe": "transcribe",
    "annotate": "annotate",
    "export_training_set": "ai_training",
    "export_commercial_data": "commercial_use",
    "public_display": "public_display",
    "redistribute": "redistribution",
}

HOLDER_ROLES = ["creator", "speaker", "institution", "third_party_content"]
THIRD_PARTY_SUBTYPES = ["background_music", "film_clip", "other_speaker",
                        "third_party_material", "subtitle", "other"]
STATES = ["A_discovered", "B_authorized", "C_verified", "D_trainable"]
DATA_CLASSES = ["real", "synthetic", "unknown"]
DERIVED_KINDS = ["original_resource", "original_audio", "transcript",
                 "ipa_annotation", "tone_annotation", "mandarin_gloss",
                 "training_dataset_version", "model_training_version"]

# Creator authorization never substitutes for the actual speaker. Only the
# bare video-file download is a creator-only permission; every use of the
# speaker's voice/content additionally requires the speaker's own grant.
# Any registered institution / third-party-content holder must additionally
# grant the same permission (checked in gate()).
REQUIRED_HOLDERS = {
    "video_download": ["creator"],
    "audio_extract": ["creator", "speaker"],
    "audio_save": ["creator", "speaker"],
    "transcribe": ["creator", "speaker"],
    "annotate": ["creator", "speaker"],
    "ai_training": ["creator", "speaker"],
    "commercial_use": ["creator", "speaker"],
    "public_display": ["creator", "speaker"],
    "redistribution": ["creator", "speaker"],
}
# Permissions that must all be valid to leave state A (core lawful-use chain).
CORE_PERMISSIONS_FOR_B = ["video_download", "audio_extract", "audio_save", "transcribe"]
LAWFUL_SEARCH_METHODS = {"manual_or_platform_authorized_search_only",
                         "public_catalog_browse", "rights_holder_provided"}
ILLEGAL_ENTRY_MARKERS = ["bypass", "paywall", "crack", "bulk_download", "scrape",
                         "anti_crawl_evasion", "绕过登录", "绕付费", "破解", "批量下载", "反爬绕过"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS registry_meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS channel(id TEXT PRIMARY KEY, name TEXT, kind TEXT, access_rule TEXT, created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS actor_authority(
  actor_id TEXT, role TEXT, granted_by TEXT, basis TEXT, evidence_ref TEXT,
  evidence_sha256 TEXT, status TEXT DEFAULT 'active', created_at TEXT, revoked_at TEXT,
  PRIMARY KEY(actor_id, role));
CREATE TABLE IF NOT EXISTS resource(
  id TEXT PRIMARY KEY, url TEXT, normalized_url TEXT UNIQUE, platform TEXT, title TEXT,
  creator_name TEXT, published_at TEXT, content_type TEXT, visibility TEXT DEFAULT 'unknown',
  province TEXT, city TEXT, county TEXT, township TEXT, candidate_point TEXT,
  dialect_category TEXT, region_basis TEXT, classification_status TEXT DEFAULT 'unknown',
  third_party_status TEXT DEFAULT 'pending_review',
  third_party_basis TEXT, third_party_evidence_ref TEXT,
  third_party_claim_status TEXT DEFAULT 'none',
  third_party_check_material_ref TEXT, third_party_check_material_sha256 TEXT,
  third_party_check_method TEXT, third_party_check_scope TEXT,
  third_party_submitted_by TEXT, third_party_reviewer TEXT, third_party_reviewed_at TEXT,
  third_party_review_basis TEXT, third_party_reviewed_evidence_sha256 TEXT,
  content_sha256 TEXT, title_fingerprint TEXT,
  state TEXT DEFAULT 'A_discovered', data_class TEXT DEFAULT 'unknown',
  claimed_data_class TEXT DEFAULT 'unknown',
  data_class_status TEXT DEFAULT 'unknown',
  is_test_fixture INTEGER DEFAULT 0, fixture_label TEXT,
  current_audio_derived_id TEXT, current_audio_sha256 TEXT, audio_version INTEGER DEFAULT 0,
  current_original_derived_id TEXT,
  frozen INTEGER DEFAULT 0, auth_epoch INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS rights_holder(
  id TEXT PRIMARY KEY, resource_id TEXT, role TEXT, subtype TEXT, display_name TEXT,
  identity_relation TEXT, identity_ref TEXT, created_at TEXT,
  UNIQUE(resource_id, role, display_name));
CREATE TABLE IF NOT EXISTS authorization(
  id TEXT PRIMARY KEY, resource_id TEXT, holder_id TEXT, permission TEXT,
  status TEXT DEFAULT 'unknown', scope TEXT, scope_permissions TEXT,
  authorization_subject_ref TEXT,
  evidence_ref TEXT, evidence_hash TEXT, evidence_file_sha256 TEXT,
  evidence_status TEXT DEFAULT 'pending_review', version INTEGER DEFAULT 1,
  valid_from TEXT, valid_to TEXT, revoke_condition TEXT, revoked INTEGER DEFAULT 0,
  recorded_by TEXT, recorded_at TEXT, updated_at TEXT,
  reviewer TEXT, reviewed_at TEXT, review_basis TEXT, reviewed_evidence_sha256 TEXT,
  UNIQUE(resource_id, holder_id, permission));
CREATE TABLE IF NOT EXISTS authorization_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, authorization_id TEXT, resource_id TEXT,
  holder_id TEXT, permission TEXT, old_status TEXT, new_status TEXT, version INTEGER,
  actor TEXT, reason TEXT, evidence_ref TEXT, evidence_file_sha256 TEXT,
  evidence_status TEXT, reviewer TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS source_evidence(
  id TEXT PRIMARY KEY, resource_id TEXT, source_type TEXT, original_resource_ref TEXT,
  acquisition_method TEXT, authorization_evidence_ref TEXT,
  file_sha256 TEXT, file_version_label TEXT, derived_id TEXT,
  evidence_ref TEXT, evidence_sha256 TEXT, is_test_fixture INTEGER DEFAULT 0,
  status TEXT DEFAULT 'pending_review', registered_by TEXT, reviewer TEXT,
  reviewed_at TEXT, review_basis TEXT, reviewed_file_sha256 TEXT,
  reviewed_evidence_sha256 TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS evidence_verification_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, review_kind TEXT, target_id TEXT,
  resource_id TEXT, reviewer TEXT, basis TEXT, registered_sha256 TEXT,
  verified_sha256 TEXT, method TEXT, locator TEXT, store_id TEXT,
  evidence_version TEXT, read_at TEXT, outcome TEXT, reason TEXT,
  created_at TEXT);
CREATE TABLE IF NOT EXISTS data_class_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT, old_class TEXT, new_class TEXT,
  old_status TEXT, new_status TEXT, basis TEXT, actor TEXT, reviewer TEXT,
  source_evidence_id TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS verifier_identity(
  id TEXT PRIMARY KEY, verifier_ref TEXT UNIQUE, display_name TEXT,
  identity_basis TEXT, qualification_basis TEXT,
  qualification_evidence_ref TEXT, qualification_evidence_sha256 TEXT,
  dialect_point_scope TEXT, submitted_by TEXT,
  qualification_status TEXT DEFAULT 'pending_review',
  qualification_reviewer TEXT, qualification_reviewed_at TEXT,
  qualification_review_basis TEXT, reviewed_evidence_sha256 TEXT,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS verification(
  id TEXT PRIMARY KEY, resource_id TEXT, verifier_ref TEXT, verifier_identity_id TEXT,
  is_native_speaker INTEGER, confirmed_point TEXT, confirmed_category TEXT,
  ipa_done INTEGER, tone_done INTEGER, mandarin_gloss_done INTEGER,
  material_ref TEXT, material_sha256 TEXT, verification_scope TEXT,
  dialect_point TEXT, audio_derived_id TEXT, audio_sha256 TEXT, audio_version INTEGER,
  verification_time TEXT, submitted_by TEXT, verified_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS qc_result(
  id TEXT PRIMARY KEY, resource_id TEXT, sha256 TEXT, duration_s REAL, sample_rate INTEGER,
  clipping_ratio REAL, rms REAL, multi_speaker TEXT, background_music TEXT, noise TEXT,
  passed INTEGER, created_at TEXT,
  derived_id TEXT, audio_sha256 TEXT, audio_version INTEGER,
  voice_presence TEXT DEFAULT 'unknown', automated_reasons TEXT,
  human_review_status TEXT DEFAULT 'pending_review', human_reviewer TEXT,
  human_reviewed_at TEXT, human_review_basis TEXT,
  human_review_evidence_ref TEXT, human_review_evidence_sha256 TEXT,
  status TEXT DEFAULT 'active', invalidated_at TEXT, invalidated_reason TEXT,
  submitted_by TEXT);
CREATE TABLE IF NOT EXISTS duplicate_link(
  id TEXT PRIMARY KEY, resource_id TEXT, duplicate_of TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS correction_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT, field TEXT, old_value TEXT,
  new_value TEXT, basis TEXT, actor TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS state_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT, from_state TEXT, to_state TEXT,
  actor TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS _state_guard(
  resource_id TEXT, from_state TEXT, to_state TEXT, nonce TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS job(
  id TEXT PRIMARY KEY, resource_id TEXT, operation TEXT, permission TEXT, actor TEXT,
  status TEXT DEFAULT 'pending', auth_epoch INTEGER, evidence_versions TEXT,
  result_ref TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS _gate_token(
  token_hash TEXT PRIMARY KEY, resource_id TEXT, operation TEXT, actor TEXT,
  auth_epoch INTEGER, evidence_versions TEXT, expires_at TEXT, used INTEGER DEFAULT 0,
  invalidated INTEGER DEFAULT 0, invalidated_reason TEXT);
CREATE TABLE IF NOT EXISTS derived_artifact(
  id TEXT PRIMARY KEY, resource_id TEXT, kind TEXT, parent_id TEXT, version_label TEXT,
  sha256 TEXT, status TEXT DEFAULT 'active', created_by TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS dataset_version(
  id TEXT PRIMARY KEY, version_label TEXT UNIQUE, status TEXT DEFAULT 'active',
  created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS dataset_membership(
  dataset_id TEXT, resource_id TEXT, derived_id TEXT, status TEXT DEFAULT 'included',
  PRIMARY KEY(dataset_id, resource_id));
CREATE TABLE IF NOT EXISTS model_training(
  id TEXT PRIMARY KEY, dataset_id TEXT, model_version TEXT, status TEXT DEFAULT 'trained',
  handling_status TEXT DEFAULT 'none', created_by TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS withdrawal_report(
  id TEXT PRIMARY KEY, resource_id TEXT, holder_id TEXT, permission TEXT, actor TEXT,
  reason TEXT, report_json TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS cleanup_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT, target_type TEXT, target_id TEXT,
  action TEXT, result TEXT, actor TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, resource_id TEXT, holder_ids TEXT, operation TEXT,
  permission TEXT, decision TEXT, actor TEXT, evidence_versions TEXT, detail TEXT, created_at TEXT);
CREATE TRIGGER IF NOT EXISTS trg_resource_insert_state
BEFORE INSERT ON resource WHEN NEW.state <> 'A_discovered'
BEGIN SELECT RAISE(ABORT, 'resource must start in A_discovered; use state machine'); END;
CREATE TRIGGER IF NOT EXISTS trg_resource_state_guard
BEFORE UPDATE OF state ON resource
WHEN NEW.state <> OLD.state AND NOT EXISTS (
  SELECT 1 FROM _state_guard g WHERE g.resource_id = OLD.id
    AND g.from_state = OLD.state AND g.to_state = NEW.state)
BEGIN SELECT RAISE(ABORT, 'direct state change forbidden; use state machine transition()'); END;
CREATE TRIGGER IF NOT EXISTS trg_resource_state_guard_consume
AFTER UPDATE OF state ON resource WHEN NEW.state <> OLD.state
BEGIN DELETE FROM _state_guard WHERE resource_id = OLD.id
  AND from_state = OLD.state AND to_state = NEW.state; END;
-- V2.2: effective data_class='real' can only be set while a matching
-- single-use guard row exists (inserted by approved source-evidence review).
CREATE TABLE IF NOT EXISTS _data_class_guard(
  resource_id TEXT, source_evidence_id TEXT, nonce TEXT, created_at TEXT);
CREATE TRIGGER IF NOT EXISTS trg_resource_insert_real
BEFORE INSERT ON resource WHEN NEW.data_class = 'real'
BEGIN SELECT RAISE(ABORT, 'real data_class cannot be self-declared at registration'); END;
CREATE TRIGGER IF NOT EXISTS trg_resource_real_guard
BEFORE UPDATE OF data_class ON resource
WHEN NEW.data_class = 'real' AND OLD.data_class <> 'real' AND NOT EXISTS (
  SELECT 1 FROM _data_class_guard g WHERE g.resource_id = OLD.id)
BEGIN SELECT RAISE(ABORT, 'real data_class requires approved source evidence review'); END;
CREATE TRIGGER IF NOT EXISTS trg_resource_real_guard_consume
AFTER UPDATE OF data_class ON resource WHEN NEW.data_class = 'real' AND OLD.data_class <> 'real'
BEGIN DELETE FROM _data_class_guard WHERE resource_id = OLD.id; END;
"""


def now():
    return datetime.now(timezone.utc).isoformat()


def today():
    return datetime.now(timezone.utc).date().isoformat()


def normalize_url(url):
    p = urlparse((url or "").strip())
    q = [(k, v) for k, v in parse_qsl(p.query)
         if not k.startswith(("utm_", "spm", "from", "share", "ref"))]
    return (f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}"
            + (("?" + urlencode(sorted(q))) if q else ""))


def fingerprint(title):
    t = unicodedata.normalize("NFKC", title or "").lower()
    t = re.sub(r"[\s\W_]+", "", t, flags=re.UNICODE)
    return hashlib.sha256(t.encode()).hexdigest() if t else None


def strict_date_ok(s):
    if s is None:
        return True
    try:
        return date.fromisoformat(s).isoformat() == s and len(s) == 10
    except Exception:
        return False


def sha256_ok(v):
    return isinstance(v, str) and bool(SHA256_RE.fullmatch(v))


def require_sha256(v, field):
    if not sha256_ok(v):
        raise ValueError(f"{field} must be a lowercase 64-hex SHA256, got {v!r}")
    return v


def parse_same_person_verified(relation):
    """Strict format (V2.2 item 4):
    same_person_verified:reviewer=<id>;evidence_ref=<ref>;evidence_sha256=<64hex>;basis=<non-empty>
    Bare prefix, empty basis, colon-only, missing reviewer/evidence are rejected.
    Returns dict or None."""
    if not relation or not relation.startswith("same_person_verified:"):
        return None
    rest = relation[len("same_person_verified:"):]
    if not rest.strip():
        return None
    parts = {}
    for seg in rest.split(";"):
        if "=" not in seg:
            return None
        k, v = seg.split("=", 1)
        parts[k.strip()] = v.strip()
    if not parts.get("reviewer") or not parts.get("evidence_ref") \
            or not sha256_ok(parts.get("evidence_sha256", "")) \
            or not parts.get("basis"):
        return None
    return parts


class GateDenied(PermissionError):
    """Raised with explicit, machine-readable denial reasons."""
    def __init__(self, reasons):
        self.reasons = list(reasons)
        super().__init__(";".join(self.reasons))


class Registry:
    def __init__(self, path=":memory:", bootstrap_admins=None,
                 evidence_store=None, evidence_store_id=None):
        """bootstrap_admins: actor ids seeded as 'admin' from deployment
        configuration (operator-controlled config, never a per-request
        parameter). With none, nobody can approve any evidence review:
        everything stays pending_review (default deny).

        evidence_store (V2.3): the ONLY trusted controlled evidence store,
        injected from deployment configuration at construction time -- never
        a per-request parameter. It is a callable(locator) -> dict or an
        object with read(locator)/read_evidence(locator) -> dict. A caller
        supplied "read result" dict is never trusted (see _verify_evidence).
        """
        self._evidence_store = evidence_store
        self._evidence_store_id = evidence_store_id or (
            type(evidence_store).__name__ if evidence_store is not None else None)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._ensure_v23_columns()
        self.db.execute(
            "INSERT INTO registry_meta VALUES('schema_version',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (REGISTRY_SCHEMA_VERSION,))
        self.db.executemany(
            "INSERT OR IGNORE INTO channel(id,name,kind,access_rule,created_by,created_at)"
            " VALUES(?,?,?,?,?,?)",
            [(c[0], c[1], c[2], c[3], "seed", now()) for c in CHANNELS])
        for admin in (bootstrap_admins or []):
            self.db.execute(
                "INSERT OR IGNORE INTO actor_authority(actor_id,role,granted_by,basis,"
                "evidence_ref,evidence_sha256,status,created_at) VALUES(?,'admin',"
                "'bootstrap_config','deployment bootstrap admin',NULL,NULL,'active',?)",
                (admin, now()))
        self.db.commit()

    # ---------- audit ----------
    def _audit(self, rid, operation, permission, decision, actor, detail="",
               holder_ids=None, evidence_versions=None):
        self.db.execute(
            "INSERT INTO audit_log(resource_id,holder_ids,operation,permission,decision,"
            "actor,evidence_versions,detail,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (rid, json.dumps(holder_ids or []), operation, permission, decision, actor,
             json.dumps(evidence_versions or {}), detail, now()))

    def audit_trail(self, rid=None):
        q = "SELECT * FROM audit_log" + (" WHERE resource_id=?" if rid else "") + " ORDER BY id"
        return [dict(r) for r in self.db.execute(q, (rid,) if rid else ())]

    def _resource(self, rid):
        row = self.db.execute("SELECT * FROM resource WHERE id=?", (rid,)).fetchone()
        if not row:
            raise ValueError(f"resource not found: {rid}")
        return row

    # ---------- reviewer authority (V2.2: no self-declared reviewers) ----------
    def has_authority(self, actor, role):
        if not actor:
            return False
        row = self.db.execute(
            "SELECT 1 FROM actor_authority WHERE actor_id=? AND role=? AND status='active'",
            (actor, role)).fetchone()
        return bool(row)

    def grant_reviewer_role(self, actor_id, role, granted_by, basis,
                            evidence_ref=None, evidence_sha256=None):
        """Only an existing admin may grant a reviewer role, with basis and
        evidence hash. Nobody can self-grant by passing a parameter."""
        if role not in REVIEWER_ROLES:
            raise ValueError(role)
        if not self.has_authority(granted_by, "admin"):
            raise GateDenied([f"reviewer_role_grant_requires_admin:{granted_by}"])
        if granted_by == actor_id and role != "admin":
            raise GateDenied(["admin_cannot_self_grant_reviewer_role_independence"])
        if not basis or not evidence_ref:
            raise ValueError("reviewer role grant requires basis and evidence_ref")
        require_sha256(evidence_sha256, "evidence_sha256")
        self.db.execute(
            "INSERT INTO actor_authority(actor_id,role,granted_by,basis,evidence_ref,"
            "evidence_sha256,status,created_at) VALUES(?,?,?,?,?,?,'active',?)"
            " ON CONFLICT(actor_id,role) DO UPDATE SET granted_by=excluded.granted_by,"
            "basis=excluded.basis,evidence_ref=excluded.evidence_ref,"
            "evidence_sha256=excluded.evidence_sha256,status='active',revoked_at=NULL",
            (actor_id, role, granted_by, basis, evidence_ref, evidence_sha256, now()))
        self._audit(None, "grant_reviewer_role", None, "allow", granted_by,
                    f"{actor_id}:{role}")
        self.db.commit()
        return {"actor_id": actor_id, "role": role, "granted_by": granted_by}

    def revoke_reviewer_role(self, actor_id, role, revoked_by, basis=""):
        if not self.has_authority(revoked_by, "admin"):
            raise GateDenied(["reviewer_role_revoke_requires_admin"])
        self.db.execute("UPDATE actor_authority SET status='revoked',revoked_at=? "
                        "WHERE actor_id=? AND role=?", (now(), actor_id, role))
        self._audit(None, "revoke_reviewer_role", None, "allow", revoked_by,
                    f"{actor_id}:{role}:{basis}")
        self.db.commit()

    def _require_reviewer(self, reviewer, role, submitter=None, extra_forbidden=()):
        reasons = []
        if not reviewer:
            reasons.append("reviewer_required")
        elif not self.has_authority(reviewer, role):
            reasons.append(f"reviewer_lacks_authority:{role}:{reviewer}")
        if reviewer and submitter and reviewer == submitter:
            reasons.append("reviewer_must_be_independent_from_submitter")
        for f in extra_forbidden:
            if reviewer and f and reviewer == f:
                reasons.append(f"reviewer_not_independent:{f}")
        if reasons:
            raise GateDenied(reasons)

    def _ensure_v23_columns(self):
        """Open a pre-V2.3 (V2.2) standalone DB fail-closed: add V2.3
        columns and downgrade every prior approval to pending_review,
        because V2.2 could record a reviewed hash copied from the
        registration without ever seeing the evidence file. Such approvals
        must be re-reviewed with actual bytes / a trusted store read.
        Fresh V2.3 DBs and reopened V2.3 DBs are untouched."""
        added = False
        for table, col in (("resource", "third_party_reviewed_evidence_sha256"),
                           ("source_evidence", "reviewed_evidence_sha256")):
            cols = {r[1] for r in self.db.execute(f"PRAGMA table_info({table})")}
            if cols and col not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN {col} TEXT")
                added = True
        if not added:
            return
        self.db.execute(
            "UPDATE authorization SET evidence_status='pending_review',"
            "reviewer=NULL,reviewed_at=NULL,review_basis=NULL,"
            "reviewed_evidence_sha256=NULL WHERE evidence_status='valid'")
        self.db.execute(
            "UPDATE source_evidence SET status='pending_review',reviewer=NULL,"
            "reviewed_at=NULL,review_basis=NULL,reviewed_file_sha256=NULL,"
            "reviewed_evidence_sha256=NULL WHERE status='approved'")
        self.db.execute(
            "UPDATE resource SET data_class='unknown',"
            "data_class_status='pending_review' WHERE data_class='real'")
        self.db.execute(
            "UPDATE verifier_identity SET qualification_status='pending_review',"
            "qualification_reviewer=NULL,qualification_reviewed_at=NULL,"
            "qualification_review_basis=NULL,reviewed_evidence_sha256=NULL "
            "WHERE qualification_status='approved'")
        self.db.execute(
            "UPDATE qc_result SET human_review_status='pending_review',"
            "human_reviewer=NULL,human_reviewed_at=NULL,human_review_basis=NULL,"
            "human_review_evidence_ref=NULL,human_review_evidence_sha256=NULL "
            "WHERE human_review_status='approved'")
        self.db.execute(
            "UPDATE resource SET third_party_status='pending_review',"
            "third_party_claim_status='pending_review',third_party_reviewer=NULL,"
            "third_party_reviewed_at=NULL,third_party_review_basis=NULL,"
            "third_party_reviewed_evidence_sha256=NULL "
            "WHERE third_party_status='none_confirmed'")
        self.db.execute("UPDATE resource SET auth_epoch=auth_epoch+1")
        self.db.execute("UPDATE _gate_token SET invalidated=1,"
                        "invalidated_reason='v23_evidence_reverification_required' "
                        "WHERE used=0")
        self._audit(None, "v23_legacy_approvals_downgraded", None, "deny",
                    "migration", "pre-V2.3 approvals lacked mandatory evidence "
                    "file verification; all reset to pending_review")

    def _record_evidence_verification(self, review_kind, target_id, resource_id,
                                      reviewer, basis, registered_sha256,
                                      verified_sha256, method, locator,
                                      evidence_version, read_at, outcome,
                                      reason=""):
        self.db.execute(
            "INSERT INTO evidence_verification_history(review_kind,target_id,"
            "resource_id,reviewer,basis,registered_sha256,verified_sha256,"
            "method,locator,store_id,evidence_version,read_at,outcome,reason,"
            "created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (review_kind, target_id, resource_id, reviewer, basis,
             registered_sha256, verified_sha256, method, locator,
             self._evidence_store_id if locator else None, evidence_version,
             read_at, outcome, reason, now()))
        self.db.commit()

    def evidence_verification_history(self, target_id=None):
        q = ("SELECT * FROM evidence_verification_history"
             + (" WHERE target_id=?" if target_id else "") + " ORDER BY id")
        return [dict(r) for r in self.db.execute(
            q, (target_id,) if target_id else ())]

    def _verify_evidence(self, review_kind, target_id, resource_id, reviewer,
                         basis, registered_sha256, registered_ref=None,
                         evidence_bytes=None, evidence_locator=None,
                         evidence_version=None, evidence_read_result=None,
                         field="evidence"):
        """V2.3 mandatory evidence-file verification (all five reviews).

        The reviewer must present EITHER the actual evidence file bytes
        (recomputed SHA256 must equal the registered hash) OR a controlled
        locator resolved through the deployment-injected trusted evidence
        store, whose read result must carry: the same locator, read
        success, actual SHA256, evidence version, read time, reviewer and
        basis matching this review, and the registered evidence ref; if
        the store also returns content bytes they are recomputed and must
        match its declared actual SHA256. Hash-only, no file, a caller
        supplied read-result dict, or any mismatch is rejected and the
        item stays pending_review. Returns a dict whose verified_sha256
        is the recomputed/actual hash -- never a copy of the registered
        hash taken on trust. Every attempt is recorded in
        evidence_verification_history."""
        def fail(reason, verified=None, method=None, locator=None,
                 version=None, read_at=None):
            self._record_evidence_verification(
                review_kind, target_id, resource_id, reviewer, basis,
                registered_sha256, verified, method, locator, version,
                read_at, "rejected", reason)
            raise GateDenied([reason])
        if not sha256_ok(registered_sha256 or ""):
            fail(f"{field}_registered_sha256_invalid")
        if evidence_read_result is not None:
            fail(f"{field}_caller_supplied_read_result_not_trusted:"
                 "use actual bytes or the deployment-injected controlled store")
        if evidence_bytes is None and not evidence_locator:
            fail(f"{field}_file_required:hash_only_or_missing_evidence_rejected:"
                 "present actual evidence bytes or a controlled-store locator")
        verified, methods, read_at, version = None, [], None, evidence_version
        if evidence_bytes is not None:
            if isinstance(evidence_bytes, str) or not isinstance(
                    evidence_bytes, (bytes, bytearray, memoryview)):
                fail(f"{field}_bytes_must_be_actual_file_bytes_not_a_hash_or_text")
            raw = bytes(evidence_bytes)
            if not raw:
                fail(f"{field}_file_empty_rejected")
            verified = hashlib.sha256(raw).hexdigest()
            if verified != registered_sha256:
                fail(f"{field}_hash_mismatch:expected={registered_sha256}"
                     f":actual={verified}", verified=verified,
                     method="direct_bytes")
            methods.append("direct_bytes")
            read_at = now()
            version = version or "direct-bytes"
        if evidence_locator:
            if self._evidence_store is None:
                fail(f"{field}_controlled_store_not_configured:"
                     "locator cannot be trusted without a deployment-injected store",
                     locator=evidence_locator)
            reader = None
            for attr in ("read_evidence", "read"):
                if hasattr(self._evidence_store, attr):
                    reader = getattr(self._evidence_store, attr)
                    break
            if reader is None and callable(self._evidence_store):
                reader = self._evidence_store
            if reader is None:
                fail(f"{field}_controlled_store_has_no_read_interface",
                     locator=evidence_locator)
            try:
                result = reader(evidence_locator)
            except Exception as e:
                fail(f"{field}_controlled_store_read_failed:"
                     f"{type(e).__name__}:{e}", locator=evidence_locator)
            if not isinstance(result, dict):
                fail(f"{field}_controlled_store_result_not_a_record",
                     locator=evidence_locator)
            get = lambda *keys: next((result[k] for k in keys
                                      if result.get(k) is not None), None)
            loc = get("locator", "controlled_id", "id", "evidence_locator")
            ok = get("ok", "read_success", "success")
            if ok is None and str(result.get("status", "")).lower() in (
                    "ok", "success", "read_success", "found"):
                ok = True
            actual = get("actual_sha256", "sha256", "verified_sha256")
            store_version = get("version", "evidence_version", "store_version")
            store_read_at = get("read_at", "read_time", "read_timestamp")
            store_reviewer = get("reviewer", "read_by")
            store_basis = get("basis", "read_basis", "purpose")
            store_ref = get("evidence_ref", "registered_ref", "ref")
            content = get("content", "evidence_bytes", "bytes", "data")
            problems = []
            if loc != evidence_locator:
                problems.append("locator_mismatch")
            if ok is not True:
                problems.append("read_not_successful")
            if not sha256_ok(actual or ""):
                problems.append("actual_sha256_missing_or_invalid")
            if not store_version or not isinstance(store_version, str):
                problems.append("version_missing")
            if evidence_version and store_version != evidence_version:
                problems.append("version_mismatch")
            try:
                parsed = datetime.fromisoformat(
                    str(store_read_at).replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=timezone.utc)
                if parsed > datetime.now(timezone.utc) + timedelta(minutes=5):
                    problems.append("read_at_in_future")
            except Exception:
                problems.append("read_at_missing_or_invalid")
            if store_reviewer != reviewer:
                problems.append("reviewer_mismatch")
            if store_basis != basis:
                problems.append("basis_mismatch")
            if registered_ref is not None and store_ref != registered_ref:
                problems.append("evidence_ref_mismatch")
            if content is not None:
                if isinstance(content, str) or not isinstance(
                        content, (bytes, bytearray, memoryview)) or not bytes(content):
                    problems.append("store_content_not_actual_bytes")
                elif hashlib.sha256(bytes(content)).hexdigest() != actual:
                    problems.append("store_content_hash_mismatch_declared_actual")
            if problems:
                fail(f"{field}_controlled_store_read_rejected:"
                     + ",".join(problems), verified=actual,
                     method="controlled_store", locator=evidence_locator,
                     version=store_version, read_at=store_read_at)
            if actual != registered_sha256:
                fail(f"{field}_hash_mismatch:expected={registered_sha256}"
                     f":actual={actual}", verified=actual,
                     method="controlled_store", locator=evidence_locator,
                     version=store_version, read_at=store_read_at)
            if verified is not None and verified != actual:
                fail(f"{field}_bytes_and_store_hash_disagree",
                     verified=actual, method="direct_bytes+controlled_store",
                     locator=evidence_locator, version=store_version,
                     read_at=store_read_at)
            verified = actual
            methods.append("controlled_store")
            read_at, version = store_read_at, store_version
        method = "+".join(methods)
        self._record_evidence_verification(
            review_kind, target_id, resource_id, reviewer, basis,
            registered_sha256, verified, method, evidence_locator, version,
            read_at, "verified", "")
        return {"verified_sha256": verified, "method": method,
                "locator": evidence_locator, "store_id":
                self._evidence_store_id if evidence_locator else None,
                "evidence_version": version, "read_at": read_at,
                "reviewer": reviewer, "basis": basis}

    # ---------- channels & lawful search plans ----------
    def channels(self):
        return [dict(r) for r in self.db.execute("SELECT * FROM channel ORDER BY rowid")]

    def register_channel(self, channel_id, name, kind, access_rule, actor="operator"):
        """Extension mechanism for new channel types (lawful entries only)."""
        if not re.fullmatch(r"[a-z0-9_]{2,64}", channel_id or ""):
            raise ValueError("channel id must be lowercase slug")
        if not name or not kind or not access_rule:
            raise ValueError("channel name/kind/access_rule required")
        self._reject_illegal(access_rule)
        self.db.execute("INSERT INTO channel VALUES(?,?,?,?,?,?)",
                        (channel_id, name, kind, access_rule, actor, now()))
        self._audit(None, "register_channel", None, "allow", actor, channel_id)
        self.db.commit()
        return channel_id

    @staticmethod
    def _reject_illegal(text):
        low = (text or "").lower()
        for marker in ILLEGAL_ENTRY_MARKERS:
            if marker in low:
                raise GateDenied([f"illegal_search_or_access_entry:{marker}"])

    def search_plan(self, province="", city="", county="", township="",
                    dialect_keyword="", method="manual_or_platform_authorized_search_only"):
        """Generate lawful discovery queries per channel. Fetches nothing."""
        if method not in LAWFUL_SEARCH_METHODS:
            raise GateDenied([f"illegal_search_method:{method}"])
        terms = [x for x in [province, city, county, township, dialect_keyword, "方言"] if x]
        for t in terms:
            self._reject_illegal(t)
        query = " ".join(terms)
        return [{"channel": c["id"], "channel_name": c["name"], "query": query,
                 "province": province, "city": city, "county": county, "township": township,
                 "dialect_keyword": dialect_keyword, "access_rule": c["access_rule"],
                 "method": method, "fetches_content": False} for c in self.channels()]

    def validate_search_entry(self, url, method="manual_or_platform_authorized_search_only"):
        """Reject illegal search/access entries (bypass, bulk download, ...)."""
        if method not in LAWFUL_SEARCH_METHODS:
            raise GateDenied([f"illegal_search_method:{method}"])
        self._reject_illegal(url)
        p = urlparse(url or "")
        if p.scheme not in ("https", "http") or not p.netloc:
            raise GateDenied(["illegal_search_entry:not_a_public_http_url"])
        return {"url": normalize_url(url), "method": method, "lawful_entry": True}

    # ---------- resource discovery registration ----------
    def register_resource(self, url, platform, title="", creator_name="", published_at=None,
                          content_type="video", visibility="unknown", province=None, city=None,
                          county=None, township=None, candidate_point=None,
                          dialect_category=None, region_basis=None, content_sha256=None,
                          data_class="unknown", actor="operator",
                          is_test_fixture=False, fixture_label=None):
        """Discovery record only (state A).

        V2.2/V2.3 item 1: data_class='real' is a CLAIM only. It is stored as
        claimed_data_class with effective data_class='unknown' and
        data_class_status='pending_review'; it takes effect only after an
        independent source-evidence review (submit_source_evidence +
        review_source_evidence). 'synthetic' is a safe downgrade and takes
        effect immediately (synthetic can never enter D). Test fixtures are
        explicitly labelled and never counted as real corpus."""
        if platform not in {c["id"] for c in self.channels()}:
            raise ValueError(f"unknown channel: {platform}")
        if data_class not in DATA_CLASSES:
            raise ValueError("bad data_class")
        if content_sha256 is not None:
            require_sha256(content_sha256, "content_sha256")
        if published_at is not None and not strict_date_ok(published_at):
            raise ValueError("invalid published_at date")
        nurl, fp = normalize_url(url), fingerprint(title)
        dup = self.db.execute("SELECT id FROM resource WHERE normalized_url=?", (nurl,)).fetchone()
        if dup:
            self._audit(dup["id"], "register_discovery", None, "deny", actor,
                        "duplicate_normalized_url")
            self.db.commit()
            return {"id": dup["id"], "duplicate": True, "reason": "normalized_url"}
        rid = "res_" + uuid.uuid4().hex[:16]
        status = "candidate" if (candidate_point and region_basis) else "unknown"
        if data_class == "real":
            effective, dc_status = "unknown", "pending_review"
        elif data_class == "synthetic":
            effective, dc_status = "synthetic", "synthetic_confirmed"
        else:
            effective, dc_status = "unknown", "unknown"
        if is_test_fixture and not fixture_label:
            fixture_label = "TEST_FIXTURE_NOT_REAL_DATA"
        self.db.execute(
            "INSERT INTO resource(id,url,normalized_url,platform,title,creator_name,published_at,"
            "content_type,visibility,province,city,county,township,candidate_point,"
            "dialect_category,region_basis,classification_status,third_party_status,"
            "content_sha256,title_fingerprint,state,data_class,claimed_data_class,"
            "data_class_status,is_test_fixture,fixture_label,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,'A_discovered',"
            "?,?,?,?,?,?,?)",
            (rid, url, nurl, platform, title, creator_name, published_at, content_type,
             visibility, province, city, county, township, candidate_point, dialect_category,
             region_basis, status, content_sha256, fp, effective, data_class, dc_status,
             1 if is_test_fixture else 0, fixture_label, now(), now()))
        self.db.execute(
            "INSERT INTO data_class_history(resource_id,old_class,new_class,old_status,"
            "new_status,basis,actor,reviewer,source_evidence_id,created_at)"
            " VALUES(?,NULL,?,NULL,?,?,?,?,NULL,?)",
            (rid, effective, dc_status,
             f"registration claim={data_class} fixture={bool(is_test_fixture)}",
             actor, None, now()))
        links = []
        for row in self.db.execute(
                "SELECT id,content_sha256,title_fingerprint FROM resource WHERE id<>? AND "
                "((content_sha256 IS NOT NULL AND content_sha256=?) OR "
                " (title_fingerprint IS NOT NULL AND title_fingerprint=?))",
                (rid, content_sha256, fp)):
            reason = ("same_content_sha256" if content_sha256
                      and row["content_sha256"] == content_sha256
                      else "same_title_fingerprint_suspect_repost")
            self.db.execute("INSERT INTO duplicate_link VALUES(?,?,?,?,?)",
                            ("dup_" + uuid.uuid4().hex[:12], rid, row["id"], reason, now()))
            links.append({"duplicate_of": row["id"], "reason": reason})
        self._audit(rid, "register_discovery", None, "allow", actor,
                    f"{platform} claimed={data_class} effective={effective} "
                    f"fixture={bool(is_test_fixture)}")
        self.db.commit()
        return {"id": rid, "duplicate": False, "state": "A_discovered",
                "classification_status": status, "third_party_status": "pending_review",
                "claimed_data_class": data_class, "data_class": effective,
                "data_class_status": dc_status, "is_test_fixture": bool(is_test_fixture),
                "duplicate_links": links}

    def declare_third_party(self, rid, status, basis=None, evidence_ref=None, actor="operator",
                            check_material_ref=None, check_material_sha256=None,
                            check_method=None, check_scope=None):
        """Submit a third-party claim (V2.2 item 5).

        'none_confirmed' is permissive, so submission alone never takes
        effect: it requires auditable check material (ref + SHA256 +
        method + scope, not a bare non-empty string) and stays
        claim_status='pending_review' with effective status
        'pending_review' until an independent third_party_reviewer approves
        via review_third_party(). 'present' blocks immediately (safe
        direction) and requires registering each third-party holder."""
        self._resource(rid)
        if status not in ("none_confirmed", "present", "pending_review"):
            raise ValueError(status)
        if status == "none_confirmed":
            missing = [k for k, v in [("basis", basis), ("evidence_ref", evidence_ref),
                                      ("check_material_ref", check_material_ref),
                                      ("check_method", check_method),
                                      ("check_scope", check_scope)] if not v]
            if missing:
                raise ValueError("none_confirmed requires auditable check material: "
                                 + ",".join(missing)
                                 + " (a bare basis/evidence string is not enough)")
            require_sha256(check_material_sha256, "check_material_sha256")
            self.db.execute(
                "UPDATE resource SET third_party_status='pending_review',"
                "third_party_claim_status='pending_review',third_party_basis=?,"
                "third_party_evidence_ref=?,third_party_check_material_ref=?,"
                "third_party_check_material_sha256=?,third_party_check_method=?,"
                "third_party_check_scope=?,third_party_submitted_by=?,"
                "third_party_reviewer=NULL,third_party_reviewed_at=NULL,"
                "third_party_review_basis=NULL,"
                "third_party_reviewed_evidence_sha256=NULL,updated_at=? WHERE id=?",
                (basis, evidence_ref, check_material_ref, check_material_sha256,
                 check_method, check_scope, actor, now(), rid))
            self._bump_epoch(rid, "third_party_claim_submitted")
            self._audit(rid, "declare_third_party", None, "allow", actor,
                        "none_confirmed submitted pending_review")
            self.db.commit()
            return "pending_review"
        if status == "present" and not basis:
            raise ValueError("present requires basis describing the third-party content")
        self.db.execute(
            "UPDATE resource SET third_party_status=?,third_party_claim_status=?,"
            "third_party_basis=?,third_party_evidence_ref=?,"
            "third_party_submitted_by=?,updated_at=? WHERE id=?",
            (status, status, basis, evidence_ref, actor, now(), rid))
        self._bump_epoch(rid, "third_party_declared_" + status)
        self._audit(rid, "declare_third_party", None, "allow", actor, status)
        self.db.commit()
        return status

    def review_third_party(self, rid, reviewer, decision="approve", basis="",
                           check_material_bytes=None, evidence_locator=None,
                           check_material_locator=None, evidence_version=None,
                           evidence_read_result=None):
        """Independent review of a none_confirmed claim. Reviewer must hold
        third_party_reviewer authority and differ from the submitter; V2.3:
        the actual check-material file bytes or a trusted controlled-store
        read is mandatory -- hash-only/missing is rejected, claim stays
        pending_review."""
        res = self._resource(rid)
        if res["third_party_claim_status"] != "pending_review":
            raise GateDenied(["third_party_claim_not_pending_review:"
                              + str(res["third_party_claim_status"])])
        self._require_reviewer(reviewer, "third_party_reviewer",
                               submitter=res["third_party_submitted_by"])
        if not basis:
            raise ValueError("third-party review requires basis")
        ver = self._verify_evidence(
            "review_third_party", rid, rid, reviewer, basis,
            res["third_party_check_material_sha256"],
            registered_ref=res["third_party_check_material_ref"],
            evidence_bytes=check_material_bytes,
            evidence_locator=evidence_locator or check_material_locator,
            evidence_version=evidence_version,
            evidence_read_result=evidence_read_result,
            field="third_party_check_material")
        if decision == "approve":
            self.db.execute(
                "UPDATE resource SET third_party_status='none_confirmed',"
                "third_party_claim_status='approved',third_party_reviewer=?,"
                "third_party_reviewed_at=?,third_party_review_basis=?,"
                "third_party_reviewed_evidence_sha256=?,updated_at=? "
                "WHERE id=?", (reviewer, now(), basis, ver["verified_sha256"],
                              now(), rid))
            out = "none_confirmed"
        elif decision == "reject":
            self.db.execute(
                "UPDATE resource SET third_party_status='pending_review',"
                "third_party_claim_status='rejected',third_party_reviewer=?,"
                "third_party_reviewed_at=?,third_party_review_basis=?,"
                "third_party_reviewed_evidence_sha256=?,updated_at=? "
                "WHERE id=?", (reviewer, now(), basis, ver["verified_sha256"],
                              now(), rid))
            out = "pending_review"
        else:
            raise ValueError(decision)
        self._bump_epoch(rid, "third_party_review_" + decision)
        self._audit(rid, "review_third_party", None, "allow", reviewer,
                    f"{decision}:{basis}")
        self.db.commit()
        return out

    def _bump_epoch(self, rid, reason):
        """Authorization/evidence change: bump epoch and invalidate every
        unused gate token for this resource (old tokens/jobs cannot ride)."""
        self.db.execute("UPDATE resource SET auth_epoch=auth_epoch+1,updated_at=? WHERE id=?",
                        (now(), rid))
        self.db.execute("UPDATE _gate_token SET invalidated=1,invalidated_reason=? "
                        "WHERE resource_id=? AND used=0", (reason, rid))

    def correct_classification(self, rid, candidate_point=None, dialect_category=None,
                               region_basis=None, actor="reviewer"):
        if not region_basis:
            raise ValueError("manual correction requires region_basis (依据)")
        if not actor:
            raise ValueError("manual correction requires actor")
        old = self._resource(rid)
        self.db.execute("UPDATE resource SET candidate_point=?,dialect_category=?,region_basis=?,"
                        "classification_status='manually_corrected',updated_at=? WHERE id=?",
                        (candidate_point, dialect_category, region_basis, now(), rid))
        self.db.execute("INSERT INTO correction_log(resource_id,field,old_value,new_value,"
                        "basis,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                        (rid, "classification", old["candidate_point"], candidate_point,
                         region_basis, actor, now()))
        self._audit(rid, "manual_correction", None, "allow", actor, region_basis)
        self.db.commit()

    # ---------- rights holders ----------
    def add_holder(self, rid, role, display_name, identity_relation="", subtype=None,
                   actor="operator", identity_ref=None):
        self._resource(rid)
        if role not in HOLDER_ROLES:
            raise ValueError(role)
        if not display_name:
            raise ValueError("display_name required")
        if role == "third_party_content" and subtype not in THIRD_PARTY_SUBTYPES:
            raise ValueError(f"third_party_content requires subtype in {THIRD_PARTY_SUBTYPES}")
        # V2.2 item 4: same-name creator/speaker only with strict
        # same_person_verified:reviewer=..;evidence_ref=..;evidence_sha256=..;basis=..
        # where reviewer holds identity_reviewer authority and is not the
        # registering actor. Bare prefix / empty basis / colon-only rejected.
        other = {"creator": "speaker", "speaker": "creator"}.get(role)
        if other:
            clash = self.db.execute(
                "SELECT id FROM rights_holder WHERE resource_id=? AND role=? AND display_name=?",
                (rid, other, display_name)).fetchone()
            if clash:
                parsed = parse_same_person_verified(identity_relation or "")
                if not parsed:
                    raise ValueError(
                        "creator and speaker with same name require strict "
                        "identity_relation='same_person_verified:reviewer=<id>;"
                        "evidence_ref=<ref>;evidence_sha256=<64hex>;basis=<non-empty>'; "
                        "bare prefix/empty basis rejected")
                self._require_reviewer(parsed["reviewer"], "identity_reviewer",
                                       submitter=actor)
        hid = "holder_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT OR IGNORE INTO rights_holder(id,resource_id,role,subtype,display_name,"
            "identity_relation,identity_ref,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (hid, rid, role, subtype, display_name, identity_relation,
             identity_ref or f"identity://{role}/{display_name}", now()))
        row = self.db.execute("SELECT id FROM rights_holder WHERE resource_id=? AND role=? "
                              "AND display_name=?", (rid, role, display_name)).fetchone()
        self._audit(rid, "add_holder", None, "allow", actor, f"{role}:{display_name}",
                    holder_ids=[row["id"]])
        self.db.commit()
        return row["id"]

    def holders(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM rights_holder WHERE resource_id=? ORDER BY rowid", (rid,))]

    # ---------- authorization records ----------
    def grant(self, rid, holder_id, permission, status="granted", scope=None,
              evidence_ref=None, evidence_status=None, valid_from=None, valid_to=None,
              revoke_condition=None, actor="operator", evidence_file_sha256=None,
              scope_permissions=None, authorization_subject_ref=None):
        """SUBMIT one permission record for one holder (V2.2 item 5).

        Submission and evidence review are split: new evidence is ALWAYS
        evidence_status='pending_review' here. Passing evidence_status=
        'valid' (forged self-approval) is rejected; only an independent
        authorization_reviewer can mark it valid via review_authorization().
        The authorization subject must bind to the holder's identity_ref,
        scope must explicitly cover this permission, and the evidence file
        SHA256 is required. Re-submission (evidence replacement) bumps the
        epoch, invalidates old gate tokens and pending jobs, and resets
        review state; full history is retained."""
        self._resource(rid)
        if permission not in PERMISSIONS:
            raise ValueError(permission)
        holder = self.db.execute("SELECT * FROM rights_holder WHERE id=? AND resource_id=?",
                                 (holder_id, rid)).fetchone()
        if not holder:
            raise ValueError("holder does not belong to this resource")
        if status not in ("granted", "denied", "unknown", "pending"):
            raise ValueError(status)
        if evidence_status is not None and evidence_status != "pending_review":
            raise ValueError("evidence_status cannot be self-declared "
                             f"{evidence_status!r} at submission; new evidence is "
                             "pending_review until independent review")
        if not strict_date_ok(valid_from) or not strict_date_ok(valid_to):
            raise ValueError("invalid date (strict YYYY-MM-DD)")
        subject_ref = authorization_subject_ref or holder["identity_ref"]
        if status == "granted":
            missing = [k for k, v in [("scope", scope), ("evidence_ref", evidence_ref),
                                      ("valid_from", valid_from), ("valid_to", valid_to),
                                      ("revoke_condition", revoke_condition)] if not v]
            if missing:
                raise ValueError("granted authorization requires: " + ",".join(missing))
            require_sha256(evidence_file_sha256, "evidence_file_sha256")
            if valid_from > valid_to:
                raise ValueError("valid_from after valid_to")
            if subject_ref != holder["identity_ref"]:
                raise GateDenied(["authorization_subject_not_bound_to_holder:"
                                  f"subject={subject_ref} holder_identity={holder['identity_ref']}"])
            perms = list(scope_permissions) if scope_permissions else \
                ([permission] if permission in (scope or "") else [])
            if permission not in perms:
                raise GateDenied([f"authorization_scope_does_not_cover_permission:{permission}"])
            unknown_perms = [p for p in perms if p not in PERMISSIONS]
            if unknown_perms:
                raise ValueError(f"unknown scope_permissions {unknown_perms}")
        else:
            perms = list(scope_permissions or [])
        ev_hash = hashlib.sha256(json.dumps(
            [rid, holder_id, permission, scope, evidence_ref, evidence_file_sha256,
             valid_from, valid_to, revoke_condition], ensure_ascii=False).encode()).hexdigest() \
            if evidence_ref else None
        existing = self.db.execute(
            "SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",
            (rid, holder_id, permission)).fetchone()
        version = (existing["version"] + 1) if existing else 1
        auth_id = existing["id"] if existing else "auth_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO authorization(id,resource_id,holder_id,permission,status,scope,"
            "scope_permissions,authorization_subject_ref,evidence_ref,evidence_hash,"
            "evidence_file_sha256,evidence_status,version,valid_from,valid_to,"
            "revoke_condition,revoked,recorded_by,recorded_at,updated_at,"
            "reviewer,reviewed_at,review_basis,reviewed_evidence_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,?,?,0,?,?,?,NULL,NULL,NULL,NULL)"
            " ON CONFLICT(resource_id,holder_id,permission) DO UPDATE SET"
            " status=excluded.status,scope=excluded.scope,"
            " scope_permissions=excluded.scope_permissions,"
            " authorization_subject_ref=excluded.authorization_subject_ref,"
            " evidence_ref=excluded.evidence_ref,evidence_hash=excluded.evidence_hash,"
            " evidence_file_sha256=excluded.evidence_file_sha256,"
            " evidence_status='pending_review',version=excluded.version,"
            " valid_from=excluded.valid_from,valid_to=excluded.valid_to,"
            " revoke_condition=excluded.revoke_condition,revoked=0,"
            " recorded_by=excluded.recorded_by,updated_at=excluded.updated_at,"
            " reviewer=NULL,reviewed_at=NULL,review_basis=NULL,"
            " reviewed_evidence_sha256=NULL",
            (auth_id, rid, holder_id, permission, status, scope, json.dumps(perms),
             subject_ref, evidence_ref, ev_hash, evidence_file_sha256, version,
             valid_from, valid_to, revoke_condition, actor, now(), now()))
        self.db.execute(
            "INSERT INTO authorization_history(authorization_id,resource_id,holder_id,"
            "permission,old_status,new_status,version,actor,reason,evidence_ref,"
            "evidence_file_sha256,evidence_status,reviewer,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (auth_id, rid, holder_id, permission,
             existing["status"] if existing else None, status, version, actor, scope,
             evidence_ref, evidence_file_sha256, "pending_review", None, now()))
        self._bump_epoch(rid, "authorization_evidence_submitted_or_replaced")
        self._audit(rid, "authorization_submitted_" + status, permission, "allow", actor,
                    f"holder={holder_id} version={version} evidence=pending_review",
                    holder_ids=[holder_id], evidence_versions={auth_id: version})
        self.db.commit()
        return {"authorization_id": auth_id, "version": version,
                "evidence_hash": ev_hash, "evidence_status": "pending_review",
                "evidence_file_sha256": evidence_file_sha256}

    def review_authorization(self, authorization_id, reviewer, decision="approve",
                             basis="", evidence_bytes=None,
                             reviewed_evidence_sha256=None,
                             evidence_locator=None, evidence_version=None,
                             evidence_read_result=None):
        """Independent evidence review (V2.2 item 5). Only an actor holding
        authorization_reviewer authority, different from the submitter, may
        mark evidence 'valid'. Records reviewer/time/basis and the exact
        evidence file SHA256 reviewed; presented bytes must hash-match."""
        a = self.db.execute("SELECT * FROM authorization WHERE id=?",
                            (authorization_id,)).fetchone()
        if not a:
            raise ValueError("authorization not found")
        if a["evidence_status"] != "pending_review":
            raise GateDenied(["authorization_evidence_not_pending_review:"
                              + str(a["evidence_status"])])
        self._require_reviewer(reviewer, "authorization_reviewer",
                               submitter=a["recorded_by"])
        if not basis:
            raise ValueError("authorization review requires basis")
        if reviewed_evidence_sha256 is not None and \
                reviewed_evidence_sha256 != a["evidence_file_sha256"]:
            raise GateDenied(["authorization_evidence_hash_mismatch:"
                              f"reviewed={reviewed_evidence_sha256} "
                              f"stored={a['evidence_file_sha256']}"])
        ver = self._verify_evidence(
            "review_authorization", authorization_id, a["resource_id"],
            reviewer, basis, a["evidence_file_sha256"],
            registered_ref=a["evidence_ref"], evidence_bytes=evidence_bytes,
            evidence_locator=evidence_locator,
            evidence_version=evidence_version,
            evidence_read_result=evidence_read_result,
            field="authorization_evidence")
        holder = self.db.execute("SELECT * FROM rights_holder WHERE id=?",
                                 (a["holder_id"],)).fetchone()
        if not holder or holder["resource_id"] != a["resource_id"] or \
                a["authorization_subject_ref"] != holder["identity_ref"]:
            raise GateDenied(["authorization_subject_not_bound_to_holder"])
        if decision == "approve":
            if a["status"] != "granted" or not a["scope"] or not a["valid_from"] \
                    or not a["valid_to"] or not a["revoke_condition"] \
                    or not sha256_ok(a["evidence_file_sha256"] or ""):
                raise GateDenied(["authorization_incomplete_cannot_approve_evidence"])
            new_status = "valid"
        elif decision == "reject":
            new_status = "rejected"
        else:
            raise ValueError(decision)
        self.db.execute(
            "UPDATE authorization SET evidence_status=?,reviewer=?,reviewed_at=?,"
            "review_basis=?,reviewed_evidence_sha256=?,updated_at=? WHERE id=?",
            (new_status, reviewer, now(), basis, ver["verified_sha256"],
             now(), authorization_id))
        self.db.execute(
            "INSERT INTO authorization_history(authorization_id,resource_id,holder_id,"
            "permission,old_status,new_status,version,actor,reason,evidence_ref,"
            "evidence_file_sha256,evidence_status,reviewer,created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (authorization_id, a["resource_id"], a["holder_id"], a["permission"],
             a["status"], a["status"], a["version"], reviewer, basis,
             a["evidence_ref"], a["evidence_file_sha256"], new_status, reviewer, now()))
        self._bump_epoch(a["resource_id"], "authorization_evidence_review_" + decision)
        self._audit(a["resource_id"], "review_authorization", a["permission"], "allow",
                    reviewer, f"{decision}:{basis}", holder_ids=[a["holder_id"]],
                    evidence_versions={authorization_id: a["version"]})
        self.db.commit()
        return {"authorization_id": authorization_id, "evidence_status": new_status,
                "reviewer": reviewer, "verified_evidence_sha256":
                ver["verified_sha256"], "evidence_verification": ver}

    def authorization_history(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM authorization_history WHERE resource_id=? ORDER BY id", (rid,))]

    def _valid_grant(self, rid, holder_id, permission, as_of):
        """Return (authorization row or None, denial reason or None).
        V2.2: evidence must be independently reviewed 'valid', the reviewed
        hash must equal the current evidence file hash (replacement/tamper
        breaks it), scope must cover the permission, and the authorization
        subject must still bind to the holder identity."""
        a = self.db.execute(
            "SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",
            (rid, holder_id, permission)).fetchone()
        if not a:
            return None, "missing"
        if a["revoked"] or a["status"] == "revoked":
            return None, "revoked"
        if a["status"] != "granted":
            return None, f"status_{a['status']}"
        if not a["evidence_ref"] or not a["scope"]:
            return None, "evidence_invalid"
        if a["evidence_status"] == "pending_review":
            return None, "evidence_pending_review"
        if a["evidence_status"] != "valid":
            return None, f"evidence_{a['evidence_status']}"
        if not sha256_ok(a["evidence_file_sha256"] or "") or \
                a["reviewed_evidence_sha256"] != a["evidence_file_sha256"]:
            return None, "evidence_hash_mismatch"
        if not a["reviewer"] or not a["reviewed_at"]:
            return None, "evidence_review_record_missing"
        try:
            perms = json.loads(a["scope_permissions"] or "[]")
        except Exception:
            perms = []
        if permission not in perms:
            return None, "scope_mismatch"
        holder = self.db.execute("SELECT * FROM rights_holder WHERE id=?",
                                 (holder_id,)).fetchone()
        if not holder or a["authorization_subject_ref"] != holder["identity_ref"]:
            return None, "subject_binding_mismatch"
        if a["valid_from"] and a["valid_from"] > as_of:
            return None, "not_yet_valid"
        if a["valid_to"] and a["valid_to"] < as_of:
            return None, "expired"
        return a, None

    # ---------- unified gate (default deny) ----------
    def gate(self, rid, permission, actor="operator", operation=None, as_of=None,
             audit=True):
        """Default-deny authorization gate.

        Returns dict(allowed, reasons, bindings) where bindings pin the
        resource id, each required holder id + role, the permission and the
        exact authorization evidence version/hash relied upon. Every allow
        and every deny is audit-logged with the actor.
        """
        if permission not in PERMISSIONS:
            raise ValueError(permission)
        as_of = as_of or today()
        if not strict_date_ok(as_of):
            raise ValueError("invalid as_of date")
        res = self.db.execute("SELECT * FROM resource WHERE id=?", (rid,)).fetchone()
        reasons, bindings = [], []
        if not res:
            reasons.append("resource_not_found")
        else:
            if res["frozen"]:
                reasons.append("resource_frozen_pending_withdrawal_review")
            if res["third_party_status"] == "pending_review":
                if res["third_party_claim_status"] == "pending_review":
                    reasons.append("third_party_none_confirmed_claim_pending_review")
                reasons.append("third_party_status_pending_review")
            elif res["third_party_status"] == "none_confirmed" and (
                    res["third_party_claim_status"] != "approved" or
                    not sha256_ok(res["third_party_check_material_sha256"] or "") or
                    res["third_party_reviewed_evidence_sha256"] !=
                    res["third_party_check_material_sha256"] or
                    not res["third_party_reviewer"] or
                    res["third_party_reviewer"] == res["third_party_submitted_by"]):
                reasons.append("third_party_none_confirmed_evidence_not_verified")
            elif res["third_party_status"] == "present":
                tp = self.db.execute(
                    "SELECT id FROM rights_holder WHERE resource_id=? "
                    "AND role='third_party_content'", (rid,)).fetchall()
                if not tp:
                    reasons.append("third_party_present_but_no_holder_registered")
            # Required roles (creator / speaker).
            for role in REQUIRED_HOLDERS[permission]:
                holders = self.db.execute(
                    "SELECT id FROM rights_holder WHERE resource_id=? AND role=?",
                    (rid, role)).fetchall()
                if not holders:
                    reasons.append(f"missing_{role}_holder_for_{permission}")
                    continue
                granted = []
                for h in holders:
                    a, why = self._valid_grant(rid, h["id"], permission, as_of)
                    if a:
                        granted.append((h["id"], a))
                    else:
                        reasons.append(f"{role}_grant_{why}_for_{permission}")
                for hid, a in granted:
                    bindings.append({"holder_id": hid, "role": role, "permission": permission,
                                     "authorization_id": a["id"], "evidence_version": a["version"],
                                     "evidence_hash": a["evidence_hash"]})
            # Registered institution / third-party holders must each grant too.
            for h in self.db.execute(
                    "SELECT id,role,subtype FROM rights_holder WHERE resource_id=? "
                    "AND role IN ('institution','third_party_content')", (rid,)):
                a, why = self._valid_grant(rid, h["id"], permission, as_of)
                if not a:
                    label = h["subtype"] or h["role"]
                    reasons.append(f"{h['role']}[{label}]_grant_{why}_for_{permission}")
                else:
                    bindings.append({"holder_id": h["id"], "role": h["role"],
                                     "permission": permission, "authorization_id": a["id"],
                                     "evidence_version": a["version"],
                                     "evidence_hash": a["evidence_hash"]})
        allowed = not reasons
        if audit:
            self._audit(rid, operation or ("gate:" + permission), permission,
                        "allow" if allowed else "deny", actor,
                        ";".join(reasons) if reasons else "all_required_grants_valid",
                        holder_ids=[b["holder_id"] for b in bindings],
                        evidence_versions={b["authorization_id"]: b["evidence_version"]
                                           for b in bindings})
            self.db.commit()
        return {"allowed": allowed, "reasons": reasons, "resource_id": rid,
                "permission": permission, "actor": actor, "bindings": bindings,
                "auth_epoch": res["auth_epoch"] if res else None}

    def _require_gate(self, rid, operation, actor, as_of=None):
        result = self.gate(rid, OPERATIONS[operation], actor=actor,
                           operation=operation, as_of=as_of)
        if not result["allowed"]:
            raise GateDenied(result["reasons"])
        return result

    # ---------- operation entry points (all gated, token-bound) ----------
    def _issue_token(self, gate_result, operation, actor):
        token = secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO _gate_token(token_hash,resource_id,operation,actor,auth_epoch,"
            "evidence_versions,expires_at,used,invalidated) VALUES(?,?,?,?,?,?,?,0,0)",
            (hashlib.sha256(token.encode()).hexdigest(), gate_result["resource_id"],
             operation, actor, gate_result["auth_epoch"],
             json.dumps({b["authorization_id"]: b["evidence_version"]
                         for b in gate_result["bindings"]}),
             (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()))
        self.db.commit()
        return token

    def _process_operation(self, token, rid, operation, actor, payload=None):
        """Underlying processor. Refuses direct calls: a valid, unused,
        unexpired gate token bound to this resource/operation/actor and to
        the current authorization epoch + evidence versions is required."""
        payload = payload or {}
        row = None
        if token:
            row = self.db.execute("SELECT * FROM _gate_token WHERE token_hash=?",
                                  (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        res = self.db.execute("SELECT auth_epoch FROM resource WHERE id=?", (rid,)).fetchone()
        reasons = []
        if not row:
            reasons.append("gate_token_missing_or_invalid_direct_call_forbidden")
        else:
            if row["used"]:
                reasons.append("gate_token_already_used")
            if row["invalidated"]:
                reasons.append("gate_token_invalidated_evidence_changed")
            if row["resource_id"] != rid or row["operation"] != operation or row["actor"] != actor:
                reasons.append("gate_token_binding_mismatch")
            if row["expires_at"] < now():
                reasons.append("gate_token_expired")
            if res and row["auth_epoch"] != res["auth_epoch"]:
                reasons.append("authorization_changed_since_gate_token_issued")
        if reasons:
            self._audit(rid, operation, OPERATIONS.get(operation), "deny", actor,
                        ";".join(reasons))
            self.db.commit()
            raise GateDenied(reasons)
        self.db.execute("UPDATE _gate_token SET used=1 WHERE token_hash=?", (row["token_hash"],))
        kind = {"download_video": "original_resource", "extract_audio": "original_audio",
                "save_audio": "original_audio", "transcribe": "transcript",
                "annotate": payload.get("kind", "ipa_annotation"),
                "public_display": "original_resource",
                "redistribute": "original_resource",
                "export_commercial_data": "original_resource"}.get(operation)
        if kind not in DERIVED_KINDS:
            raise ValueError(f"bad derived kind {kind}")
        content = payload.get("content_bytes")
        sha = hashlib.sha256(content).hexdigest() if isinstance(content, (bytes, bytearray)) \
            else payload.get("sha256")
        if sha is not None:
            require_sha256(sha, "sha256")
        did = "derived_" + uuid.uuid4().hex[:16]
        self.db.execute(
            "INSERT INTO derived_artifact VALUES(?,?,?,?,?,?,'active',?,?,?)",
            (did, rid, kind, payload.get("parent_id"), payload.get("version_label"),
             sha, actor, now(), now()))
        audio_version = None
        if operation == "download_video" and sha:
            self.db.execute("UPDATE resource SET content_sha256=?,"
                            "current_original_derived_id=?,updated_at=? WHERE id=?",
                            (sha, did, now(), rid))
        if operation in ("extract_audio", "save_audio") and sha:
            # V2.2 item 3: this becomes the resource's current authorized
            # received audio. Any previous QC is automatically invalidated
            # (history retained); verifications bound to the old audio
            # version become stale for C/D.
            cur = self._resource(rid)
            audio_version = (cur["audio_version"] or 0) + 1
            self.db.execute(
                "UPDATE qc_result SET status='invalidated',invalidated_at=?,"
                "invalidated_reason='audio_changed_new_version' WHERE resource_id=? "
                "AND status='active'", (now(), rid))
            self.db.execute(
                "UPDATE resource SET current_audio_derived_id=?,current_audio_sha256=?,"
                "audio_version=?,updated_at=? WHERE id=?",
                (did, sha, audio_version, now(), rid))
        self._audit(rid, operation, OPERATIONS[operation], "allow", actor,
                    f"derived={did} kind={kind} audio_version={audio_version}")
        self.db.commit()
        return {"resource_id": rid, "operation": operation, "derived_id": did,
                "kind": kind, "sha256": sha, "status": "active",
                "audio_version": audio_version,
                "note": "authorized local intake/record only; no platform download performed"}

    def perform_operation(self, rid, operation, actor="operator", payload=None, as_of=None):
        """Single public entry for the nine gated operations."""
        if operation not in OPERATIONS:
            raise ValueError(operation)
        if operation == "export_training_set":
            return self.export_training_set([rid], actor=actor,
                                            version_label=(payload or {}).get("version_label"),
                                            as_of=as_of)
        gate_result = self._require_gate(rid, operation, actor, as_of=as_of)
        token = self._issue_token(gate_result, operation, actor)
        return self._process_operation(token, rid, operation, actor, payload)

    # Named entry points (thin wrappers over the unified gated path).
    def download_video(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "download_video", actor, payload, as_of)

    def request_download(self, url, actor="operator"):
        """Unauthorized/unknown download requests are always refused: only a
        registered resource with a valid video_download grant may proceed,
        and even then no platform fetching is implemented."""
        row = self.db.execute("SELECT id FROM resource WHERE normalized_url=?",
                              (normalize_url(url),)).fetchone()
        if not row:
            self._audit(None, "download_video", "video_download", "deny", actor,
                        "unregistered_resource_download_refused")
            self.db.commit()
            raise GateDenied(["unregistered_resource_download_refused"])
        return self.download_video(row["id"], actor=actor)

    def extract_audio(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "extract_audio", actor, payload, as_of)

    def save_audio(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "save_audio", actor, payload, as_of)

    def transcribe(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "transcribe", actor, payload, as_of)

    def annotate(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "annotate", actor, payload, as_of)

    def export_commercial_data(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "export_commercial_data", actor, payload, as_of)

    def public_display(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "public_display", actor, payload, as_of)

    def redistribute(self, rid, actor="operator", payload=None, as_of=None):
        return self.perform_operation(rid, "redistribute", actor, payload, as_of)

    # ---------- jobs bound to authorization epoch ----------
    def create_job(self, rid, operation, actor="operator", as_of=None):
        if operation not in OPERATIONS:
            raise ValueError(operation)
        gate_result = self._require_gate(rid, operation, actor, as_of=as_of)
        jid = "job_" + uuid.uuid4().hex[:16]
        self.db.execute(
            "INSERT INTO job VALUES(?,?,?,?,?,'pending',?,?,NULL,?,?)",
            (jid, rid, operation, OPERATIONS[operation], actor, gate_result["auth_epoch"],
             json.dumps({b["authorization_id"]: b["evidence_version"]
                         for b in gate_result["bindings"]}), now(), now()))
        self._audit(rid, "create_job:" + operation, OPERATIONS[operation], "allow", actor, jid)
        self.db.commit()
        return jid

    def run_job(self, job_id, actor="operator", payload=None, as_of=None):
        """Re-gates at run time: an old job can never continue on an expired,
        revoked or superseded authorization."""
        job = self.db.execute("SELECT * FROM job WHERE id=?", (job_id,)).fetchone()
        if not job:
            raise ValueError("job not found")
        if job["status"] != "pending":
            raise GateDenied([f"job_not_runnable_status_{job['status']}"])
        res = self._resource(job["resource_id"])
        result = self.gate(job["resource_id"], job["permission"], actor=actor,
                           operation="run_job:" + job["operation"], as_of=as_of)
        reasons = list(result["reasons"])
        if job["auth_epoch"] != res["auth_epoch"]:
            reasons.append("authorization_changed_since_job_created_old_grant_not_reusable")
        if reasons:
            self.db.execute("UPDATE job SET status='frozen',updated_at=? WHERE id=?",
                            (now(), job_id))
            self._audit(job["resource_id"], "run_job:" + job["operation"], job["permission"],
                        "deny", actor, ";".join(reasons))
            self.db.commit()
            raise GateDenied(reasons)
        out = self.perform_operation(job["resource_id"], job["operation"], actor,
                                     payload, as_of)
        self.db.execute("UPDATE job SET status='completed',result_ref=?,updated_at=? WHERE id=?",
                        (out.get("derived_id") or out.get("dataset_id"), now(), job_id))
        self.db.commit()
        return out

    def jobs(self, rid=None):
        q = "SELECT * FROM job" + (" WHERE resource_id=?" if rid else "") + " ORDER BY rowid"
        return [dict(r) for r in self.db.execute(q, (rid,) if rid else ())]

    # ---------- real-source evidence (V2.2 item 1) ----------
    def submit_source_evidence(self, rid, source_type, original_resource_ref,
                               acquisition_method, authorization_evidence_ref,
                               file_sha256, evidence_ref, evidence_sha256,
                               registered_by, file_version_label=None, derived_id=None,
                               is_test_fixture=False):
        """Register real-source evidence. Status starts pending_review and
        effective data_class stays unknown until independent review.
        Test-fixture evidence is labelled and never counts as real corpus."""
        res = self._resource(rid)
        if source_type not in SOURCE_TYPES:
            raise ValueError(f"source_type must be one of {SOURCE_TYPES}")
        missing = [k for k, v in [("original_resource_ref", original_resource_ref),
                                  ("acquisition_method", acquisition_method),
                                  ("authorization_evidence_ref", authorization_evidence_ref),
                                  ("evidence_ref", evidence_ref),
                                  ("registered_by", registered_by)] if not v]
        if missing:
            raise ValueError("source evidence requires: " + ",".join(missing))
        require_sha256(file_sha256, "file_sha256")
        require_sha256(evidence_sha256, "evidence_sha256")
        if res["data_class"] == "synthetic":
            raise GateDenied(["synthetic_confirmed_cannot_be_upgraded_to_real"])
        sid = "src_" + uuid.uuid4().hex[:16]
        self.db.execute(
            "INSERT INTO source_evidence(id,resource_id,source_type,original_resource_ref,"
            "acquisition_method,authorization_evidence_ref,file_sha256,file_version_label,"
            "derived_id,evidence_ref,evidence_sha256,is_test_fixture,status,registered_by,"
            "created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,?)",
            (sid, rid, source_type, original_resource_ref, acquisition_method,
             authorization_evidence_ref, file_sha256, file_version_label, derived_id,
             evidence_ref, evidence_sha256, 1 if is_test_fixture else 0,
             registered_by, now(), now()))
        if res["data_class"] != "real":
            self.db.execute("UPDATE resource SET claimed_data_class='real',"
                            "data_class_status='pending_review',updated_at=? WHERE id=?",
                            (now(), rid))
        self._audit(rid, "submit_source_evidence", None, "allow", registered_by,
                    f"{sid} pending_review fixture={bool(is_test_fixture)}")
        self.db.commit()
        return {"source_evidence_id": sid, "status": "pending_review",
                "data_class": self._resource(rid)["data_class"]}

    def _source_binding_ok(self, res, ev):
        """Evidence must bind this resource and its current file version:
        file_sha256 equals the current original file (content_sha256 /
        current original derived) and derived_id, if given, is that file."""
        if ev["resource_id"] != res["id"]:
            return "source_evidence_resource_mismatch"
        if not res["content_sha256"]:
            return "resource_has_no_received_original_file_to_bind"
        if ev["file_sha256"] != res["content_sha256"]:
            return "source_file_sha256_mismatch_current_file_version"
        if ev["derived_id"] and ev["derived_id"] != res["current_original_derived_id"]:
            return "source_derived_id_mismatch_current_file_version"
        return None

    def review_source_evidence(self, source_evidence_id, reviewer, decision="approve",
                               basis="", evidence_bytes=None,
                               evidence_locator=None, evidence_version=None,
                               evidence_read_result=None):
        ev = self.db.execute("SELECT * FROM source_evidence WHERE id=?",
                             (source_evidence_id,)).fetchone()
        if not ev:
            raise ValueError("source evidence not found")
        if ev["status"] != "pending_review":
            raise GateDenied(["source_evidence_not_pending_review:" + str(ev["status"])])
        self._require_reviewer(reviewer, "source_reviewer",
                               submitter=ev["registered_by"])
        if not basis:
            raise ValueError("source review requires basis")
        ver = self._verify_evidence(
            "review_source_evidence", source_evidence_id, ev["resource_id"],
            reviewer, basis, ev["evidence_sha256"],
            registered_ref=ev["evidence_ref"], evidence_bytes=evidence_bytes,
            evidence_locator=evidence_locator,
            evidence_version=evidence_version,
            evidence_read_result=evidence_read_result,
            field="source_evidence")
        res = self._resource(ev["resource_id"])
        if decision == "approve":
            why = self._source_binding_ok(res, ev)
            if why:
                raise GateDenied([why])
            if res["data_class"] == "synthetic":
                raise GateDenied(["synthetic_confirmed_cannot_be_upgraded_to_real"])
            self.db.execute(
                "UPDATE source_evidence SET status='approved',reviewer=?,reviewed_at=?,"
                "review_basis=?,reviewed_file_sha256=?,reviewed_evidence_sha256=?,"
                "updated_at=? WHERE id=?",
                (reviewer, now(), basis, ev["file_sha256"],
                 ver["verified_sha256"], now(), source_evidence_id))
            self.db.execute("INSERT INTO _data_class_guard VALUES(?,?,?,?)",
                            (res["id"], source_evidence_id, uuid.uuid4().hex, now()))
            self.db.execute(
                "UPDATE resource SET data_class='real',data_class_status='approved_real',"
                "updated_at=? WHERE id=?", (now(), res["id"]))
            self.db.execute(
                "INSERT INTO data_class_history(resource_id,old_class,new_class,old_status,"
                "new_status,basis,actor,reviewer,source_evidence_id,created_at)"
                " VALUES(?,?, 'real',?,'approved_real',?,?,?,?,?)",
                (res["id"], res["data_class"], res["data_class_status"], basis,
                 ev["registered_by"], reviewer, source_evidence_id, now()))
            out = "approved"
        elif decision == "reject":
            self.db.execute(
                "UPDATE source_evidence SET status='rejected',reviewer=?,reviewed_at=?,"
                "review_basis=?,reviewed_evidence_sha256=?,updated_at=? WHERE id=?",
                (reviewer, now(), basis, ver["verified_sha256"], now(),
                 source_evidence_id))
            if res["data_class"] != "real":
                self.db.execute("UPDATE resource SET data_class_status='rejected',"
                                "updated_at=? WHERE id=?", (now(), res["id"]))
                self.db.execute(
                    "INSERT INTO data_class_history(resource_id,old_class,new_class,"
                    "old_status,new_status,basis,actor,reviewer,source_evidence_id,"
                    "created_at) VALUES(?,?,?,?, 'rejected',?,?,?,?,?)",
                    (res["id"], res["data_class"], res["data_class"],
                     res["data_class_status"], basis, ev["registered_by"], reviewer,
                     source_evidence_id, now()))
            out = "rejected"
        else:
            raise ValueError(decision)
        self._bump_epoch(res["id"], "source_evidence_review_" + decision)
        self._audit(res["id"], "review_source_evidence", None, "allow", reviewer,
                    f"{source_evidence_id}:{decision}:{basis}")
        self.db.commit()
        return {"source_evidence_id": source_evidence_id, "status": out,
                "data_class": self._resource(res["id"])["data_class"],
                "verified_evidence_sha256": ver["verified_sha256"],
                "evidence_verification": ver}

    def invalidate_source_evidence(self, source_evidence_id, reviewer, basis=""):
        """Evidence replacement/withdrawal: approved real classification is
        withdrawn back to unknown/pending, epoch bumped, history retained."""
        ev = self.db.execute("SELECT * FROM source_evidence WHERE id=?",
                             (source_evidence_id,)).fetchone()
        if not ev:
            raise ValueError("source evidence not found")
        self._require_reviewer(reviewer, "source_reviewer",
                               submitter=ev["registered_by"])
        if not basis:
            raise ValueError("invalidate requires basis")
        res = self._resource(ev["resource_id"])
        self.db.execute("UPDATE source_evidence SET status='invalidated',reviewer=?,"
                        "reviewed_at=?,review_basis=?,updated_at=? WHERE id=?",
                        (reviewer, now(), basis, now(), source_evidence_id))
        if res["data_class"] == "real":
            self.db.execute("UPDATE resource SET data_class='unknown',"
                            "data_class_status='pending_review',updated_at=? WHERE id=?",
                            (now(), res["id"]))
            self.db.execute(
                "INSERT INTO data_class_history(resource_id,old_class,new_class,old_status,"
                "new_status,basis,actor,reviewer,source_evidence_id,created_at)"
                " VALUES(?,'real','unknown',?,'pending_review',?,?,?,?,?)",
                (res["id"], res["data_class_status"], basis, reviewer, reviewer,
                 source_evidence_id, now()))
        self._bump_epoch(res["id"], "source_evidence_invalidated")
        self._audit(res["id"], "invalidate_source_evidence", None, "allow", reviewer, basis)
        self.db.commit()
        return {"source_evidence_id": source_evidence_id, "status": "invalidated"}

    def declare_synthetic(self, rid, actor, basis=""):
        """Safe downgrade to synthetic (never D). Recorded in history."""
        res = self._resource(rid)
        if not basis:
            raise ValueError("declare_synthetic requires basis")
        self.db.execute("UPDATE resource SET data_class='synthetic',"
                        "claimed_data_class='synthetic',"
                        "data_class_status='synthetic_confirmed',updated_at=? WHERE id=?",
                        (now(), rid))
        self.db.execute(
            "INSERT INTO data_class_history(resource_id,old_class,new_class,old_status,"
            "new_status,basis,actor,reviewer,source_evidence_id,created_at)"
            " VALUES(?,?,'synthetic',?,'synthetic_confirmed',?,?,NULL,NULL,?)",
            (rid, res["data_class"], res["data_class_status"], basis, actor, now()))
        self._bump_epoch(rid, "declared_synthetic")
        self.db.commit()
        return "synthetic"

    def data_class_history(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM data_class_history WHERE resource_id=? ORDER BY id", (rid,))]

    def _approved_source_evidence(self, res):
        """Approved source evidence still bound to current file version."""
        for ev in self.db.execute(
                "SELECT * FROM source_evidence WHERE resource_id=? AND status='approved' "
                "ORDER BY rowid DESC", (res["id"],)):
            if ev["reviewed_file_sha256"] == ev["file_sha256"] and \
                    ev["reviewed_evidence_sha256"] == ev["evidence_sha256"] and \
                    not self._source_binding_ok(res, ev) and ev["reviewer"] and \
                    ev["reviewer"] != ev["registered_by"]:
                return ev
        return None

    # ---------- verifier identity & qualification (V2.2 item 2) ----------
    def register_verifier_identity(self, verifier_ref, display_name, identity_basis,
                                   qualification_basis, qualification_evidence_ref,
                                   qualification_evidence_sha256, dialect_point_scope,
                                   submitted_by):
        """Identity + qualification record. Qualification starts
        pending_review; claiming native-speaker status in a parameter
        never makes anyone qualified."""
        missing = [k for k, v in [("verifier_ref", verifier_ref),
                                  ("display_name", display_name),
                                  ("identity_basis", identity_basis),
                                  ("qualification_basis", qualification_basis),
                                  ("qualification_evidence_ref", qualification_evidence_ref),
                                  ("dialect_point_scope", dialect_point_scope),
                                  ("submitted_by", submitted_by)] if not v]
        if missing:
            raise ValueError("verifier identity requires: " + ",".join(missing))
        require_sha256(qualification_evidence_sha256, "qualification_evidence_sha256")
        vid = "verifier_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO verifier_identity(id,verifier_ref,display_name,identity_basis,"
            "qualification_basis,qualification_evidence_ref,qualification_evidence_sha256,"
            "dialect_point_scope,submitted_by,qualification_status,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,'pending_review',?,?)",
            (vid, verifier_ref, display_name, identity_basis, qualification_basis,
             qualification_evidence_ref, qualification_evidence_sha256,
             dialect_point_scope, submitted_by, now(), now()))
        self._audit(None, "register_verifier_identity", None, "allow", submitted_by,
                    verifier_ref)
        self.db.commit()
        return {"verifier_identity_id": vid, "qualification_status": "pending_review"}

    def review_verifier_qualification(self, verifier_identity_id, reviewer,
                                      decision="approve", basis="",
                                      evidence_bytes=None, evidence_locator=None,
                                      evidence_version=None,
                                      evidence_read_result=None):
        v = self.db.execute("SELECT * FROM verifier_identity WHERE id=?",
                            (verifier_identity_id,)).fetchone()
        if not v:
            raise ValueError("verifier identity not found")
        if v["qualification_status"] != "pending_review":
            raise GateDenied(["verifier_qualification_not_pending_review:"
                              + str(v["qualification_status"])])
        self._require_reviewer(reviewer, "verifier_qualification_reviewer",
                               submitter=v["submitted_by"],
                               extra_forbidden=(v["verifier_ref"],))
        if not basis:
            raise ValueError("qualification review requires basis")
        ver = self._verify_evidence(
            "review_verifier_qualification", verifier_identity_id, None,
            reviewer, basis, v["qualification_evidence_sha256"],
            registered_ref=v["qualification_evidence_ref"],
            evidence_bytes=evidence_bytes, evidence_locator=evidence_locator,
            evidence_version=evidence_version,
            evidence_read_result=evidence_read_result,
            field="verifier_qualification_evidence")
        status = {"approve": "approved", "reject": "rejected"}.get(decision)
        if not status:
            raise ValueError(decision)
        self.db.execute(
            "UPDATE verifier_identity SET qualification_status=?,"
            "qualification_reviewer=?,qualification_reviewed_at=?,"
            "qualification_review_basis=?,reviewed_evidence_sha256=?,updated_at=? "
            "WHERE id=?",
            (status, reviewer, now(), basis, ver["verified_sha256"], now(),
             verifier_identity_id))
        self._audit(None, "review_verifier_qualification", None, "allow", reviewer,
                    f"{v['verifier_ref']}:{status}:{basis}")
        self.db.commit()
        return {"verifier_identity_id": verifier_identity_id,
                "qualification_status": status,
                "verified_evidence_sha256": ver["verified_sha256"],
                "evidence_verification": ver}

    # ---------- verification & audio QC ----------
    def add_verification(self, rid, verifier_identity_id, confirmed_point=None,
                         confirmed_category=None, ipa_done=False, tone_done=False,
                         mandarin_gloss_done=False, material_ref=None,
                         material_sha256=None, verification_scope=None,
                         dialect_point=None, audio_derived_id=None, audio_sha256=None,
                         verification_time=None, notes="", actor="operator"):
        """Submit a native-speaker verification record (V2.2 item 2).

        Bound to a registered verifier identity, verification material
        (ref+SHA256), time, scope, dialect point and the resource's
        CURRENT audio version (derived id + SHA256). Empty material,
        forged/unknown verifier, or audio-version mismatch is rejected at
        submission. Qualification approval is checked again at C/D time:
        an unreviewed qualification can never support C/D."""
        self._require_gate(rid, "annotate", actor)
        res = self._resource(rid)
        v = self.db.execute("SELECT * FROM verifier_identity WHERE id=?",
                            (verifier_identity_id,)).fetchone()
        if not v:
            raise GateDenied(["verifier_identity_not_found_forged_or_unregistered"])
        missing = [k for k, val in [("confirmed_point", confirmed_point),
                                    ("material_ref", material_ref),
                                    ("verification_scope", verification_scope),
                                    ("dialect_point", dialect_point),
                                    ("audio_derived_id", audio_derived_id),
                                    ("audio_sha256", audio_sha256),
                                    ("verification_time", verification_time)] if not val]
        if missing:
            raise ValueError("verification requires: " + ",".join(missing))
        require_sha256(material_sha256, "material_sha256")
        require_sha256(audio_sha256, "audio_sha256")
        if confirmed_point == "unknown" or dialect_point == "unknown":
            raise ValueError("confirmed dialect point cannot be unknown")
        if audio_derived_id != res["current_audio_derived_id"] or \
                audio_sha256 != res["current_audio_sha256"]:
            raise GateDenied(["verification_audio_version_mismatch:"
                              f"submitted_derived={audio_derived_id} "
                              f"current_derived={res['current_audio_derived_id']}"])
        vid = "ver_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO verification(id,resource_id,verifier_ref,verifier_identity_id,"
            "is_native_speaker,confirmed_point,confirmed_category,ipa_done,tone_done,"
            "mandarin_gloss_done,material_ref,material_sha256,verification_scope,"
            "dialect_point,audio_derived_id,audio_sha256,audio_version,"
            "verification_time,submitted_by,verified_at,notes)"
            " VALUES(?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (vid, rid, v["verifier_ref"], verifier_identity_id, confirmed_point,
             confirmed_category, 1 if ipa_done else 0, 1 if tone_done else 0,
             1 if mandarin_gloss_done else 0, material_ref, material_sha256,
             verification_scope, dialect_point, audio_derived_id, audio_sha256,
             res["audio_version"], verification_time, actor, now(), notes))
        self._audit(rid, "add_verification", "annotate", "allow", actor,
                    f"verifier={v['verifier_ref']} qualification={v['qualification_status']}")
        self.db.commit()
        return vid

    def _verification_reasons(self, res):
        rows = self.db.execute(
            "SELECT * FROM verification WHERE resource_id=? ORDER BY rowid DESC",
            (res["id"],)).fetchall()
        if not rows:
            return ["native_speaker_verification_missing"]
        best = None
        for v in rows:
            reasons = []
            ident = self.db.execute("SELECT * FROM verifier_identity WHERE id=?",
                                    (v["verifier_identity_id"],)).fetchone()
            if not ident:
                reasons.append("verifier_identity_not_found")
            else:
                if ident["qualification_status"] != "approved":
                    reasons.append("verifier_qualification_not_approved:"
                                   + str(ident["qualification_status"]))
                if ident["qualification_status"] == "approved" and \
                        ident["reviewed_evidence_sha256"] != \
                        ident["qualification_evidence_sha256"]:
                    reasons.append("verifier_qualification_evidence_hash_mismatch")
                scope_points = [x.strip() for x in re.split(r"[;,/]", ident["dialect_point_scope"] or "")]
                if v["dialect_point"] not in scope_points:
                    reasons.append("verifier_qualification_scope_mismatch_dialect_point")
            if not v["confirmed_point"] or v["confirmed_point"] == "unknown" \
                    or not v["ipa_done"] or not v["tone_done"] \
                    or not v["mandarin_gloss_done"]:
                reasons.append("native_speaker_verification_incomplete:"
                               "requires_confirmed_point+IPA+tone+mandarin_gloss")
            if not v["material_ref"] or not sha256_ok(v["material_sha256"] or ""):
                reasons.append("verification_material_missing_or_hash_invalid")
            if not v["verification_scope"] or not v["verification_time"]:
                reasons.append("verification_scope_or_time_missing")
            if v["audio_derived_id"] != res["current_audio_derived_id"] or \
                    v["audio_sha256"] != res["current_audio_sha256"] or \
                    v["audio_version"] != res["audio_version"]:
                reasons.append("verification_audio_version_mismatch_stale")
            if not reasons:
                return []
            if best is None or len(reasons) < len(best):
                best = reasons
        return best or ["native_speaker_verification_incomplete"]

    def _verification_complete(self, rid):
        res = self._resource(rid)
        if self._verification_reasons(res):
            return None
        return self.db.execute(
            "SELECT * FROM verification WHERE resource_id=? ORDER BY rowid DESC",
            (rid,)).fetchone()

    @staticmethod
    def _dominant_energy_ratio(samples):
        """Peak 3-bin FFT energy ratio on a Hann-windowed segment.
        A pure sine concentrates ~all energy there; voice-like signals
        spread energy across harmonics/formants."""
        n = 8192
        if len(samples) < 1024:
            return 1.0
        seg = samples[len(samples)//2 - min(n, len(samples))//2:
                      len(samples)//2 - min(n, len(samples))//2 + min(n, len(samples))]
        m = 1
        while m < len(seg):
            m *= 2
        import cmath, math as _math
        x = [complex(seg[i] * (0.5 - 0.5 * _math.cos(2 * _math.pi * i / max(len(seg)-1, 1))), 0)
             if i < len(seg) else 0j for i in range(m)]
        # iterative radix-2 FFT
        j = 0
        for i in range(1, m):
            bit = m >> 1
            while j & bit:
                j ^= bit; bit >>= 1
            j |= bit
            if i < j:
                x[i], x[j] = x[j], x[i]
        length = 2
        while length <= m:
            ang = -2j * _math.pi / length
            wlen = cmath.exp(ang)
            for i in range(0, m, length):
                w = 1 + 0j
                for k in range(length // 2):
                    u, v = x[i+k], x[i+k+length//2] * w
                    x[i+k], x[i+k+length//2] = u+v, u-v
                    w *= wlen
            length *= 2
        energies = [abs(x[i]) ** 2 for i in range(1, m//2)]
        total = sum(energies)
        if total <= 0:
            return 1.0
        peak = max(range(len(energies)), key=lambda i: energies[i])
        lo, hi = max(0, peak-1), min(len(energies), peak+2)
        return sum(energies[lo:hi]) / total

    def audio_qc_wav(self, rid, path, actor="operator", derived_id=None,
                     expected_sha256=None, multi_speaker="unknown",
                     background_music="unknown", noise="unknown"):
        """Automated QC bound to the current authorized audio (V2.2 item 3).

        The WAV file's SHA256 must equal the current original-audio derived
        record (id + SHA256 + version); an unrelated WAV is recorded as a
        rejected attempt and denied. Pure sine / silence fails automated
        signal checks. Multi-speaker/BGM/noise start 'unknown' (submitter
        cannot self-confirm them) and require human review; voice presence
        likewise requires human confirmation."""
        self._require_gate(rid, "save_audio", actor)
        res = self._resource(rid)
        for field, val in [("multi_speaker", multi_speaker),
                           ("background_music", background_music), ("noise", noise)]:
            if val != "unknown":
                raise ValueError(f"{field} cannot be self-confirmed at QC submission; "
                                 "it starts unknown and needs human review")
        raw = open(path, "rb").read()
        sha = hashlib.sha256(raw).hexdigest()
        if expected_sha256 is not None:
            require_sha256(expected_sha256, "expected_sha256")
        binding_reasons = []
        if not res["current_audio_derived_id"]:
            binding_reasons.append("no_current_authorized_audio_to_bind_qc")
        if derived_id != res["current_audio_derived_id"]:
            binding_reasons.append("qc_derived_id_mismatch_current_audio:"
                                   f"submitted={derived_id} "
                                   f"current={res['current_audio_derived_id']}")
        if sha != res["current_audio_sha256"]:
            binding_reasons.append("qc_audio_sha256_mismatch_current_audio:"
                                   "unrelated_or_wrong_version_wav")
        if expected_sha256 is not None and expected_sha256 != sha:
            binding_reasons.append("qc_expected_sha256_mismatch_file")
        with wave.open(path, "rb") as w:
            n, rate, sw, ch = w.getnframes(), w.getframerate(), w.getsampwidth(), w.getnchannels()
            frames = w.readframes(n)
        if sw != 2:
            raise ValueError("only 16-bit PCM wav supported in basic QC")
        ints = struct.unpack("<%dh" % (len(frames) // 2), frames)
        if ch > 1:
            samples = [sum(ints[i:i+ch]) / ch for i in range(0, len(ints) - ch + 1, ch)]
        else:
            samples = list(ints)
        clip = sum(1 for s_ in samples if abs(s_) >= 32760) / max(len(samples), 1)
        rms = (sum(s_ * s_ for s_ in samples) / max(len(samples), 1)) ** 0.5 / 32768
        silence_ratio = sum(1 for s_ in samples if abs(s_) < 100) / max(len(samples), 1)
        dom = self._dominant_energy_ratio(samples)
        duration = n / rate if rate else 0
        reasons = list(binding_reasons)
        if duration < 1.0:
            reasons.append("duration_too_short")
        if clip >= 0.01:
            reasons.append("clipping")
        if rms <= 0.005 or silence_ratio > 0.9:
            reasons.append("silence_or_too_quiet_no_voice")
        if dom > 0.90:
            reasons.append(f"pure_tone_or_single_frequency_signal:dominant_ratio={dom:.3f}")
        passed = not reasons
        voice = ("absent_pure_signal_or_silence" if any(
            r.startswith(("pure_tone", "silence")) for r in reasons)
            else "unknown_requires_human_review")
        qc_id = "qc_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO qc_result(id,resource_id,sha256,duration_s,sample_rate,"
            "clipping_ratio,rms,multi_speaker,background_music,noise,passed,created_at,"
            "derived_id,audio_sha256,audio_version,voice_presence,automated_reasons,"
            "human_review_status,status,submitted_by)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?, ?,?,?,?,?,?,'pending_review',?,?)",
            (qc_id, rid, sha, duration, rate, clip, rms, "unknown", "unknown",
             "unknown", 1 if passed else 0, now(), derived_id, sha,
             res["audio_version"], voice, json.dumps(reasons),
             "active" if not binding_reasons else "rejected_binding", actor))
        self._audit(rid, "audio_qc", "audio_save",
                    "allow" if passed else "deny", actor,
                    f"qc={qc_id} passed={passed} reasons={reasons}")
        self.db.commit()
        if binding_reasons:
            raise GateDenied(binding_reasons)
        return {"qc_id": qc_id, "sha256": sha, "duration_s": duration,
                "clipping_ratio": clip, "rms": rms, "dominant_energy_ratio": dom,
                "passed": passed, "automated_reasons": reasons,
                "voice_presence": voice, "multi_speaker": "unknown",
                "background_music": "unknown", "noise": "unknown",
                "human_review_status": "pending_review",
                "derived_id": derived_id, "audio_version": res["audio_version"]}

    def review_audio_qc(self, qc_id, reviewer, voice_presence="unknown",
                        multi_speaker="unknown", background_music="unknown",
                        noise="unknown", basis="", evidence_ref=None,
                        evidence_sha256=None, evidence_bytes=None,
                        evidence_locator=None, evidence_version=None,
                        evidence_read_result=None):
        """Human QC review (V2.2 item 3). Only a qc_reviewer independent
        from the QC submitter may confirm voice presence / single speaker /
        no BGM / acceptable noise, with basis + evidence hash. Unknown or
        adverse findings cannot be approved; automated failure (pure tone,
        silence, binding mismatch) cannot be overridden."""
        qc = self.db.execute("SELECT * FROM qc_result WHERE id=?", (qc_id,)).fetchone()
        if not qc:
            raise ValueError("qc record not found")
        self._require_reviewer(reviewer, "qc_reviewer", submitter=qc["submitted_by"])
        if not basis or not evidence_ref:
            raise ValueError("human QC review requires basis and evidence_ref")
        require_sha256(evidence_sha256, "evidence_sha256")
        ver = self._verify_evidence(
            "review_audio_qc", qc_id, qc["resource_id"], reviewer, basis,
            evidence_sha256, registered_ref=evidence_ref,
            evidence_bytes=evidence_bytes, evidence_locator=evidence_locator,
            evidence_version=evidence_version,
            evidence_read_result=evidence_read_result,
            field="qc_review_evidence")
        res = self._resource(qc["resource_id"])
        if qc["status"] != "active" or qc["derived_id"] != res["current_audio_derived_id"] \
                or qc["audio_sha256"] != res["current_audio_sha256"] \
                or qc["audio_version"] != res["audio_version"]:
            raise GateDenied(["qc_stale_or_binding_mismatch_current_audio"])
        if not qc["passed"]:
            raise GateDenied(["qc_automated_failed_cannot_human_approve:"
                              + str(qc["automated_reasons"])])
        adverse = []
        if voice_presence != "present":
            adverse.append(f"voice_presence_not_confirmed:{voice_presence}")
        if multi_speaker != "single_confirmed":
            adverse.append(f"multi_speaker_unresolved:{multi_speaker}")
        if background_music != "absent_confirmed":
            adverse.append(f"background_music_unresolved:{background_music}")
        if noise != "acceptable_confirmed":
            adverse.append(f"noise_unresolved:{noise}")
        if adverse:
            # Record the unresolved findings; stays pending (not approved).
            self.db.execute(
                "UPDATE qc_result SET voice_presence=?,multi_speaker=?,"
                "background_music=?,noise=?,human_reviewer=?,human_reviewed_at=?,"
                "human_review_basis=? WHERE id=?",
                (voice_presence, multi_speaker, background_music, noise,
                 reviewer, now(), basis, qc_id))
            self._audit(qc["resource_id"], "review_audio_qc", "audio_save", "deny",
                        reviewer, ";".join(adverse))
            self.db.commit()
            raise GateDenied(adverse)
        self.db.execute(
            "UPDATE qc_result SET voice_presence='present',"
            "multi_speaker='single_confirmed',background_music='absent_confirmed',"
            "noise='acceptable_confirmed',human_review_status='approved',"
            "human_reviewer=?,human_reviewed_at=?,human_review_basis=?,"
            "human_review_evidence_ref=?,human_review_evidence_sha256=? WHERE id=?",
            (reviewer, now(), basis, evidence_ref, ver["verified_sha256"],
             qc_id))
        self._audit(qc["resource_id"], "review_audio_qc", "audio_save", "allow",
                    reviewer, basis)
        self.db.commit()
        return {"qc_id": qc_id, "human_review_status": "approved",
                "verified_evidence_sha256": ver["verified_sha256"],
                "evidence_verification": ver}

    def _qc_reasons(self, res):
        rows = self.db.execute(
            "SELECT * FROM qc_result WHERE resource_id=? ORDER BY rowid DESC",
            (res["id"],)).fetchall()
        if not rows:
            return ["audio_qc_missing"]
        best = None
        for qc in rows:
            reasons = []
            if qc["status"] != "active":
                reasons.append(f"qc_not_active:{qc['status']}")
            if qc["derived_id"] != res["current_audio_derived_id"] or \
                    qc["audio_sha256"] != res["current_audio_sha256"] or \
                    qc["audio_version"] != res["audio_version"]:
                reasons.append("qc_audio_binding_mismatch_or_stale_version")
            if not qc["passed"]:
                reasons.append("audio_qc_automated_not_passed")
            if qc["human_review_status"] != "approved":
                reasons.append("audio_qc_human_review_not_approved:"
                               + str(qc["human_review_status"]))
            elif not sha256_ok(qc["human_review_evidence_sha256"] or "") or \
                    not qc["human_reviewer"] or \
                    qc["human_reviewer"] == qc["submitted_by"]:
                reasons.append("audio_qc_human_review_evidence_not_verified")
            if qc["voice_presence"] != "present":
                reasons.append(f"voice_presence_not_confirmed:{qc['voice_presence']}")
            if qc["multi_speaker"] != "single_confirmed":
                reasons.append(f"multi_speaker_unresolved:{qc['multi_speaker']}")
            if qc["background_music"] != "absent_confirmed":
                reasons.append(f"background_music_unresolved:{qc['background_music']}")
            if qc["noise"] != "acceptable_confirmed":
                reasons.append(f"noise_unresolved:{qc['noise']}")
            if not reasons:
                return []
            if best is None or len(reasons) < len(best):
                best = reasons
        return best or ["audio_qc_not_passed"]

    def qc_history(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM qc_result WHERE resource_id=? ORDER BY rowid", (rid,))]

    # ---------- A-D state machine (explicit, no skipping) ----------
    def _set_state(self, rid, to_state, actor, reason):
        cur = self._resource(rid)["state"]
        if cur == to_state:
            return cur
        nonce = uuid.uuid4().hex
        self.db.execute("INSERT INTO _state_guard VALUES(?,?,?,?,?)",
                        (rid, cur, to_state, nonce, now()))
        self.db.execute("UPDATE resource SET state=?,updated_at=? WHERE id=?",
                        (to_state, now(), rid))
        self.db.execute("INSERT INTO state_history(resource_id,from_state,to_state,actor,"
                        "reason,created_at) VALUES(?,?,?,?,?,?)",
                        (rid, cur, to_state, actor, reason, now()))
        return to_state

    def _d_eligibility_reasons(self, res, actor="operator", as_of=None):
        reasons = []
        if res["data_class"] != "real":
            reasons.append(f"data_class_{res['data_class']}_can_never_enter_D_only_real"
                           f":status={res['data_class_status']}"
                           f":claimed={res['claimed_data_class']}")
        elif not self._approved_source_evidence(res):
            reasons.append("real_source_evidence_not_approved_or_not_bound_to_"
                           "current_file_version")
        if res["classification_status"] == "unknown" or not res["candidate_point"] \
                or res["candidate_point"] == "unknown":
            reasons.append("dialect_point_unknown_cannot_enter_D")
        reasons += self._verification_reasons(res)
        reasons += self._qc_reasons(res)
        for p in CORE_PERMISSIONS_FOR_B + ["annotate", "ai_training"]:
            reasons += self.gate(res["id"], p, actor=actor,
                                 operation="transition:D", as_of=as_of)["reasons"]
        # de-duplicate, keep order
        return list(dict.fromkeys(reasons))

    def transition(self, rid, target, actor="operator", reason="", as_of=None):
        """Only A->B, B->C, C->D. No automatic upgrade, no skipping.

        B: core authorization chain with independently reviewed evidence.
        C: B + qualified-verifier verification bound to current audio +
           automated QC passed + human QC review approved (voice present,
           single speaker, no BGM, acceptable noise).
        D: C + effective real data_class backed by approved source
           evidence bound to the current file version + annotate and
           ai_training gates. synthetic/unknown never enter D."""
        if target not in STATES:
            raise ValueError(target)
        res = self._resource(rid)
        cur = res["state"]
        if STATES.index(target) != STATES.index(cur) + 1:
            self._audit(rid, "transition", None, "deny", actor,
                        f"illegal_transition_{cur}_to_{target}")
            self.db.commit()
            raise GateDenied([f"no_auto_or_skip_upgrade:{cur}->{target}"])
        reasons = []
        if target == "B_authorized":
            for p in CORE_PERMISSIONS_FOR_B:
                reasons += self.gate(rid, p, actor=actor, operation="transition:B",
                                     as_of=as_of)["reasons"]
        elif target == "C_verified":
            reasons += self._verification_reasons(res)
            reasons += self._qc_reasons(res)
            for p in CORE_PERMISSIONS_FOR_B:
                reasons += self.gate(rid, p, actor=actor, operation="transition:C",
                                     as_of=as_of)["reasons"]
        elif target == "D_trainable":
            reasons += self._d_eligibility_reasons(res, actor=actor, as_of=as_of)
        reasons = list(dict.fromkeys(reasons))
        if reasons:
            self._audit(rid, "transition", None, "deny", actor,
                        f"{cur}->{target}:" + ";".join(reasons))
            self.db.commit()
            raise GateDenied(reasons)
        self._set_state(rid, target, actor, reason or f"explicit_transition_{cur}_to_{target}")
        self._audit(rid, "transition", None, "allow", actor, f"{cur}->{target}:{reason}")
        self.db.commit()
        return target

    def state_history(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM state_history WHERE resource_id=? ORDER BY id", (rid,))]

    # ---------- training-set export & model training records ----------
    def export_training_set(self, resource_ids, actor="operator", version_label=None,
                            as_of=None):
        """Assemble a training dataset *version record*. Every member must be
        state D and pass the ai_training gate; one failure denies the whole
        export. Does not train anything."""
        if not resource_ids:
            raise ValueError("empty export")
        for rid in resource_ids:
            res = self._resource(rid)
            reasons = []
            if res["state"] != "D_trainable":
                reasons.append(f"resource_not_D_trainable:{res['state']}")
            else:
                # Re-validate at export time: stale source/verifier/QC/auth
                # evidence blocks export even if state still says D.
                reasons += self._d_eligibility_reasons(res, actor=actor, as_of=as_of)
            if reasons:
                self._audit(rid, "export_training_set", "ai_training", "deny", actor,
                            ";".join(reasons))
                self.db.commit()
                raise GateDenied(reasons)
        label = version_label or ("dataset-" + uuid.uuid4().hex[:12])
        dsid = "dataset_" + uuid.uuid4().hex[:16]
        self.db.execute("INSERT INTO dataset_version VALUES(?,?,'active',?,?)",
                        (dsid, label, actor, now()))
        derived = []
        for rid in resource_ids:
            did = "derived_" + uuid.uuid4().hex[:16]
            self.db.execute("INSERT INTO derived_artifact VALUES(?,?,"
                            "'training_dataset_version',NULL,?,NULL,'active',?,?,?)",
                            (did, rid, label, actor, now(), now()))
            self.db.execute("INSERT INTO dataset_membership VALUES(?,?,?,'included')",
                            (dsid, rid, did))
            derived.append(did)
            self._audit(rid, "export_training_set", "ai_training", "allow", actor,
                        f"dataset={dsid} label={label}")
        self.db.commit()
        return {"dataset_id": dsid, "version_label": label, "members": list(resource_ids),
                "derived_ids": derived, "status": "active"}

    def register_model_training(self, dataset_id, model_version, actor="operator",
                                deployed=False, as_of=None):
        """Record that a model version was trained on a dataset version.
        Re-gates ai_training for every included member first."""
        ds = self.db.execute("SELECT * FROM dataset_version WHERE id=?", (dataset_id,)).fetchone()
        if not ds:
            raise ValueError("dataset not found")
        if ds["status"] != "active":
            raise GateDenied([f"dataset_not_active:{ds['status']}"])
        members = [r["resource_id"] for r in self.db.execute(
            "SELECT resource_id FROM dataset_membership WHERE dataset_id=? AND status='included'",
            (dataset_id,))]
        if not members:
            raise GateDenied(["dataset_has_no_included_members"])
        for rid in members:
            r = self.gate(rid, "ai_training", actor=actor,
                          operation="register_model_training", as_of=as_of)
            if not r["allowed"]:
                raise GateDenied(r["reasons"])
        mid = "model_" + uuid.uuid4().hex[:16]
        self.db.execute("INSERT INTO model_training VALUES(?,?,?,?,'none',?,?)",
                        (mid, dataset_id, model_version,
                         "deployed" if deployed else "trained", actor, now()))
        for rid in members:
            self.db.execute("INSERT INTO derived_artifact VALUES(?,?,"
                            "'model_training_version',?,?,NULL,'active',?,?,?)",
                            ("derived_" + uuid.uuid4().hex[:16], rid, dataset_id,
                             model_version, actor, now(), now()))
            self._audit(rid, "register_model_training", "ai_training", "allow", actor,
                        f"model={mid} version={model_version}")
        self.db.commit()
        return {"model_id": mid, "dataset_id": dataset_id, "model_version": model_version,
                "members": members}

    def derived_artifacts(self, rid):
        return [dict(r) for r in self.db.execute(
            "SELECT * FROM derived_artifact WHERE resource_id=? ORDER BY rowid", (rid,))]

    # ---------- revocation & derived-data tracing ----------
    def revoke(self, rid, holder_id, permission, actor="operator", reason=""):
        """Revoke one grant and run the full withdrawal cascade: freeze jobs,
        downgrade state, block/mark every derived artifact, exclude from
        training datasets, assess model impact, record cleanup. Returning
        the resource to state A alone is explicitly NOT the whole process."""
        if permission not in PERMISSIONS:
            raise ValueError(permission)
        res = self._resource(rid)
        a = self.db.execute(
            "SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",
            (rid, holder_id, permission)).fetchone()
        if not a:
            raise ValueError("no such authorization to revoke")
        self.db.execute("UPDATE authorization SET revoked=1,status='revoked',"
                        "version=version+1,updated_at=? WHERE id=?", (now(), a["id"]))
        self.db.execute(
            "INSERT INTO authorization_history(authorization_id,resource_id,holder_id,permission,"
            "old_status,new_status,version,actor,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (a["id"], rid, holder_id, permission, a["status"], "revoked",
             a["version"] + 1, actor, reason, now()))
        self.db.execute("UPDATE resource SET auth_epoch=auth_epoch+1,frozen=1,updated_at=? "
                        "WHERE id=?", (now(), rid))
        report = self._withdrawal_cascade(rid, holder_id, permission, actor, reason,
                                          from_state=res["state"])
        self._audit(rid, "authorization_revoked", permission, "deny", actor,
                    f"holder={holder_id} reason={reason} report={report['report_id']}",
                    holder_ids=[holder_id])
        self.db.commit()
        return report

    def _withdrawal_cascade(self, rid, holder_id, permission, actor, reason, from_state):
        frozen_jobs = [r["id"] for r in self.db.execute(
            "SELECT id FROM job WHERE resource_id=? AND status IN ('pending','running')", (rid,))]
        self.db.execute("UPDATE job SET status='frozen',updated_at=? WHERE resource_id=? "
                        "AND status IN ('pending','running')", (now(), rid))
        derived = [dict(r) for r in self.db.execute(
            "SELECT id,kind,status FROM derived_artifact WHERE resource_id=?", (rid,))]
        self.db.execute("UPDATE derived_artifact SET status='withdrawn_blocked',updated_at=? "
                        "WHERE resource_id=? AND status='active'", (now(), rid))
        memberships = [dict(r) for r in self.db.execute(
            "SELECT dataset_id,status FROM dataset_membership WHERE resource_id=?", (rid,))]
        self.db.execute("UPDATE dataset_membership SET status='excluded_withdrawn' "
                        "WHERE resource_id=? AND status='included'", (rid,))
        datasets, models = [], []
        for m in memberships:
            ds = self.db.execute("SELECT * FROM dataset_version WHERE id=?",
                                 (m["dataset_id"],)).fetchone()
            if ds and ds["status"] == "active":
                self.db.execute("UPDATE dataset_version SET status="
                                "'contaminated_requires_new_version' WHERE id=?", (ds["id"],))
            datasets.append({"dataset_id": m["dataset_id"],
                             "version_label": ds["version_label"] if ds else None,
                             "action": "member_excluded;dataset_marked_contaminated;"
                                       "new_clean_version_required_before_any_use"})
            for mo in self.db.execute("SELECT * FROM model_training WHERE dataset_id=?",
                                      (m["dataset_id"],)):
                handling = ("requires_takedown_pending_assessment" if mo["status"] == "deployed"
                            else "requires_retrain_without_withdrawn_data")
                self.db.execute("UPDATE model_training SET handling_status=? WHERE id=?",
                                (handling, mo["id"]))
                models.append({"model_id": mo["id"], "model_version": mo["model_version"],
                               "dataset_id": m["dataset_id"], "model_status": mo["status"],
                               "handling_status": handling,
                               "impact": "withdrawn resource was in training dataset; "
                                         "continued use/export/training forbidden until "
                                         "retrain or takedown decision is executed"})
        # Conservative downgrade to A (recorded in state_history via guard).
        self._set_state(rid, "A_discovered", actor,
                        f"revocation:{permission}:{reason}")
        cleanup = []
        for d in derived:
            entry = {"target_type": "derived_artifact:" + d["kind"], "target_id": d["id"],
                     "action": "mark_withdrawn_blocked_and_forbid_use",
                     "result": "blocked_in_registry;physical copies outside registry "
                               "require operator deletion confirmation (not assumed done)"}
            cleanup.append(entry)
        for ds in datasets:
            cleanup.append({"target_type": "dataset_version", "target_id": ds["dataset_id"],
                            "action": "exclude_member_and_contaminate_version",
                            "result": "excluded_from_usable_training_sets"})
        for mo in models:
            cleanup.append({"target_type": "model_training", "target_id": mo["model_id"],
                            "action": "model_impact_assessment",
                            "result": mo["handling_status"]})
        for c in cleanup:
            self.db.execute("INSERT INTO cleanup_log(resource_id,target_type,target_id,"
                            "action,result,actor,created_at) VALUES(?,?,?,?,?,?,?)",
                            (rid, c["target_type"], c["target_id"], c["action"],
                             c["result"], actor, now()))
        report = {
            "report_id": "withdrawal_" + uuid.uuid4().hex[:16],
            "resource_id": rid, "holder_id": holder_id, "permission": permission,
            "actor": actor, "reason": reason, "from_state": from_state,
            "to_state": "A_discovered", "resource_frozen": True,
            "continued_use_forbidden": True,
            "frozen_jobs": frozen_jobs,
            "derived_artifacts_marked": [
                {"id": d["id"], "kind": d["kind"], "status": "withdrawn_blocked"}
                for d in derived],
            "datasets_affected": datasets,
            "model_impact": models,
            "cleanup_records": cleanup,
            "note": "state downgrade alone is not completion; see cleanup_records and "
                    "model_impact handling_status",
        }
        self.db.execute("INSERT INTO withdrawal_report VALUES(?,?,?,?,?,?,?,?)",
                        (report["report_id"], rid, holder_id, permission, actor, reason,
                         json.dumps(report, ensure_ascii=False), now()))
        return report

    def unfreeze(self, rid, actor="operator", basis=None):
        """Unfreeze only after review basis is recorded and no revoked grant
        remains (a revoked permission must be re-granted with new evidence)."""
        if not basis:
            raise ValueError("unfreeze requires review basis")
        revoked = self.db.execute(
            "SELECT permission FROM authorization WHERE resource_id=? AND revoked=1",
            (rid,)).fetchall()
        if revoked:
            raise GateDenied(["revoked_grants_remain:" +
                              ",".join(r["permission"] for r in revoked)])
        self.db.execute("UPDATE resource SET frozen=0,updated_at=? WHERE id=?", (now(), rid))
        self._audit(rid, "unfreeze", None, "allow", actor, basis)
        self.db.commit()
        return True

    # ---------- statistics (real / synthetic / unknown always separate) ----------
    def stats(self):
        by_state = {s_: 0 for s_ in STATES}
        by_class = {c: 0 for c in DATA_CLASSES}
        by_claimed = {c: 0 for c in DATA_CLASSES}
        for r in self.db.execute("SELECT state,data_class,claimed_data_class,COUNT(*) c "
                                 "FROM resource GROUP BY state,data_class,claimed_data_class"):
            by_state[r["state"]] += r["c"]
            by_class[r["data_class"]] += r["c"]
            by_claimed[r["claimed_data_class"]] += r["c"]
        one = lambda q: self.db.execute(q).fetchone()["c"]
        return {
            "by_state": by_state, "by_data_class": by_class,
            "by_claimed_data_class": by_claimed,
            "discovered_A": by_state["A_discovered"],
            "authorized_B": by_state["B_authorized"],
            "verified_C": by_state["C_verified"],
            "trainable_D": by_state["D_trainable"],
            "pending_review_third_party": one(
                "SELECT COUNT(*) c FROM resource WHERE third_party_status='pending_review'"),
            "real_pending_review": one(
                "SELECT COUNT(*) c FROM resource WHERE data_class_status='pending_review'"),
            "approved_real": one(
                "SELECT COUNT(*) c FROM resource WHERE data_class='real' "
                "AND data_class_status='approved_real' AND is_test_fixture=0"),
            "test_fixtures": one(
                "SELECT COUNT(*) c FROM resource WHERE is_test_fixture=1"),
            "fixture_trainable_D": one(
                "SELECT COUNT(*) c FROM resource WHERE state='D_trainable' "
                "AND is_test_fixture=1"),
            "real_corpus_trainable": one(
                "SELECT COUNT(*) c FROM resource WHERE state='D_trainable' "
                "AND data_class='real' AND is_test_fixture=0"),
            "note": "claimed real != approved real; test fixtures are labelled and "
                    "never counted as real corpus; discovered/public counts are NOT "
                    "real dialect points or real corpus",
        }

def production_stats():
    """Statistics of a fresh production registry: everything is zero.
    No real discovery/authorization/verification/corpus/point exists yet."""
    reg = Registry()
    s = reg.stats()
    s.update({"production_discovered": 0, "production_authorized": 0,
              "production_verified": 0, "production_trainable": 0,
              "production_real_corpus": 0, "production_real_dialect_points": 0,
              "registry_schema_version": REGISTRY_SCHEMA_VERSION})
    return s

def migrate_v21r_db(src_path, dst_path, bootstrap_admins=None,
                    evidence_store=None, evidence_store_id=None):
    """Migrate a V2.1-revision standalone registry DB into V2.3.
    Conservative: resources restart A + third-party pending_review;
    claimed/effective 'real' is downgraded to unknown/pending_review
    (source evidence must be submitted and independently reviewed);
    old authorization evidence becomes pending_review (must be
    re-reviewed); verifications/QC are NOT carried over as valid
    (they lack V2.2 identity/material/audio binding). Stage-2 schema v7
    is never touched."""
    src = sqlite3.connect(src_path)
    src.row_factory = sqlite3.Row
    dst = Registry(dst_path, bootstrap_admins=bootstrap_admins,
                   evidence_store=evidence_store,
                   evidence_store_id=evidence_store_id)
    copied = {"resource": 0, "rights_holder": 0, "authorization": 0}
    cols = {r[1] for r in src.execute("PRAGMA table_info(resource)")}
    for r in src.execute("SELECT * FROM resource"):
        claimed = r["data_class"] if "data_class" in cols else "unknown"
        effective = "synthetic" if claimed == "synthetic" else "unknown"
        dc_status = ("synthetic_confirmed" if claimed == "synthetic"
                     else "pending_review" if claimed == "real" else "unknown")
        dst.db.execute(
            "INSERT OR IGNORE INTO resource(id,url,normalized_url,platform,title,"
            "creator_name,published_at,content_type,province,city,county,township,"
            "candidate_point,dialect_category,region_basis,classification_status,"
            "third_party_status,content_sha256,title_fingerprint,state,data_class,"
            "claimed_data_class,data_class_status,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,'A_discovered',"
            "?,?,?,?,?)",
            (r["id"], r["url"], r["normalized_url"], r["platform"], r["title"],
             r["creator_name"], r["published_at"], r["content_type"], r["province"],
             r["city"], r["county"], r["township"], r["candidate_point"],
             r["dialect_category"], r["region_basis"], r["classification_status"],
             r["content_sha256"], r["title_fingerprint"], effective, claimed,
             dc_status, r["created_at"], now()))
        copied["resource"] += 1
    hcols = {r[1] for r in src.execute("PRAGMA table_info(rights_holder)")}
    for h in src.execute("SELECT * FROM rights_holder"):
        dst.db.execute(
            "INSERT OR IGNORE INTO rights_holder(id,resource_id,role,subtype,display_name,"
            "identity_relation,identity_ref,created_at) VALUES(?,?,?,?,?,?,?,?)",
            (h["id"], h["resource_id"], h["role"],
             h["subtype"] if "subtype" in hcols else None, h["display_name"],
             h["identity_relation"], f"identity://{h['role']}/{h['display_name']}", now()))
        copied["rights_holder"] += 1
    for a in src.execute("SELECT * FROM authorization"):
        status = a["status"] if a["status"] in ("revoked", "denied") else "pending"
        dst.db.execute(
            "INSERT OR IGNORE INTO authorization(id,resource_id,holder_id,permission,"
            "status,scope,evidence_ref,evidence_status,version,valid_from,valid_to,"
            "revoke_condition,revoked,recorded_by,recorded_at,updated_at)"
            " VALUES(?,?,?,?,?,NULL,?,'pending_review',1,NULL,?,?,?,'migration',?,?)",
            (a["id"], a["resource_id"], a["holder_id"], a["permission"], status,
             a["evidence_ref"], a["valid_to"], a["revoke_condition"], a["revoked"],
             a["created_at"] if "created_at" in a.keys() else now(), now()))
        copied["authorization"] += 1
    dst.db.commit()
    return {"migrated": copied,
            "note": "restart A/pending_review; real downgraded to unknown/pending; "
                    "authorization evidence pending re-review; verification/QC not "
                    "carried over as valid"}


# Backwards-compatible alias name used in V2.1-revision docs.
migrate_v21_db = migrate_v21r_db
# V2.2 DBs are opened fail-closed by Registry._ensure_v23_columns (prior
# approvals downgraded to pending_review); this alias documents that path.
migrate_v22_db = migrate_v21r_db


if __name__ == "__main__":
    reg = Registry(sys.argv[1] if len(sys.argv) > 1 else ":memory:")
    print(json.dumps({"channels": reg.channels(), "stats": reg.stats(),
                      "production": production_stats()}, ensure_ascii=False, indent=2))
