# S04 第二阶段 fix11 整改报告

分支 `dialect-stage2-fix11`，直接父提交 (fix10)
`c44ef9e16e9b73b94066984a596783a4bbe0a69e`（远程核实一致，fix9
`3321c4181d3f76b3adb731d0b2aeab1021f6d64e`）。`gh-pages` 冻结
`853ef7499a53b64f6c7134401d36a51ae410230e`、`deploy-candidate-v79`
`7a9cf84b968229401a32782a6037f293607b25bf` 均未修改。schema v7
未改。真实方言数据采集仍为 0；本轮"真实口径"记录均为测试构造
（来源链完整以验证统计逻辑），不是真实方言覆盖。不采集、不训练、
不进入第三阶段、不部署正式网站。本报告不宣布第二阶段通过，
等待 GPT 独立审查。

## P1-1 目录清理完整所有权

修复前：`OwnedResources.register()` 对目录仅记 dev/inode，
`_verify()` 只验自身 inode，`cleanup()` 直接 `shutil.rmtree`；
注册后目录内被放入无关文件仍会被递归删除。fix10 harness 的
`remove_simulated()` 只查哨兵哈希即递归删除模拟目录。

修复后（`tests/_deployment_guard.py`，差异见
`evidence/stage2_fix11_logic_diff.txt`）：

1. `register(path)` 在内容最终确定后递归扫描完整目录树
   （目录 fd + `O_NOFOLLOW`，不跟随符号链接）：每层目录/普通
   文件/符号链接/其他类型均记录相对路径、类型、dev、inode、
   uid、gid、权限；普通文件加 size 与 SHA256；符号链接记链接
   目标；fifo/socket/设备记 rdev。扫描任一层失败即抛异常
   （fail-closed），不得忽略。
2. 清理前重新扫描与清单逐项比较（`diff_entries`）：新增/缺失/
   内容/权限/属主/inode/类型/链接目标/结构任一变化，拒绝清理
   整个受影响目录——不删除其中任何条目、不部分递归删除；
   拒绝项保留并列入 `refused` 与逐项差异 `details`，测试计 FAIL。
3. 确认归属后逐项按清单逆序（深层优先、根最后）删除：每项在
   父目录 fd 下、沿途逐层复核目录身份后，删除前再复核条目
   身份（含文件 SHA256、链接目标），防检查-删除竞态；竞态中
   外部放入文件使根目录 rmdir 失败时停删、报告 refused 并保留
   外部文件。守卫内无 `shutil`/`rmtree`，不得仅凭顶层 inode
   无条件递归删除。
4. 生命周期：创建后内容还会合法变化的目录先
   `register_identity()` 记录顶层身份，内容最终确定后
   `seal(path, allowed_relpaths=...)` 校验顶层 inode/类型未变
   且实际条目是允许集子集才封存完整清单；允许集外无关文件使
   封存被拒、清理整目录拒绝，不得洗白为自有资源；未封存者
   清理一律拒绝保留。fix9 的运维/运行时/数据库目录据此改造
   （数据库目录允许集仅 `dialect.sqlite` 与其 journal）；
   unit 增加 `Environment=PYTHONDONTWRITEBYTECODE=1`，防止
   服务进程在已封存运维目录内生成 `__pycache__`。
5. fix10 harness `remove_simulated()` 改为完整所有权清理
   （哨兵哈希仅作附加校验）；临时目录与标记文件同样经
   `OwnedResources` 逐项清理，harness 内无无条件递归删除。

破坏性回归 `tests/test_stage2_fix11.py` B 组：无变化（含嵌套/
符号链接/fifo）按清单清理；额外无关文件、新增嵌套目录文件、
改内容、替换文件/目录 inode、添加符号链接、文件被符号链接
替换、改文件/目录权限、改属主、文件缺失、改名、链接目标
变化、seal 允许集外文件、未封存、竞态放入文件、异常退出、
多资源部分拒绝、文件/符号链接根变化——逐项拒绝且拒绝后
目录树（文件/内容/权限/属主/inode）全不变。逐项 JSON 见
`evidence/stage2_fix11_results.json`，原始日志
`evidence/stage2_fix11_raw_log.txt`。

## P1-2 混合数据统计隔离

修复前：`is_synthetic = bool(synthetic_fixture or detected)`，
任一合成标记使整库真实统计清零，隐藏混合库中的真实数据。

修复后（`tools/dialect_quality_check.py`）：逐条记录按其自身
来源链分类，来源/区划/方言点/语料分类/发音人/同意/授权关系
可追溯（`classification` 逐条给出类别、理由与各关系 ID，
`source_counts_by_classification`、`point_classification`
可解释各类来源/点数量）：

- synthetic：任一明确合成标记（合成许可证/证明/同意文档/区划
  data_version/方言点名/分类名、音频 `synthetic://`、AI 草稿
  等）；只进 `synthetic_fixture_*`，永不进真实采集/覆盖/当地
  核验/真实录音/训练/导出。音频按父记录分类并叠加自身标记。
- real：来源链完整可追溯且无合成标记（区划/点/分类已批准且
  有来源、来源权利 confirmed、授权 granted+文本范围
  approved/allowed、发音人-同意-方言点一致、A 级有当地核验
  记录等）；按原授权/等级/核验/用途视图规则正常统计，混合库
  中不被合成记录清零。
- unknown：无法证明来源性质；只进 `unknown_*` 并列入
  `issues.unknown_provenance`，不冒充真实也不冒充合成。

`real_dialect_data` 按实际符合真实统计条件（usable A/B 且
real 分类）的记录计算，不写死 0。`--synthetic-fixture` 语义
明确：仅声明输入含合成夹具，只影响 JSON 中完全无来源追溯
字段的记录（按声明归合成）与 `synthetic_fixture_declared`
标记；不能掩盖混合库真实口径数据，也不能把未知洗成合成/真实。
业务一致性/授权/待审/撤回/权限/墓碑/绑定检查全部保留。

历史夹具适配（断言强度不降低）：stage2/remediation/fix10 的
JSON 夹具补齐来源链追溯字段成为真实口径记录，原条数/点数/
冲突检出/真实覆盖断言不变；授权缺失等不完整记录按新口径
归 unknown。

混合回归（fix11 C/D 组）：一条完整合成记录 + 一条来源/同意/
发音人/方言点/授权完整且满足真实统计条件的测试构造记录
（不同来源、不同方言点）+ 一条未知来源记录，DB 与 JSON、
声明与未声明、CLI 均验证合成只计合成、真实仍计真实（
`real_dialect_data=1`，含核验/录音/训练/导出/商业各 1）、
未知不误计；纯合成/纯真实/纯未知四类回归齐全。四类统计
结果见 `evidence/stage2_fix11_results.json` 的 evidence 与
`evidence/stage2_fix11_regression_summary.json`。

## 回归结果

- fix11 新增：40/40 PASS，failed=0，blocked=0（PASS/FAIL/
  BLOCKED 分开统计，BLOCKED 不算 PASS）。
- 历史套件全部保留：fix2 39/39、remediation 81/81、stage2
  16/16、hard constraints 21/21、fix3 16/16、fix4 32/32、
  fix5 114/114、fix6 40/40、fix7 44/44、fix8 24/24、
  fix9 真实 systemd 24/24（专用一次性 VM 授权标记，完整清单
  清理 refused=[]）、fix10 22/22。各套原始日志见
  `evidence/stage2_fix11_test_*_log.txt`，汇总见
  `evidence/stage2_fix11_regression_summary.json`，SHA256 清单
  `evidence/SHA256SUMS-fix11.txt`。
