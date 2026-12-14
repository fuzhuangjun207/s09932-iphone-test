-- S04 V2.1 revision standalone registry schema (NOT stage-2 schema v7)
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
