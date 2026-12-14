-- S04 V2.3 standalone registry schema (NOT stage-2 schema v7)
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
