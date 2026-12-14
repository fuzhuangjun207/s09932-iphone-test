-- S05-A standalone discovery registry schema (NOT stage-2 schema v7)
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
