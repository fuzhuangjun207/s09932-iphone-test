#!/usr/bin/env python3
"""S04 stage-3 V2.1 revision: nationwide internet multi-channel dialect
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

REGISTRY_SCHEMA_VERSION = "v21-revision-1"  # standalone; NOT stage-2 schema v7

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
CREATE TABLE IF NOT EXISTS resource(
  id TEXT PRIMARY KEY, url TEXT, normalized_url TEXT UNIQUE, platform TEXT, title TEXT,
  creator_name TEXT, published_at TEXT, content_type TEXT, visibility TEXT DEFAULT 'unknown',
  province TEXT, city TEXT, county TEXT, township TEXT, candidate_point TEXT,
  dialect_category TEXT, region_basis TEXT, classification_status TEXT DEFAULT 'unknown',
  third_party_status TEXT DEFAULT 'pending_review',  -- pending_review|none_confirmed|present
  third_party_basis TEXT, third_party_evidence_ref TEXT,
  content_sha256 TEXT, title_fingerprint TEXT,
  state TEXT DEFAULT 'A_discovered', data_class TEXT DEFAULT 'unknown',
  frozen INTEGER DEFAULT 0, auth_epoch INTEGER DEFAULT 0,
  created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS rights_holder(
  id TEXT PRIMARY KEY, resource_id TEXT, role TEXT, subtype TEXT, display_name TEXT,
  identity_relation TEXT, created_at TEXT, UNIQUE(resource_id, role, display_name));
CREATE TABLE IF NOT EXISTS authorization(
  id TEXT PRIMARY KEY, resource_id TEXT, holder_id TEXT, permission TEXT,
  status TEXT DEFAULT 'unknown', scope TEXT, evidence_ref TEXT, evidence_hash TEXT,
  evidence_status TEXT DEFAULT 'unverified', version INTEGER DEFAULT 1,
  valid_from TEXT, valid_to TEXT, revoke_condition TEXT, revoked INTEGER DEFAULT 0,
  recorded_by TEXT, recorded_at TEXT, updated_at TEXT,
  UNIQUE(resource_id, holder_id, permission));
CREATE TABLE IF NOT EXISTS authorization_history(
  id INTEGER PRIMARY KEY AUTOINCREMENT, authorization_id TEXT, resource_id TEXT,
  holder_id TEXT, permission TEXT, old_status TEXT, new_status TEXT, version INTEGER,
  actor TEXT, reason TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS verification(
  id TEXT PRIMARY KEY, resource_id TEXT, verifier_ref TEXT, is_native_speaker INTEGER,
  confirmed_point TEXT, confirmed_category TEXT, ipa_done INTEGER, tone_done INTEGER,
  mandarin_gloss_done INTEGER, verified_at TEXT, notes TEXT);
CREATE TABLE IF NOT EXISTS qc_result(
  id TEXT PRIMARY KEY, resource_id TEXT, sha256 TEXT, duration_s REAL, sample_rate INTEGER,
  clipping_ratio REAL, rms REAL, multi_speaker TEXT, background_music TEXT, noise TEXT,
  passed INTEGER, created_at TEXT);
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
  auth_epoch INTEGER, evidence_versions TEXT, expires_at TEXT, used INTEGER DEFAULT 0);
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
-- State machine enforcement inside the database itself: a resource can only
-- be inserted in state A, and state can only change while a matching
-- single-use guard row (inserted by Registry._set_state) exists. A direct
-- UPDATE of resource.state therefore aborts.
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


class GateDenied(PermissionError):
    """Raised with explicit, machine-readable denial reasons."""
    def __init__(self, reasons):
        self.reasons = list(reasons)
        super().__init__(";".join(self.reasons))


class Registry:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.execute("INSERT OR IGNORE INTO registry_meta VALUES('schema_version',?)",
                        (REGISTRY_SCHEMA_VERSION,))
        self.db.executemany(
            "INSERT OR IGNORE INTO channel(id,name,kind,access_rule,created_by,created_at)"
            " VALUES(?,?,?,?,?,?)",
            [(c[0], c[1], c[2], c[3], "seed", now()) for c in CHANNELS])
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
                          data_class="unknown", actor="operator"):
        """Discovery record only (state A). Public visibility is recorded but
        is NOT authorization. Third-party status defaults to pending_review:
        unknown third-party content is never assumed absent."""
        if platform not in {c["id"] for c in self.channels()}:
            raise ValueError(f"unknown channel: {platform}")
        if data_class not in DATA_CLASSES:
            raise ValueError("bad data_class")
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
        self.db.execute(
            "INSERT INTO resource(id,url,normalized_url,platform,title,creator_name,published_at,"
            "content_type,visibility,province,city,county,township,candidate_point,"
            "dialect_category,region_basis,classification_status,third_party_status,"
            "content_sha256,title_fingerprint,state,data_class,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,'A_discovered',?,?,?)",
            (rid, url, nurl, platform, title, creator_name, published_at, content_type,
             visibility, province, city, county, township, candidate_point, dialect_category,
             region_basis, status, content_sha256, fp, data_class, now(), now()))
        links = []
        for row in self.db.execute(
                "SELECT id,content_sha256,title_fingerprint FROM resource WHERE id<>? AND "
                "((content_sha256 IS NOT NULL AND content_sha256=?) OR "
                " (title_fingerprint IS NOT NULL AND title_fingerprint=?))",
                (rid, content_sha256, fp)):
            if content_sha256 and row["content_sha256"] == content_sha256:
                reason = "same_content_sha256"
            else:
                reason = "same_title_fingerprint_suspect_repost"
            self.db.execute("INSERT INTO duplicate_link VALUES(?,?,?,?,?)",
                            ("dup_" + uuid.uuid4().hex[:12], rid, row["id"], reason, now()))
            links.append({"duplicate_of": row["id"], "reason": reason})
        self._audit(rid, "register_discovery", None, "allow", actor, platform)
        self.db.commit()
        return {"id": rid, "duplicate": False, "state": "A_discovered",
                "classification_status": status, "third_party_status": "pending_review",
                "duplicate_links": links}

    def declare_third_party(self, rid, status, basis=None, evidence_ref=None, actor="reviewer"):
        """status: none_confirmed (requires basis+evidence) | present | pending_review.
        'present' additionally requires registering each third-party holder."""
        self._resource(rid)
        if status not in ("none_confirmed", "present", "pending_review"):
            raise ValueError(status)
        if status == "none_confirmed" and not (basis and evidence_ref):
            raise ValueError("none_confirmed requires basis and evidence_ref; "
                             "otherwise stay pending_review")
        if status == "present" and not basis:
            raise ValueError("present requires basis describing the third-party content")
        self.db.execute("UPDATE resource SET third_party_status=?,third_party_basis=?,"
                        "third_party_evidence_ref=?,updated_at=? WHERE id=?",
                        (status, basis, evidence_ref, now(), rid))
        self._audit(rid, "declare_third_party", None, "allow", actor, status)
        self.db.commit()
        return status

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
                   actor="operator"):
        self._resource(rid)
        if role not in HOLDER_ROLES:
            raise ValueError(role)
        if not display_name:
            raise ValueError("display_name required")
        if role == "third_party_content" and subtype not in THIRD_PARTY_SUBTYPES:
            raise ValueError(f"third_party_content requires subtype in {THIRD_PARTY_SUBTYPES}")
        # Creator != speaker: the same name in both roles is only accepted
        # with explicit same-person verification recorded as the relation.
        other = {"creator": "speaker", "speaker": "creator"}.get(role)
        if other:
            clash = self.db.execute(
                "SELECT id FROM rights_holder WHERE resource_id=? AND role=? AND display_name=?",
                (rid, other, display_name)).fetchone()
            if clash and not (identity_relation or "").startswith("same_person_verified"):
                raise ValueError("creator and speaker with same name require "
                                 "identity_relation='same_person_verified:<basis>'; "
                                 "creator authorization never auto-represents the speaker")
        hid = "holder_" + uuid.uuid4().hex[:12]
        self.db.execute("INSERT OR IGNORE INTO rights_holder VALUES(?,?,?,?,?,?,?)",
                        (hid, rid, role, subtype, display_name, identity_relation, now()))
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
              evidence_ref=None, evidence_status="valid", valid_from=None, valid_to=None,
              revoke_condition=None, actor="operator"):
        """Record one permission for one holder. A 'granted' record is only
        accepted with subject (holder), scope, evidence, validity window and
        revocation condition; anything missing is rejected, never assumed."""
        self._resource(rid)
        if permission not in PERMISSIONS:
            raise ValueError(permission)
        holder = self.db.execute("SELECT * FROM rights_holder WHERE id=? AND resource_id=?",
                                 (holder_id, rid)).fetchone()
        if not holder:
            raise ValueError("holder does not belong to this resource")
        if status not in ("granted", "denied", "unknown", "pending"):
            raise ValueError(status)
        if not strict_date_ok(valid_from) or not strict_date_ok(valid_to):
            raise ValueError("invalid date (strict YYYY-MM-DD)")
        if status == "granted":
            missing = [k for k, v in [("scope", scope), ("evidence_ref", evidence_ref),
                                      ("valid_from", valid_from), ("valid_to", valid_to),
                                      ("revoke_condition", revoke_condition)] if not v]
            if missing:
                raise ValueError("granted authorization requires: " + ",".join(missing))
            if valid_from > valid_to:
                raise ValueError("valid_from after valid_to")
            if evidence_status != "valid":
                raise ValueError("granted authorization requires evidence_status='valid'")
        ev_hash = hashlib.sha256(json.dumps(
            [rid, holder_id, permission, scope, evidence_ref, valid_from, valid_to,
             revoke_condition], ensure_ascii=False).encode()).hexdigest() if evidence_ref else None
        existing = self.db.execute(
            "SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",
            (rid, holder_id, permission)).fetchone()
        version = (existing["version"] + 1) if existing else 1
        auth_id = existing["id"] if existing else "auth_" + uuid.uuid4().hex[:12]
        self.db.execute(
            "INSERT INTO authorization(id,resource_id,holder_id,permission,status,scope,"
            "evidence_ref,evidence_hash,evidence_status,version,valid_from,valid_to,"
            "revoke_condition,revoked,recorded_by,recorded_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)"
            " ON CONFLICT(resource_id,holder_id,permission) DO UPDATE SET"
            " status=excluded.status,scope=excluded.scope,evidence_ref=excluded.evidence_ref,"
            " evidence_hash=excluded.evidence_hash,evidence_status=excluded.evidence_status,"
            " version=excluded.version,valid_from=excluded.valid_from,valid_to=excluded.valid_to,"
            " revoke_condition=excluded.revoke_condition,revoked=0,"
            " recorded_by=excluded.recorded_by,updated_at=excluded.updated_at",
            (auth_id, rid, holder_id, permission, status, scope, evidence_ref, ev_hash,
             evidence_status, version, valid_from, valid_to, revoke_condition, actor, now(), now()))
        self.db.execute(
            "INSERT INTO authorization_history(authorization_id,resource_id,holder_id,permission,"
            "old_status,new_status,version,actor,reason,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (auth_id, rid, holder_id, permission,
             existing["status"] if existing else None, status, version, actor, scope, now()))
        # Any authorization change bumps the epoch: previously issued gate
        # tokens and pending jobs can no longer ride on the old grant.
        self.db.execute("UPDATE resource SET auth_epoch=auth_epoch+1,updated_at=? WHERE id=?",
                        (now(), rid))
        self._audit(rid, "authorization_" + status, permission, "allow", actor,
                    f"holder={holder_id} version={version}", holder_ids=[holder_id],
                    evidence_versions={auth_id: version})
        self.db.commit()
        return {"authorization_id": auth_id, "version": version, "evidence_hash": ev_hash}

    def _valid_grant(self, rid, holder_id, permission, as_of):
        """Return (authorization row or None, denial reason or None)."""
        a = self.db.execute(
            "SELECT * FROM authorization WHERE resource_id=? AND holder_id=? AND permission=?",
            (rid, holder_id, permission)).fetchone()
        if not a:
            return None, "missing"
        if a["revoked"] or a["status"] == "revoked":
            return None, "revoked"
        if a["status"] != "granted":
            return None, f"status_{a['status']}"
        if not a["evidence_ref"] or a["evidence_status"] != "valid" or not a["scope"]:
            return None, "evidence_invalid"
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
                reasons.append("third_party_status_pending_review")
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
            "INSERT INTO _gate_token VALUES(?,?,?,?,?,?,?,0)",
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
        did = "derived_" + uuid.uuid4().hex[:16]
        self.db.execute(
            "INSERT INTO derived_artifact VALUES(?,?,?,?,?,?,'active',?,?,?)",
            (did, rid, kind, payload.get("parent_id"), payload.get("version_label"),
             sha, actor, now(), now()))
        if operation == "download_video" and sha:
            self.db.execute("UPDATE resource SET content_sha256=?,updated_at=? WHERE id=?",
                            (sha, now(), rid))
        self._audit(rid, operation, OPERATIONS[operation], "allow", actor,
                    f"derived={did} kind={kind}")
        self.db.commit()
        return {"resource_id": rid, "operation": operation, "derived_id": did,
                "kind": kind, "sha256": sha, "status": "active",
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

    # ---------- verification & audio QC ----------
    def add_verification(self, rid, verifier_ref, is_native_speaker, confirmed_point=None,
                         confirmed_category=None, ipa_done=False, tone_done=False,
                         mandarin_gloss_done=False, notes="", actor="reviewer"):
        self._require_gate(rid, "annotate", actor)
        vid = "ver_" + uuid.uuid4().hex[:12]
        self.db.execute("INSERT INTO verification VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                        (vid, rid, verifier_ref, 1 if is_native_speaker else 0, confirmed_point,
                         confirmed_category, 1 if ipa_done else 0, 1 if tone_done else 0,
                         1 if mandarin_gloss_done else 0, now(), notes))
        self._audit(rid, "add_verification", "annotate", "allow", actor, verifier_ref)
        self.db.commit()
        return vid

    def _verification_complete(self, rid):
        v = self.db.execute(
            "SELECT * FROM verification WHERE resource_id=? AND is_native_speaker=1 "
            "AND confirmed_point IS NOT NULL AND confirmed_point<>'' "
            "AND confirmed_point<>'unknown' AND ipa_done=1 AND tone_done=1 "
            "AND mandarin_gloss_done=1 ORDER BY rowid DESC", (rid,)).fetchone()
        return v

    def audio_qc_wav(self, rid, path, actor="operator"):
        """Basic QC on an already-authorized local WAV (gated by audio_save)."""
        self._require_gate(rid, "save_audio", actor)
        raw = open(path, "rb").read()
        sha = hashlib.sha256(raw).hexdigest()
        with wave.open(path, "rb") as w:
            n, rate, sw = w.getnframes(), w.getframerate(), w.getsampwidth()
            frames = w.readframes(n)
        if sw != 2:
            raise ValueError("only 16-bit PCM wav supported in basic QC")
        samples = struct.unpack("<%dh" % (len(frames) // 2), frames)
        clip = sum(1 for s in samples if abs(s) >= 32760) / max(len(samples), 1)
        rms = (sum(s * s for s in samples) / max(len(samples), 1)) ** 0.5 / 32768
        passed = clip < 0.01 and rms > 0.005 and n / rate >= 1.0
        self.db.execute("INSERT INTO qc_result VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("qc_" + uuid.uuid4().hex[:12], rid, sha, n / rate, rate, clip, rms,
                         "unknown", "unknown", "unknown", 1 if passed else 0, now()))
        self._audit(rid, "audio_qc", "audio_save", "allow", actor, f"passed={passed}")
        self.db.commit()
        return {"sha256": sha, "duration_s": n / rate, "clipping_ratio": clip, "rms": rms,
                "passed": passed,
                "multi_speaker": "unknown_requires_human_or_model_check",
                "background_music": "unknown"}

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

    def transition(self, rid, target, actor="operator", reason="", as_of=None):
        """Only A->B, B->C, C->D. No automatic upgrade, no skipping, no
        manual downgrade (downgrade happens only via revocation cascade)."""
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
                r = self.gate(rid, p, actor=actor, operation="transition:B", as_of=as_of)
                reasons += r["reasons"]
        elif target == "C_verified":
            if not self._verification_complete(rid):
                reasons.append("native_speaker_verification_incomplete:"
                               "requires_local_native_verifier+confirmed_point+IPA+tone+"
                               "mandarin_gloss")
            qc = self.db.execute("SELECT id FROM qc_result WHERE resource_id=? AND passed=1",
                                 (rid,)).fetchone()
            if not qc:
                reasons.append("audio_qc_not_passed")
            for p in CORE_PERMISSIONS_FOR_B:
                reasons += self.gate(rid, p, actor=actor, operation="transition:C",
                                     as_of=as_of)["reasons"]
        elif target == "D_trainable":
            if res["data_class"] != "real":
                reasons.append(f"data_class_{res['data_class']}_can_never_enter_D_only_real")
            if res["classification_status"] == "unknown" or not res["candidate_point"] \
                    or res["candidate_point"] == "unknown":
                reasons.append("dialect_point_unknown_cannot_enter_D")
            if not self._verification_complete(rid):
                reasons.append("native_speaker_verification_incomplete")
            qc = self.db.execute("SELECT id FROM qc_result WHERE resource_id=? AND passed=1",
                                 (rid,)).fetchone()
            if not qc:
                reasons.append("audio_qc_not_passed")
            for p in CORE_PERMISSIONS_FOR_B + ["annotate", "ai_training"]:
                reasons += self.gate(rid, p, actor=actor, operation="transition:D",
                                     as_of=as_of)["reasons"]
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
            reasons += self.gate(rid, "ai_training", actor=actor,
                                 operation="export_training_set", as_of=as_of)["reasons"]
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
        by_state = {s: 0 for s in STATES}
        by_class = {c: 0 for c in DATA_CLASSES}
        for r in self.db.execute("SELECT state,data_class,COUNT(*) c FROM resource "
                                 "GROUP BY state,data_class"):
            by_state[r["state"]] += r["c"]
            by_class[r["data_class"]] += r["c"]
        one = lambda q: self.db.execute(q).fetchone()["c"]
        return {
            "by_state": by_state, "by_data_class": by_class,
            "discovered_A": by_state["A_discovered"],
            "authorized_B": by_state["B_authorized"],
            "verified_C": by_state["C_verified"],
            "trainable_D": by_state["D_trainable"],
            "pending_review_third_party": one(
                "SELECT COUNT(*) c FROM resource WHERE third_party_status='pending_review'"),
            "real_corpus_trainable": one(
                "SELECT COUNT(*) c FROM resource WHERE state='D_trainable' AND data_class='real'"),
            "note": "discovered/public counts are NOT real dialect points or real corpus; "
                    "test fixtures must never be counted as real coverage",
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


def migrate_v21_db(src_path, dst_path):
    """Migrate a V2.1 standalone registry DB into the revision schema.
    Copies channels/resources/holders/authorizations conservatively:
    migrated resources restart in A_discovered + pending_review + frozen=0
    and must re-pass gates/state machine; nothing is auto-upgraded.
    The stage-2 schema v7 database is never touched by this function."""
    src = sqlite3.connect(src_path)
    src.row_factory = sqlite3.Row
    dst = Registry(dst_path)
    copied = {"resource": 0, "rights_holder": 0, "authorization": 0}
    for r in src.execute("SELECT * FROM resource"):
        dst.db.execute(
            "INSERT OR IGNORE INTO resource(id,url,normalized_url,platform,title,creator_name,"
            "published_at,content_type,province,city,county,township,candidate_point,"
            "dialect_category,region_basis,classification_status,third_party_status,"
            "content_sha256,title_fingerprint,state,data_class,created_at,updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'pending_review',?,?,'A_discovered',?,?,?)",
            (r["id"], r["url"], r["normalized_url"], r["platform"], r["title"],
             r["creator_name"], r["published_at"], r["content_type"], r["province"], r["city"],
             r["county"], r["township"], r["candidate_point"], r["dialect_category"],
             r["region_basis"], r["classification_status"], r["content_sha256"],
             r["title_fingerprint"], r["data_class"], r["created_at"], now()))
        copied["resource"] += 1
    for h in src.execute("SELECT * FROM rights_holder"):
        dst.db.execute("INSERT OR IGNORE INTO rights_holder VALUES(?,?,?,NULL,?,?,?)",
                       (h["id"], h["resource_id"], h["role"], h["display_name"],
                        h["identity_relation"], now()))
        copied["rights_holder"] += 1
    for a in src.execute("SELECT * FROM authorization"):
        # Old grants lacked scope/valid_from: keep them as non-granted history
        # (status preserved only if already revoked/denied) so they can never
        # silently pass the stricter gate.
        status = a["status"] if a["status"] in ("revoked", "denied") else "pending"
        dst.db.execute(
            "INSERT OR IGNORE INTO authorization(id,resource_id,holder_id,permission,status,"
            "scope,evidence_ref,evidence_status,version,valid_from,valid_to,revoke_condition,"
            "revoked,recorded_by,recorded_at,updated_at)"
            " VALUES(?,?,?,?,?,NULL,?,'unverified',1,NULL,?,?,?, 'migration',?,?)",
            (a["id"], a["resource_id"], a["holder_id"],
             {"download_save": "video_download",
              "transcribe_annotate": "transcribe"}.get(a["permission"], a["permission"]),
             status, a["evidence_ref"], a["valid_to"], a["revoke_condition"],
             a["revoked"], a["created_at"], now()))
        copied["authorization"] += 1
    dst.db.commit()
    return {"migrated": copied, "note": "resources restart at A/pending_review; "
            "old grants downgraded to pending until re-evidenced with scope+validity"}


if __name__ == "__main__":
    reg = Registry(sys.argv[1] if len(sys.argv) > 1 else ":memory:")
    print(json.dumps({"channels": reg.channels(), "stats": reg.stats(),
                      "production": production_stats()}, ensure_ascii=False, indent=2))
