-- 全国方言数据库 Schema v7 (SQLite; S04 第二阶段 fix6 内部权限信任边界)
-- 原则(数据库层强制, 不依赖应用/检查器自觉):
--  * 来源"已知" != 权利"已确认": 无有效 source_authorization 记录(许可+证明+范围+
--    有效期+复审通过)一律不进任何可用集; authorization_proof 非空本身不构成授权。
--  * unknown / forbidden / needs_application 在来源层或授权记录层任一层出现,
--    即不进相应用途可用集(商业/再分发双层检查, fail-closed)。
--  * 发音人同意五范围独立: 文字/录音/商业/AI训练/再分发, 任一范围不推导其他范围。
--  * authorization_status='granted' 不能手动改出: 置 granted 必须已有真实授权记录
--    且范围覆盖文字; A 级升级同理, 且须当地核验 correct。
--  * 来源/授权撤销或到期、同意撤回或到期 -> 视图即时自动退出, 无需同步语料行。
--  * 单用途复审凭证 (fix5): 每用途独立 pending_cycle_<purpose> 与
--    review_status_<purpose>; 任一权利字段(含单用途 scope/commercial_use/
--    redistribution)变更只推进受影响用途的新周期并把其逐用途状态与实体
--    汇总 review_status 置 pending_review, 未受影响用途周期/状态/队列/凭证
--    不受影响。清某用途 pending 必须有绑定当前逐用途周期+该用途队列行的
--    review_approval 凭证(批准人=session actor、依据=session basis、日期=
--    当日、批准人<>权利变更人)且该队列行已以凭证同一批准人/时间/依据
--    resolved; 旧周期/旧 review_status approved/仅 actor+basis 均不能
--    结案或清 pending。凭证不可改删, 一队列行一凭证。
--  * 审计 append-only: 普通 UPDATE/DELETE 被触发器拒绝; 语料增/改/升级/撤回自动留痕。
--  * 墓碑状态只能单向推进; 恢复备份必须先重放墓碑(见 tools/replay_tombstones.py)。
-- 局限: 数据库只能校验"授权记录存在且范围/期限/复审状态齐全", 不能核验外部证明
-- 文件真伪; 证明真伪与签署人权限须由登记/复审流程与法律审查保证(见
-- AUTHORIZATION_AND_CONSENT.md)。拥有数据库文件写权限者可绕过触发器, 生产环境
-- 须配合最小权限、审计外送/WORM 存储, 本 schema 不宣称防特权篡改。
PRAGMA foreign_keys = ON;
PRAGMA recursive_triggers = OFF;

CREATE TABLE schema_version (
  version INTEGER NOT NULL,
  applied_at TEXT NOT NULL DEFAULT (datetime('now')),
  note TEXT
);
INSERT INTO schema_version(version, note) VALUES (7, 'S04 stage2 fix6: internal flag only writable via trusted connection authorizer; untrusted connection fail-closed (host function required)');

CREATE TABLE session_context (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  actor TEXT,
  basis TEXT,
  internal_audit_write INTEGER NOT NULL DEFAULT 0 CHECK (internal_audit_write IN (0,1)),
  scratch_cycle TEXT
);
INSERT INTO session_context(id) VALUES (1);

-- fix6 内部权限信任边界: internal_audit_write/scratch_cycle 只能由触发器
-- 在可信连接(tools/trusted_connection.py, connection authorizer 区分外部
-- SQL 与触发器内部写入)中维护。守卫引用宿主函数 dialect_trusted_connection:
-- 未经可信连接打开时函数不存在, 触碰内部字段的语句直接报错 (fail-closed),
-- 普通 SQL 不能先把 internal_audit_write 置 1 再绕过审计/队列/pending 守卫;
-- 可信连接内普通 SQL 直接改内部字段由 authorizer 拒绝。拥有数据库文件
-- 写权限的特权人员不在此防线内 (见 trusted_connection.py 边界声明)。
CREATE TRIGGER trg_session_internal_guard BEFORE UPDATE OF internal_audit_write, scratch_cycle ON session_context
WHEN dialect_trusted_connection() IS NULL OR dialect_trusted_connection() <> 1
BEGIN SELECT RAISE(ABORT,'session internal fields only maintained by triggers on trusted connection'); END;
CREATE TRIGGER trg_session_no_delete BEFORE DELETE ON session_context
BEGIN SELECT RAISE(ABORT,'session_context delete forbidden'); END;
CREATE TRIGGER trg_session_no_insert_internal BEFORE INSERT ON session_context
WHEN NEW.internal_audit_write <> 0 OR NEW.scratch_cycle IS NOT NULL
BEGIN SELECT RAISE(ABORT,'session_context internal fields cannot be forged on insert'); END;
CREATE TRIGGER trg_session_id_guard BEFORE UPDATE OF id ON session_context
BEGIN SELECT RAISE(ABORT,'session_context id immutable'); END;

CREATE TABLE admin_division (
  code TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  parent_code TEXT REFERENCES admin_division(code),
  level TEXT NOT NULL CHECK (level IN ('country','province','prefecture','county','township','village')),
  division_type TEXT,
  former_names TEXT,
  valid_from TEXT, valid_to TEXT,
  source_id TEXT,
  data_version TEXT NOT NULL,
  missing_fields TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE dialect_classification (
  class_id TEXT PRIMARY KEY,
  parent_id TEXT REFERENCES dialect_classification(class_id),
  level TEXT NOT NULL CHECK (level IN ('group','subgroup','cluster','subcluster','local_variant')),
  name TEXT NOT NULL,
  local_self_name TEXT,
  geographic_scope TEXT,
  source_id TEXT,
  credibility TEXT NOT NULL DEFAULT 'unverified'
    CHECK (credibility IN ('verified','sourced','unverified','disputed')),
  dispute_note TEXT,
  review_status TEXT NOT NULL DEFAULT 'pending'
    CHECK (review_status IN ('pending','approved','rejected'))
);

CREATE TABLE dialect_point (
  point_id TEXT PRIMARY KEY,
  admin_code TEXT NOT NULL REFERENCES admin_division(code),
  class_id TEXT REFERENCES dialect_classification(class_id),
  point_name TEXT NOT NULL,
  granularity TEXT NOT NULL CHECK (granularity IN ('county','township','village')),
  local_self_name TEXT,
  survey_status TEXT NOT NULL DEFAULT 'not_collected'
    CHECK (survey_status IN ('not_collected','planned','collecting','collected','verified')),
  source_id TEXT,
  missing_fields TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX idx_point_admin ON dialect_point(admin_code);

CREATE TABLE data_source (
  source_id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  organization TEXT,
  source_type TEXT NOT NULL CHECK (source_type IN
    ('field_collection','public_dataset','academic','local_records','legacy_hardcoded','ai_generated')),
  url TEXT,
  license TEXT,
  commercial_use TEXT NOT NULL DEFAULT 'unknown'
    CHECK (commercial_use IN ('allowed','forbidden','unknown','needs_application')),
  redistribution TEXT NOT NULL DEFAULT 'unknown'
    CHECK (redistribution IN ('allowed','forbidden','unknown','needs_application')),
  authorization_proof TEXT,
  rights_status TEXT NOT NULL DEFAULT 'unknown'
    CHECK (rights_status IN ('unknown','confirmed','forbidden','needs_application','revoked','expired')),
  revoked_at TEXT,
  expires_at TEXT,
  pending_text INTEGER NOT NULL DEFAULT 0 CHECK (pending_text IN (0,1)),
  pending_audio INTEGER NOT NULL DEFAULT 0 CHECK (pending_audio IN (0,1)),
  pending_commercial INTEGER NOT NULL DEFAULT 0 CHECK (pending_commercial IN (0,1)),
  pending_ai_training INTEGER NOT NULL DEFAULT 0 CHECK (pending_ai_training IN (0,1)),
  pending_redistribution INTEGER NOT NULL DEFAULT 0 CHECK (pending_redistribution IN (0,1)),
  review_status TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status IN ('pending_review','approved','rejected')),
  pending_cycle TEXT,
  pending_cycle_text TEXT,
  review_status_text TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_text IN ('pending_review','approved','rejected')),
  pending_cycle_audio TEXT,
  review_status_audio TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_audio IN ('pending_review','approved','rejected')),
  pending_cycle_commercial TEXT,
  review_status_commercial TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_commercial IN ('pending_review','approved','rejected')),
  pending_cycle_ai_training TEXT,
  review_status_ai_training TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_ai_training IN ('pending_review','approved','rejected')),
  pending_cycle_redistribution TEXT,
  review_status_redistribution TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_redistribution IN ('pending_review','approved','rejected')),
  obtained_at TEXT,
  notes TEXT,
  CHECK (revoked_at IS NULL OR rights_status = 'revoked')
);

CREATE TABLE source_authorization (
  auth_id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL REFERENCES data_source(source_id),
  license_name TEXT NOT NULL CHECK (TRIM(license_name) <> ''),
  license_text_ref TEXT,
  proof_ref TEXT NOT NULL CHECK (TRIM(proof_ref) <> ''),
  scope_text TEXT NOT NULL DEFAULT 'unknown'
    CHECK (scope_text IN ('allowed','forbidden','unknown','needs_application')),
  scope_audio TEXT NOT NULL DEFAULT 'unknown'
    CHECK (scope_audio IN ('allowed','forbidden','unknown','needs_application')),
  scope_commercial TEXT NOT NULL DEFAULT 'unknown'
    CHECK (scope_commercial IN ('allowed','forbidden','unknown','needs_application')),
  scope_ai_training TEXT NOT NULL DEFAULT 'unknown'
    CHECK (scope_ai_training IN ('allowed','forbidden','unknown','needs_application')),
  scope_redistribution TEXT NOT NULL DEFAULT 'unknown'
    CHECK (scope_redistribution IN ('allowed','forbidden','unknown','needs_application')),
  status TEXT NOT NULL DEFAULT 'granted'
    CHECK (status IN ('granted','pending','revoked','expired')),
  review_status TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status IN ('pending_review','approved','rejected')),
  valid_from TEXT,
  valid_to TEXT,
  granted_by TEXT,
  basis TEXT,
  supersedes_auth_id TEXT REFERENCES source_authorization(auth_id),
  pending_text INTEGER NOT NULL DEFAULT 0 CHECK (pending_text IN (0,1)),
  pending_audio INTEGER NOT NULL DEFAULT 0 CHECK (pending_audio IN (0,1)),
  pending_commercial INTEGER NOT NULL DEFAULT 0 CHECK (pending_commercial IN (0,1)),
  pending_ai_training INTEGER NOT NULL DEFAULT 0 CHECK (pending_ai_training IN (0,1)),
  pending_redistribution INTEGER NOT NULL DEFAULT 0 CHECK (pending_redistribution IN (0,1)),
  pending_cycle TEXT,
  pending_cycle_text TEXT,
  review_status_text TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_text IN ('pending_review','approved','rejected')),
  pending_cycle_audio TEXT,
  review_status_audio TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_audio IN ('pending_review','approved','rejected')),
  pending_cycle_commercial TEXT,
  review_status_commercial TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_commercial IN ('pending_review','approved','rejected')),
  pending_cycle_ai_training TEXT,
  review_status_ai_training TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_ai_training IN ('pending_review','approved','rejected')),
  pending_cycle_redistribution TEXT,
  review_status_redistribution TEXT NOT NULL DEFAULT 'pending_review'
    CHECK (review_status_redistribution IN ('pending_review','approved','rejected')),
  revoked_at TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  CHECK (valid_from IS NULL OR valid_to IS NULL OR valid_to >= valid_from),
  CHECK (status <> 'revoked' OR revoked_at IS NOT NULL),
  CHECK (revoked_at IS NULL OR status = 'revoked'),
  CHECK (scope_text='allowed' OR scope_audio='allowed' OR scope_commercial='allowed'
         OR scope_ai_training='allowed' OR scope_redistribution='allowed'
         OR status IN ('pending','revoked','expired'))
);
CREATE INDEX idx_source_auth_source ON source_authorization(source_id, status, review_status);

CREATE TABLE speaker (
  speaker_id TEXT PRIMARY KEY,
  point_id TEXT REFERENCES dialect_point(point_id),
  age_band TEXT CHECK (age_band IN ('18-29','30-44','45-59','60-74','75+','unknown')),
  gender TEXT CHECK (gender IN ('female','male','other','undisclosed')),
  local_years INTEGER,
  native_use TEXT,
  consent_id TEXT,
  missing_fields TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE consent_record (
  consent_id TEXT PRIMARY KEY,
  speaker_id TEXT NOT NULL REFERENCES speaker(speaker_id),
  signed_at TEXT NOT NULL,
  scope_text INTEGER NOT NULL DEFAULT 0 CHECK (scope_text IN (0,1)),
  scope_audio INTEGER NOT NULL DEFAULT 0 CHECK (scope_audio IN (0,1)),
  scope_commercial INTEGER NOT NULL DEFAULT 0 CHECK (scope_commercial IN (0,1)),
  scope_ai_training INTEGER NOT NULL DEFAULT 0 CHECK (scope_ai_training IN (0,1)),
  scope_redistribution INTEGER NOT NULL DEFAULT 0 CHECK (scope_redistribution IN (0,1)),
  retention TEXT,
  expires_at TEXT,
  document_ref TEXT NOT NULL CHECK (TRIM(document_ref) <> ''),
  withdrawn_at TEXT,
  CHECK (scope_text + scope_audio + scope_commercial + scope_ai_training + scope_redistribution > 0),
  CHECK (expires_at IS NULL OR expires_at >= signed_at)
);
CREATE INDEX idx_consent_speaker ON consent_record(speaker_id, withdrawn_at);

CREATE TABLE corpus_record (
  record_id TEXT PRIMARY KEY,
  record_type TEXT NOT NULL CHECK (record_type IN ('word','phrase','sentence','dialogue','idiom')),
  point_id TEXT REFERENCES dialect_point(point_id),
  admin_code TEXT REFERENCES admin_division(code),
  class_id TEXT REFERENCES dialect_classification(class_id),
  local_self_name TEXT,
  mandarin_text TEXT NOT NULL,
  dialect_text TEXT NOT NULL,
  meaning TEXT,
  context TEXT,
  ipa TEXT,
  tone TEXT,
  corpus_origin TEXT NOT NULL DEFAULT 'public_dataset'
    CHECK (corpus_origin IN ('speaker_field','public_dataset','legacy','ai_draft')),
  speaker_id TEXT REFERENCES speaker(speaker_id),
  consent_id TEXT REFERENCES consent_record(consent_id),
  collected_at TEXT,
  source_id TEXT REFERENCES data_source(source_id),
  source_authorization_id TEXT REFERENCES source_authorization(auth_id),
  authenticity_grade TEXT NOT NULL CHECK (authenticity_grade IN ('A','B','C','D','E')),
  authorization_status TEXT NOT NULL DEFAULT 'missing'
    CHECK (authorization_status IN ('granted','missing','pending','withdrawn','not_applicable_legacy')),
  verification_status TEXT NOT NULL DEFAULT 'unverified'
    CHECK (verification_status IN ('unverified','locally_verified','disputed','rejected')),
  is_homograph INTEGER NOT NULL DEFAULT 0 CHECK (is_homograph IN (0,1)),
  is_polysemous INTEGER NOT NULL DEFAULT 0 CHECK (is_polysemous IN (0,1)),
  version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
  withdrawn INTEGER NOT NULL DEFAULT 0 CHECK (withdrawn IN (0,1)),
  missing_fields TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  CHECK (authenticity_grade <> 'A' OR (verification_status='locally_verified'
         AND (authorization_status='granted' OR withdrawn=1)
         AND point_id IS NOT NULL AND source_id IS NOT NULL)),
  CHECK (authenticity_grade <> 'B' OR (source_id IS NOT NULL AND point_id IS NOT NULL
         AND (authorization_status='granted' OR withdrawn=1))),
  CHECK (authenticity_grade <> 'C' OR (source_id IS NOT NULL AND point_id IS NOT NULL)),
  CHECK (authenticity_grade <> 'D' OR verification_status <> 'locally_verified'),
  CHECK (authenticity_grade NOT IN ('D','E') OR authorization_status <> 'granted'),
  CHECK (withdrawn = 0 OR authorization_status <> 'granted'),
  CHECK (speaker_id IS NULL OR corpus_origin = 'speaker_field'),
  CHECK (speaker_id IS NOT NULL OR corpus_origin IN ('public_dataset','legacy','ai_draft')),
  CHECK (consent_id IS NULL OR speaker_id IS NOT NULL),
  CHECK (source_authorization_id IS NULL OR source_id IS NOT NULL)
);
CREATE INDEX idx_corpus_point ON corpus_record(point_id, authenticity_grade);
CREATE INDEX idx_corpus_mandarin ON corpus_record(mandarin_text);
CREATE INDEX idx_corpus_source ON corpus_record(source_id);
CREATE INDEX idx_corpus_speaker ON corpus_record(speaker_id);

CREATE TABLE audio_file (
  audio_id TEXT PRIMARY KEY,
  record_id TEXT NOT NULL REFERENCES corpus_record(record_id),
  speaker_id TEXT NOT NULL REFERENCES speaker(speaker_id),
  file_ref TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  format TEXT, duration_ms INTEGER, sample_rate INTEGER,
  quality_status TEXT NOT NULL DEFAULT 'unchecked'
    CHECK (quality_status IN ('unchecked','pass','fail')),
  consent_id TEXT NOT NULL REFERENCES consent_record(consent_id),
  withdrawn INTEGER NOT NULL DEFAULT 0 CHECK (withdrawn IN (0,1)),
  deletion_status TEXT NOT NULL DEFAULT 'active'
    CHECK (deletion_status IN ('active','withdrawal_pending_delete','deleted')),
  deleted_at TEXT,
  deletion_verified_by TEXT,
  CHECK (deletion_status <> 'deleted' OR (withdrawn=1 AND deleted_at IS NOT NULL
         AND deletion_verified_by IS NOT NULL AND TRIM(deletion_verified_by) <> '')),
  CHECK (withdrawn=0 OR deletion_status <> 'active')
);
CREATE INDEX idx_audio_record ON audio_file(record_id);

CREATE TABLE verification_record (
  verification_id TEXT PRIMARY KEY,
  record_id TEXT NOT NULL REFERENCES corpus_record(record_id),
  verifier_role TEXT NOT NULL,
  verifier_id TEXT NOT NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('correct','incorrect','disputed','needs_context')),
  comment TEXT,
  verified_at TEXT NOT NULL
);

CREATE TABLE record_version_log (
  log_id TEXT PRIMARY KEY,
  record_id TEXT NOT NULL,
  version INTEGER NOT NULL,
  change_type TEXT NOT NULL CHECK (change_type IN ('create','update','verify','upgrade','withdraw','restore')),
  changed_by TEXT NOT NULL,
  changed_at TEXT NOT NULL,
  reason TEXT,
  before_json TEXT,
  after_json TEXT,
  snapshot_json TEXT
);

CREATE TABLE audit_log (
  audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_type TEXT NOT NULL,
  entity_id TEXT NOT NULL,
  action TEXT NOT NULL,
  actor TEXT NOT NULL,
  basis TEXT,
  before_json TEXT,
  after_json TEXT,
  occurred_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id, audit_id);

CREATE TABLE authorization_review_queue (
  review_id TEXT PRIMARY KEY,
  source_id TEXT NOT NULL,
  auth_id TEXT,
  reason TEXT NOT NULL,
  affected_scopes TEXT,
  cycle_id TEXT,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','in_review','resolved','rejected')),
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  created_by TEXT,
  created_basis TEXT,
  resolved_by TEXT,
  resolved_at TEXT,
  resolution_basis TEXT,
  CHECK (status NOT IN ('resolved','rejected')
         OR (resolved_by IS NOT NULL AND resolved_at IS NOT NULL))
);

-- 逐用途审批凭证: 只能针对当前逐用途周期、当前 pending 用途的队列行创建;
-- 不可改/删; 一队列行至多一凭证; 批准人/依据须与 session 一致且批准人
-- 不得为该周期权利变更人(queue.created_by)。
CREATE TABLE review_approval (
  approval_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL CHECK (entity_type IN ('data_source','source_authorization')),
  entity_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  auth_id TEXT,
  queue_id TEXT NOT NULL UNIQUE REFERENCES authorization_review_queue(review_id),
  cycle_id TEXT NOT NULL,
  purpose TEXT NOT NULL CHECK (purpose IN ('text','audio','commercial','ai_training','redistribution')),
  decision TEXT NOT NULL DEFAULT 'approved' CHECK (decision = 'approved'),
  approved_by TEXT NOT NULL CHECK (TRIM(approved_by) <> ''),
  approved_at TEXT NOT NULL,
  basis TEXT NOT NULL CHECK (TRIM(basis) <> ''),
  CHECK ((entity_type='source_authorization' AND auth_id IS NOT NULL AND entity_id=auth_id)
      OR (entity_type='data_source' AND auth_id IS NULL AND entity_id=source_id))
);
CREATE INDEX idx_review_approval_entity ON review_approval(entity_type, entity_id, purpose, cycle_id);

CREATE TABLE data_deletion_log (
  deletion_id TEXT PRIMARY KEY,
  entity_type TEXT NOT NULL CHECK (entity_type IN
    ('corpus_record','audio_file','speaker','consent_record','data_source','source_authorization')),
  entity_id TEXT NOT NULL,
  reason TEXT NOT NULL CHECK (reason IN ('consent_withdrawn','source_revoked','retention_expired','legal_request','duplicate','other')),
  requested_at TEXT NOT NULL,
  primary_deleted_at TEXT,
  backup_purged_at TEXT,
  verified_by TEXT,
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending','primary_deleted','backup_purged','verified')),
  CHECK (status <> 'primary_deleted' OR primary_deleted_at IS NOT NULL),
  CHECK (status <> 'backup_purged' OR (primary_deleted_at IS NOT NULL AND backup_purged_at IS NOT NULL)),
  CHECK (status <> 'verified' OR (primary_deleted_at IS NOT NULL AND backup_purged_at IS NOT NULL
         AND verified_by IS NOT NULL AND TRIM(verified_by) <> ''))
);
CREATE INDEX idx_tombstone_entity ON data_deletion_log(entity_type, entity_id);

CREATE TABLE dataset_membership (
  membership_id TEXT PRIMARY KEY,
  purpose TEXT NOT NULL CHECK (purpose IN ('text','audio','commercial','ai_training','redistribution')),
  record_id TEXT REFERENCES corpus_record(record_id),
  audio_id TEXT REFERENCES audio_file(audio_id),
  created_by TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  basis TEXT,
  CHECK ((purpose = 'audio' AND audio_id IS NOT NULL)
         OR (purpose <> 'audio' AND record_id IS NOT NULL))
);

CREATE TABLE backup_restore_log (
  restore_id TEXT PRIMARY KEY,
  backup_ref TEXT NOT NULL,
  restored_at TEXT NOT NULL DEFAULT (datetime('now')),
  tombstones_replayed INTEGER NOT NULL DEFAULT 0,
  violations_after_replay INTEGER,
  performed_by TEXT NOT NULL,
  basis TEXT
);

-- ===== 可用集视图(统一口径) =====
CREATE VIEW usable_text_corpus AS
SELECT c.* FROM corpus_record c
JOIN data_source ds ON ds.source_id = c.source_id
WHERE c.withdrawn = 0
  AND c.authorization_status = 'granted'
  AND c.authenticity_grade IN ('A','B','C')
  AND ds.license IS NOT NULL AND TRIM(ds.license) <> ''
  AND ds.rights_status = 'confirmed'
  AND ds.revoked_at IS NULL AND ds.pending_text = 0
  AND (ds.expires_at IS NULL OR ds.expires_at >= date('now'))
  AND NOT EXISTS (SELECT 1 FROM data_deletion_log t WHERE
      (t.entity_type='corpus_record' AND t.entity_id=c.record_id)
      OR (t.entity_type='speaker' AND t.entity_id=c.speaker_id)
      OR (t.entity_type='consent_record' AND t.entity_id=c.consent_id)
      OR (t.entity_type='data_source' AND t.entity_id=c.source_id)
      OR (t.entity_type='source_authorization' AND t.entity_id=c.source_authorization_id))
  AND EXISTS (SELECT 1 FROM source_authorization sa
              WHERE sa.source_id = c.source_id AND sa.pending_text = 0
                AND sa.auth_id = c.source_authorization_id
                AND sa.status = 'granted' AND sa.review_status_text = 'approved'
                AND sa.revoked_at IS NULL
                AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                AND sa.scope_text = 'allowed')
  AND (c.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
              WHERE k.speaker_id = c.speaker_id
                AND k.consent_id = c.consent_id
                AND k.withdrawn_at IS NULL
                AND (k.expires_at IS NULL OR k.expires_at >= date('now'))
                AND k.scope_text = 1));

CREATE VIEW usable_corpus AS SELECT * FROM usable_text_corpus;

CREATE VIEW usable_commercial_corpus AS
SELECT c.* FROM usable_text_corpus c
JOIN data_source ds ON ds.source_id = c.source_id AND ds.commercial_use = 'allowed' AND ds.pending_commercial = 0
WHERE EXISTS (SELECT 1 FROM source_authorization sa
              WHERE sa.source_id = c.source_id
                AND sa.auth_id = c.source_authorization_id
                AND sa.status='granted' AND sa.review_status_commercial='approved' AND sa.revoked_at IS NULL
                AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                AND sa.scope_commercial = 'allowed' AND sa.pending_commercial = 0)
  AND (c.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
              WHERE k.speaker_id = c.speaker_id
                AND k.consent_id = c.consent_id
                AND k.withdrawn_at IS NULL
                AND (k.expires_at IS NULL OR k.expires_at >= date('now'))
                AND k.scope_commercial = 1));

CREATE VIEW usable_training_corpus AS
SELECT c.* FROM usable_text_corpus c
JOIN data_source ds ON ds.source_id = c.source_id AND ds.pending_ai_training = 0
WHERE EXISTS (SELECT 1 FROM source_authorization sa
              WHERE sa.source_id = c.source_id
                AND sa.auth_id = c.source_authorization_id
                AND sa.status='granted' AND sa.review_status_ai_training='approved' AND sa.revoked_at IS NULL
                AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                AND sa.scope_ai_training = 'allowed' AND sa.pending_ai_training = 0)
  AND (c.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
              WHERE k.speaker_id = c.speaker_id
                AND k.consent_id = c.consent_id
                AND k.withdrawn_at IS NULL
                AND (k.expires_at IS NULL OR k.expires_at >= date('now'))
                AND k.scope_ai_training = 1));

CREATE VIEW usable_export_corpus AS
SELECT c.* FROM usable_text_corpus c
JOIN data_source ds ON ds.source_id = c.source_id AND ds.redistribution = 'allowed' AND ds.pending_redistribution = 0
WHERE EXISTS (SELECT 1 FROM source_authorization sa
              WHERE sa.source_id = c.source_id
                AND sa.auth_id = c.source_authorization_id
                AND sa.status='granted' AND sa.review_status_redistribution='approved' AND sa.revoked_at IS NULL
                AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                AND sa.scope_redistribution = 'allowed' AND sa.pending_redistribution = 0)
  AND (c.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
              WHERE k.speaker_id = c.speaker_id
                AND k.consent_id = c.consent_id
                AND k.withdrawn_at IS NULL
                AND (k.expires_at IS NULL OR k.expires_at >= date('now'))
                AND k.scope_redistribution = 1));

CREATE VIEW usable_audio AS
SELECT a.* FROM audio_file a
JOIN corpus_record c ON c.record_id = a.record_id
JOIN data_source ds ON ds.source_id = c.source_id
JOIN consent_record k ON k.consent_id = a.consent_id
WHERE a.withdrawn = 0 AND a.deletion_status = 'active' AND a.quality_status = 'pass'
  AND c.withdrawn = 0 AND c.authenticity_grade IN ('A','B','C')
  AND k.speaker_id = a.speaker_id AND k.scope_audio = 1 AND k.withdrawn_at IS NULL
  AND (k.expires_at IS NULL OR k.expires_at >= date('now'))
  AND ds.license IS NOT NULL AND TRIM(ds.license) <> ''
  AND ds.rights_status = 'confirmed' AND ds.revoked_at IS NULL AND ds.pending_audio = 0
  AND (ds.expires_at IS NULL OR ds.expires_at >= date('now'))
  AND NOT EXISTS (SELECT 1 FROM data_deletion_log t WHERE
      (t.entity_type='audio_file' AND t.entity_id=a.audio_id)
      OR (t.entity_type='corpus_record' AND t.entity_id=c.record_id)
      OR (t.entity_type='speaker' AND t.entity_id=a.speaker_id)
      OR (t.entity_type='consent_record' AND t.entity_id=a.consent_id)
      OR (t.entity_type='data_source' AND t.entity_id=c.source_id)
      OR (t.entity_type='source_authorization' AND t.entity_id=c.source_authorization_id))
  AND EXISTS (SELECT 1 FROM source_authorization sa
              WHERE sa.source_id = c.source_id
                AND sa.auth_id = c.source_authorization_id
                AND sa.status='granted' AND sa.review_status_audio='approved' AND sa.revoked_at IS NULL
                AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                AND sa.scope_audio = 'allowed' AND sa.pending_audio = 0);

CREATE VIEW verified_corpus AS
SELECT * FROM usable_text_corpus
WHERE authenticity_grade = 'A' AND verification_status = 'locally_verified';

CREATE VIEW archived_corpus AS
SELECT * FROM corpus_record WHERE withdrawn = 0 AND authenticity_grade IN ('A','B','C');
CREATE VIEW candidate_corpus AS
SELECT * FROM archived_corpus
WHERE record_id NOT IN (SELECT record_id FROM usable_text_corpus);

CREATE VIEW corpus_rights_state AS
SELECT c.record_id, c.authenticity_grade,
  CASE WHEN c.source_id IS NOT NULL THEN 1 ELSE 0 END AS source_known,
  CASE WHEN EXISTS (SELECT 1 FROM source_authorization sa
                    WHERE sa.source_id = c.source_id
                      AND sa.auth_id = c.source_authorization_id
                      AND sa.status='granted' AND sa.review_status_text='approved'
                      AND sa.revoked_at IS NULL
                      AND (sa.valid_from IS NULL OR sa.valid_from <= date('now'))
                      AND (sa.valid_to IS NULL OR sa.valid_to >= date('now'))
                      AND sa.scope_text='allowed' AND sa.pending_text=0)
       THEN 1 ELSE 0 END AS rights_confirmed_text,
  CASE WHEN c.record_id IN (SELECT record_id FROM usable_text_corpus) THEN 1 ELSE 0 END AS in_usable_text
FROM corpus_record c;

CREATE VIEW grade_stats AS
SELECT authenticity_grade, COUNT(*) AS records,
       COUNT(DISTINCT point_id) AS points,
       SUM(is_homograph) AS homographs, SUM(is_polysemous) AS polysemous
FROM corpus_record WHERE withdrawn = 0
GROUP BY authenticity_grade;

CREATE VIEW point_coverage AS
SELECT p.point_id, p.point_name, p.survey_status,
  (SELECT COUNT(*) FROM candidate_corpus c WHERE c.point_id = p.point_id) AS candidate_records,
  (SELECT COUNT(*) FROM archived_corpus c WHERE c.point_id = p.point_id) AS archived_records,
  (SELECT COUNT(*) FROM usable_text_corpus c WHERE c.point_id = p.point_id
     AND c.authenticity_grade IN ('A','B')) AS real_records,
  (SELECT COUNT(*) FROM verified_corpus c WHERE c.point_id = p.point_id) AS verified_records,
  (SELECT COUNT(*) FROM usable_audio a JOIN corpus_record c ON c.record_id = a.record_id
     WHERE c.point_id = p.point_id) AS audio_records,
  (SELECT COUNT(*) FROM usable_commercial_corpus c WHERE c.point_id = p.point_id) AS commercial_records,
  (SELECT COUNT(*) FROM usable_training_corpus c WHERE c.point_id = p.point_id) AS training_records,
  (SELECT COUNT(*) FROM usable_export_corpus c WHERE c.point_id = p.point_id) AS export_records
FROM dialect_point p;

CREATE VIEW coverage_summary AS
SELECT
  (SELECT COUNT(*) FROM dialect_point) AS total_points,
  (SELECT COUNT(DISTINCT point_id) FROM candidate_corpus WHERE point_id IS NOT NULL) AS candidate_points,
  (SELECT COUNT(DISTINCT point_id) FROM archived_corpus WHERE point_id IS NOT NULL) AS archived_points,
  (SELECT COUNT(DISTINCT point_id) FROM usable_text_corpus
     WHERE authenticity_grade IN ('A','B') AND point_id IS NOT NULL) AS real_corpus_points_AB,
  (SELECT COUNT(DISTINCT point_id) FROM verified_corpus WHERE point_id IS NOT NULL) AS locally_verified_points_A,
  (SELECT COUNT(DISTINCT c.point_id) FROM usable_audio a
     JOIN corpus_record c ON c.record_id = a.record_id WHERE c.point_id IS NOT NULL) AS audio_points,
  (SELECT COUNT(DISTINCT point_id) FROM usable_text_corpus
     WHERE authenticity_grade = 'C' AND point_id IS NOT NULL) AS unverified_authorized_points_C,
  (SELECT COUNT(DISTINCT point_id) FROM usable_commercial_corpus WHERE point_id IS NOT NULL) AS commercial_points,
  (SELECT COUNT(DISTINCT point_id) FROM usable_training_corpus WHERE point_id IS NOT NULL) AS training_points,
  (SELECT COUNT(DISTINCT point_id) FROM usable_export_corpus WHERE point_id IS NOT NULL) AS export_points;

CREATE VIEW tombstone_violations AS
SELECT 'corpus_record' AS entity_type, c.record_id AS entity_id FROM corpus_record c
  JOIN data_deletion_log t ON t.entity_type='corpus_record' AND t.entity_id=c.record_id
  WHERE c.withdrawn = 0
UNION ALL
SELECT 'audio_file', a.audio_id FROM audio_file a
  JOIN data_deletion_log t ON t.entity_type='audio_file' AND t.entity_id=a.audio_id
  WHERE a.withdrawn = 0 OR a.deletion_status = 'active'
UNION ALL
SELECT 'consent_record', k.consent_id FROM consent_record k
  JOIN data_deletion_log t ON t.entity_type='consent_record' AND t.entity_id=k.consent_id
  WHERE k.withdrawn_at IS NULL
UNION ALL
SELECT 'data_source', ds.source_id FROM data_source ds
  JOIN data_deletion_log t ON t.entity_type='data_source' AND t.entity_id=ds.source_id
  WHERE ds.revoked_at IS NULL
UNION ALL
SELECT 'source_authorization', sa.auth_id FROM source_authorization sa
  JOIN data_deletion_log t ON t.entity_type='source_authorization' AND t.entity_id=sa.auth_id
  WHERE sa.status = 'granted'
UNION ALL
SELECT 'speaker', sp.speaker_id FROM speaker sp
  JOIN data_deletion_log t ON t.entity_type='speaker' AND t.entity_id=sp.speaker_id
  WHERE EXISTS (SELECT 1 FROM consent_record k WHERE k.speaker_id=sp.speaker_id AND k.withdrawn_at IS NULL)
     OR EXISTS (SELECT 1 FROM corpus_record c WHERE c.speaker_id=sp.speaker_id AND c.withdrawn=0)
     OR EXISTS (SELECT 1 FROM audio_file a WHERE a.speaker_id=sp.speaker_id
                AND (a.withdrawn=0 OR a.deletion_status='active'));

-- ===== 审计防篡改 =====
CREATE TRIGGER trg_audit_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END;
CREATE TRIGGER trg_audit_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END;
CREATE TRIGGER trg_audit_no_direct_insert BEFORE INSERT ON audit_log
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0) <> 1
BEGIN SELECT RAISE(ABORT,'audit_log written only by triggers'); END;
CREATE TRIGGER trg_vlog_no_update BEFORE UPDATE ON record_version_log
BEGIN SELECT RAISE(ABORT,'record_version_log is append-only'); END;
CREATE TRIGGER trg_vlog_no_delete BEFORE DELETE ON record_version_log
BEGIN SELECT RAISE(ABORT,'record_version_log is append-only'); END;
CREATE TRIGGER trg_vlog_no_direct_insert BEFORE INSERT ON record_version_log
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0) <> 1
BEGIN SELECT RAISE(ABORT,'record_version_log written only by triggers'); END;
CREATE TRIGGER trg_corpus_no_delete BEFORE DELETE ON corpus_record
BEGIN SELECT RAISE(ABORT,'corpus_record physical delete forbidden; withdraw + tombstone'); END;
CREATE TRIGGER trg_audio_no_delete BEFORE DELETE ON audio_file
BEGIN SELECT RAISE(ABORT,'audio_file physical delete forbidden; withdraw + tombstone'); END;
CREATE TRIGGER trg_consent_no_delete BEFORE DELETE ON consent_record
BEGIN SELECT RAISE(ABORT,'consent_record delete forbidden'); END;
CREATE TRIGGER trg_speaker_no_delete BEFORE DELETE ON speaker
BEGIN SELECT RAISE(ABORT,'speaker delete forbidden; tombstone'); END;
CREATE TRIGGER trg_source_no_delete BEFORE DELETE ON data_source
BEGIN SELECT RAISE(ABORT,'data_source delete forbidden; revoke'); END;
CREATE TRIGGER trg_source_auth_no_delete BEFORE DELETE ON source_authorization
BEGIN SELECT RAISE(ABORT,'source_authorization delete forbidden; revoke'); END;
CREATE TRIGGER trg_verification_no_delete BEFORE DELETE ON verification_record
BEGIN SELECT RAISE(ABORT,'verification_record delete forbidden'); END;
CREATE TRIGGER trg_tombstone_no_delete BEFORE DELETE ON data_deletion_log
BEGIN SELECT RAISE(ABORT,'data_deletion_log (tombstone) delete forbidden'); END;
CREATE TRIGGER trg_review_queue_no_delete BEFORE DELETE ON authorization_review_queue
BEGIN SELECT RAISE(ABORT,'authorization_review_queue delete forbidden'); END;

-- ===== 来源授权 =====
CREATE TRIGGER trg_source_auth_actor_insert BEFORE INSERT ON source_authorization
WHEN COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'') = ''
  OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'') = ''
BEGIN SELECT RAISE(ABORT,'source_authorization requires session actor and basis'); END;
CREATE TRIGGER trg_source_auth_actor_update BEFORE UPDATE ON source_authorization
WHEN COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'') = ''
  OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'') = ''
BEGIN SELECT RAISE(ABORT,'source_authorization change requires session actor and basis'); END;
CREATE TRIGGER trg_source_auth_transition BEFORE UPDATE ON source_authorization
WHEN NEW.auth_id <> OLD.auth_id OR NEW.source_id <> OLD.source_id
  OR (OLD.status = 'revoked' AND NEW.status <> 'revoked')
  OR (OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS NULL)
  OR (OLD.status = 'expired' AND NEW.status = 'granted')
BEGIN SELECT RAISE(ABORT,'source_authorization identity/revocation is terminal'); END;
CREATE TRIGGER trg_source_auth_audit_insert AFTER INSERT ON source_authorization
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('source_authorization',NEW.auth_id,'create',
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('source_id',NEW.source_id,'license_name',NEW.license_name,'license_text_ref',NEW.license_text_ref,'proof_ref',NEW.proof_ref,'granted_by',NEW.granted_by,'supersedes_auth_id',NEW.supersedes_auth_id,
      'scope_text',NEW.scope_text,'scope_audio',NEW.scope_audio,'scope_commercial',NEW.scope_commercial,
      'scope_ai_training',NEW.scope_ai_training,'scope_redistribution',NEW.scope_redistribution,
      'status',NEW.status,'review_status',NEW.review_status,'valid_from',NEW.valid_from,'valid_to',NEW.valid_to));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_source_auth_audit_update AFTER UPDATE ON source_authorization
WHEN NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref
  OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by
  OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id
  OR NEW.scope_text<>OLD.scope_text OR NEW.scope_audio<>OLD.scope_audio
  OR NEW.scope_commercial<>OLD.scope_commercial OR NEW.scope_ai_training<>OLD.scope_ai_training
  OR NEW.scope_redistribution<>OLD.scope_redistribution
  OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to
  OR NEW.revoked_at IS NOT OLD.revoked_at
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('source_authorization',NEW.auth_id,
    CASE WHEN NEW.status='revoked' AND OLD.status<>'revoked' THEN 'revoke' ELSE 'update' END,
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('license_name',OLD.license_name,'license_text_ref',OLD.license_text_ref,'proof_ref',OLD.proof_ref,'granted_by',OLD.granted_by,'supersedes_auth_id',OLD.supersedes_auth_id,'scope_text',OLD.scope_text,
      'scope_audio',OLD.scope_audio,'scope_commercial',OLD.scope_commercial,
      'scope_ai_training',OLD.scope_ai_training,'scope_redistribution',OLD.scope_redistribution,
      'status',OLD.status,'review_status',OLD.review_status,'valid_from',OLD.valid_from,'valid_to',OLD.valid_to),
    json_object('license_name',NEW.license_name,'license_text_ref',NEW.license_text_ref,'proof_ref',NEW.proof_ref,'granted_by',NEW.granted_by,'supersedes_auth_id',NEW.supersedes_auth_id,'scope_text',NEW.scope_text,
      'scope_audio',NEW.scope_audio,'scope_commercial',NEW.scope_commercial,
      'scope_ai_training',NEW.scope_ai_training,'scope_redistribution',NEW.scope_redistribution,
      'status',NEW.status,'review_status',NEW.review_status,'valid_from',NEW.valid_from,'valid_to',NEW.valid_to));
  UPDATE session_context SET scratch_cycle='RC-'||lower(hex(randomblob(8))) WHERE id=1;
  UPDATE source_authorization SET
    pending_text=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_text<>OLD.scope_text) THEN 1 ELSE pending_text END,
    pending_cycle_text=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_text<>OLD.scope_text) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_text END,
    review_status_text=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_text<>OLD.scope_text) THEN 'pending_review' ELSE review_status_text END,
    pending_audio=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_audio<>OLD.scope_audio) THEN 1 ELSE pending_audio END,
    pending_cycle_audio=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_audio<>OLD.scope_audio) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_audio END,
    review_status_audio=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_audio<>OLD.scope_audio) THEN 'pending_review' ELSE review_status_audio END,
    pending_commercial=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_commercial<>OLD.scope_commercial) THEN 1 ELSE pending_commercial END,
    pending_cycle_commercial=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_commercial<>OLD.scope_commercial) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_commercial END,
    review_status_commercial=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_commercial<>OLD.scope_commercial) THEN 'pending_review' ELSE review_status_commercial END,
    pending_ai_training=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_ai_training<>OLD.scope_ai_training) THEN 1 ELSE pending_ai_training END,
    pending_cycle_ai_training=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_ai_training<>OLD.scope_ai_training) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_ai_training END,
    review_status_ai_training=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_ai_training<>OLD.scope_ai_training) THEN 'pending_review' ELSE review_status_ai_training END,
    pending_redistribution=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_redistribution<>OLD.scope_redistribution) THEN 1 ELSE pending_redistribution END,
    pending_cycle_redistribution=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_redistribution<>OLD.scope_redistribution) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_redistribution END,
    review_status_redistribution=CASE WHEN ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR NEW.scope_redistribution<>OLD.scope_redistribution) THEN 'pending_review' ELSE review_status_redistribution END,
    pending_cycle=(SELECT scratch_cycle FROM session_context WHERE id=1),
    review_status='pending_review'
   WHERE auth_id=NEW.auth_id;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NEW.auth_id,
         'source authorization rights changed; purpose exits usable set until per-purpose re-review approval',
         'text',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.scope_text<>OLD.scope_text;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NEW.auth_id,
         'source authorization rights changed; purpose exits usable set until per-purpose re-review approval',
         'audio',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.scope_audio<>OLD.scope_audio;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NEW.auth_id,
         'source authorization rights changed; purpose exits usable set until per-purpose re-review approval',
         'commercial',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.scope_commercial<>OLD.scope_commercial;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NEW.auth_id,
         'source authorization rights changed; purpose exits usable set until per-purpose re-review approval',
         'ai_training',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.scope_ai_training<>OLD.scope_ai_training;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NEW.auth_id,
         'source authorization rights changed; purpose exits usable set until per-purpose re-review approval',
         'redistribution',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.scope_redistribution<>OLD.scope_redistribution;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_source_auth_review AFTER UPDATE OF review_status ON source_authorization
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND NEW.review_status <> OLD.review_status
 AND NEW.scope_text=OLD.scope_text AND NEW.scope_audio=OLD.scope_audio
 AND NEW.scope_commercial=OLD.scope_commercial AND NEW.scope_ai_training=OLD.scope_ai_training
 AND NEW.scope_redistribution=OLD.scope_redistribution AND NEW.status=OLD.status
 AND NEW.license_name=OLD.license_name AND NEW.license_text_ref IS OLD.license_text_ref
 AND NEW.proof_ref=OLD.proof_ref AND NEW.granted_by IS OLD.granted_by
 AND NEW.supersedes_auth_id IS OLD.supersedes_auth_id
 AND NEW.valid_from IS OLD.valid_from AND NEW.valid_to IS OLD.valid_to
 AND NEW.revoked_at IS OLD.revoked_at
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('source_authorization',NEW.auth_id,'review_'||NEW.review_status,
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('review_status',OLD.review_status),json_object('review_status',NEW.review_status));
  -- 手动汇总状态变更同步逐用途状态; approved 仅在无 pending 时允许(见 guard),
  -- 有 pending 用途的批准只能走逐用途凭证, 汇总 approved 不能替代凭证。
  UPDATE source_authorization SET review_status_text=NEW.review_status,review_status_audio=NEW.review_status,review_status_commercial=NEW.review_status,review_status_ai_training=NEW.review_status,review_status_redistribution=NEW.review_status
   WHERE auth_id=NEW.auth_id;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
  UPDATE authorization_review_queue
     SET status='rejected',
         resolved_by=(SELECT actor FROM session_context WHERE id=1),
         resolved_at=date('now'),
         resolution_basis=(SELECT basis FROM session_context WHERE id=1)
   WHERE NEW.review_status='rejected' AND auth_id=NEW.auth_id AND status IN ('pending','in_review');
END;
CREATE TRIGGER trg_source_actor_update BEFORE UPDATE ON data_source
WHEN (NEW.license IS NOT OLD.license OR NEW.commercial_use<>OLD.commercial_use
   OR NEW.redistribution<>OLD.redistribution OR NEW.rights_status<>OLD.rights_status
   OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at
   OR NEW.authorization_proof IS NOT OLD.authorization_proof)
 AND (COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
   OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='')
BEGIN SELECT RAISE(ABORT,'data_source rights change requires session actor and basis'); END;
CREATE TRIGGER trg_source_revoke_terminal BEFORE UPDATE ON data_source
WHEN NEW.source_id<>OLD.source_id
  OR (OLD.revoked_at IS NOT NULL AND NEW.revoked_at IS NULL)
  OR (OLD.rights_status='revoked' AND NEW.rights_status<>'revoked')
BEGIN SELECT RAISE(ABORT,'data_source revocation is terminal'); END;
CREATE TRIGGER trg_source_audit_update AFTER UPDATE ON data_source
WHEN NEW.license IS NOT OLD.license OR NEW.commercial_use<>OLD.commercial_use
  OR NEW.redistribution<>OLD.redistribution OR NEW.rights_status<>OLD.rights_status
  OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at
  OR NEW.authorization_proof IS NOT OLD.authorization_proof
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('data_source',NEW.source_id,
    CASE WHEN NEW.revoked_at IS NOT NULL AND OLD.revoked_at IS NULL THEN 'revoke' ELSE 'rights_update' END,
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('license',OLD.license,'commercial_use',OLD.commercial_use,'redistribution',OLD.redistribution,
      'rights_status',OLD.rights_status,'revoked_at',OLD.revoked_at,'expires_at',OLD.expires_at,'authorization_proof',OLD.authorization_proof),
    json_object('license',NEW.license,'commercial_use',NEW.commercial_use,'redistribution',NEW.redistribution,
      'rights_status',NEW.rights_status,'revoked_at',NEW.revoked_at,'expires_at',NEW.expires_at,'authorization_proof',NEW.authorization_proof));
  UPDATE session_context SET scratch_cycle='RC-'||lower(hex(randomblob(8))) WHERE id=1;
  UPDATE data_source SET
    pending_text=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 1 ELSE pending_text END,
    pending_cycle_text=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_text END,
    review_status_text=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 'pending_review' ELSE review_status_text END,
    pending_audio=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 1 ELSE pending_audio END,
    pending_cycle_audio=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_audio END,
    review_status_audio=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 'pending_review' ELSE review_status_audio END,
    pending_commercial=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.commercial_use<>OLD.commercial_use) THEN 1 ELSE pending_commercial END,
    pending_cycle_commercial=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.commercial_use<>OLD.commercial_use) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_commercial END,
    review_status_commercial=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.commercial_use<>OLD.commercial_use) THEN 'pending_review' ELSE review_status_commercial END,
    pending_ai_training=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 1 ELSE pending_ai_training END,
    pending_cycle_ai_training=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_ai_training END,
    review_status_ai_training=CASE WHEN (NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) THEN 'pending_review' ELSE review_status_ai_training END,
    pending_redistribution=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.redistribution<>OLD.redistribution) THEN 1 ELSE pending_redistribution END,
    pending_cycle_redistribution=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.redistribution<>OLD.redistribution) THEN (SELECT scratch_cycle FROM session_context WHERE id=1) ELSE pending_cycle_redistribution END,
    review_status_redistribution=CASE WHEN ((NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR NEW.redistribution<>OLD.redistribution) THEN 'pending_review' ELSE review_status_redistribution END,
    pending_cycle=(SELECT scratch_cycle FROM session_context WHERE id=1),
    review_status='pending_review'
   WHERE source_id=NEW.source_id;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NULL,
         'data_source rights changed; purpose exits usable set until per-purpose re-review approval',
         'text',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NULL,
         'data_source rights changed; purpose exits usable set until per-purpose re-review approval',
         'audio',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NULL,
         'data_source rights changed; purpose exits usable set until per-purpose re-review approval',
         'commercial',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof OR NEW.commercial_use<>OLD.commercial_use;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NULL,
         'data_source rights changed; purpose exits usable set until per-purpose re-review approval',
         'ai_training',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof;
  INSERT INTO authorization_review_queue(review_id,source_id,auth_id,reason,affected_scopes,cycle_id)
  SELECT 'RQ-'||lower(hex(randomblob(8))),NEW.source_id,NULL,
         'data_source rights changed; purpose exits usable set until per-purpose re-review approval',
         'redistribution',(SELECT scratch_cycle FROM session_context WHERE id=1)
   WHERE NEW.license IS NOT OLD.license OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof OR NEW.redistribution<>OLD.redistribution;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;

-- 单用途凭证与 pending 解除强制绑定 (fix5):
-- 清某用途 pending 必须同时满足: session actor+basis; 本次更新不含权利/
-- review/周期变更(独立步骤, 且 session basis 须不同于凭证依据);
-- 该用途 review_status_<purpose>='approved'; 当前逐用途周期该用途最新
-- 队列行已 resolved 且绑定同周期同用途 review_approval 凭证, 结案人/
-- 时间/依据与凭证完全一致。旧周期凭证、旧 review_status approved、
-- 仅 actor/basis 均不能清。
CREATE TRIGGER trg_source_pending_clear_guard BEFORE UPDATE ON data_source
WHEN (OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0) OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0) OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0) OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)
BEGIN
  SELECT RAISE(ABORT,'clearing rights pending requires session actor and basis')
   WHERE COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
      OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='';
  SELECT RAISE(ABORT,'pending clear must be separate from rights/review/cycle change')
   WHERE (NEW.license IS NOT OLD.license OR NEW.commercial_use<>OLD.commercial_use OR NEW.redistribution<>OLD.redistribution OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof)
      OR NEW.review_status<>OLD.review_status
      OR NEW.pending_cycle IS NOT OLD.pending_cycle
      OR NEW.pending_cycle_text IS NOT OLD.pending_cycle_text OR NEW.review_status_text<>OLD.review_status_text OR NEW.pending_cycle_audio IS NOT OLD.pending_cycle_audio OR NEW.review_status_audio<>OLD.review_status_audio OR NEW.pending_cycle_commercial IS NOT OLD.pending_cycle_commercial OR NEW.review_status_commercial<>OLD.review_status_commercial OR NEW.pending_cycle_ai_training IS NOT OLD.pending_cycle_ai_training OR NEW.review_status_ai_training<>OLD.review_status_ai_training OR NEW.pending_cycle_redistribution IS NOT OLD.pending_cycle_redistribution OR NEW.review_status_redistribution<>OLD.review_status_redistribution;
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (text)')
   WHERE OLD.pending_text=1 AND NEW.pending_text=0 AND NOT (
     OLD.review_status_text='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.source_id=OLD.source_id AND q.auth_id IS NULL AND q.affected_scopes='text' AND q.cycle_id IS OLD.pending_cycle_text
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='data_source' AND a.auth_id IS NULL AND a.entity_id=OLD.source_id AND a.source_id=OLD.source_id AND a.purpose='text' AND a.cycle_id IS OLD.pending_cycle_text
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.source_id=OLD.source_id AND q2.auth_id IS NULL AND q2.affected_scopes='text'
                        AND q2.cycle_id IS OLD.pending_cycle_text)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (audio)')
   WHERE OLD.pending_audio=1 AND NEW.pending_audio=0 AND NOT (
     OLD.review_status_audio='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.source_id=OLD.source_id AND q.auth_id IS NULL AND q.affected_scopes='audio' AND q.cycle_id IS OLD.pending_cycle_audio
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='data_source' AND a.auth_id IS NULL AND a.entity_id=OLD.source_id AND a.source_id=OLD.source_id AND a.purpose='audio' AND a.cycle_id IS OLD.pending_cycle_audio
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.source_id=OLD.source_id AND q2.auth_id IS NULL AND q2.affected_scopes='audio'
                        AND q2.cycle_id IS OLD.pending_cycle_audio)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (commercial)')
   WHERE OLD.pending_commercial=1 AND NEW.pending_commercial=0 AND NOT (
     OLD.review_status_commercial='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.source_id=OLD.source_id AND q.auth_id IS NULL AND q.affected_scopes='commercial' AND q.cycle_id IS OLD.pending_cycle_commercial
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='data_source' AND a.auth_id IS NULL AND a.entity_id=OLD.source_id AND a.source_id=OLD.source_id AND a.purpose='commercial' AND a.cycle_id IS OLD.pending_cycle_commercial
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.source_id=OLD.source_id AND q2.auth_id IS NULL AND q2.affected_scopes='commercial'
                        AND q2.cycle_id IS OLD.pending_cycle_commercial)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (ai_training)')
   WHERE OLD.pending_ai_training=1 AND NEW.pending_ai_training=0 AND NOT (
     OLD.review_status_ai_training='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.source_id=OLD.source_id AND q.auth_id IS NULL AND q.affected_scopes='ai_training' AND q.cycle_id IS OLD.pending_cycle_ai_training
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='data_source' AND a.auth_id IS NULL AND a.entity_id=OLD.source_id AND a.source_id=OLD.source_id AND a.purpose='ai_training' AND a.cycle_id IS OLD.pending_cycle_ai_training
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.source_id=OLD.source_id AND q2.auth_id IS NULL AND q2.affected_scopes='ai_training'
                        AND q2.cycle_id IS OLD.pending_cycle_ai_training)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (redistribution)')
   WHERE OLD.pending_redistribution=1 AND NEW.pending_redistribution=0 AND NOT (
     OLD.review_status_redistribution='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.source_id=OLD.source_id AND q.auth_id IS NULL AND q.affected_scopes='redistribution' AND q.cycle_id IS OLD.pending_cycle_redistribution
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='data_source' AND a.auth_id IS NULL AND a.entity_id=OLD.source_id AND a.source_id=OLD.source_id AND a.purpose='redistribution' AND a.cycle_id IS OLD.pending_cycle_redistribution
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.source_id=OLD.source_id AND q2.auth_id IS NULL AND q2.affected_scopes='redistribution'
                        AND q2.cycle_id IS OLD.pending_cycle_redistribution)));
END;
CREATE TRIGGER trg_source_auth_pending_clear_guard BEFORE UPDATE ON source_authorization
WHEN (OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0) OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0) OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0) OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)
BEGIN
  SELECT RAISE(ABORT,'clearing rights pending requires session actor and basis')
   WHERE COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
      OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='';
  SELECT RAISE(ABORT,'pending clear must be separate from rights/review/cycle change')
   WHERE (NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.scope_text<>OLD.scope_text OR NEW.scope_audio<>OLD.scope_audio OR NEW.scope_commercial<>OLD.scope_commercial OR NEW.scope_ai_training<>OLD.scope_ai_training OR NEW.scope_redistribution<>OLD.scope_redistribution OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at)
      OR NEW.review_status<>OLD.review_status
      OR NEW.pending_cycle IS NOT OLD.pending_cycle
      OR NEW.pending_cycle_text IS NOT OLD.pending_cycle_text OR NEW.review_status_text<>OLD.review_status_text OR NEW.pending_cycle_audio IS NOT OLD.pending_cycle_audio OR NEW.review_status_audio<>OLD.review_status_audio OR NEW.pending_cycle_commercial IS NOT OLD.pending_cycle_commercial OR NEW.review_status_commercial<>OLD.review_status_commercial OR NEW.pending_cycle_ai_training IS NOT OLD.pending_cycle_ai_training OR NEW.review_status_ai_training<>OLD.review_status_ai_training OR NEW.pending_cycle_redistribution IS NOT OLD.pending_cycle_redistribution OR NEW.review_status_redistribution<>OLD.review_status_redistribution;
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (text)')
   WHERE OLD.pending_text=1 AND NEW.pending_text=0 AND NOT (
     OLD.review_status_text='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.auth_id=OLD.auth_id AND q.affected_scopes='text' AND q.cycle_id IS OLD.pending_cycle_text
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='source_authorization' AND a.auth_id=OLD.auth_id AND a.entity_id=OLD.auth_id AND a.purpose='text' AND a.cycle_id IS OLD.pending_cycle_text
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.auth_id=OLD.auth_id AND q2.affected_scopes='text'
                        AND q2.cycle_id IS OLD.pending_cycle_text)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (audio)')
   WHERE OLD.pending_audio=1 AND NEW.pending_audio=0 AND NOT (
     OLD.review_status_audio='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.auth_id=OLD.auth_id AND q.affected_scopes='audio' AND q.cycle_id IS OLD.pending_cycle_audio
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='source_authorization' AND a.auth_id=OLD.auth_id AND a.entity_id=OLD.auth_id AND a.purpose='audio' AND a.cycle_id IS OLD.pending_cycle_audio
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.auth_id=OLD.auth_id AND q2.affected_scopes='audio'
                        AND q2.cycle_id IS OLD.pending_cycle_audio)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (commercial)')
   WHERE OLD.pending_commercial=1 AND NEW.pending_commercial=0 AND NOT (
     OLD.review_status_commercial='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.auth_id=OLD.auth_id AND q.affected_scopes='commercial' AND q.cycle_id IS OLD.pending_cycle_commercial
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='source_authorization' AND a.auth_id=OLD.auth_id AND a.entity_id=OLD.auth_id AND a.purpose='commercial' AND a.cycle_id IS OLD.pending_cycle_commercial
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.auth_id=OLD.auth_id AND q2.affected_scopes='commercial'
                        AND q2.cycle_id IS OLD.pending_cycle_commercial)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (ai_training)')
   WHERE OLD.pending_ai_training=1 AND NEW.pending_ai_training=0 AND NOT (
     OLD.review_status_ai_training='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.auth_id=OLD.auth_id AND q.affected_scopes='ai_training' AND q.cycle_id IS OLD.pending_cycle_ai_training
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='source_authorization' AND a.auth_id=OLD.auth_id AND a.entity_id=OLD.auth_id AND a.purpose='ai_training' AND a.cycle_id IS OLD.pending_cycle_ai_training
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.auth_id=OLD.auth_id AND q2.affected_scopes='ai_training'
                        AND q2.cycle_id IS OLD.pending_cycle_ai_training)));
  SELECT RAISE(ABORT,'pending clear requires current-cycle per-purpose approval credential + resolved queue (redistribution)')
   WHERE OLD.pending_redistribution=1 AND NEW.pending_redistribution=0 AND NOT (
     OLD.review_status_redistribution='approved'
     AND EXISTS (SELECT 1 FROM authorization_review_queue q
       JOIN review_approval a ON a.queue_id=q.review_id
       WHERE q.auth_id=OLD.auth_id AND q.affected_scopes='redistribution' AND q.cycle_id IS OLD.pending_cycle_redistribution
         AND q.status='resolved'
         AND COALESCE(TRIM(q.resolved_by),'')<>'' AND q.resolved_at IS NOT NULL
         AND COALESCE(TRIM(q.resolution_basis),'')<>''
         AND a.entity_type='source_authorization' AND a.auth_id=OLD.auth_id AND a.entity_id=OLD.auth_id AND a.purpose='redistribution' AND a.cycle_id IS OLD.pending_cycle_redistribution
         AND a.decision='approved'
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND a.approved_at IS NOT NULL
         AND COALESCE(TRIM(a.basis),'')<>''
         AND q.resolved_by=a.approved_by AND q.resolved_at=a.approved_at
         AND q.resolution_basis=a.basis
         AND (SELECT basis FROM session_context WHERE id=1) <> a.basis
         AND q.rowid=(SELECT MAX(q2.rowid) FROM authorization_review_queue q2
                      WHERE q2.auth_id=OLD.auth_id AND q2.affected_scopes='redistribution'
                        AND q2.cycle_id IS OLD.pending_cycle_redistribution)));
END;
CREATE TRIGGER trg_source_pending_set_guard BEFORE UPDATE ON data_source
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND (((OLD.pending_text=0 AND NEW.pending_text=1) OR (OLD.pending_audio=0 AND NEW.pending_audio=1) OR (OLD.pending_commercial=0 AND NEW.pending_commercial=1) OR (OLD.pending_ai_training=0 AND NEW.pending_ai_training=1) OR (OLD.pending_redistribution=0 AND NEW.pending_redistribution=1) OR NEW.pending_cycle_text IS NOT OLD.pending_cycle_text OR NEW.pending_cycle_audio IS NOT OLD.pending_cycle_audio OR NEW.pending_cycle_commercial IS NOT OLD.pending_cycle_commercial OR NEW.pending_cycle_ai_training IS NOT OLD.pending_cycle_ai_training OR NEW.pending_cycle_redistribution IS NOT OLD.pending_cycle_redistribution OR NEW.review_status_text<>OLD.review_status_text OR NEW.review_status_audio<>OLD.review_status_audio OR NEW.review_status_commercial<>OLD.review_status_commercial OR NEW.review_status_ai_training<>OLD.review_status_ai_training OR NEW.review_status_redistribution<>OLD.review_status_redistribution) OR NEW.pending_cycle IS NOT OLD.pending_cycle)
BEGIN SELECT RAISE(ABORT,'pending flags/per-purpose cycle/status only set by rights-change or approval-credential trigger'); END;
CREATE TRIGGER trg_source_auth_pending_set_guard BEFORE UPDATE ON source_authorization
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND (((OLD.pending_text=0 AND NEW.pending_text=1) OR (OLD.pending_audio=0 AND NEW.pending_audio=1) OR (OLD.pending_commercial=0 AND NEW.pending_commercial=1) OR (OLD.pending_ai_training=0 AND NEW.pending_ai_training=1) OR (OLD.pending_redistribution=0 AND NEW.pending_redistribution=1) OR NEW.pending_cycle_text IS NOT OLD.pending_cycle_text OR NEW.pending_cycle_audio IS NOT OLD.pending_cycle_audio OR NEW.pending_cycle_commercial IS NOT OLD.pending_cycle_commercial OR NEW.pending_cycle_ai_training IS NOT OLD.pending_cycle_ai_training OR NEW.pending_cycle_redistribution IS NOT OLD.pending_cycle_redistribution OR NEW.review_status_text<>OLD.review_status_text OR NEW.review_status_audio<>OLD.review_status_audio OR NEW.review_status_commercial<>OLD.review_status_commercial OR NEW.review_status_ai_training<>OLD.review_status_ai_training OR NEW.review_status_redistribution<>OLD.review_status_redistribution) OR NEW.pending_cycle IS NOT OLD.pending_cycle)
BEGIN SELECT RAISE(ABORT,'pending flags/per-purpose cycle/status only set by rights-change or approval-credential trigger'); END;
-- review_status 变更不得与权利变更或 pending 解除同批
CREATE TRIGGER trg_source_review_batch_guard BEFORE UPDATE ON data_source
WHEN NEW.review_status<>OLD.review_status AND ((NEW.license IS NOT OLD.license OR NEW.commercial_use<>OLD.commercial_use OR NEW.redistribution<>OLD.redistribution OR NEW.rights_status<>OLD.rights_status OR NEW.revoked_at IS NOT OLD.revoked_at OR NEW.expires_at IS NOT OLD.expires_at OR NEW.authorization_proof IS NOT OLD.authorization_proof) OR ((OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0) OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0) OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0) OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)))
BEGIN SELECT RAISE(ABORT,'review_status change must be separate from rights change and pending clear'); END;
CREATE TRIGGER trg_source_auth_review_batch_guard BEFORE UPDATE ON source_authorization
WHEN NEW.review_status<>OLD.review_status AND ((NEW.license_name<>OLD.license_name OR NEW.license_text_ref IS NOT OLD.license_text_ref OR NEW.proof_ref<>OLD.proof_ref OR NEW.granted_by IS NOT OLD.granted_by OR NEW.supersedes_auth_id IS NOT OLD.supersedes_auth_id OR NEW.scope_text<>OLD.scope_text OR NEW.scope_audio<>OLD.scope_audio OR NEW.scope_commercial<>OLD.scope_commercial OR NEW.scope_ai_training<>OLD.scope_ai_training OR NEW.scope_redistribution<>OLD.scope_redistribution OR NEW.status<>OLD.status OR NEW.valid_from IS NOT OLD.valid_from OR NEW.valid_to IS NOT OLD.valid_to OR NEW.revoked_at IS NOT OLD.revoked_at) OR ((OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0) OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0) OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0) OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)))
BEGIN SELECT RAISE(ABORT,'review_status change must be separate from rights change and pending clear'); END;
-- data_source 复审状态审计; rejected 时未结案队列行一并 rejected
CREATE TRIGGER trg_source_review AFTER UPDATE OF review_status ON data_source
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND NEW.review_status<>OLD.review_status
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('data_source',NEW.source_id,'review_'||NEW.review_status,
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('review_status',OLD.review_status),json_object('review_status',NEW.review_status));
  UPDATE data_source SET review_status_text=NEW.review_status,review_status_audio=NEW.review_status,review_status_commercial=NEW.review_status,review_status_ai_training=NEW.review_status,review_status_redistribution=NEW.review_status
   WHERE source_id=NEW.source_id;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
  UPDATE authorization_review_queue
     SET status='rejected',
         resolved_by=(SELECT actor FROM session_context WHERE id=1),
         resolved_at=date('now'),
         resolution_basis=(SELECT basis FROM session_context WHERE id=1)
   WHERE NEW.review_status='rejected' AND source_id=NEW.source_id AND auth_id IS NULL
     AND status IN ('pending','in_review');
END;
CREATE TRIGGER trg_source_pending_clear_audit AFTER UPDATE ON data_source
WHEN (OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0)
  OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0)
  OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0)
  OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('data_source',NEW.source_id,'rights_rereview_approved',
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('pending_text',OLD.pending_text,'pending_audio',OLD.pending_audio,
      'pending_commercial',OLD.pending_commercial,'pending_ai_training',OLD.pending_ai_training,
      'pending_redistribution',OLD.pending_redistribution),
    json_object('pending_text',NEW.pending_text,'pending_audio',NEW.pending_audio,
      'pending_commercial',NEW.pending_commercial,'pending_ai_training',NEW.pending_ai_training,
      'pending_redistribution',NEW.pending_redistribution));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_source_auth_pending_clear_audit AFTER UPDATE ON source_authorization
WHEN (OLD.pending_text=1 AND NEW.pending_text=0) OR (OLD.pending_audio=1 AND NEW.pending_audio=0)
  OR (OLD.pending_commercial=1 AND NEW.pending_commercial=0)
  OR (OLD.pending_ai_training=1 AND NEW.pending_ai_training=0)
  OR (OLD.pending_redistribution=1 AND NEW.pending_redistribution=0)
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('source_authorization',NEW.auth_id,'rights_rereview_approved',
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('pending_text',OLD.pending_text,'pending_audio',OLD.pending_audio,
      'pending_commercial',OLD.pending_commercial,'pending_ai_training',OLD.pending_ai_training,
      'pending_redistribution',OLD.pending_redistribution),
    json_object('pending_text',NEW.pending_text,'pending_audio',NEW.pending_audio,
      'pending_commercial',NEW.pending_commercial,'pending_ai_training',NEW.pending_ai_training,
      'pending_redistribution',NEW.pending_redistribution));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;


-- 逐用途周期/状态防伪造: 插入时只能取默认值, 由触发器按汇总 review_status 同步;
-- 手动汇总 approved 在任一用途 pending 时被拒(批准只能走逐用途凭证)。
CREATE TRIGGER trg_source_insert_guard BEFORE INSERT ON data_source
WHEN NEW.pending_text<>0 OR NEW.pending_cycle_text IS NOT NULL OR NEW.review_status_text<>'pending_review' OR NEW.pending_audio<>0 OR NEW.pending_cycle_audio IS NOT NULL OR NEW.review_status_audio<>'pending_review' OR NEW.pending_commercial<>0 OR NEW.pending_cycle_commercial IS NOT NULL OR NEW.review_status_commercial<>'pending_review' OR NEW.pending_ai_training<>0 OR NEW.pending_cycle_ai_training IS NOT NULL OR NEW.review_status_ai_training<>'pending_review' OR NEW.pending_redistribution<>0 OR NEW.pending_cycle_redistribution IS NOT NULL OR NEW.review_status_redistribution<>'pending_review'
  OR NEW.pending_cycle IS NOT NULL
BEGIN SELECT RAISE(ABORT,'per-purpose pending/cycle/status cannot be forged on insert'); END;
CREATE TRIGGER trg_source_auth_insert_guard BEFORE INSERT ON source_authorization
WHEN NEW.pending_text<>0 OR NEW.pending_cycle_text IS NOT NULL OR NEW.review_status_text<>'pending_review' OR NEW.pending_audio<>0 OR NEW.pending_cycle_audio IS NOT NULL OR NEW.review_status_audio<>'pending_review' OR NEW.pending_commercial<>0 OR NEW.pending_cycle_commercial IS NOT NULL OR NEW.review_status_commercial<>'pending_review' OR NEW.pending_ai_training<>0 OR NEW.pending_cycle_ai_training IS NOT NULL OR NEW.review_status_ai_training<>'pending_review' OR NEW.pending_redistribution<>0 OR NEW.pending_cycle_redistribution IS NOT NULL OR NEW.review_status_redistribution<>'pending_review'
  OR NEW.pending_cycle IS NOT NULL
BEGIN SELECT RAISE(ABORT,'per-purpose pending/cycle/status cannot be forged on insert'); END;
CREATE TRIGGER trg_source_insert_sync AFTER INSERT ON data_source
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  UPDATE data_source SET review_status_text=NEW.review_status,review_status_audio=NEW.review_status,review_status_commercial=NEW.review_status,review_status_ai_training=NEW.review_status,review_status_redistribution=NEW.review_status WHERE source_id=NEW.source_id;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_source_auth_insert_sync AFTER INSERT ON source_authorization
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  UPDATE source_authorization SET review_status_text=NEW.review_status,review_status_audio=NEW.review_status,review_status_commercial=NEW.review_status,review_status_ai_training=NEW.review_status,review_status_redistribution=NEW.review_status WHERE auth_id=NEW.auth_id;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_source_global_approved_guard BEFORE UPDATE OF review_status ON data_source
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND NEW.review_status='approved' AND OLD.review_status<>'approved'
 AND (OLD.pending_text=1 OR OLD.pending_audio=1 OR OLD.pending_commercial=1 OR OLD.pending_ai_training=1 OR OLD.pending_redistribution=1)
BEGIN SELECT RAISE(ABORT,'global approved cannot approve pending purposes; per-purpose review_approval credential required'); END;
CREATE TRIGGER trg_source_auth_global_approved_guard BEFORE UPDATE OF review_status ON source_authorization
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND NEW.review_status='approved' AND OLD.review_status<>'approved'
 AND (OLD.pending_text=1 OR OLD.pending_audio=1 OR OLD.pending_commercial=1 OR OLD.pending_ai_training=1 OR OLD.pending_redistribution=1)
BEGIN SELECT RAISE(ABORT,'global approved cannot approve pending purposes; per-purpose review_approval credential required'); END;
CREATE TRIGGER trg_review_approval_no_update BEFORE UPDATE ON review_approval
BEGIN SELECT RAISE(ABORT,'review_approval is immutable'); END;
CREATE TRIGGER trg_review_approval_no_delete BEFORE DELETE ON review_approval
BEGIN SELECT RAISE(ABORT,'review_approval delete forbidden'); END;

-- ===== 同意五范围 =====
CREATE TRIGGER trg_consent_tombstoned BEFORE INSERT ON consent_record
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE (t.entity_type='consent_record' AND t.entity_id=NEW.consent_id)
                OR (t.entity_type='speaker' AND t.entity_id=NEW.speaker_id))
BEGIN SELECT RAISE(ABORT,'consent/speaker tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_speaker_tombstoned BEFORE INSERT ON speaker
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE t.entity_type='speaker' AND t.entity_id=NEW.speaker_id)
BEGIN SELECT RAISE(ABORT,'speaker_id tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_source_tombstoned BEFORE INSERT ON data_source
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE t.entity_type='data_source' AND t.entity_id=NEW.source_id)
BEGIN SELECT RAISE(ABORT,'source_id tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_source_auth_tombstoned BEFORE INSERT ON source_authorization
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE (t.entity_type='source_authorization' AND t.entity_id=NEW.auth_id)
                OR (t.entity_type='data_source' AND t.entity_id=NEW.source_id))
BEGIN SELECT RAISE(ABORT,'source authorization tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_consent_audit_insert AFTER INSERT ON consent_record
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('consent_record',NEW.consent_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('speaker_id',NEW.speaker_id,'scope_text',NEW.scope_text,'scope_audio',NEW.scope_audio,
      'scope_commercial',NEW.scope_commercial,'scope_ai_training',NEW.scope_ai_training,
      'scope_redistribution',NEW.scope_redistribution,'expires_at',NEW.expires_at));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_consent_transition BEFORE UPDATE ON consent_record
WHEN NEW.consent_id<>OLD.consent_id OR NEW.speaker_id<>OLD.speaker_id
  OR NEW.signed_at<>OLD.signed_at OR NEW.document_ref<>OLD.document_ref
  OR (OLD.withdrawn_at IS NOT NULL AND NEW.withdrawn_at IS NULL)
  OR (OLD.withdrawn_at IS NOT NULL AND (NEW.scope_text<>OLD.scope_text OR NEW.scope_audio<>OLD.scope_audio
      OR NEW.scope_commercial<>OLD.scope_commercial OR NEW.scope_ai_training<>OLD.scope_ai_training
      OR NEW.scope_redistribution<>OLD.scope_redistribution))
BEGIN SELECT RAISE(ABORT,'consent identity/withdrawal is terminal'); END;
CREATE TRIGGER trg_consent_withdraw_actor BEFORE UPDATE ON consent_record
WHEN OLD.withdrawn_at IS NULL AND NEW.withdrawn_at IS NOT NULL
 AND (COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
   OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='')
BEGIN SELECT RAISE(ABORT,'consent withdrawal requires session actor and basis'); END;
CREATE TRIGGER trg_consent_audit_update AFTER UPDATE ON consent_record
WHEN NEW.scope_text<>OLD.scope_text OR NEW.scope_audio<>OLD.scope_audio
  OR NEW.scope_commercial<>OLD.scope_commercial OR NEW.scope_ai_training<>OLD.scope_ai_training
  OR NEW.scope_redistribution<>OLD.scope_redistribution
  OR NEW.withdrawn_at IS NOT OLD.withdrawn_at OR NEW.expires_at IS NOT OLD.expires_at
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('consent_record',NEW.consent_id,
    CASE WHEN NEW.withdrawn_at IS NOT NULL AND OLD.withdrawn_at IS NULL THEN 'withdraw' ELSE 'scope_update' END,
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('scope_text',OLD.scope_text,'scope_audio',OLD.scope_audio,'scope_commercial',OLD.scope_commercial,
      'scope_ai_training',OLD.scope_ai_training,'scope_redistribution',OLD.scope_redistribution,
      'withdrawn_at',OLD.withdrawn_at,'expires_at',OLD.expires_at),
    json_object('scope_text',NEW.scope_text,'scope_audio',NEW.scope_audio,'scope_commercial',NEW.scope_commercial,
      'scope_ai_training',NEW.scope_ai_training,'scope_redistribution',NEW.scope_redistribution,
      'withdrawn_at',NEW.withdrawn_at,'expires_at',NEW.expires_at));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
  INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status)
  SELECT 'DEL-'||lower(hex(randomblob(8))),'consent_record',NEW.consent_id,'consent_withdrawn',
         NEW.withdrawn_at,'pending'
   WHERE NEW.withdrawn_at IS NOT NULL AND OLD.withdrawn_at IS NULL
     AND NOT EXISTS (SELECT 1 FROM data_deletion_log t
                     WHERE t.entity_type='consent_record' AND t.entity_id=NEW.consent_id);
END;

-- ===== 语料 =====
CREATE TRIGGER trg_corpus_no_direct_A BEFORE INSERT ON corpus_record
WHEN NEW.authenticity_grade='A'
BEGIN SELECT RAISE(ABORT,'A grade requires prior verification_record; insert as B/C then promote'); END;
CREATE TRIGGER trg_corpus_tombstoned BEFORE INSERT ON corpus_record
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE t.entity_type='corpus_record' AND t.entity_id=NEW.record_id)
BEGIN SELECT RAISE(ABORT,'record_id tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_corpus_linkage_insert BEFORE INSERT ON corpus_record
WHEN (NEW.speaker_id IS NOT NULL AND NEW.consent_id IS NULL)
  OR (NEW.consent_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM consent_record k WHERE k.consent_id=NEW.consent_id AND k.speaker_id=NEW.speaker_id))
  OR ((NEW.authenticity_grade='B' OR NEW.authorization_status='granted')
      AND NEW.source_authorization_id IS NULL)
  OR (NEW.source_authorization_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM source_authorization sa WHERE sa.auth_id=NEW.source_authorization_id AND sa.source_id=NEW.source_id))
  OR EXISTS (SELECT 1 FROM data_deletion_log t WHERE
        (t.entity_type='speaker' AND t.entity_id=NEW.speaker_id)
        OR (t.entity_type='consent_record' AND t.entity_id=NEW.consent_id)
        OR (t.entity_type='data_source' AND t.entity_id=NEW.source_id)
        OR (t.entity_type='source_authorization' AND t.entity_id=NEW.source_authorization_id))
BEGIN SELECT RAISE(ABORT,'exact binding required: speaker corpus needs its own consent_id, granted/B corpus needs its own source_authorization_id, mismatched/tombstoned linkage forbidden (no borrowing other records)'); END;
CREATE TRIGGER trg_corpus_linkage_update BEFORE UPDATE ON corpus_record
WHEN NEW.withdrawn=0 AND ((NEW.speaker_id IS NOT NULL AND NEW.consent_id IS NULL)
  OR (NEW.consent_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM consent_record k WHERE k.consent_id=NEW.consent_id AND k.speaker_id=NEW.speaker_id))
  OR ((NEW.authenticity_grade='B' OR NEW.authorization_status='granted')
      AND NEW.source_authorization_id IS NULL)
  OR (NEW.source_authorization_id IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM source_authorization sa WHERE sa.auth_id=NEW.source_authorization_id AND sa.source_id=NEW.source_id))
  OR EXISTS (SELECT 1 FROM data_deletion_log t WHERE
        (t.entity_type='speaker' AND t.entity_id=NEW.speaker_id)
        OR (t.entity_type='consent_record' AND t.entity_id=NEW.consent_id)
        OR (t.entity_type='data_source' AND t.entity_id=NEW.source_id)
        OR (t.entity_type='source_authorization' AND t.entity_id=NEW.source_authorization_id)))
BEGIN SELECT RAISE(ABORT,'exact binding required: speaker corpus needs its own consent_id, granted/B corpus needs its own source_authorization_id, mismatched/tombstoned linkage forbidden (no borrowing other records)'); END;
CREATE TRIGGER trg_corpus_B_rights BEFORE INSERT ON corpus_record
WHEN NEW.authenticity_grade='B' AND NOT EXISTS (
  SELECT 1 FROM data_source ds JOIN source_authorization sa ON sa.source_id=ds.source_id
  WHERE ds.source_id=NEW.source_id
    AND sa.auth_id=NEW.source_authorization_id
    AND ds.license IS NOT NULL AND TRIM(ds.license)<>'' AND ds.rights_status='confirmed'
    AND ds.revoked_at IS NULL AND ds.pending_text=0 AND (ds.expires_at IS NULL OR ds.expires_at>=date('now'))
    AND sa.pending_text=0 AND sa.status='granted' AND sa.review_status_text='approved' AND sa.revoked_at IS NULL
    AND (sa.valid_from IS NULL OR sa.valid_from<=date('now'))
    AND (sa.valid_to IS NULL OR sa.valid_to>=date('now'))
    AND sa.scope_text='allowed')
BEGIN SELECT RAISE(ABORT,'B grade requires effective source authorization (license+scope_text+review+validity), proof alone insufficient'); END;
CREATE TRIGGER trg_corpus_granted_insert BEFORE INSERT ON corpus_record
WHEN NEW.authorization_status='granted' AND NOT (
  EXISTS (SELECT 1 FROM data_source ds JOIN source_authorization sa ON sa.source_id=ds.source_id
          WHERE ds.source_id=NEW.source_id
            AND sa.auth_id=NEW.source_authorization_id
            AND ds.license IS NOT NULL AND TRIM(ds.license)<>'' AND ds.rights_status='confirmed'
            AND ds.revoked_at IS NULL AND ds.pending_text=0 AND (ds.expires_at IS NULL OR ds.expires_at>=date('now'))
            AND sa.pending_text=0 AND sa.status='granted' AND sa.review_status_text='approved' AND sa.revoked_at IS NULL
            AND (sa.valid_from IS NULL OR sa.valid_from<=date('now'))
            AND (sa.valid_to IS NULL OR sa.valid_to>=date('now'))
            AND sa.scope_text='allowed')
  AND (NEW.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
          WHERE k.speaker_id=NEW.speaker_id
            AND k.consent_id=NEW.consent_id
            AND k.withdrawn_at IS NULL AND (k.expires_at IS NULL OR k.expires_at>=date('now'))
            AND k.scope_text=1)))
BEGIN SELECT RAISE(ABORT,'granted requires effective source authorization scope_text + speaker consent scope_text'); END;
CREATE TRIGGER trg_corpus_granted_update BEFORE UPDATE ON corpus_record
WHEN NEW.authorization_status='granted' AND OLD.authorization_status<>'granted' AND NOT (
  EXISTS (SELECT 1 FROM data_source ds JOIN source_authorization sa ON sa.source_id=ds.source_id
          WHERE ds.source_id=NEW.source_id
            AND sa.auth_id=NEW.source_authorization_id
            AND ds.license IS NOT NULL AND TRIM(ds.license)<>'' AND ds.rights_status='confirmed'
            AND ds.revoked_at IS NULL AND ds.pending_text=0 AND (ds.expires_at IS NULL OR ds.expires_at>=date('now'))
            AND sa.pending_text=0 AND sa.status='granted' AND sa.review_status_text='approved' AND sa.revoked_at IS NULL
            AND (sa.valid_from IS NULL OR sa.valid_from<=date('now'))
            AND (sa.valid_to IS NULL OR sa.valid_to>=date('now'))
            AND sa.scope_text='allowed')
  AND (NEW.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
          WHERE k.speaker_id=NEW.speaker_id
            AND k.consent_id=NEW.consent_id
            AND k.withdrawn_at IS NULL AND (k.expires_at IS NULL OR k.expires_at>=date('now'))
            AND k.scope_text=1)))
BEGIN SELECT RAISE(ABORT,'manual granted forbidden without effective authorization record + consent scope_text'); END;
CREATE TRIGGER trg_corpus_grade_change BEFORE UPDATE OF authenticity_grade ON corpus_record
WHEN NEW.authenticity_grade <> OLD.authenticity_grade AND NOT (
  OLD.authenticity_grade IN ('B','C') AND NEW.authenticity_grade='A'
  AND NEW.verification_status='locally_verified' AND NEW.authorization_status='granted'
  AND EXISTS (SELECT 1 FROM verification_record v WHERE v.record_id=OLD.record_id AND v.verdict='correct')
  AND EXISTS (SELECT 1 FROM data_source ds JOIN source_authorization sa ON sa.source_id=ds.source_id
          WHERE ds.source_id=NEW.source_id
            AND sa.auth_id=NEW.source_authorization_id
            AND ds.license IS NOT NULL AND TRIM(ds.license)<>'' AND ds.rights_status='confirmed'
            AND ds.revoked_at IS NULL AND ds.pending_text=0 AND (ds.expires_at IS NULL OR ds.expires_at>=date('now'))
            AND sa.pending_text=0 AND sa.status='granted' AND sa.review_status_text='approved' AND sa.revoked_at IS NULL
            AND (sa.valid_from IS NULL OR sa.valid_from<=date('now'))
            AND (sa.valid_to IS NULL OR sa.valid_to>=date('now'))
            AND sa.scope_text='allowed')
  AND (NEW.speaker_id IS NULL OR EXISTS (SELECT 1 FROM consent_record k
          WHERE k.speaker_id=NEW.speaker_id
            AND k.consent_id=NEW.consent_id
            AND k.withdrawn_at IS NULL AND (k.expires_at IS NULL OR k.expires_at>=date('now'))
            AND k.scope_text=1)))
BEGIN SELECT RAISE(ABORT,'grade change forbidden except B/C->A with correct verification + effective authorization scope + consent'); END;
CREATE TRIGGER trg_corpus_withdraw_terminal BEFORE UPDATE ON corpus_record
WHEN NEW.record_id<>OLD.record_id
  OR (OLD.withdrawn=1 AND NEW.withdrawn=0)
  OR (OLD.authorization_status='withdrawn' AND NEW.authorization_status<>'withdrawn')
  OR (OLD.withdrawn=1 AND NEW.authorization_status='granted')
BEGIN SELECT RAISE(ABORT,'withdrawal is terminal'); END;
CREATE TRIGGER trg_corpus_version_step BEFORE UPDATE ON corpus_record
WHEN NEW.version <> OLD.version + 1
BEGIN SELECT RAISE(ABORT,'corpus update must set version = version + 1'); END;
CREATE TRIGGER trg_corpus_audit_insert AFTER INSERT ON corpus_record
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO record_version_log(log_id,record_id,version,change_type,changed_by,changed_at,reason,before_json,after_json)
  VALUES ('VL-'||lower(hex(randomblob(8))),NEW.record_id,NEW.version,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),datetime('now'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('grade',NEW.authenticity_grade,'authorization_status',NEW.authorization_status,
      'verification_status',NEW.verification_status,'withdrawn',NEW.withdrawn,'point_id',NEW.point_id,
      'source_id',NEW.source_id,'speaker_id',NEW.speaker_id,'version',NEW.version));
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('corpus_record',NEW.record_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('grade',NEW.authenticity_grade,'authorization_status',NEW.authorization_status,
      'verification_status',NEW.verification_status,'withdrawn',NEW.withdrawn,'version',NEW.version));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_corpus_audit_update AFTER UPDATE ON corpus_record
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO record_version_log(log_id,record_id,version,change_type,changed_by,changed_at,reason,before_json,after_json)
  VALUES ('VL-'||lower(hex(randomblob(8))),NEW.record_id,NEW.version,
    CASE WHEN NEW.withdrawn=1 AND OLD.withdrawn=0 THEN 'withdraw'
         WHEN NEW.authenticity_grade='A' AND OLD.authenticity_grade<>'A' THEN 'upgrade'
         WHEN NEW.verification_status<>OLD.verification_status THEN 'verify'
         ELSE 'update' END,
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),datetime('now'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('grade',OLD.authenticity_grade,'authorization_status',OLD.authorization_status,
      'verification_status',OLD.verification_status,'withdrawn',OLD.withdrawn,'point_id',OLD.point_id,
      'source_id',OLD.source_id,'speaker_id',OLD.speaker_id,'version',OLD.version),
    json_object('grade',NEW.authenticity_grade,'authorization_status',NEW.authorization_status,
      'verification_status',NEW.verification_status,'withdrawn',NEW.withdrawn,'point_id',NEW.point_id,
      'source_id',NEW.source_id,'speaker_id',NEW.speaker_id,'version',NEW.version));
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('corpus_record',NEW.record_id,
    CASE WHEN NEW.withdrawn=1 AND OLD.withdrawn=0 THEN 'withdraw'
         WHEN NEW.authenticity_grade='A' AND OLD.authenticity_grade<>'A' THEN 'upgrade'
         ELSE 'update' END,
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('grade',OLD.authenticity_grade,'authorization_status',OLD.authorization_status,
      'verification_status',OLD.verification_status,'withdrawn',OLD.withdrawn,'version',OLD.version),
    json_object('grade',NEW.authenticity_grade,'authorization_status',NEW.authorization_status,
      'verification_status',NEW.verification_status,'withdrawn',NEW.withdrawn,'version',NEW.version));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
  INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status)
  SELECT 'DEL-'||lower(hex(randomblob(8))),'corpus_record',NEW.record_id,'consent_withdrawn',
         datetime('now'),'pending'
   WHERE NEW.withdrawn=1 AND OLD.withdrawn=0
     AND NOT EXISTS (SELECT 1 FROM data_deletion_log t
                     WHERE t.entity_type='corpus_record' AND t.entity_id=NEW.record_id);
END;

-- ===== 音频 =====
CREATE TRIGGER trg_audio_tombstoned BEFORE INSERT ON audio_file
WHEN EXISTS (SELECT 1 FROM data_deletion_log t
             WHERE t.entity_type='audio_file' AND t.entity_id=NEW.audio_id)
BEGIN SELECT RAISE(ABORT,'audio_id tombstoned; resurrection forbidden'); END;
CREATE TRIGGER trg_audio_consent_insert BEFORE INSERT ON audio_file
WHEN EXISTS (SELECT 1 FROM data_deletion_log t WHERE
        (t.entity_type='speaker' AND t.entity_id=NEW.speaker_id)
        OR (t.entity_type='consent_record' AND t.entity_id=NEW.consent_id)
        OR (t.entity_type='corpus_record' AND t.entity_id=NEW.record_id))
  OR NOT EXISTS (SELECT 1 FROM corpus_record c0 WHERE c0.record_id=NEW.record_id
                 AND c0.speaker_id=NEW.speaker_id AND c0.consent_id=NEW.consent_id)
  OR NOT EXISTS (SELECT 1 FROM consent_record k
                 WHERE k.consent_id=NEW.consent_id AND k.speaker_id=NEW.speaker_id
                   AND k.scope_audio=1 AND k.withdrawn_at IS NULL
                   AND (k.expires_at IS NULL OR k.expires_at>=date('now')))
  OR NOT EXISTS (SELECT 1 FROM corpus_record c
                 JOIN data_source ds ON ds.source_id=c.source_id
                 JOIN source_authorization sa ON sa.source_id=c.source_id
                 WHERE c.record_id=NEW.record_id AND c.withdrawn=0
                   AND c.authenticity_grade IN ('A','B','C')
                   AND sa.auth_id=c.source_authorization_id
                   AND ds.license IS NOT NULL AND TRIM(ds.license)<>'' AND ds.rights_status='confirmed'
                   AND ds.revoked_at IS NULL AND ds.pending_audio=0 AND (ds.expires_at IS NULL OR ds.expires_at>=date('now'))
                   AND sa.pending_audio=0 AND sa.status='granted' AND sa.review_status_audio='approved' AND sa.revoked_at IS NULL
                   AND (sa.valid_from IS NULL OR sa.valid_from<=date('now'))
                   AND (sa.valid_to IS NULL OR sa.valid_to>=date('now'))
                   AND sa.scope_audio='allowed')
BEGIN SELECT RAISE(ABORT,'audio requires consent scope_audio=1 (active) + source authorization scope_audio=allowed'); END;
CREATE TRIGGER trg_audio_linkage_update BEFORE UPDATE ON audio_file
WHEN NEW.withdrawn=0 AND (NOT EXISTS (SELECT 1 FROM consent_record k WHERE k.consent_id=NEW.consent_id AND k.speaker_id=NEW.speaker_id)
  OR NOT EXISTS (SELECT 1 FROM corpus_record c WHERE c.record_id=NEW.record_id
                 AND c.speaker_id=NEW.speaker_id AND c.consent_id=NEW.consent_id)
  OR EXISTS (SELECT 1 FROM data_deletion_log t WHERE t.entity_type='speaker' AND t.entity_id=NEW.speaker_id))
BEGIN SELECT RAISE(ABORT,'audio speaker/consent/corpus exact linkage required'); END;
CREATE TRIGGER trg_audio_transition BEFORE UPDATE ON audio_file
WHEN NEW.audio_id<>OLD.audio_id OR NEW.record_id<>OLD.record_id OR NEW.consent_id<>OLD.consent_id
  OR (OLD.withdrawn=1 AND NEW.withdrawn=0)
  OR (OLD.deletion_status='active' AND NEW.deletion_status='deleted')
  OR (OLD.deletion_status='withdrawal_pending_delete' AND NEW.deletion_status='active')
  OR (OLD.deletion_status='deleted' AND NEW.deletion_status<>'deleted')
BEGIN SELECT RAISE(ABORT,'audio withdrawal/deletion transition invalid or terminal'); END;
CREATE TRIGGER trg_audio_audit_insert AFTER INSERT ON audio_file
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('audio_file',NEW.audio_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('record_id',NEW.record_id,'speaker_id',NEW.speaker_id,'consent_id',NEW.consent_id,
      'quality_status',NEW.quality_status,'withdrawn',NEW.withdrawn,'deletion_status',NEW.deletion_status));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_audio_audit_update AFTER UPDATE ON audio_file
WHEN NEW.withdrawn<>OLD.withdrawn OR NEW.deletion_status<>OLD.deletion_status
  OR NEW.quality_status<>OLD.quality_status
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('audio_file',NEW.audio_id,
    CASE WHEN NEW.deletion_status='deleted' THEN 'deleted'
         WHEN NEW.withdrawn=1 AND OLD.withdrawn=0 THEN 'withdraw' ELSE 'update' END,
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('quality_status',OLD.quality_status,'withdrawn',OLD.withdrawn,'deletion_status',OLD.deletion_status),
    json_object('quality_status',NEW.quality_status,'withdrawn',NEW.withdrawn,'deletion_status',NEW.deletion_status));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
  INSERT INTO data_deletion_log(deletion_id,entity_type,entity_id,reason,requested_at,status)
  SELECT 'DEL-'||lower(hex(randomblob(8))),'audio_file',NEW.audio_id,'consent_withdrawn',
         datetime('now'),'pending'
   WHERE NEW.withdrawn=1 AND OLD.withdrawn=0
     AND NOT EXISTS (SELECT 1 FROM data_deletion_log t
                     WHERE t.entity_type='audio_file' AND t.entity_id=NEW.audio_id);
END;

CREATE TRIGGER trg_verification_insert_guard BEFORE INSERT ON verification_record
WHEN NOT EXISTS (SELECT 1 FROM corpus_record c WHERE c.record_id=NEW.record_id
                 AND c.withdrawn=0 AND c.authenticity_grade IN ('A','B','C'))
BEGIN SELECT RAISE(ABORT,'verification requires active A/B/C corpus record'); END;
CREATE TRIGGER trg_verification_audit AFTER INSERT ON verification_record
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('verification_record',NEW.verification_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('record_id',NEW.record_id,'verifier_id',NEW.verifier_id,'verdict',NEW.verdict));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;

-- ===== 墓碑状态机 =====
CREATE TRIGGER trg_tombstone_insert_guard BEFORE INSERT ON data_deletion_log
WHEN NEW.status<>'pending' OR NEW.primary_deleted_at IS NOT NULL
  OR NEW.backup_purged_at IS NOT NULL
BEGIN SELECT RAISE(ABORT,'tombstone must start pending with no completion timestamps'); END;
CREATE TRIGGER trg_tombstone_transition BEFORE UPDATE ON data_deletion_log
WHEN NEW.deletion_id<>OLD.deletion_id OR NEW.entity_type<>OLD.entity_type
  OR NEW.entity_id<>OLD.entity_id OR NEW.reason<>OLD.reason OR NEW.requested_at<>OLD.requested_at
  OR NOT ((OLD.status='pending' AND NEW.status IN ('pending','primary_deleted'))
       OR (OLD.status='primary_deleted' AND NEW.status IN ('primary_deleted','backup_purged'))
       OR (OLD.status='backup_purged' AND NEW.status IN ('backup_purged','verified'))
       OR (OLD.status='verified' AND NEW.status='verified'))
  OR (NEW.primary_deleted_at IS NOT NULL AND OLD.primary_deleted_at IS NOT NULL
      AND NEW.primary_deleted_at<>OLD.primary_deleted_at)
  OR (NEW.backup_purged_at IS NOT NULL AND OLD.backup_purged_at IS NOT NULL
      AND NEW.backup_purged_at<>OLD.backup_purged_at)
BEGIN SELECT RAISE(ABORT,'tombstone transition invalid: pending->primary_deleted->backup_purged->verified only'); END;
CREATE TRIGGER trg_tombstone_audit_insert AFTER INSERT ON data_deletion_log
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('data_deletion_log',NEW.deletion_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),NULL,
    json_object('entity_type',NEW.entity_type,'entity_id',NEW.entity_id,'reason',NEW.reason,'status',NEW.status));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_tombstone_audit_update AFTER UPDATE ON data_deletion_log
WHEN NEW.status<>OLD.status
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('data_deletion_log',NEW.deletion_id,'transition',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('status',OLD.status),json_object('status',NEW.status,'verified_by',NEW.verified_by));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
-- 复审队列: 逐用途一行; 新行只能 pending 入队且绑定实体当前逐用途周期与
-- 该用途 pending=1 (拒绝后重新复审须新建行, 不得借旧周期/旧批准);
-- resolved 结案必须有绑定本队列行/当前周期/该用途的 review_approval 凭证,
-- 且结案人/时间/依据与凭证完全一致; 旧 review_status approved 不构成结案依据。
CREATE TRIGGER trg_review_queue_insert_guard BEFORE INSERT ON authorization_review_queue
BEGIN
  SELECT RAISE(ABORT,'review queue insert requires session actor and basis')
   WHERE COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
      OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='';
  SELECT RAISE(ABORT,'review queue must start pending, single purpose, no resolution/creator fields')
   WHERE NEW.status<>'pending' OR NEW.resolved_by IS NOT NULL OR NEW.resolved_at IS NOT NULL
      OR NEW.resolution_basis IS NOT NULL OR NEW.created_by IS NOT NULL OR NEW.created_basis IS NOT NULL
      OR NEW.affected_scopes NOT IN ('text','audio','commercial','ai_training','redistribution')
      OR NEW.cycle_id IS NULL OR TRIM(NEW.cycle_id)='';
  SELECT RAISE(ABORT,'review queue must bind current per-purpose pending cycle of its entity and pending purpose')
   WHERE NOT ((NEW.auth_id IS NOT NULL AND EXISTS (SELECT 1 FROM source_authorization sa
        WHERE sa.auth_id=NEW.auth_id AND sa.source_id=NEW.source_id
          AND (CASE NEW.affected_scopes WHEN 'text' THEN sa.pending_cycle_text WHEN 'audio' THEN sa.pending_cycle_audio WHEN 'commercial' THEN sa.pending_cycle_commercial WHEN 'ai_training' THEN sa.pending_cycle_ai_training WHEN 'redistribution' THEN sa.pending_cycle_redistribution END) IS NEW.cycle_id
          AND (CASE NEW.affected_scopes WHEN 'text' THEN sa.pending_text WHEN 'audio' THEN sa.pending_audio WHEN 'commercial' THEN sa.pending_commercial WHEN 'ai_training' THEN sa.pending_ai_training WHEN 'redistribution' THEN sa.pending_redistribution END)=1))
     OR (NEW.auth_id IS NULL AND EXISTS (SELECT 1 FROM data_source ds
        WHERE ds.source_id=NEW.source_id
          AND (CASE NEW.affected_scopes WHEN 'text' THEN ds.pending_cycle_text WHEN 'audio' THEN ds.pending_cycle_audio WHEN 'commercial' THEN ds.pending_cycle_commercial WHEN 'ai_training' THEN ds.pending_cycle_ai_training WHEN 'redistribution' THEN ds.pending_cycle_redistribution END) IS NEW.cycle_id
          AND (CASE NEW.affected_scopes WHEN 'text' THEN ds.pending_text WHEN 'audio' THEN ds.pending_audio WHEN 'commercial' THEN ds.pending_commercial WHEN 'ai_training' THEN ds.pending_ai_training WHEN 'redistribution' THEN ds.pending_redistribution END)=1)));
  SELECT RAISE(ABORT,'duplicate active/resolved review queue row for current cycle and purpose')
   WHERE EXISTS (SELECT 1 FROM authorization_review_queue q
     WHERE q.source_id=NEW.source_id AND q.auth_id IS NEW.auth_id
       AND q.affected_scopes=NEW.affected_scopes AND q.cycle_id IS NEW.cycle_id
       AND q.status IN ('pending','in_review','resolved'));
END;
CREATE TRIGGER trg_review_queue_created_by AFTER INSERT ON authorization_review_queue
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  UPDATE authorization_review_queue
     SET created_by=(SELECT actor FROM session_context WHERE id=1),
         created_basis=(SELECT basis FROM session_context WHERE id=1)
   WHERE review_id=NEW.review_id;
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_review_queue_transition BEFORE UPDATE ON authorization_review_queue
WHEN COALESCE((SELECT internal_audit_write FROM session_context WHERE id=1),0)<>1 AND (NEW.review_id<>OLD.review_id OR NEW.source_id<>OLD.source_id
  OR NEW.auth_id IS NOT OLD.auth_id OR NEW.affected_scopes IS NOT OLD.affected_scopes
  OR NEW.cycle_id IS NOT OLD.cycle_id OR NEW.reason<>OLD.reason OR NEW.created_at<>OLD.created_at
  OR NEW.created_by IS NOT OLD.created_by OR NEW.created_basis IS NOT OLD.created_basis
  OR (OLD.status IN ('resolved','rejected') AND (NEW.status<>OLD.status
      OR NEW.resolved_by IS NOT OLD.resolved_by OR NEW.resolved_at IS NOT OLD.resolved_at
      OR NEW.resolution_basis IS NOT OLD.resolution_basis))
  OR NOT ((OLD.status='pending' AND NEW.status IN ('pending','in_review','resolved','rejected'))
       OR (OLD.status='in_review' AND NEW.status IN ('in_review','resolved','rejected'))
       OR (OLD.status IN ('resolved','rejected') AND NEW.status=OLD.status)))
BEGIN SELECT RAISE(ABORT,'review queue transition/identity invalid'); END;
CREATE TRIGGER trg_review_queue_decision_guard BEFORE UPDATE ON authorization_review_queue
WHEN OLD.status IN ('pending','in_review') AND NEW.status IN ('resolved','rejected')
BEGIN
  SELECT RAISE(ABORT,'review decision requires session actor and basis')
   WHERE COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
      OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='';
  SELECT RAISE(ABORT,'review decision requires resolver, time and resolution basis')
   WHERE COALESCE(TRIM(NEW.resolved_by),'')='' OR NEW.resolved_at IS NULL
      OR COALESCE(TRIM(NEW.resolution_basis),'')='';
  SELECT RAISE(ABORT,'review decision resolver/basis must match session actor/basis and date must be today')
   WHERE NEW.resolved_by<>(SELECT actor FROM session_context WHERE id=1)
      OR NEW.resolution_basis<>(SELECT basis FROM session_context WHERE id=1)
      OR substr(NEW.resolved_at,1,10)<>date('now');
  SELECT RAISE(ABORT,'queue resolved requires current-cycle per-purpose review_approval credential for this queue row')
   WHERE NEW.status='resolved' AND NOT (
     ((OLD.auth_id IS NOT NULL AND EXISTS (SELECT 1 FROM source_authorization sa
        WHERE sa.auth_id=OLD.auth_id AND sa.source_id=OLD.source_id
          AND (CASE OLD.affected_scopes WHEN 'text' THEN sa.pending_cycle_text WHEN 'audio' THEN sa.pending_cycle_audio WHEN 'commercial' THEN sa.pending_cycle_commercial WHEN 'ai_training' THEN sa.pending_cycle_ai_training WHEN 'redistribution' THEN sa.pending_cycle_redistribution END) IS OLD.cycle_id
          AND (CASE OLD.affected_scopes WHEN 'text' THEN sa.pending_text WHEN 'audio' THEN sa.pending_audio WHEN 'commercial' THEN sa.pending_commercial WHEN 'ai_training' THEN sa.pending_ai_training WHEN 'redistribution' THEN sa.pending_redistribution END)=1))
     OR (OLD.auth_id IS NULL AND EXISTS (SELECT 1 FROM data_source ds
        WHERE ds.source_id=OLD.source_id
          AND (CASE OLD.affected_scopes WHEN 'text' THEN ds.pending_cycle_text WHEN 'audio' THEN ds.pending_cycle_audio WHEN 'commercial' THEN ds.pending_cycle_commercial WHEN 'ai_training' THEN ds.pending_cycle_ai_training WHEN 'redistribution' THEN ds.pending_cycle_redistribution END) IS OLD.cycle_id
          AND (CASE OLD.affected_scopes WHEN 'text' THEN ds.pending_text WHEN 'audio' THEN ds.pending_audio WHEN 'commercial' THEN ds.pending_commercial WHEN 'ai_training' THEN ds.pending_ai_training WHEN 'redistribution' THEN ds.pending_redistribution END)=1)))
     AND EXISTS (SELECT 1 FROM review_approval a
       WHERE a.queue_id=OLD.review_id AND a.purpose=OLD.affected_scopes
         AND a.cycle_id IS OLD.cycle_id AND a.decision='approved'
         AND a.source_id=OLD.source_id AND a.auth_id IS OLD.auth_id
         AND ((OLD.auth_id IS NOT NULL AND a.entity_type='source_authorization' AND a.entity_id=OLD.auth_id)
           OR (OLD.auth_id IS NULL AND a.entity_type='data_source' AND a.entity_id=OLD.source_id))
         AND a.approved_by=NEW.resolved_by AND a.approved_at=NEW.resolved_at
         AND a.basis=NEW.resolution_basis
         AND COALESCE(TRIM(a.approved_by),'')<>'' AND COALESCE(TRIM(a.basis),'')<>''));
  SELECT RAISE(ABORT,'queue with approval credential cannot be rejected; resolve it instead')
   WHERE NEW.status='rejected' AND EXISTS (SELECT 1 FROM review_approval a WHERE a.queue_id=OLD.review_id);
END;
CREATE TRIGGER trg_review_queue_decision_audit AFTER UPDATE ON authorization_review_queue
WHEN OLD.status IN ('pending','in_review') AND NEW.status IN ('resolved','rejected')
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('authorization_review_queue',NEW.review_id,'review_'||NEW.status,
    (SELECT actor FROM session_context WHERE id=1),(SELECT basis FROM session_context WHERE id=1),
    json_object('status',OLD.status,'affected_scopes',OLD.affected_scopes,'cycle_id',OLD.cycle_id),
    json_object('status',NEW.status,'affected_scopes',NEW.affected_scopes,'cycle_id',NEW.cycle_id,
                'resolved_by',NEW.resolved_by,'resolution_basis',NEW.resolution_basis));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;

-- 审批凭证守卫: 只能针对当前逐用途周期当前 pending 用途的未结案队列行创建;
-- 批准人/依据须与 session 一致、日期为当日、批准人<>权利变更人且依据不同于
-- 权利变更依据(批准与权利变更不得同批/同一人); 创建后逐用途状态置 approved
-- 并入审计。凭证本身不清除 pending, 清除须独立后续操作(见 clear guard)。
CREATE TRIGGER trg_review_approval_insert_guard BEFORE INSERT ON review_approval
BEGIN
  SELECT RAISE(ABORT,'review approval requires session actor and basis')
   WHERE COALESCE(TRIM((SELECT actor FROM session_context WHERE id=1)),'')=''
      OR COALESCE(TRIM((SELECT basis FROM session_context WHERE id=1)),'')='';
  SELECT RAISE(ABORT,'review approval approver/basis must match session and approved_at must be today')
   WHERE NEW.approved_by<>(SELECT actor FROM session_context WHERE id=1)
      OR NEW.basis<>(SELECT basis FROM session_context WHERE id=1)
      OR NEW.approved_at<>date('now') OR NEW.decision<>'approved';
  SELECT RAISE(ABORT,'review approval must bind current per-purpose cycle, pending purpose and open queue row')
   WHERE NOT EXISTS (SELECT 1 FROM authorization_review_queue q
     WHERE q.review_id=NEW.queue_id AND q.status IN ('pending','in_review')
       AND q.affected_scopes=NEW.purpose AND q.cycle_id IS NEW.cycle_id
       AND q.source_id=NEW.source_id AND q.auth_id IS NEW.auth_id
       AND q.created_by IS NOT NULL AND q.created_by<>NEW.approved_by
       AND q.created_basis IS NOT NULL AND q.created_basis<>NEW.basis
       AND ((NEW.entity_type='source_authorization' AND NEW.auth_id IS NOT NULL AND NEW.entity_id=NEW.auth_id
             AND EXISTS (SELECT 1 FROM source_authorization sa
               WHERE sa.auth_id=NEW.auth_id AND sa.source_id=NEW.source_id
                 AND (CASE NEW.purpose WHEN 'text' THEN sa.pending_cycle_text WHEN 'audio' THEN sa.pending_cycle_audio WHEN 'commercial' THEN sa.pending_cycle_commercial WHEN 'ai_training' THEN sa.pending_cycle_ai_training WHEN 'redistribution' THEN sa.pending_cycle_redistribution END) IS NEW.cycle_id
                 AND (CASE NEW.purpose WHEN 'text' THEN sa.pending_text WHEN 'audio' THEN sa.pending_audio WHEN 'commercial' THEN sa.pending_commercial WHEN 'ai_training' THEN sa.pending_ai_training WHEN 'redistribution' THEN sa.pending_redistribution END)=1
                 AND (CASE NEW.purpose WHEN 'text' THEN sa.review_status_text WHEN 'audio' THEN sa.review_status_audio WHEN 'commercial' THEN sa.review_status_commercial WHEN 'ai_training' THEN sa.review_status_ai_training WHEN 'redistribution' THEN sa.review_status_redistribution END) IN ('pending_review','rejected')))
         OR (NEW.entity_type='data_source' AND NEW.auth_id IS NULL AND NEW.entity_id=NEW.source_id
             AND EXISTS (SELECT 1 FROM data_source ds
               WHERE ds.source_id=NEW.source_id
                 AND (CASE NEW.purpose WHEN 'text' THEN ds.pending_cycle_text WHEN 'audio' THEN ds.pending_cycle_audio WHEN 'commercial' THEN ds.pending_cycle_commercial WHEN 'ai_training' THEN ds.pending_cycle_ai_training WHEN 'redistribution' THEN ds.pending_cycle_redistribution END) IS NEW.cycle_id
                 AND (CASE NEW.purpose WHEN 'text' THEN ds.pending_text WHEN 'audio' THEN ds.pending_audio WHEN 'commercial' THEN ds.pending_commercial WHEN 'ai_training' THEN ds.pending_ai_training WHEN 'redistribution' THEN ds.pending_redistribution END)=1
                 AND (CASE NEW.purpose WHEN 'text' THEN ds.review_status_text WHEN 'audio' THEN ds.review_status_audio WHEN 'commercial' THEN ds.review_status_commercial WHEN 'ai_training' THEN ds.review_status_ai_training WHEN 'redistribution' THEN ds.review_status_redistribution END) IN ('pending_review','rejected')))));
END;
CREATE TRIGGER trg_review_approval_apply AFTER INSERT ON review_approval
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  UPDATE source_authorization SET review_status_text='approved',
    review_status=CASE WHEN review_status_audio='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='source_authorization' AND NEW.purpose='text' AND auth_id=NEW.auth_id;
  UPDATE data_source SET review_status_text='approved',
    review_status=CASE WHEN review_status_audio='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='data_source' AND NEW.purpose='text' AND source_id=NEW.source_id;
  UPDATE source_authorization SET review_status_audio='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='source_authorization' AND NEW.purpose='audio' AND auth_id=NEW.auth_id;
  UPDATE data_source SET review_status_audio='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='data_source' AND NEW.purpose='audio' AND source_id=NEW.source_id;
  UPDATE source_authorization SET review_status_commercial='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='source_authorization' AND NEW.purpose='commercial' AND auth_id=NEW.auth_id;
  UPDATE data_source SET review_status_commercial='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_ai_training='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='data_source' AND NEW.purpose='commercial' AND source_id=NEW.source_id;
  UPDATE source_authorization SET review_status_ai_training='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_commercial='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='source_authorization' AND NEW.purpose='ai_training' AND auth_id=NEW.auth_id;
  UPDATE data_source SET review_status_ai_training='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_commercial='approved' AND review_status_redistribution='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='data_source' AND NEW.purpose='ai_training' AND source_id=NEW.source_id;
  UPDATE source_authorization SET review_status_redistribution='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='source_authorization' AND NEW.purpose='redistribution' AND auth_id=NEW.auth_id;
  UPDATE data_source SET review_status_redistribution='approved',
    review_status=CASE WHEN review_status_text='approved' AND review_status_audio='approved' AND review_status_commercial='approved' AND review_status_ai_training='approved' THEN 'approved' ELSE 'pending_review' END
   WHERE NEW.entity_type='data_source' AND NEW.purpose='redistribution' AND source_id=NEW.source_id;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('review_approval',NEW.approval_id,'review_approved',
    NEW.approved_by,NEW.basis,NULL,
    json_object('entity_type',NEW.entity_type,'entity_id',NEW.entity_id,'queue_id',NEW.queue_id,
                'cycle_id',NEW.cycle_id,'purpose',NEW.purpose,'approved_at',NEW.approved_at));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;

-- ===== 用途集入集 =====
CREATE TRIGGER trg_membership_guard BEFORE INSERT ON dataset_membership
WHEN (NEW.purpose='text' AND NOT EXISTS (SELECT 1 FROM usable_text_corpus WHERE record_id=NEW.record_id))
  OR (NEW.purpose='commercial' AND NOT EXISTS (SELECT 1 FROM usable_commercial_corpus WHERE record_id=NEW.record_id))
  OR (NEW.purpose='ai_training' AND NOT EXISTS (SELECT 1 FROM usable_training_corpus WHERE record_id=NEW.record_id))
  OR (NEW.purpose='redistribution' AND NOT EXISTS (SELECT 1 FROM usable_export_corpus WHERE record_id=NEW.record_id))
  OR (NEW.purpose='audio' AND NOT EXISTS (SELECT 1 FROM usable_audio WHERE audio_id=NEW.audio_id))
BEGIN SELECT RAISE(ABORT,'dataset membership requires corresponding usable set (scope authorization missing)'); END;
CREATE TRIGGER trg_membership_audit AFTER INSERT ON dataset_membership
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('dataset_membership',NEW.membership_id,'create',
    COALESCE((SELECT actor FROM session_context WHERE id=1),NEW.created_by),
    COALESCE((SELECT basis FROM session_context WHERE id=1),NEW.basis),NULL,
    json_object('purpose',NEW.purpose,'record_id',NEW.record_id,'audio_id',NEW.audio_id));
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
CREATE TRIGGER trg_membership_no_update BEFORE UPDATE ON dataset_membership
BEGIN SELECT RAISE(ABORT,'dataset_membership immutable; delete + re-add with audit'); END;
CREATE TRIGGER trg_membership_audit_delete AFTER DELETE ON dataset_membership
BEGIN
  UPDATE session_context SET internal_audit_write=1 WHERE id=1;
  INSERT INTO audit_log(entity_type,entity_id,action,actor,basis,before_json,after_json)
  VALUES ('dataset_membership',OLD.membership_id,'delete',
    COALESCE((SELECT actor FROM session_context WHERE id=1),'unattributed'),
    (SELECT basis FROM session_context WHERE id=1),
    json_object('purpose',OLD.purpose,'record_id',OLD.record_id,'audio_id',OLD.audio_id),NULL);
  UPDATE session_context SET internal_audit_write=0 WHERE id=1;
END;
