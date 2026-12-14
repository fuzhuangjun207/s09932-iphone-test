# S04 第二阶段完整 Git 证据补交

日期：2026-12-14。等待 GPT 独立审查，不自行宣布第二阶段通过。
未采集真实语料，未改正式线上，未部署，未覆盖 v79。

## 1. Git 证据
- 仓库：`fuzhuangjun207/ai-translation-full`（https://github.com/fuzhuangjun207/ai-translation-full）
- 独立分支：`dialect-stage2`
- 补交前 HEAD：`bfb63930f4e07f72e5a26d3ed798cb256310fac5`，其父：`17b6fe743d9a9543f447dc6b82181301b248d9ca`，再父（诊断基线）：`de719d208e5d9a92ab7e3f5b4fe76d7605a5f7a2`
- 本补交提交的完整 SHA 在交付消息中给出（文件内无法自引用自身提交哈希）；其父即上述 `bfb6393...`。
- 正式 `gh-pages`：`853ef7499a53b64f6c7134401d36a51ae410230e`（冻结）；`deploy-candidate-v79`：`7a9cf84b968229401a32782a6037f293607b25bf`（未覆盖）。

## 2. 文件完整内容定位与 SHA256
完整内容即仓库内对应文件（schema/工具/测试/模板均全文入仓，非节选）：

| 文件 | 字节 | 行数 | SHA256 |
|---|---:|---:|---|
| `dialect-stage2/schema.sql` | 15950 | 285 | `9b16bc127ee631b3c0961922f724a729a94380368ebc0c3b5a0b5d9cc535d2e1` |
| `dialect-stage2/tools/dialect_quality_check.py` | 4899 | 94 | `d594843ca7ef94ed84660ced6d66980a86fdb9c281815834a1f74bde48e3df71` |
| `dialect-stage2/tests/test_stage2.py` | 6379 | 85 | `36d4cd1cdc5b4a015818c99305db1118625e791f13779725a6ee12fdf5a2a027` |
| `dialect-stage2/tests/test_db_hard_constraints.py` | 9615 | 109 | `a213cb715f77a436ebe2473383317fe89c6a11deea3523182d3024a4a9ec2e22` |
| `dialect-stage2/templates/corpus_collection.csv` | 329 | 1 | `989745232dadc10c280ee2863143ecb1b39f8ec404a79c1ba41f3fc1e42c0fc4` |
| `dialect-stage2/templates/dialect_point_survey.csv` | 158 | 1 | `626e9121e4ba078e624e345ab25b62b9f651e3896e1cc8d73fde4e511e4f890a` |
| `dialect-stage2/templates/speaker_registration.csv` | 198 | 1 | `ca3675d8eef9307bc4d5c6b3b3ebdb6b62f99379389f1590dc2a0b32e5a487e0` |
| `dialect-stage2/templates/verification.csv` | 80 | 1 | `2c68cd939ea7c107b110ed740e8607b5fa0410c5aabc548f1a1aa99454687bb6` |
| `dialect-stage2/evidence/test_stage2_raw_log.txt` | 488 | 17 | `a3f168090b8ab85b664f67009641dbdc51c0735122780b391ae6e81458a4c913` |
| `dialect-stage2/evidence/test_stage2_results.json` | 1214 | 67 | `8c9825b327a8f62e2d67d67b63690cff1cb9b36972e4b1f651852c685768cc1b` |
| `dialect-stage2/evidence/hard_constraints_raw_log.txt` | 1977 | 25 | `77944fd609af0013a0b634f4277b131822797b9cefadfd1efde371e7b75c99a9` |
| `dialect-stage2/evidence/stage2_hard_constraints_results.json` | 3213 | 111 | `472f8b9c5330c1cc804cd27bc74e26193ae0b5a5357c86de4240b1124f3ca0d4` |
| `dialect-stage2/evidence/stage2_hard_constraints.sqlite` | 126976 | - | `a154b59f69242ca273a413241e0713a39bf4dd1e9be6298bdc9e88f123f1c137` |
| `dialect-stage2/AUDIO_GOVERNANCE.md` | 2102 | 21 | `93c4120f7e47f299876301232832b60ccde23d5f05701a4c51d483e4a1ca57f8` |

## 3. 本轮发现并修复的绕过点
1. A 可直接 INSERT 伪造 → 触发器禁止直插 A，必须 B/C 入库 + `verification_record(correct)` + 授权 granted 后升级。
2. D/E 可 UPDATE 改级冒充 → 改级触发器仅允许 B/C→A 且核验/授权齐全，D/E 永不得改级。
3. B 来源无授权证明可入库 → 触发器要求 `data_source.authorization_proof` 非空；C 无来源/方言点被 CHECK 拒绝。
4. 撤回可 UPDATE 恢复 → 语料/音频/同意撤回终局触发器；同意撤回经视图传播，即使语料行仍 granted 也退出可用集。
5. 覆盖按条数误读风险 → 新增 `coverage_summary` 按 `COUNT(DISTINCT point_id)` 统计。
6. B/A 撤回时授权字段变更被原 CHECK 挡住 → CHECK 豁免 `withdrawn=1`，撤回流程可执行且不可逆。
7. 音频删除无状态 → `deletion_status/deleted_at/deletion_verified_by` + `data_deletion_log` 墓碑 + `usable_audio` 视图；权限/备份/恢复重放墓碑见 `AUDIO_GOVERNANCE.md`（设计，未落地真实音频）。

## 4. 测试证据（合成数据，非真实语料）
- `tests/test_stage2.py`：15/15 PASS（原 14 项 + DISTINCT 覆盖汇总 1 项），原始日志 `evidence/test_stage2_raw_log.txt`，JSON `evidence/test_stage2_results.json`。
- `tests/test_db_hard_constraints.py`：20/20 PASS，直接建 SQLite 文件库 `evidence/stage2_hard_constraints.sqlite` 并以原始 SQL 触发约束，不经 Python 质量检查器；原始日志 `evidence/hard_constraints_raw_log.txt`，JSON `evidence/stage2_hard_constraints_results.json`（含 DB 与 schema SHA256）。
- 覆盖：A 直插伪造拒、C 无核验/无授权升级 A 拒、C+核验+授权升级成功、B 无证明拒、C 无来源拒、未授权 C 不进可用集、D/E 改级拒、撤回退出且不可恢复、同意撤回传播且不可逆、音频删除终局、墓碑日志、同点多条 DISTINCT 只算 1 点。

## 5. 真实覆盖率视图 SQL（DISTINCT 方言点）
```sql
-- 真实覆盖率汇总: 按 DISTINCT 方言点统计, 同点多条语料只算 1 个点
CREATE VIEW coverage_summary AS
SELECT
  (SELECT COUNT(*) FROM dialect_point) AS total_points,
  (SELECT COUNT(DISTINCT c.point_id) FROM usable_corpus c
     WHERE c.authenticity_grade IN ('A','B') AND c.point_id IS NOT NULL) AS real_corpus_points_AB,
  (SELECT COUNT(DISTINCT c.point_id) FROM verified_corpus c
     WHERE c.point_id IS NOT NULL) AS locally_verified_points_A,
  (SELECT COUNT(DISTINCT c.point_id) FROM usable_audio a
     JOIN corpus_record c ON c.record_id=a.record_id
     WHERE c.point_id IS NOT NULL) AS audio_points,
  (SELECT COUNT(DISTINCT c.point_id) FROM usable_corpus c
     WHERE c.authenticity_grade='C' AND c.point_id IS NOT NULL) AS unverified_authorized_points_C;
```

## 6. 四张 CSV 模板完整内容

### templates/corpus_collection.csv

```csv
record_id,record_type,point_id,province,city,county,township,village,admin_code,dialect_group,dialect_cluster,dialect_subcluster,local_self_name,mandarin_text,dialect_text,meaning,context,ipa,tone,audio_ref,audio_sha256,speaker_id,collected_at,source_id,authenticity_grade,authorization_status,verification_status,missing_fields
```

### templates/dialect_point_survey.csv

```csv
point_id,province,city,county,township,village,admin_code,granularity,local_self_name,classification_basis,classification_source,survey_status,missing_fields
```

### templates/speaker_registration.csv

```csv
speaker_id,point_id,age_band,gender,local_years,native_use,consent_id,consent_scope_text,consent_scope_audio,consent_scope_commercial,consent_scope_ai_training,retention,document_ref,missing_fields
```

### templates/verification.csv

```csv
verification_id,record_id,verifier_id,verifier_role,verdict,comment,verified_at
```

## 7. 未完成
真实语料/录音/当地核验仍为 0；同意书法律审查、对象存储与权限系统落地、玉山实地定点均 PENDING；第三阶段待审查批准。
