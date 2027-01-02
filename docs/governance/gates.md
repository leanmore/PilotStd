# 门禁清单（Gates）

> 本文档是 PilotStd 项目全部门禁的索引。每项门禁在 CI 的 `repo-compliance` job 中执行，失败即阻断合并。
>
> **维护规则**：新增或修改门禁时，必须同步更新本文档。G-031 门禁会检查 `.github/workflows/` 或 `scripts/` 变更时是否更新了本文档。
>
> **入口（2026-10-17 起）**：**`.husky/` 是唯一活入口**——`.husky/pre-commit`（`check_all.sh --fast --guards --local` + SEC-001 / G-013 / Mixin 三项）与 `.husky/commit-msg`（提交信息格式 + G-013 规则 0）。原 根目录原 pre-commit 配置 已 `git mv` 归档为 `docs/archive/pre-commit-config.archived.yaml`：因 `core.hooksPath` 指向 `.husky`，那份配置的 **31 个 hook 从未执行**（详见该文件顶部作废说明）。**不要再 `pre-commit install`，也不要把配置接回 `core.hooksPath`。**

---

## 门禁总览

| 编号 | 名称 | 检查内容 | 阻断条件 | 脚本路径 | 状态 |
|------|------|---------|---------|---------|------|
| G-005 | 日志规范 | `pilotstd/`、`docker/` 代码禁止 `_log()`、裸 `print()`、`print(stderr)`（`pilotstd/templates/` 与 `_core.py`/`logger.py` 排除；ui.md 登记的 2 处 stderr 豁免） | 命中违规写法 | `scripts/check_g_005_log_tags.py` | ✅ 已部署（`--fast` + 2026-10-17 补入 CI `repo-compliance`） |
| G-008 | 依赖完整性检查 | 代码 import 与依赖声明（requirements）一致 | 有 import 无声明或反之 | `scripts/check_dependencies.py` | ✅ 已部署（CI `test-backend` 步骤 `G-008 — Check dependency completeness`） |
| G-009 | CHANGELOG 版本一致性 | `CHANGELOG.md` 版本与 `pilotstd/__init__.py` 的 `__version__` 一致 | 不一致 | `scripts/check_changelog_version.py` | ✅ 已部署（CI `test-backend` 步骤 `G-009 — Check CHANGELOG version consistency`） |
| G-010 | 代码规模控制 | 文件有效代码行≤500行（>400警告）、函数≤80行；>500行阻断时须提供拆分证据 | 文件>500行/函数>80行（拆分证据不足亦阻断） | `scripts/check_g_010_code_size.py` | ✅ 已部署 |
| G-011 | 动态属性完整性 | `self.xxx` 的引用必须有对应的定义或声明（`_done`/`_msg` 后缀识别） | 断裂引用 | `scripts/check_g_011_attr_integrity.py` | ✅ 已部署（`--fast` + CI `test-backend`） |
| G-012 | SQL 列引用 + 注释规范 | ① SQL 字符串里的列必须存在于库（**静态复算**迁移链 schema 后比对；G-062 整改后不再 import `Database`，也不建临时库跑迁移）；② 注释密度与注释语言（`[LANG]` 仅警告不阻断；语言按**词**判定：工具指令/反引号/文件名/代码标识符豁免，只拦英文普通词） | ① SQL 引用不存在的列；② 注释密度阻断项 | `scripts/check_g_012_sql_schema.py`、`scripts/check_g_012_comment_density.py` | ✅ 已部署（`--fast` + 2026-10-17 补入 CI `repo-compliance`；2026-12-05 G-062 改静态 schema，输出与真库逐表逐列一致；⚠️ CI 原有的 `check_schema_consistency.py` 是**另一个脚本**，不可混同） |
| G-013 | 测试联动（变更伴随测试） | 业务目录（`pilotstd/` 下 manager/organizer/download/query/tasks/monitor/wechat_ip/announcement/core/i18n）的公开/高风险私有 API 变更必须带测试变更；**测试变更**含 `tests/**` 与 `web/src/**/*.test.ts`（2026-10-29 B5/A-19） | `[TEST-BLOCK]` 高风险变更无测试 | `scripts/check_g_013_test_coverage.py` | ✅ 已部署（2026-10-17 接入 `.husky/pre-commit`；只挂本地——判据依赖暂存区）。**v2.05**：规则 0（`fix` 必须带测试）改由 `.husky/commit-msg` 用 `--commit-msg-file "$1"` 执行，pre-commit 传 `--no-commit-msg`；**v2.06**：`is_business_file()` 修正——原按 git 路径第一段匹配，而路径是 `pilotstd/manager/...` ⇒ **`pilotstd/` 下所有业务代码从未被检查过**；同时补 `docker`/`scan` 两个目录，测试判据统一为"tests/ 下任一测试变更"（精确映射实测 0/16、文件名启发式 3/16，都会常红）；**v2.27**：变更文件范围不可知时 exit 2（而非静默 PASS）；干净仓库（git 正常返回空）仍 PASS；**v2.28**：新增 `--range BASE...HEAD`（CI 用 `before..sha`，PR 回退 `origin/<base>...HEAD`）并接入 `repo-compliance`，`--no-verify`/直推 main 时不再失守 | **2026-11-21 豁免**：提交信息命中 `\b(fix|bugfix|hotfix|bug)\b` 且**全部改动位于 `docs/` 或 `*.md`**（且改动非空）时，规则 0 放行；含任一代码/脚本/配置路径不豁免。实现 `is_docs_only()`，10 例回归。 |
| G-015 | 相对导入检查 | 所有 import 正确 | 违规 | `scripts/check_g_015_relative_imports.py` | ✅ 已部署 |
| G-018 | UI 敏感字段保护 | 密钥/令牌类字段在 UI 层必须掩码（Password 组件 / `type=password`） | 命中未掩码字段 | `scripts/check_ui_sensitive_fields.py` | ✅ 已部署（CI `test-frontend` 步骤 `G-018 — Check UI sensitive fields protection`） |
| G-025 | 适配器列表一致性 | 查询适配器与公告适配器必须存在且定义 `DISPLAY_NAME`，与列表登记一致（**纯 AST 静态读取** `ADAPTER_TYPE_MAP` 与各适配器模块的 `DISPLAY_NAME`，不 import 适配器；G-062 整改后不再需要 `PYTHONPATH`） | 缺失/模块不可解析/缺 `DISPLAY_NAME` | `scripts/check_g_025_adapters.py` | ✅ 已部署（CI `test-backend`；2026-12-05 G-062 改为纯 AST） |
| G-026 | Docker 挂载黑名单 | `docker-compose.yml` 的挂载不得包含黑名单路径 | 命中黑名单路径 | `scripts/check_g_026_docker_mounts.py` | ✅ 已部署（CI `repo-compliance`） |
| G-027 | Vue 组件 `defineOptions` 检查 | `web/src/{components,views}` 下所有 `<script setup>` 组件必须声明 `defineOptions` | 缺失 | `scripts/check_g_027_define_options.py` | ✅ 已部署（CI + 本地 `--fast`） |
| G-029 | UI 测试联动检查 | `pilotstd/ui/` 变更 → GUI 测试同步更新 | 未同步；显式范围 0 文件 | `scripts/check_g_029_test_coverage.py` | ✅ 已部署（v2.06 修：范围改读 `G029_RANGE`，0 文件不再静默 PASS；映射收敛为 UI） |
| G-030 | 技术债联动检查 | 新增 `# TECH-DEBT:` / `# TODO(debt):` 标记必须同步技术债登记簿 | 新增标记但登记簿未同步 | `scripts/check_g_030_tech_debt.py` | ✅ 已部署 |
| G-031 | 文档同步检查 | 改核心模块 → 文档同步更新 | 文档存在但未同步更新 | `scripts/check_g_031_docs_sync.py` | ✅ 已部署（2026-10-17 核实：脚本存在且已接入 `check_all.sh` 的 `--local`；原标"待创建"是**状态谎报**，实测可阻断） |
| G-032 | 文档健康度守护 | 生成器存活 / 人工层新鲜度 / 交叉引用完整 / 数据源唯一性 四维度 | 任一维度违规 | `scripts/check_g_032_doc_health.py` | ✅ 已部署 |
| G-033 | ADR 完整性检查 | 架构变更须有有效 ADR（非 proposed/draft） | 架构变更但无有效 ADR | `scripts/check_g_033_adr_integrity.py` | ✅ 已部署 |
| G-034 | 覆盖率阈值检查 | 整体行覆盖率 ≥ `pyproject.toml` 的 `fail_under`（当前 **51%**；80% 降级为长期棘轮目标） | 低于阈值或数据缺失 | `scripts/check_g_034_coverage_threshold.py` | ✅ **已接线（v2.04）**：CI `test-backend` 在 pytest（带 `--cov-report=xml`）之后先重生成报告再断言；本地 `check_all.sh --docs` 同序执行。阈值解析与生成器共用 `scripts/_coverage_threshold.py`（单一来源），CI 的 45/58 仅作**作业级下限** |
| G-035 | 测试联动门禁 | 生产代码变更（列数/字段/API接口）时测试断言同步 | 测试中硬编码值与生产代码不一致 | 人工审查 | ⏳ 待创建 |
| G-036 | 文档联动门禁 | 变更触发文档更新规则时，对应文档必须同步变更 | 文档未更新且无合法 N/A 理由 | 人工审查 + pre-commit 提醒 | ⏳ 待创建 |
| G-037 | 触发条件对齐检查 | AGENTS.md 触发条件表与 index.md 条目完全一致 | 存在遗漏或不一致 | `scripts/check_g_037_trigger_alignment.py` | ✅ 已部署 |
| G-038 | 历史遗留错误清零 | 静态检查（Ruff/Mypy）发现的历史遗留错误 | 存在任何未修复的历史遗留错误 | `scripts/check_g_038_legacy_errors.py` | ✅ 已部署 |
| G-039 | 冲突标记检查 | 提交/入库内容不得含 `<<<<<<<` / `=======` / `>>>>>>>` 合并冲突标记 | 命中冲突块或孤立标记 | `scripts/check_no_conflict_markers.py` | ✅ 已部署 |
| G-040 | i18n 硬编码检查 | `web/src/**/*.{vue,ts}` 里不得**新增**写死的中文文案（注释除外；存量走基线） | 超出 `scripts/i18n_hardcoded_baseline.txt` 的行数 | `scripts/check_i18n_hardcoded.py` | ✅ 已部署 |
| G-043 | 敏感端点审计接线 | `docker/api/**/*.py` 中命中敏感清单（S1 凭证生命周期 / S2 权限与身份边界 / S3 不可逆批量销毁）的状态变更端点必须有 `write_audit` | 敏感路由所属模块内无 `write_audit` 调用 | `scripts/check_sensitive_endpoint_audit.py` | ✅ 已部署 |
| G-044 | 术语与禁用词检查 | `notification.*` 作用域内的文案不得命中术语表的 `forbidden` 词组；术语表 `keys` 登记的键三语值必须与登记值严格相等 | 命中禁用词，或术语三语不一致 | `scripts/check_terminology.py` | ✅ 已部署 |

> **按语境豁免（第四层白名单，2026-10-07）**：术语条目的 `alias_exempt_keys` 声明「该别名在这些键的语境下本就是规范用法」（如「消息」在『这是一条测试消息』中指单条内容、「保存」在『保存配置』中指配置写入）⇒ **仅跳过检测 3（别名提示）**；检测 1（禁用词）与检测 2（登记键三语严格相等）**照旧阻断**，故不削弱门禁。当前豁免 6 个键（`notice` 4 + `archive` 2）⇒ G-044 别名提示 **12 → 6 → 0**。专属回归测试：`tests/test_check_terminology.py`（6 例，含 2 例「按语境豁免后禁用词仍阻断」「豁免不影响其它键」的不削弱证明）。
| G-045 | 通知系统覆盖度基线 | **A 类**：每个已注册事件必须 i18n 三语键齐备、**契约四字段合法且 `trigger_file` 物理存在**、安全类事件触发文件含 `write_audit`；**B1–B4**：渠道声明的实现类/自洽性/后端无字面量/前端硬编码棘轮与三层集合一致 | 任一维度缺失（术语登记为跟踪项，`--strict` 才升阻断；B4 已全阻断，基线 0） | `scripts/audit_notification_coverage.py` | ✅ 已部署 |
| G-046 | 通知链路审计 | 通知构建器不得出现空文本风险、不得缺空值守卫、不得静默吞错 | 任一发现（`--strict`，零基线） | `scripts/audit_notification_chain.py` | ✅ 已部署 |
| G-047 | Python 侧 i18n 硬编码检查 | `pilotstd/`、`docker/` 的 **Python 字符串字面量**中不得**新增**写死的中文（**跳过 docstring**——G-012 强制其中文；注释不在 AST 中不计） | 超出 `scripts/i18n_hardcoded_python_baseline.json` 的新增 | `scripts/check_i18n_hardcoded_python.py` | ✅ 已部署 |
| G-048 | 架构文档模块计数一致性 | `docs/architecture/modules/core.md` 的「子模块数」必须等于 `pilotstd/core/` 递归全部 `.py` 数（含 `__init__.py`，不含 `__pycache__`） | 文档数字与实际文件数不符 | `scripts/check_g_048_core_module_count.py` | ✅ 已部署 |
| G-049 | 通知模块防膨胀门禁 | `pilotstd/core/notification/`：`manager.py` **≤340**、`aggregate_buffer.py` **≤400**、`_builders_batch.py` **≤380**、`callback_service.py` / `_builders_system.py` / `_manager_ops.py` **≤350**、`renderer.py` **≤300**（有效代码行，口径与 G-010 一致；静态规格数据表 `*_data.py` 不纳入） | 任一文件有效行超上限（输出文件/当前值/上限） | `scripts/check_g_049_manager_size.py` | ✅ 已部署（A-2，2026-10-18 扩展） |
| G-050 | 静默吞错棘轮 | 三类失败不可见：`except: pass`、`except → return 空/False/None`、`except` 内 `logger.debug`（`pilotstd/`+`docker/`，排除 templates） | 任一文件任一类别计数 > 基线 | `scripts/check_g_050_silent_errors.py` | ✅ 已部署（v2.07；基线 `scripts/silent_errors_baseline.json`） |
| G-051 | API 权限矩阵 | 写操作路由必须有显式 `@require_role("admin")`（或用户白名单/公开白名单），前端 `http.*` 调用必须能匹配到后端路由 | 任一缺口（`--check`） | `scripts/audit_api_matrix.py` | ✅ 已部署（2026-11-05） |
| G-052 | 文档漂移 | `docs/` 中出现的 `/api/...` 必须是真实路由，配置键必须在 defaults/scope，表名必须在迁移中（归档/ADR/债务台账豁免）；**P2-07（2026-11-13）**：另校验 `COUNT_CLAIMS` 里 6 处写死的数字（router 模块/唯一 API 路径/route×method/表数/迁移模块数），声明缺失也阻断。**G-062 整改（2026-12-05）**：配置键/事件/状态枚举改为 AST 静态读取（不 import `pilotstd`），`notification.rules.*` 订阅键由 `EVENT_SPECS` 声明复算 | 任一不存在或数字不符（`check_docs_drift.py`） | `scripts/check_docs_drift.py` | ✅ 已部署（2026-11-05；数字校验 2026-11-13；AST 静态读取 2026-12-05） |
| G-053 | backend 测试 GUI import 守卫 | `tests/test_*.py` 的**模块级** import 不得出现 `pilotstd.ui` / `PyQt6`（`tests/gui/` 与 backend CI 已忽略文件除外） | 任一命中（`check_backend_test_imports.py`） | `scripts/check_backend_test_imports.py` | ✅ 已部署（2026-11-10，U37） |
| G-055 | 设计令牌门禁（棘轮） | `web/src/**/*.{vue,css}` 内**不得新增**可映射到已定义令牌的硬编码视觉样式（颜色 / 字号 / 间距 / 圆角 / 高度 / 行高 / 字重），内联 `style` 同样适用；存量按基线 `scripts/design_token_baseline.json` 放行（只含 C 类分组、B 类 TODO 项与 2 条内联白名单），**A 类必须为 0** | A 类出现；或 B/C 类**超出基线次数**（`check_design_tokens.py`） | `scripts/check_design_tokens.py`（`check_all.sh --fast` + CI `test-frontend`） | ✅ 已部署（2026-11-21；基线 611 条目 / 18 组 / A 0 · B 115 · C 628） |
| G-055（基线） | **2026-11-21 基线收敛**：A-51 消除 3 条后 `B 115→113`、`C 628→627`；P5-1（`--text-on-primary`）后 `B 113→107`，当前口径 `A=0 / B=156 / C=629`；删除 `inline-whitelist` 整组与 C 类 `PendingView.vue width 20px`；`check_design_tokens.py` 复跑 A=0 / B=113 / C=627 / D=0、`[STALE]` 0 条 | 基线为人工维护，禁止脚本自动更新 |
| G-054 | GUI 单文件覆盖率棘轮 | 基线 `scripts/gui_coverage_baseline.json` 里登记的前端**运行时**文件，行覆盖率不得低于基线 0.5pp；纯类型文件（`type_only`）一旦出现可执行行即 FAIL（需升格进棘轮或把代码移出）；**规则**：① 提升覆盖率的 PR **必须在同 PR 内收紧基线**，否则视为未完成；② 文件改名/移动**同 PR 改基线路径，不允许加豁免** | 任一文件下降超缓冲、基线文件从报告消失、`type_only` 出现可执行行（`check_gui_coverage_ratchet.py`） | `scripts/check_gui_coverage_ratchet.py`（CI `test-frontend`） | ✅ 已部署（2026-11-14，P2-08；v2.48 加固） |

| G-057 | 架构层边界 | `pilotstd/{core,manager,query,download,scan,announcement,announce,organizer,pipeline,quality,services,task,tasks,monitor,i18n,constants,legal,llm,compliance,archive_pdf}` 禁止 import `PyQt6`/`PySide6`/`fastapi`/`starlette`/`docker`/`pilotstd.ui`/`pilotstd.platform`；`pilotstd/ui`、`pilotstd/platform` 禁止 `docker`/`fastapi`/`starlette`；`docker/**` 允许 import `pilotstd.*`；基线豁免失效即 FAIL（修复后必须清空） | 未豁免越界或基线失效 | `scripts/check_arch_layers.py` | ✅ 已部署（B0.5，2026-12-02；受控测试 `tests/test_arch_layers_gate.py`）；2026-12-02 v0.252.0 起 V2 已修复、基线清空；2026-12-21 法规合规 P1-A 将 `legal` 加入 `CORE_PACKAGES` 扫描（完整禁 import 清单不变，无基线豁免） |
| G-058 | Win 视觉字面量门禁 | `pilotstd/ui/**/*.py` 与 `main.py` 的**字符串常量**不得写死颜色（hex / `rgb(a)` / `hsl(a)`）；注释与 docstring 不计；允许清单仅 `pilotstd/ui/tokens_generated.py`（生成产物），**不设基线，A 必须为 0**；生成器 `--check` 同时校验 legacy 回滚快照（形态/版本/开关/固定指纹/不得等于生成配色，2026-12-07） | 任一命中（`check_win_visual_literals.py` exit 1）；解析失败/扫描目标缺失亦 FAIL；`gen_win_tokens.py --check` 不一致或 legacy 快照非法 FAIL | `scripts/check_win_visual_literals.py`（`check_all.sh --fast` + CI `repo-compliance`）；`scripts/gen_win_tokens.py --check`（同入口） | ✅ 已部署（2026-12-04，v0.263.0 视觉令牌收口；受控测试 `tests/test_check_win_visual_literals.py` 13 例；2026-12-07 增 legacy 快照受控校验与 QSS 布局尺寸自检 `theme:qss-dims`） |
| G-059 | 站点能力书一致性 | `config/site_capabilities.yaml` 必须：① `schema_version` 为 3.x；② 站点集 == `ALL_ADAPTERS`（24/24，缺/多/重复/未知均阻断）；③ 每站点 v3 必填字段齐全（classification / capabilities / constraints / status，值可为 `unknown`，**不许缺省**；`status.measured_at` 未测为 null）；④ `capabilities.supports_replaces_detail` 逐站等于适配器类属性；⑤ 枚举/类型合法且 `supported_code_systems` 覆盖 `supported_types` 归一化结果；⑥ `measurement_status=measured` 时必须有 `measured_at` 且 `sample_size>0`；⑦ 顶层 `book_version` 必填且为 `YYYYMMDD.N`（真实日期、N≥1，v0.272.0）；⑧ `measurement_status=measured` 时 `status.measurement_a`/`measurement_b`（按 `finished_at` 排序：a=较早、b=较晚）必须存在且结构合法（`run_id`/`started_at`/`finished_at`/`inferred`/计数/`sample_size`/`measured_at`），`a.finished_at <= b.finished_at`，旧字段 `measurement_round1/2` 视为未迁移；测量块校验拆分为 `scripts/site_capability_measurement_check.py`（G-010）。**读取方式：纯 AST 静态解析 registry.py/各 adapter 源码，不 import 任何 pilotstd/adapter/网络库**（`repo-compliance` 作业无 httpx，import 会导致假红） | 任一违规（`check_site_capabilities.py` exit 1）；能力书缺失/无法解析/源码静态解析失败 exit 2 | `scripts/check_site_capabilities.py`（`check_all.sh --fast` + CI `repo-compliance`） | ✅ 已部署（2026-12-04，v0.266.0 能力书 v3；PR #155 修复 import 依赖后为纯 AST；2026-12-07 v0.272.0 增 book_version + measurement_a/b 校验（拆分件守 G-010）；受控测试 `tests/test_check_site_capabilities.py` 50 例，含「阻断 httpx/requests/pilotstd 后仍 exit 0」回归） |
| G-060 | 能力矩阵文档同步 | `docs/reference/adapter-capabilities.md` 必须与 `config/site_capabilities.yaml` **逐字节一致**（由生成器产出，禁止手改；24 行矩阵 + 统计口径 + 备注表；v0.272.0 起统计口径含 `book_version` 与 `measurement_a/b` 说明） | 文档缺失或内容漂移（`gen_adapter_capability_doc.py --check` exit 1）；能力书缺失/无法解析 exit 2 | `scripts/gen_adapter_capability_doc.py --check`（`check_all.sh --fast` + CI `repo-compliance`） | ✅ 已部署（2026-12-04，v0.266.0；2026-12-07 v0.272.0 同步版本号/a-b 口径；受控测试 `tests/test_check_adapter_capability_doc.py`） |
| G-061 | Win UI i18n 文案门禁 | `pilotstd/ui/**/*.py` 字符串字面量**不得残留未翻译的中文 UI 文案**（UI 可见文案须走 `_()/tr()` 三语键）：排除 docstring/属性 docstring、`logger.*` 等日志调用实参、`# i18n-allow` 行、被 `_()/tr()/t()/gettext()` 包裹的字符串；整文件豁免仅 4 个**非 UI** 模块（`_self_check.py` 开发自检 / `table_constants.py` 数据键 / `themes.py` QSS / `download_flow_engine.py` 阶段 2 纯逻辑，理由见 `scripts/win_ui_i18n_baseline.json`）。UI 文案三语必须同步（zh_CN/zh_TW/en 键集一致） | 任一未翻译 UI 中文文案（`check_win_ui_i18n_literals.py` exit 1）；扫描根缺失/基线不可解析/待扫文件语法错误 exit 2 | `scripts/check_win_ui_i18n_literals.py`（`check_all.sh --fast` + CI `repo-compliance`） | ✅ 已部署（2026-12-05，v0.268.0 P1-C 收口；真实仓库 0 违规；受控测试 `tests/test_check_win_ui_i18n_literals.py` 17 例） |
| G-062 | 门禁只读源码硬规则 | **门禁脚本不得在运行期 import 被测业务代码**：`scripts/check_*.py`（含 `scripts/ops/check_*.py`）出现模块级/函数级 `import pilotstd…`/`from pilotstd…`/`import docker…`/`from docker…` 即违规；`importlib.import_module` / `__import__` / `runpy.run_*` / `exec` / `eval` 间接加载业务代码亦违规（仅「明显常量且非业务路径」放行）。门禁一律 AST/文本解析（标准库/工具库 import 不受限） | 任一违规（exit 1）；扫描根缺 `scripts/`/门禁脚本语法错误（exit 2） | `scripts/check_gate_ast_only.py`（`check_all.sh --fast` + CI `repo-compliance`） | ✅ 已部署（2026-12-05，v0.270.0；真实仓库 **57** 个门禁脚本 0 违规；受控测试 `tests/test_check_gate_ast_only.py` 18 例 + 5 门禁改造等价性 `tests/test_gate_ast_refactors.py` 14 例） |
| G-064 | 分支意图注释门禁 | Python AST + TypeScript Compiler AST 全仓（非 diff，生产 `pilotstd/`、`docker/`、`scripts/` 与 `web/src/`）识别 guard/fallback_except/keyword_comment/config_switch/magic_constant/magic_threshold；候选须紧邻 why 注释、`# 无需注释: <理由>`，或命中 `scripts/intent_comment_baseline.json`（仅 C/决定不写 B，file+代码指纹非行号、每条带理由）。基线**只减不增**：新增须 PR 理由+评审，并设 `INTENT_BASELINE_APPROVED=1` 且新条目带 review。G-012 的 3% 密度仅防裸代码，不作质量/注释率指标，不调高 | 任一候选无 why/豁免/基线（exit 1）；基线格式/重复/无理由或相对 base-ref 增长（exit 1）；扫描器/Node+TypeScript 不可用或语法错误（exit 2） | `scripts/check_g_064_intent_comments.py` + `scripts/_intent_comments_web.cjs`（CI `test-frontend` + `.husky/pre-commit`；受控测试 `tests/test_check_g_064_intent_comments.py`） | ✅ 已部署（2026-12-19；全仓 4,288 候选 0 违规（盘点原4,273+门禁脚本自身15）；基线 3,339 唯一指纹，覆盖 C 2,609 + 不写 B 1,236 因同文件同代码指纹折叠；阻断级） |

> G-051 在 CI 的 `repo-compliance` 作业中执行：`python scripts/audit_api_matrix.py --check`（写端点缺显式 admin 或前端死调用即失败）。
| repo-compliance | 入仓合规检查 | 五条入仓标准；另含文本编码门禁：所有 git 跟踪文件不得以 UTF-8 BOM（EF BB BF）开头，PR 标题/正文与 commit message 不得含连续 3 个以上半角问号或 U+FFFD；编码检查在“无新增文件”早退之前执行（`scripts/check_text_encoding.py`，只读 git/事件，不 import 业务代码） | 违规 | `.github/scripts/check-repo-compliance.sh`、`scripts/check_text_encoding.py` | ✅ 已部署（2026-12-18 编码门禁） |

---

## 门禁依赖边界（G-062 硬规则，2026-12-05 起）

> 本节是**不可协商**规则：门禁/门禁测试与「被测业务代码的依赖环境」解耦。违反即 G-062 阻断。

### 规则定义

1. **门禁一律 AST/文本解析**：`scripts/check_*.py`（门禁脚本，含 `scripts/ops/check_*.py`）
   **不得在运行期 import 被测业务代码**——`import pilotstd…`、`from pilotstd…`、
   `import docker…`、`from docker…` 一律违规，**模块级/函数级/try 内都不行**
   （不允许用 `try: import … except ImportError` 把依赖缺失伪装成「可降级」）。
2. **禁止间接加载**：`importlib.import_module(...)`、`__import__(...)`、`runpy.run_path/run_module(...)`、
   `exec(...)`、`eval(...)` 若加载业务代码即违规。判定口径（保守）：
   - 实参全是**字符串字面量常量**且拼接后不含 `pilotstd`/`docker` → 放行（明显常量非业务路径）；
   - 变量 / f-string / 表达式 / 无实参 / 常量含业务路径 → **违规**（无法静态判定即判违规）。
   `ast.literal_eval(...)` / `json.loads(...)` 不是 import 机制，不误报。
3. **允许**：`from __future__`、标准库与工具库（`ast` / `json` / `re` / `pathlib` /
   `sqlite3` 只读 schema 或内存 DDL 回放 / `yaml` 等）。需要业务事实时静态解析源码
   （先例：G-059 读 `registry.py`/adapter 源码、G-052 读 `defaults.py`/`events.py`、
   G-012 静态复算迁移链 DDL）。
4. **不装依赖**：门禁作业（CI `repo-compliance`）**不为其被测代码装运行期依赖**；
   需要新依赖才能跑的门禁视为设计错误，改静态解析，不改 CI 环境。

### 校验方式（机械，无例外清单）

```bash
python scripts/check_gate_ast_only.py    # 0=通过；1=违规；2=扫描根缺失/门禁脚本语法错误
```

接入 `check_all.sh --fast` 与 CI `repo-compliance`。输出逐条 `文件:行: 原因`。
门禁脚本自身语法错误 → exit 2（不允许「解析不了就放行」的假绿）。

### 自测（受控）

`tests/test_check_gate_ast_only.py`（18 例）覆盖：真实仓库 0 违规、构造 `import pilotstd…`
门禁被判 exit 1、干净纯 AST 门禁 exit 0、`importlib.import_module("pilotstd…")` 违规、
语法错误 exit 2、普通 generator（非 `check_*.py`）不被扫描/不误报、`scripts/ops/` 同样扫描。
`tests/test_gate_ast_refactors.py`（14 例）锁 5 个历史违规门禁的改造等价性：以真库/运行期
常量为 oracle，并做「硬阻断 `pilotstd`/`docker` import 的子进程仍 exit 0」反向验证。

### 例外审批

**当前例外清单为空。** 确需运行期 import 被测代码的检查器**不是门禁**：不得命名
`check_*.py`、不得接入 `check_all.sh`/CI 门禁入口。若确需例外：先改本节与 G-062 规则
（说明理由、范围、失效日期），同 PR 增加受控测试，经评审后合入；**禁止**
`# noqa`/`skip`/`continue-on-error`/环境变量开关式的临时绕过。

### 事故背景（为什么规矩化）

- **第一次**（G-059，2026-12-04）：能力书门禁 `from pilotstd.query.adapters.registry import ALL_ADAPTERS`，
  CI `repo-compliance` 作业无 `httpx` → `No module named 'httpx'`，把「环境缺依赖」误判成
  「能力书不一致」（PR #155 假红）。已改纯 AST（v2.75）。
- **第二次**（2026-12-05）：i18n 完整性测试 import UI 常量 → 后端 CI 缺 `PyQt6` 假红（PR #159 已改 AST）。
- **同批清账**：G-012/G-025/G-052/`check_schema_consistency`/`check_channel_schema_parity`
  共 5 个门禁仍在运行期 import `pilotstd`（含 `Database`/`ADAPTER_TYPE_MAP`/`channel_spec`），
  本批全部改为 AST/文本解析（v2.77 记录）。

> **对 `scripts/` 的连带要求**：门禁引用的 `scripts/_*.py` 工具模块同样只能依赖标准库/
> 工具库与本目录工具（如 `_gate_ast_read.py`/`_schema_static.py`/`_docs_drift_facts.py`）；
> `gen_*.py`/`ops/*` 等非门禁脚本不在 G-062 强制范围，但一旦接入门禁入口即按门禁口径要求。

---

## 门禁详细说明

### G-010：代码规模控制

- **检查内容**：Python 文件不超过 500 行，函数不超过 80 行
- **排除目录**：`.git`、`__pycache__`、`node_modules`、`dist`、`build`、`.venv`、`pilotstd_env`、`.mypy_cache`、`.pytest_cache`、`.ruff_cache`、`.qwen`、`.superpowers`、`tests`
- **两档制**：
  - ⚠️ 警告档：文件有效代码行 >400 且 ≤500 → 输出 warning，不强制拆分
  - 🔴 阻断档：文件有效代码行 >500 → 输出 error，exit 1，并要求拆分验证
- **阻断解除条件**（v2，同时满足，缺一不可）：
  1. **拆分证据存在**：同目录下存在 `{原文件名}/` 子目录 **或** `{原文件名}_*.py` 模块文件
  2. **原文件 ≤500 行**：原文件的有效代码行 ≤500
- **拆分证据不校验质量**：空模块/占位文件也视为证据，拆分质量由 PR Review 把关
- **执行方式**：`python scripts/check_g_010_code_size.py`
- **2026-11-29 基线收紧（NEW-45 余项）**：`scripts/g010_warn_baseline.json` 按实测收紧 2 条——`web/src/views/TaskView.vue` 475→472、`pilotstd/manager/facade/_organize.py` 436→417；复跑 `[STALE]` 0 条、`PASS`。

### G-015：相对导入检查

- **检查内容**：所有相对导入指向存在的模块
- **扫描范围**：`pilotstd/`、`docker/`、`web/src/` 下所有 `.py` 文件（`pilotstd/templates/` 模板目录除外；`docker/` 按 PEP 420 命名空间包处理）
- **阻断条件**：存在未受 try/except 保护的无效相对导入 → 阻断（try/except 保护的失效导入仅警告，视为有意的可选依赖回退）
- **执行方式**：`python scripts/check_g_015_relative_imports.py`（已接入 `check_all.sh --fast` 与 ci.yml repo-compliance job）

### G-029：UI 测试联动检查

- **检查内容**：`pilotstd/ui/` 变更时，GUI 测试同步更新
- **映射规则**：`pilotstd/ui/` → `tests/gui/`、`tests/test_ui*`、`tests/test_windows_tray*` 任一
- **为何只管 UI**（v2.06）：parser / query.adapters / scanner 等目录**已由 G-013 覆盖**（2026-10-17 修好 `pilotstd/` 识别后）；原精确映射（`tests/test_parser.py` 等）实测 **2/2 假阳性**——改动方实际写的是 test_exact_matcher.py 等按功能命名的测试。一个文件只由一条门禁判定，避免两套规则互相打架
- **范围取值**（v2.06）：CI 传 `G029_RANGE=<before>..<sha>`；`before` 全零（新分支）回退 `origin/<base>...HEAD` 再 `HEAD~1..HEAD`；**显式范围 0 文件 → FAIL**（原用 `origin/main..HEAD`，直推 main 时恒空 ⇒ 打印"无变更文件 PASS"的假绿）
- **阻断条件**：UI 变更但测试未同步 → 阻断
- **执行方式**：`python scripts/check_g_029_test_coverage.py`（CI `repo-compliance` job）

### G-030：技术债联动检查

- **检查内容**：检测本次变更中**新增**的 `# TECH-DEBT:` / `# TODO(debt):` 标记（仅增量，忽略存量与文档文件）
- **联动要求**：新增标记的同次提交必须包含技术债登记簿（`docs/technical-debt.md`，唯一数据源；旧簿已于 2026-09-27 废止归档）的变更
- **阻断条件**：检测到新增标记但登记簿未同步变更 → 阻断
- **执行方式**：`python scripts/check_g_030_tech_debt.py`（ci.yml repo-compliance job 部署）

> **v2.27**：变更文件范围不可知时 exit 2（而非静默 PASS）；干净仓库（git 正常返回空）仍 PASS。

### G-031：文档同步检查

**2027-01-01 GOV-04 缓存归属拆分（scripts 基线联动）**：`scripts/design_token_baseline.json` 删除已删旧缓存组件的 2 条 C 类过期条目（`layout-dimension`/`relative-unit`，C 567→565），`scripts/intent_comment_baseline.json` 删除其 1 条过期条目；G-055/G-064 门禁脚本与规则未改，基线只减不增、两门禁仍 PASS。本行按 G-031 同步登记（`scripts/` → 本文件，并联动 `docs/governance/README.md`）。

**2026-11-29 版本号前跳语义修复补记**：`.github/workflows/ci.yml` 的 `version` job 语义修正——并行车道集成会让 main 的 `VERSION` **前跳**（实测最后 tag `v0.215.0`、`VERSION=0.224.0`），而旧校验只接受「按提交类型逐级 +1 算出的期望值」（0.216.0），把合法前跳判红 → main 无法打 tag/发镜像。现规则：**前跳合法、回退非法、同版本无变更不算 bump**；Bump 步骤以仓库 `VERSION` 为权威（`scripts/version.py --release --base`），Verify 步骤校验三要素（VERSION > 最后 tag、CHANGELOG 顶部有 `## v<VERSION>`、`__init__.__version__` 一致），tag/镜像/Release 都用该权威版本。判定抽成 `scripts/version.py::resolve_release_version` 与 `scripts/bump_version.py::verify_release`（可单测，回归 `tests/test_version_forward_jump.py` + `tests/test_ci_version_tag_step.py`），教训见 `docs/ci-lessons.md`「版本号前跳」节。本行同时是 `scripts/`、`.github/workflows/` 与 `docs/` 三类变更的 G-031 同步登记。

**2026-11-29 G-052 \--fix\ 事故与修复**：\check_docs_drift.py --fix\ 曾因回调返回全文导致文档成倍膨胀（03/19/20 被污染，已回滚到干净版本并修正计数）；现只替换匹配片段，新增「输出不变+幂等」单测与 \docs/\ 防膨胀守卫。

**2026-11-29 G-052 计数声明自愈**：`check_docs_drift.py --fix` 可按 `COUNT_CLAIMS.expected()` 自动重写文档里的路由/事件/迁移计数（只改数字不改句式；声明缺失仍阻断）。

**2026-11-28 聚合搜索 P1 补记**：新增 `scripts/ops/smoke_aggregate_online.py`（线上短窗口冒烟：版本闸门 → 临时开 `query.aggregate.enabled` → 3 条查询 → finally 关回 + 409 复验）；本脚本只读业务数据，唯一写操作是配置开关且必然恢复。

**2026-11-27 聚合搜索 P0 补记**：新增 `scripts/query_aggregate_matrix.py`（3 站矩阵验证，默认离线、`--live` 联网）；`pilotstd/query/aggregation.py` 的 `AggregationService` + `GET /api/query/aggregate`，配置 `query.aggregate.enabled`（2026-11-29 投产起默认开启；此前默认关闭）。

**2026-11-26 阶段二补记**：`scripts/ops/probe_v0207.py` 的 A-40 复查排除 `event_type='test'`（管理员测试消息不是系统事件）；`scripts/` 变更按 G-031 同步本文件与 `docs/governance/README.md`。

**2026-11-26 D-1 补记**：`web/src` 的 overlay/阴影字面量令牌化（`--ds-overlay-*`/`--ds-shadow-*`，零视觉：四页截图像素差异 0）；`scripts/design_token_baseline.json` 同步收紧（过期提示 14→0）。

**2026-11-26 批次 14 验收补记**：`scripts/ops/probe_pending_paths.py` 的 `mass_delete_guard` 判据改为「缺失行已全部标 `file_missing` → 幂等 no-op → PASS」，批次 12 后不再误报阻断；实测 `probe_v0207 11/11`、`probe_all 45 通过/0 失败`、`probe_batch1 10 通过/0 失败`。

**2026-11-26 NEW-47 补记**：`.github/workflows/ci.yml` 的 `test-backend` 改为「首跑失败→只重跑失败用例一次→summary always 写 step summary」；真失败仍红（`tests/test_ci_backend_flake_guard.py` 锁定）。

**2026-11-29 NEW-47 加固补记**：nodeid 解析抽到 `scripts/ci_failed_nodes.py`（可单测，`tests/test_ci_failed_nodes.py` 锁定模块级/测试类/参数化三类还原），workflow 改用 `mapfile` + bash 数组按行传递——本仓含空格的参数化 nodeid 约 250 个，旧写法 `pytest $(cat ...)` 会被词分割导致重跑直接报错；summary 增加重试结果（`RETRY_OUTCOME`）以区分「flake 已消化」与「真失败」。配套 `tests/test_ci_backend_flake_guard.py` 增 3 例静态契约。

**2026-11-26 v0.207.0 验收脚本**：新增 `scripts/ops/probe_v0207.py`（只读，自动核对版本/状态口径/数据治理/统计四组共 11 项），配套 `tests/ops/test_probe_v0207.py`（3 例：全绿/旧版本/口径回退）。该脚本不参与任何门禁模式，属部署验收入口。ersion.py 对齐补记**：scripts/version.py 计算版本时同样跳过 infra scope（ci/docs/test/build/ops），与 check_version_bump.py 同口径，避免「版本想 bump / 门禁豁免」互相矛盾。

**2026-11-26 tag 身份补记**：`.github/workflows/ci.yml` 的 tag 步骤显式配置 committer 身份（`git tag -a` 必需；原 commit 步骤删除后身份配置一并丢失，导致 CI 发布 tag 失败）。

**2026-11-26 版本门禁修正**：`.github/workflows/ci.yml` 的「版本号 bump 校验」改为仅 `pull_request` 事件强制（push 事件交给 version job 的发布三要素校验 `bump_version.py --check --base`，见 2026-11-29 版本号前跳语义修复），避免把已合并 PR 的 feat/fix 提交重复判违规。

**2026-11-25 适配器节点 A2 补记**：新增 `scripts/smoke_adapters.py`（4 站冒烟，默认离线、`--live` 联网），离线一致性由 `tests/test_adapter_site_conformance.py` 锁定；福建站仍 BLOCKED（全端口 TCP 超时）。该脚本**不参与任何门禁模式**，与 `scripts/encrypt_config_secrets.py` 同为运维/诊断脚本。发布 tag 步骤补记**：.github/workflows/ci.yml 的 tag 步骤先 git fetch origin main 再判祖先（浅克隆下 origin/main 引用可能不存在）；教训见 docs/ci-lessons.md。A-52 方案 a 补记**：清理 **32 处死 fallback**（`var(--已定义令牌, 字面量)` → `var(--令牌)`，令牌在四主题均有定义 → 视觉零变化）；同步 `scripts/design_token_baseline.json` 收紧基线（G-055 过期提示 62 → **0**）。

**2026-11-25 适配器节点 A2 补记**：新增 `scripts/smoke_adapters.py`（4 站冒烟，默认离线、`--live` 联网），离线一致性由 `tests/test_adapter_site_conformance.py` 锁定；福建站仍 BLOCKED（全端口 TCP 超时）。该脚本**不参与任何门禁模式**，与 `scripts/encrypt_config_secrets.py` 同为运维/诊断脚本。

**2026-11-25 版本号流程补记**：`scripts/bump_version.py` / `scripts/check_version_bump.py` 引入后，探针与发版测试不得写死版本号（`tests/ops/test_probe_scripts.py` 已改为动态读取 `VERSION`）。

**2026-11-25 补充（版本号流程修复同批）**：`scripts/`（门禁/发布脚本）与 `.github/workflows/`（流水线定义）的变更必须同批更新本文件；本次新增 `scripts/bump_version.py`（PR 内 bump）与 `scripts/check_version_bump.py`（feat/fix 必须同批改 `VERSION` 的门禁），并把 `version` job 的直推 main 逻辑改为「校验 + 只在已在 main 的提交上打 tag」（杜绝孤儿 tag）。

- **检查内容**：核心模块变更时，对应文档同步更新
- **事实归属判据**（本条门禁的设计依据）：文档是代码的另一层简写，唯一价值是与代码一致。因此只问一句——**这次变更改变了哪个事实？承载那个事实的是哪份文档？** 是则必须同批同步，不是则门禁不该管。据此，每个变更文件按**最长匹配前缀**归属**唯一**目标文档（一份事实只由一份文档承载），避免"改了 `pilotstd/scan/parser/` 还要顺带碰 `scan.md`"这类形式联动。
- **映射规则**（与 `scripts/check_g_031_docs_sync.py` 的 `DOC_SYNC_MAP` 逐条对应；源前缀必须是仓库内真实存在的路径，否则该条永不触发 = 死映射/门禁假绿；目标文档必须是承载该源路径事实的那一份）：
  - `pilotstd/scan/parser/` → `docs/architecture/modules/parser.md`（parser.md 自述模块路径即此，核心类 `StandardParser`）
  - `pilotstd/query/adapters/` → `docs/architecture/modules/query.md`
  - `pilotstd/scan/` → `docs/architecture/modules/scan.md`（scan.md 自述模块路径即此）
  - `pilotstd/ui/main_window/` → `docs/architecture/modules/ui.md`
  - `pilotstd/manager/` → `docs/architecture/modules/manager.md`（manager/facade/_scan.py 属此，不再牵连 scan.md）
  - `pilotstd/core/` → `docs/architecture/modules/core.md`（**2026-09-25 补入**，原为已知缺口：core.md 自述"G-031 映射 `pilotstd/core/`"却不在表里，改任何 core 文件都不触发同步）
  - `pilotstd/announcement/` → `docs/reference/announcement-pipeline.md`（**2026-09-25 补入**，该文档即 AGENTS.md §八 8.2 指定的回写目标）
  - `pilotstd/download/` → `docs/reference/download-pipeline.md`（**2026-09-26 补入**，技术债 #24：该目录此前不在表里，改下载适配器不触发任何文档同步——#21 的三处流程变化只写进了代码 docstring；新建的 download-pipeline.md 承载 hcno 权威来源 / 端点族 `/bzgk/std/*` / 步骤链 / 历史事故 / 防回归测试清单）
  - `scripts/` → `docs/governance/gates.md`
  - `.github/workflows/` → `docs/governance/gates.md`
  - `docs/governance/` → `docs/governance/README.md`
  - `docs/adr/` → `docs/adr/README.md`（**仅新增/删除/重命名**时要求同步：改 ADR 正文只影响该 ADR 自身，"有哪些决策"这份清单并未变化）
- **已知缺口**：无（2026-09-25 起原两条缺口已补；2026-09-26 再补第三条；映射共 **12 条**，自检脚本可验证"源前缀与目标文档均存在"，确保无死映射）
- **机器生成产物豁免**：`docs/governance/capabilities_registry.md`（由 `scripts/generate_capabilities.py` 生成，且已登记在 `docs/governance/README.md` 索引中）**单独**变更时不要求同步 README —— 重生成只改时间戳/行号，不改变索引语义；AGENTS.md §七 又强制其随 `pilotstd/core/`、`docker/api/` 变更一并提交，若不豁免，则每次重生成都会撞上本条规则，只能做装饰性改动或绕过门禁。同批若还含 `docs/governance/` 下的人工文档变更，仍按上表阻断；豁免命中时输出 `[G-031] SKIP: ...`，不静默跳过
- **阻断条件**：目标文档存在但未同步更新 → 阻断；目标文档不存在 → 按模式处理，`block` 同样阻断、`warn` 仅告警（当前 12 条均为 `block`，且 12 个目标文档均已存在）
- **执行方式**：`python scripts/check_g_031_docs_sync.py`
- **文档检索工具**（2026-11-07）：`scripts/find_docs.py` 是只读检索工具，不是门禁；它用于任务开始前按关键词找文档。按本表 `scripts/` → 本文件的映射，新增该脚本时同步登记本条；检索结果仍需人工打开原文确认，不能替代 G-031/G-037/G-052。
- **令牌审计工具**（2026-11-21）：`scripts/audit_design_tokens.py` 是只读审计工具，**不是门禁**；扫描 `web/src` 下 `.vue`/`.css` 的硬编码视觉字面量，按 A/B/C/D 四类归档，并刷新 `docs/design-token-audit.md` 的生成区块（`<!-- AUDIT:BEGIN -->`…）。按本表 `scripts/` → 本文件的映射，新增该脚本时同步登记本条；它的**阻断形态**是 G-055（棘轮门禁，只拦新增），二者共用同一套分类函数。

> **v2.27**：变更文件范围不可知时 exit 2（而非静默 PASS）；干净仓库（git 正常返回空）仍 PASS。

### G-032：文档健康度守护

- **检查内容**：四维度守护
  1. 生成器存活：STATUS.md / coverage-report.md 的 AUTO-GENERATED 标记与时间戳（无标记首跑赦免）
  2. 人工层新鲜度：人工维护文档按类别分级检查最后修改时间（30/60 天宽限期）
  3. 交叉引用完整性：文档引用的文件路径存在性
  4. 数据源唯一性：STATUS.md 人工区禁止裸覆盖率/测试数（可标记 `[legacy-manual]` 豁免）
- **阻断条件**：任一维度错误（警告不阻断）
- **执行方式**：`python scripts/check_g_032_doc_health.py`（ci.yml repo-compliance job 部署）

> **CI 环境行为说明**：
>
> 本门禁在 CI 环境（GitHub Actions）中的校验强度低于本地环境，原因如下：
> - `STATUS.md` 设计为**本地状态文件，不入仓库**（文件头自述"本地状态文件，不入仓库"，见仓库根目录 `STATUS.md`）
> - CI 全新检出时没有 `STATUS.md` 文件，因此该门禁的维度1（STATUS.md 标记新鲜度）和维度4（STATUS.md 人工区完整）自动放行（缺失即警告）
> - CI 中实际生效的是：`coverage-report.md` 的标记新鲜度 + 人工层新鲜度 + 交叉引用等
>
> 这是**设计决策**，非功能缺陷。如需在 CI 中获得完整校验，需改变 `STATUS.md` 的设计（纳入版本控制），此决策不在当前范围。

### G-033：ADR 完整性检查

- **检查内容**：ADR 编号连续、历史 ADR 未被修改；**编号唯一性**——同一 `ADR-0NN` 前缀只能对应一个文件（R-001：编号不得复用）
- **扫描范围**：`docs/adr/ADR-*.md`
- **阻断条件**：
  - 编号不连续 → 阻断
  - 历史 ADR 文件被修改 → 阻断
  - 同一 ADR 编号被 >1 个文件占用 → 阻断（2026-10-17 新增；该断言不依赖 git diff，任何场景先执行）
- **执行方式**：`python scripts/check_g_033_adr_integrity.py`

> **v2.27**：变更文件范围不可知时 exit 2（而非静默 PASS）；干净仓库（git 正常返回空）仍 PASS。

### G-034：覆盖率阈值检查

- **检查内容**：整体行覆盖率 ≥ `pyproject.toml` 的 `[tool.coverage.report] fail_under`（当前 **51%**）
- **阈值口径**：唯一权威＝`pyproject.toml` 的 `fail_under`；CI `test-backend` 的 `--cov-fail-under=45` 与 GUI 作业的 `--fail-under=58` 是**作业级下限**（收集范围不同，故意更宽松）；**80%** 是长期棘轮目标，不是当前门槛
- **数据来源**：`docs/testing/coverage-report.md`，且必须由**本次** `coverage.xml` 重新生成（v2.04 起不再接受陈旧快照）
- **阻断条件**：
  - 文件不存在 → 阻断
  - 解析不出覆盖率数据 → 阻断
  - 覆盖率 < 阈值 → 阻断
- **执行方式**：
  - CI：`test-backend` 的 pytest 带 `--cov-report=xml`，随后 `python scripts/generate_coverage_report.py` → `python scripts/check_g_034_coverage_threshold.py`
  - 本地：`bash scripts/check_all.sh --docs`（报告生成后立即执行）
  - 阈值解析实现：`scripts/_coverage_threshold.py`（与生成器共用，避免再次出现四套口径）
  - **2026-11-29（CI 提速分层）**：`test-backend` 拆 fast/full 两层后，本步骤只在 **full 层**执行
    （`if: steps.tier.outputs.tier == 'full'`），同时 full 层保留 `--cov-fail-under=45`；
    fast 层是子集、覆盖率必然低于全量阈值，故不设阈值（否则是结构性假红）。
    **阈值口径与阻断强度不变**：main push / 每日定时 / PR `ci:full` 标签下仍双重阻断。
    fast/full 的分层清单与依据见 `scripts/ci_test_tiers.py`（唯一事实来源）与 `docs/ci-lessons.md`。

### G-050：静默吞错棘轮

- **检查内容**：生产代码（`pilotstd/` + `docker/` + `scripts/`，排除 `templates/` 与 `scripts/archive/`）中三类"失败不可见"——`except` 体只有 `pass`、`except` 体只有 `return` 空/False/None、`except` 体内 `logger.debug`
- **基线**：`scripts/silent_errors_baseline.json`（按文件 × 类别计数；**2026-11-13 重算（P2-10 批 2）**：pass **46** / return **48** / debug **70**，合计 **164**；批 1 前 168）
- **阻断条件**：任一文件任一类别当前计数 > 基线 → 阻断；< 基线仅 WARN（提示收紧基线）
- **执行方式**：`python scripts/check_g_050_silent_errors.py`（`check_all.sh --fast` 与 CI `repo-compliance`）
- **识别口径（2026-11-09 修正，U34-E1）**：`debug` 类识别 `logger`/`log`/`logging`/`*_log` 以及 `self.log`/`self.logger`/`_core.log` 等接收者（原只认 `Name("logger")`）；遍历 handler 时**剪掉内层 `except` 与函数/lambda 体**（原 `ast.walk` 会把内层 handler、内层函数的 debug 重复算到外层）；`return` 类同时识别 `set()`/`list()`/`dict()`/`tuple()` 无参构造（原先只认字面量）。
- **背景**：体检 D-8/D-9/D-10。存量 91 处已分批修复并带测试；剩余 165 处中 **40 处为迁移文件**（P-106 不可改），**125 处非迁移已进入 triage**（批 1 处理 50 条：3 条升 warning + 47 条 allowlist，见 `docs/debt/p2-10-silent-errors-triage.md`）

**P2-10 triage 进度（2026-11-13）**

- 批 1 已做（50 条）：`docker/_static_token.py`（静态令牌落库失败）、`docker/scheduler.py`（备份目录不可读）、`pilotstd/core/config/manager.py`（`.bak` 回滚失败）三处 `debug`/空 `return` 升 `warning`；其余 47 条按"回退即预期行为/热路径防刷屏"allowlist，逐条理由见 `docs/debt/p2-10-silent-errors-triage.md`。
- 批 2 已做（scripts 22 条，21 allowlist + 1 升可见）：`scripts/check_g_013_test_coverage.py` 读 commit message 失败改为 stderr `[WARN]`（空消息会让"fix 必须带测试"规则失效）；其余为"读文件/解析失败→保守回退，语法错误由 ruff 兜底"。
- 批 3 已做（query 19 + wechat_ip 5 + scan 4 = 28 条，**全部 allowlist**）：网络/解析/浏览器回退的失败由上层结果暴露，逐条升 warning 会在批量查询时刷屏；基线保持 164 不变。
- 基线随批收紧 168 → 164；批 1 新增 `tests/test_p2_10_silent_error_triage.py` 3 例锁定 warning。
- 剩余 28 条：`pilotstd/ui/`（批 4）。

**G-050 已知局限（2026-11-09）**

- **多语句 handler 不识别 `return` 类**：`except: logger.info(...); return None` 这类多语句 handler 不计入 `return` 类，当前 3 处（`pilotstd/manager/facade/_query_subsystem.py`）。理由：单语句口径有意过滤「补救动作」，放宽会制造噪声；且 `info` 级在生产日志中**可见**，不属"失败不可见"。
- **同一 handler 多条 `debug` 只算 1**：基线口径偏松（修掉 3 条中的 1 条计数不变），但不影响「新增即阻断」的漏报检测。
- **基线按文件路径键控**：文件改名/拆分后新路径从 0 起算 → 必然超基线，**纯重构会假红**。触发时需人工确认是「真新增」还是「路径变化」。
- **`SyntaxError` 文件静默跳过**：语法坏文件不计数，依赖 ruff / G-038 等其他门禁兜底。
- **`scripts/` 已纳入（2026-11-09，E2-batch2）**：门禁/检查器自身也受棘轮保护（它们吞错会直接制造假绿）。`scripts/archive/` 是历史探针/一次性脚本，按前缀排除。纳入前先修了 9 处「读文件失败静默跳过」（加 `[WARN]` 后 handler 变多语句，不再被三类计入），故基线只增加真正未修的 A 类条数。

**G-050 裁定：except: continue 不纳入第 4 类（2026-11-09）**

- **except: continue 不纳入 G-050 第 4 类**（2026-11-09 裁定）：全库 52 处 `except → continue` 中 **73%（38/52）是批量循环的合理跳过**（试下一个日期格式/候选 URL、跳过坏 JSON 行），AST 无法区分"合理跳过"与"吞错"；这 38 条**不进门禁、不进基线**，维持现状；
  **B 类 8 条**（`scripts/` 门禁"读文件失败静默跳过"）**已单独加 `[WARN]`**（E-fix-scripts 已落地），不依赖本门禁；
  **若未来新增 `continue` 需要判定，人工 review。**
- **判定依据**：`docs/.local/U34-E3-triage.md`（52 条逐条分类：A 合理跳过 38 / B 吞错 8 / C 一次性脚本 6 / D 待确认 0）。

### repo-compliance：入仓合规检查

> **E-5（2026-10-18）**：`scripts/check_no_migrating.sh` 原先**无任何调用方**（写了门禁不运行），现已接入 CI `repo-compliance` 与本地 `check_all.sh --fast`；governance-check.yml 触发条件补 `push: branches [main] + docs/governance/**`，直推路径不再跳过治理文档检查。
> **E-1（2026-10-18）**：`generate_capabilities.py --check` 接入同一批步骤——能力矩阵未随代码更新即阻断（忽略时间戳），AGENTS §七从"文字约定"变为可执行门禁。

- **检查内容**：五条入仓标准（白名单/黑名单/文件名模式/根目录/路径守卫）
- **数据来源**：`docs/governance/file-inclusion-criteria.md`
- **阻断条件**：任一规则违规 → 阻断
- **执行方式**：`bash .github/scripts/check-repo-compliance.sh`

### G-035：测试联动门禁

- **触发条件**：以下任一生产代码变更时触发
  1. 函数签名变更（参数增减、类型变更）
  2. 数据结构变更（INSERT 列数变更、字段新增/删除）
  3. API 接口变更（路由、参数、返回格式）
  4. 常量/枚举值变更
- **检查方式**：扫描 `tests/` 中相关测试文件，检查硬编码值/断言/常量是否与生产代码一致
- **阻断条件**：测试中存在与生产代码不一致的硬编码值 → 阻断
- **执行方式**：由执行者在提交前人工审查（后续可脚本化）
- **N/A 处理**：不涉及上述触发条件时可跳过，须在交付报告中说明原因
- **历史案例**：2026-07-18 matcher.py INSERT 从 10 列扩至 15 列，`test_announcement_matcher_full.py` 中 `len(row)` 和测试数据元组未同步更新

### G-036：文档联动门禁

- **触发条件**：参考 AGENTS.md R-004（联动改）及"同步更新文档"触发规则表：
  1. API 行为变更 → `docs/architecture.md`
  2. 数据库表结构/查询逻辑变更 → `docs/architecture.md`
  3. 工具链配置变更 → `docs/development.md` 或 `docs/ci-lessons.md`
  4. 新增或修改 E2E 测试 → `docs/testing/e2e-test-manifest.md`
  5. 新增或修改 Handler/Engine 范式 → `docs/guides/*.md`
  6. 架构决策 → `docs/adr/`
  7. 门禁规则新增/修改 → `docs/governance/gates.md`
- **检查方式**：提交前检查本次修改是否触发上述规则，确认对应文档是否有变更
- **阻断条件**：触发规则但对应文档未更新且无合法 N/A 理由 → 阻断
- **执行方式**：由 pre-commit hook 输出文档联动提醒（不阻断），CI 中由 G-031 阻断
- **N/A 处理**：允许 N/A，须写明原因（如"仅修改内部实现，对外接口不变"）
- **与 G-031 的关系**：G-031 是自动化执行脚本，G-036 是规则定义。G-036 定义"何时需要更新文档"，G-031 执行检查

### G-037：文档生命周期对齐检查

- **检查内容**：三维度守护——① 读取侧双向对齐：比对 `AGENTS.md` 8.1"读文档触发条件表"与 `docs/index.md` 文档索引条目；② 回写侧存在性：`AGENTS.md` 8.2 回写清单列出的文档物理存在；③ 回写侧覆盖完整性：8.1 中标记为「代码说明书」的文档与 8.2 回写清单完全一致。
- **阻断条件**：任一维度违规 → 阻断（索引遗漏 / 回写文档缺失 / 代码说明书漏同步）。
- **执行方式**：`python scripts/check_g_037_trigger_alignment.py`

### G-038：历史遗留错误清零

- **检查内容**：运行 Ruff 和 Mypy 静态检查，扫描项目全量代码。
- **阻断条件**：发现任何历史遗留的 lint 或类型错误 → 阻断。禁止使用 `# noqa` 或 `--add-noqa` 静默历史错误。执行者必须当场修复代码，确保零错误后方可继续提交流程。
- **CI 门禁**：`ci.yml` test-backend job 中运行 `ruff check pilotstd/ docker/ tests/ scripts/ --output-format=github`，位于后端测试之前（fail-fast），失败即阻断 PR。
- **基线**：0 errors（2026-08-14，commit `594ab8f2`）。
- **策略**：零容忍，任何新增的 lint 错误（F841/E501/E702/F401/I001 等）直接在 PR 阶段被 CI 拦截。
- **执行方式**：`python scripts/check_g_038_legacy_errors.py`

---

### G-039：冲突标记检查

**检查内容**：禁止把合并冲突标记提交入库——命中「一行以 7 个 `<` 开头且其后存在一行以 7 个 `>` 开头」的**冲突块**，
或**孤立**的 `<`/`>` 标记行，即阻断。块内以 7 个 `=` 开头的行一并报告（`=======` 在 Markdown 里是合法的 Setext 标题下划线，
**只在成块时**才算违规，避免误伤）。

**扫描范围**（优先级）：显式路径参数 > 暂存区（`git diff --cached`，pre-commit 场景）> 全库已跟踪文件（`git ls-files`，CI 场景）。
**排除**：`.gitignore` 忽略的文件；`WHITELIST_NAME_SUFFIXES`（仅限“用于测试本门禁自身”的 fixture 文件名）。

**起因**（2026-09-26）：一次多分支合并中，解析脚本断言失败后同一条命令里的 `git add` + `git commit` 仍然执行，
产生了**带冲突标记的合并提交**，而它通过了当时 pre-commit 的**全部**门禁——在此之前没有任何机制能拦住这类提交。

**执行方式**：`python scripts/check_no_conflict_markers.py`（已在 `check_all.sh --fast` 与 CI `repo-compliance` 接入）；
受控测试：`tests/test_check_no_conflict_markers.py`（8 例：正常文件 / 冲突块 / 孤立标记 / Setext 下划线不误伤 / 白名单 / CLI 退出码 / 自扫描 / 二进制跳过）。

---

### G-040：i18n 硬编码检查

**检查内容**：扫描 `web/src/**/*.vue`、`web/src/**/*.ts`，去掉注释后若某行出现**中日韩统一表意文字**
（U+3400–U+9FFF、U+F900–U+FAFF），即记一处；只有**超出基线**的部分才阻断。输出格式为 `文件:行号: 片段`。

**排除**：`*.test.ts` / `*.spec.ts` / `*.d.ts`、`web/src/locales/`（语言包本体）、`node_modules`、`dist`。
**豁免**：① 注释（**行首与行尾** `//`、`/* */`、`<!-- -->` 都不计）；② 行内标记 `i18n-allow`——本行或上一行含该注释即跳过
（用于与后端中文状态值比较、开发日志、审计元数据等确不需翻译的文案）；③ 存量基线；
④ **路径级豁免**（仅精确路径，不按前缀/通配）：`EXCLUDE_FILES`=语言包本体（如 `web/src/lib/primevueLocale.ts`，
文件内已含三语，属本地化数据）。（v1.23 曾并存 `EXEMPT_DEAD_CODE`=死代码豁免；该批死代码已于 v1.24 删除，豁免随之取消。）

**注释识别口径**（v1.23 起）：改为**字符串状态机**逐字符判定——只有"知道自己在不在字符串里"才能区分
`'#065f46', // 深绿…`（真行尾注释 → 抹掉）与 `'https://x/y 中文'`（字符串内的 `//` → 不截断）。
`tokenize` 只适用于 Python 源码（本门禁扫 `.vue`/`.ts`），纯正则无法可靠判定引号配对。单/双引号串按 JS 语义
**不跨行**（遇换行复位），反引号模板串允许跨行。同一处修复还消除了旧 `/*…*/` 正则的**漏报**：`accept="image/*"`
里的 `/*` 会与后面任意 `*/` 配对、把中间整段真实文案抹平（实测漏掉 3 行）。

**存量基线**：`scripts/i18n_hardcoded_baseline.txt`，格式 `<相对路径>::<行数>`。设计原则是**只拦新增**：
- 文件不在基线里且有中文 → 全部算违规（新文件必须一开始就走 i18n）；
- 文件在基线里但**行数变多** → 只报多出来的行（同一文件里新写死的中文照样拦得住）；
- 文件在基线里但行数变少 → 只打印 `[STALE]` 提示（不阻断），可跑 `--update-baseline` 收紧基线。

**起因**（2026-09-26）：`web/src/views/settings/SettingsTabSchedule.vue` 整页 0 处 `useI18n` / `t()`，
文案全是硬编码中文（用户切到 en 界面仍是中文），而当时**没有任何门禁**能拦住——`check_i18n_key_count.py`
只比对 locales 的顶层 key，与“组件是否真的用了 i18n”无关。同一轮还发现三语存在 9 个叶子键漂移
（zh-CN 缺 5 个 `nav.*`、zh-TW/en 各缺 4 个 `home.*`），遂把该脚本升级到 v1.1.0 增加**叶子键路径**对齐检查。

**执行方式**：`python scripts/check_i18n_hardcoded.py`（`check_all.sh --fast` 与 CI `test-frontend` 步骤均已接入）；
辅助模式：`--report`（存量排行，供专项清理排期）、`--update-baseline`（偿还后收紧基线）、`<file|dir>`（只扫指定目标）。
受控测试：`tests/test_check_i18n_hardcoded.py`（**19 例**：干净文件 / 模板硬编码 / 脚本硬编码 / 三类注释 /
`https://` 不误判 / **尾随 `//` 注释不报** / **字符串内 `//` 仍报** / **`/*` 不再吞代码** /
`i18n-allow` 行内与上一行 / 排除规则 / **路径级豁免生效且不波及其它文件** / 基线内通过 / 只报超出部分 /
基线过期不阻断 / 更新基线 / report 不判失败 / 仓库自检）。

**存量（B0 前置清理后，2026-09-27）**：基线 **897 行/76 文件 → 786 行/61 文件**（−111）。分解：
① 注释口径修复 −48 行（行尾 `//` 误报，19 个文件）+3 行（旧 `/*…*/` 正则漏报，`SettingsTabAppearanceMixed.vue`）；
② 路径豁免 −43 行/3 文件（语言包 16 + 死代码 27）；③ `i18n-allow` −23 行（后端中文状态值 9 + 开发日志 12 + 审计元数据 2）。

**存量（v1.24 删除死代码后）**：门禁口径**仍为 786 行/61 文件**——被豁免的 3 个文件从不进基线，删掉其中 2 个自然不改变基线；
但**源码里的中文实际减少 27 行**（`types/dashboard.ts` 24 + `constants/sourceMapping.ts` 的 `SOURCE_LABEL` 3），
即按「含豁免文件」计的真实存量 829 → **802** 行（语言包本体 16 行仍在）。

**存量（批 1 通知域 i18n 化后，2026-09-27）**：基线 **786 行/61 文件 → 627 行/57 文件**（−159）。本批清零 4 个文件（A 类文案全部改走 `t()`）：
`NotificationConfig.vue` 77→0、`NotificationLogsView.vue` 72→0、`NotificationBell.vue` 8→0、`settings/SettingsTabNotification.vue` 2→0；
三语新增 `notification.*` 命名空间 **175 行/文件**（叶子键 129 → 307）。

**存量（批 2 设置页 i18n 化 + 事件名统一后，2026-09-27）**：基线 **627 行/57 文件 → 388 行/43 文件**（−239，实测值；阶段 1 报告预估 229）。
清零 14 个文件：`SettingsTabUsers` 30、`SettingsTabToken` 19、`SettingsTabValidity` 16、`SettingsTabCircuit` 15、`SettingsTabSystem` 2、
`SettingsView` 11、`ValidityConfig` 54、`WechatTrustIP` 45（第 46 行 `current_ip !== '未知'` 属 C-2，按决策 2 只豁免）、
`FileMonitor` 17、`CacheManager` 11、`SettingsTabSchema` 5、`SettingsTabAppearanceMixed` 7、`DynamicSettingField` 2、`config/themes.ts` 4。
三语 `settings.*` 扩展 + `common.yes/no`，叶子键 **307 → 471**；事件名合并为单一 `notification.event.*`（36 项，取配置页措辞，删除 `config.event`/`logs.event` 两套，叶子键 307→272 后并入本批）。

**存量（批 3 任务/下载/整理 i18n 化 + settings.tasks 键迁移后，2026-09-27）**：基线 **388 行/43 文件 → 248 行/35 文件**（−140，实测值；阶段 1 报告预估 136）。
清零 8 个文件：`TaskView` 42、`TaskManager` 35、`DownloadImport` 15、`OrganizeView` 14、`PendingView` 11（第 60-62 行 C-2 状态值按决策 2 保持 `i18n-allow` 不动）、
`QualityView` 10、`SchedulerStatus` 9、`DownloadQueue` 4。三语扩展 `task.*`（含 `task.manager.*`）/`organize.*`/`quality.*`/`scheduler.*`/`download.manual_import.*`/`download.queue.*` + `pending.*` 补 9 键，
叶子键 **469 → 612**；另把 `settings.tasks.save/saved` 迁移到批 2 建的通用键 `settings.save_config/saved` 并删除重复（叶子键 471 → 469）。

**存量（批 4 公告/标准状态 i18n 化后，2026-09-27）**：基线 **248 行/35 文件 → 176 行/31 文件**（−72，实测值；阶段 1 报告预估 67）。
清零 4 个文件：`StandardsStatusView` 24（其中 3 行 filter `value` 属 C-2 后端中文状态值，按决策 2 加 `i18n-allow`；另 3 行既有豁免未动）、
`AnnounceDetail` 20、`composables/useAnnounceDetail` 18、`AnnounceView` 10。三语新增 `announce.view.*` / `announce.detail.*`（含 `parse_status`/`record_status`/`toast` 子表）+ 新顶层 `standards.*`，
叶子键 **612 → 694**（静态 70 + 动态拼接 12）。**新增 `web/src/i18n.ts`**：把全局 i18n 实例从 `main.ts` 抽出（`main.ts` 有效行 123 → 107，注册/语言切换行为不变），供 composable 等非组件模块用 `i18n.global.t`。

**存量（批 5 仪表板/布局 i18n 化后，2026-09-27）**：基线 **176 行/31 文件 → 83 行/16 文件**（−93，实测值；阶段 1 报告预估 88）。
清零 15 个文件：`AppLayout` 7、`AppHeader` 4、`AppSidebar` 2、`composables/useDashboard` 9、9 个 widget（`AdapterStatusCard` 11 / `AdapterStatusAnnounceCard` 9 / `QuickActionsCard` 9 /
`SystemInfoCard` 9 / `TaskTrendCard` 8 / `SystemLogCard` 7 / `AdapterStatusQueryCard` 5 / `RecentAnnounceCard` 6 / `PendingItemsCard` 4）+ `PlaceholderWidget` 2 + `StatsCard` 1。
三语新增顶层 `dashboard.*`（`common`/`card`/`layout`/`header`/`sidebar`/`adapter`/`announce_adapter`/`query_adapter`/`quick_actions`/`sys_info`/`trend`/`sys_log`/`recent_announce`/`pending`/`placeholder`/`stats`），
叶子键 **694 → 772**（静态 68 + 表驱动 10）。**模块级表按 `labelKey` 机制改**：`useDashboard.ts` 的 `CARD_REGISTRY.label/zhName` → **`labelKey`/`titleKey`**（渲染端 `t()`），消费方 `AppLayout`（`t(card.labelKey)`）/`HomeView`（`:title-key`）/`AdapterStatusQueryCard`（`props.titleKey`）同批跟随。

**存量（批 6 登录/注册/收藏/通用 i18n 化后，2026-09-27）**：基线 **83 行/16 文件 → 0 行/0 文件**（−83）——**i18n 主线收尾，存量清零**，
`scripts/i18n_hardcoded_baseline.txt` 只剩两行表头（此后任何新写死中文都是新文件违规，直接阻断）。
清零 16 个文件：`FavoritesView` 19、`RegisterView` 10、`RouteDebugPanel` 9、`BackupView` 6、`LoginView` 5、`LogBar` 5、`TableLoadFooter` 5、
`QueryHistory` 4、`StandardTable` 4、`SystemResources` 4、`useFavorite` 3、`UnifiedFilterBar` 3、`api/http` 2、`router` 2、`useQueryAdapters` 1、`LegacyRedirect` 1。
三语新增 12 个顶层命名空间（`favorites`/`register`/`route_debug`/`backup`/`logbar`/`table_load`/`query_history`/`standard_table`/`system_resources`/`http`/`legacy`/`query_adapters`）
+ 扩展 `login` 4 键 / `announce.type_long.*` 3 键 / `announce.detail.route_title`，叶子键 **772 → 860**（静态 75 + 动态/扩展 13）。
`router.ts` 两条详情路由的中文 `meta.title` 兜底删除、改用既有 `titleKey` 机制；模块级表 `typeTabs`/`STD_TYPE_LABEL`/`UnifiedFilterBar.types` 存 key、渲染期 `t()`；
非组件模块 `api/http.ts`/`useQueryAdapters.ts`/`useFavorite.ts` 走批 4 建好的 `i18n.global.t`。

---

### G-047：Python 侧 i18n 硬编码检查

**检查内容**：扫描 `pilotstd/`、`docker/` 下的 `.py`，统计 **AST 字符串字面量**（`ast.Constant` 且 `str`）
中命中中日韩统一表意文字（U+3400–U+4DBF、U+4E00–U+9FFF、U+F900–U+FAFF）的位置；
只有**超出基线**的部分才阻断。输出格式为 `文件:行号: 片段`。

**为何必须走 AST，不能用行级正则**（本门禁的判定核心）：
`check_g_012_comment_density.py` **强制要求注释与 docstring 必须是中文**。行级正则扫
`pilotstd/**/*.py` 会命中约 **8791 行**（其中注释 3417 + docstring 2152 正是 G-012 强制存在的中文），
而 AST 非 docstring 字面量口径只有约 **2055 处** —— **误报比约 4.6:1**，且会把门禁强制的规范判为违规
（**自我否证**）。故：
- **跳过 docstring**（`_docstring_lines()` 收集 `Module`/`FunctionDef`/`AsyncFunctionDef`/`ClassDef`
  的首个 `Expr(Constant[str])`，含三引号跨行的**全部行**）；
- **注释不在 AST 中**，天然不计。

**口径边界（明确声明）**：本门禁**含 `logger` 实参**（日志确实是给非中文用户看的内容，但 i18n 化收益低）。
按 P-104 采用**简单可辩护口径**（"Python 字符串字面量中的中文"），**不引入"日志豁免"**——
那需要判定调用者身份、增加误报来源。若要治理日志文案，应另立专项。

**存量基线**：`scripts/i18n_hardcoded_python_baseline.json`，格式 `{相对路径: 行数}`，机制与 G-040 一致：
- 文件不在基线里且有中文 → **全部算违规**（新文件必须一开始就走 i18n）；
- 文件在基线里但处数变多 → 只报多出来的（同一文件里新写死的中文照样拦得住）；
- 文件在基线里但处数变少 → 只打印 `[STALE]` 提示（不阻断）。

**空基线 ≠ 门禁失效**：上一条"文件不在基线里 → 全部违规"正是该护栏。G-040 曾因基线清零后
门禁看似失效而出过 CI 红（run `36293074107`），故 `tests/test_check_i18n_hardcoded_python.py`
专门有 `test_empty_baseline_still_blocks_new_file` 与 `test_missing_baseline_file_still_blocks` 两例锁定。

**扫描面与排除**：`SCAN_DIRS = ("pilotstd", "docker")`；排除任意层级的
`__pycache__`/`node_modules`/`build`/`dist`/`.venv`/`venv`/`tests`/`test`；
路径级豁免 `pilotstd/i18n/__init__.py`（语言包加载器本体，自身即本地化数据入口）。
**`scripts/` 不在扫描面**——门禁脚本面向中文维护者，i18n 化无收益。

**不继承 G-040 的一个缺口**：G-040 的 `collect_files()` 对**显式文件参数**跳过了 `is_scannable()`，
使 check_i18n_hardcoded.py 带 foo.py 参数时会真的扫 Python 文件。本门禁**对显式目标也执行 `is_scannable`**，
保持"默认路径与显式路径判定一致"；对应受控用例 `test_explicit_target_also_filtered`。

**起因**（技术债阶段批次⑤）：G-040 只扫 `web/src/**/*.{vue,ts}`（其 `SCAN_SUFFIXES`），**Python 侧完全无门禁**
—— 今天往 `pilotstd/` 里写死中文，**13 道 CI 全绿**。设计文档 `notification-refactor-design.md`（已归档至 docs/.local/archive/2026-11-08/docs/plans/） §6 排名 13 与
§7.3 已把它登记为"预存问题（本轮不修）"，并明确"若要治理，先加只拦新增的基线门禁，而非全量重写"。

**存量（首次接入，实测）**：**249 文件 / 2055 处**。首次运行即 PASS（扫描 399 个 `.py`，违规 0），
证明基线生成口径与判定口径一致。

**执行方式**：`python scripts/check_i18n_hardcoded_python.py`（`check_all.sh --fast` 与 CI `test-frontend` 步骤均已接入）；
辅助模式：`--report`（存量排行）、`--update-baseline`（偿还后收紧基线）、`<file|dir>`（只扫指定目标）。
受控测试：`tests/test_check_i18n_hardcoded_python.py`（**24 例**：基本判定 / **中文注释与 docstring 必须 PASS** /
跨行与模块级 docstring / **docstring 之后的普通字符串仍被报** / `i18n-allow` 行内与上一行 /
基线三态 / **空基线与基线缺失都必须拦** / 排除规则 / **显式参数也过滤** / report 不判失败 / 仓库基线完整自检）。

---

### G-048：架构文档模块计数一致性

**检查内容**：`docs/architecture/modules/core.md` 的「子模块数」行声明的数字，必须等于
`pilotstd/core/` 下**递归全部 `.py`** 的文件数。

**口径（显式写死，避免歧义）**：含 `__init__.py`、不含 `__pycache__`（其中为 `.pyc`）；
**统计文件系统而非 `git ls-files`**——后者看不见未纳入版本控制的文件，会放过"加了模块却忘提交/忘同步文档"的场景，判别力更弱。

**起因（实测）**：该行**自 2026-10-01 起连续漂移 12 个文件**（`8ccc8b85` 写 74 → 实测 86），
跨 2 天、涉及 5 个迁移实现 + 7 个通知模块，**长期无人察觉**——因为它不在任何门禁的比对范围内：
G-031 只校验"文档存在且映射齐全"，**不校验文档里的内容数字**。本门禁把"漂移"从"事后考古"变成"提交即红"。

**处置指引**：增删 `pilotstd/core/**` 下的 `.py` 后，在同一 commit 内同步该行数字（门禁输出会直接给出
声明值与实际值）。若计数合法变化（如新增模块），改文档即可；若不该变，则说明误加了文件。

**执行方式**：`python scripts/check_g_048_core_module_count.py`（已接入 `check_all.sh --fast`，
故 pre-commit 与 CI 的 `--fast` 路径均覆盖）。

**判别力（实测）**：临时在 `pilotstd/core/` 下新建一个 `.py` 而不改文档 → **EXIT=1**
（输出 `文档声明: 86 / 实际统计: 87`）；删除该文件后复跑 → **EXIT=0**。

---

### G-043：敏感端点审计接线

**检查内容**：用 **AST** 扫描 `docker/api/**/*.py` + `docker/auth.py` 的状态变更路由
（`POST`/`PUT`/`DELETE`/`PATCH`），对命中 `SENSITIVE_ROUTES` 的路由做 **L1 函数级**判定：
**该路由的函数必须可达 `write_audit`**；否则 FAIL。

**APIRouter 前缀**：模块先解析 `router = APIRouter(prefix="/api/...")`，再按 decorator 所属
router 变量拼接完整路径（如 `query_debug` 的 `/debug` → `/api/query/debug`、`system` 的 `/update`
→ `/api/system/update`）。漏拼前缀会把带前缀的敏感路由误报为短路径；回归见
`tests/test_gate_unregistered_routes.py::TestRouterPrefixPaths`（含“带前缀的敏感路由漏审计必须红”
反例）。

**函数级判定的折中（AUDIT_WRAPPERS）**：可达性不靠"展开同模块全部辅助函数"——那会因
`trigger_cleanup → get_stats` 这类非审计调用而**假 PASS**。改为**显式注册表** `AUDIT_WRAPPERS`
（当前 8 条，含 `write_audit` 本体），配合 `validate_wrappers()` 自校验（每条必须真调用
`write_audit`）。**本方案以人工维护注册表换取判定精确性，不是消除依赖**。

**敏感端点判定标准**（三类，命中任一即纳入）：

| 编号 | 判据 | 本批示例 |
|------|------|---------|
| S1 | 凭证/密钥生命周期变更（创建、替换、轮换、撤销）与认证校验失败 | `PUT /api/notification/config`、`PUT /api/users/password`、`POST /api/settings/token/refresh`、`POST /api/login` |
| S2 | 权限与身份边界变更（改变谁能访问什么，或增删身份主体） | `POST /api/users`、`DELETE /api/users/{id}`、`POST /api/auth/register` |
| S3 | 不可逆批量数据销毁 | `DELETE /api/admin/logs`、`POST /api/cache/cleanup` |

**豁免**：`EXEMPT_ROUTES` 是**显式登记**的待接入清单，每条必须带理由字符串（禁止无理由豁免）。
**当前为空（0 条）**——L-01 批次把 6 项 P1/P2 端点（用户增删 / 自助注册 / 日志批删 / 缓存清理 /
手动备份）共 24 处出口全部接入；`POST /query` 本就函数可达 `write_audit`，移出豁免。
`[覆盖摘要]` 的豁免段现在**仅在 `exempted > 0` 时**输出。

**L2（出口覆盖）不进门禁**：门禁只做 L1。"产生状态变更的**出口**"无法纯静态判定（需理解语义），
故 L2 由**接线约定 + 测试断言**承担（见 `notification_coverage.md` 的 L-01 专项）。

**清单完备性提示（只提示不阻断）**：本门禁只校验两张清单**内**的路由，清单外路由不拦截。
`[覆盖摘要]` 给出**未登记的状态变更路由数量与前 10 项**（每项标注 `[已有审计]` / `[无审计]`），
实测当前 **55 项**。不阻断的理由：判定"哪个路由敏感"需**语义理解**（`POST /api/scan` 与
`PUT /api/notification/policy` 都改状态但敏感度不同）——与 L2 一致：无法静态判定者交给人。

**扫描范围**：`docker/api/**/*.py` + `docker/auth.py`（后者承接 `POST /api/login`、`POST /api/logout`
路由，不在 `docker/api/` 下；第 8 批纳入，否则登录路由对门禁不可见）。
注意 `docker/api/backup.py` **在扫描面内**，但其**读**端点 `GET /api/backup/list` 不在
`SENSITIVE_ROUTES`（只读不改状态，无留痕价值）；**写**端点 `POST /api/backup/create` 在清单内
且已接线（写 `BACKUP_CREATE` / `BACKUP_CREATE_FAILED`）。

**⚠️ `@require_role` 必须配 `request: Request` 参数（易踩陷阱）**：`require_role` 的实现是
**遍历 `args`/`kwargs` 查找 `Request` 对象**以读取 Cookie 中的 JWT。若端点签名无 `request`，
wrapper 取不到请求对象 → `current_role` 回落默认 `"user"` → **连 admin 也被 403**。
收尾 B 实测踩到：给 `GET /api/backup/list` 加 `@require_role("admin")` 后 admin 仍得 403，
直到补上 `request: Request`。护栏：`tests/test_backup_auth.py` 的
`test_admin_gated_endpoints_have_request_param`（静态检查多个文件的 admin 端点）。

**起因**（2026-09-26，第 2 批安全审计闭环）：全库仅 **4 处** `write_audit`
（`ACCESS_DENIED` / `DB_QUERY` / `SETTINGS_WRITE`），而使用 `@require_role` 的端点有 **61 处**；
改密、轮换静态令牌、改写通知渠道凭证这三类 P0 安全操作「放行不写审计」此前无任何门禁拦截。
同一轮还补齐了审计**读取**入口 `GET /api/admin/audit`（`docker/api/audit.py`）——此前
`read_audit` 无任何 API 暴露，审计只写不可读，等于死数据。

**执行方式**：`python scripts/check_sensitive_endpoint_audit.py`；
辅助模式 `--compare`（两套判定结论对比）、`--list`（列出敏感路由与接线状态）。
退出码 0=通过，1=存在未接线敏感端点。
**已接入**：`scripts/check_all.sh`（`--fast` 路径）与 `.github/workflows/ci.yml`。
受控测试：`tests/test_gate_unregistered_routes.py`（10 例，含 5 项注入验证）。

---

### G-044：术语与禁用词检查

**检查内容**：以 `docs/governance/glossary.json` 为唯一数据源（26 条术语），对 `pilotstd/i18n/{zh_CN,zh_TW,en}.json` 执行三条检测：

| # | 检测 | 阻断 | 说明 |
|---|------|------|------|
| 1 | **禁用词命中** | ✅ | `notification.*` 作用域内的值出现术语表 `forbidden` 词组（如 `保存完成`、`适配器`、`堆栈`、`未命中`） |
| 2 | **三语术语一致性** | ✅ | 术语表 `keys` 登记的键，三语值必须与登记值**严格相等**——防"改了简体忘改繁体" |
| 3 | `aliases` 命中 | ❌ 仅提示 | 值内出现可接受的同义写法（如 `消息`），打印 `::warning::` 但不阻断 |

**白名单三层**（均为显式登记，禁止无理由豁免）：① `exempt_keys`——该键整体跳过（配置字段名场景，如 `webhook_url`）；② `exempt_terms`——这些词在任何键内出现都不算禁用词（英文技术标识如 `bot_token`/`api_key`）；③ 行内 `_allow_legacy` 后缀——值以该标记结尾时跳过（与 G-040 基线策略同源）。

**作用域限 `notification.*`（209 键）**：界面标签（478 键）的用词自由度天然更高，且全量扫描会命中"保存项目/保存CSV"等**正确**用法。`forbidden` 只登记**词组**不登记单字，同理。

**起因**（2026-09-26，第 5 批术语治理）：实测语言包内同一概念多译法——`归档`(24 键)/`保存`(29 键)、`废止`(11)/`作废`(4)、`无法识别`(6)/`未识别`(5)、`未查询到`(6)/`未命中`(1)；且技术黑话残留：`适配器`(2 处，内部代号)、`堆栈`(1 处)；另有 `scan_complete` 与 `scan_empty` 标题**完全同值**（都是"扫描完成"）导致用户无法区分。同批修复 10 键文案并新增 `notification.scan.scan_complete.title.clean`（`failed==0` 时的标题变体，构建器按失败数分支选择）。

**执行方式**：`python scripts/check_terminology.py`；辅助模式 `--report`（空跑，仅报告不阻断，用于上线前验证）/ `--list`（列出术语表与白名单）。退出码 0=通过（可能带 aliases 提示），1=存在阻断项。
**已接入**：`scripts/check_all.sh`（紧跟 G-043，`--fast` 路径）与 `.github/workflows/ci.yml`（紧跟 G-043）。

---

### G-045：通知系统覆盖度基线

**检查内容**：以 `pilotstd/core/notification/events.py` 的 `ALL_EVENTS` 为事件全集，对每个事件校验三个**阻断**维度 + 一个**跟踪**维度：

| 维度 | 合格标准 | 性质 |
|------|---------|------|
| i18n | 该事件构建器调用的全部 `t()` 键在 zh_CN/zh_TW/en 三语中齐备 | 阻断 |
| e2e / 契约四字段 | **以事件规格为源**（`event_spec.py`，AST 读）：`levels` 非空且按严重度升序、`module_key` 三语齐备、`aggregation` 取值闭集、`payload_keys` 非空字符串集、`builder_ref` 指向真实构建器函数；**且 `trigger_file` 物理存在**（2026-10-03 起契约由规格派生，故不再解析契约副本——同源比较恒真） | 阻断 |
| 审计 | **安全类**事件（`security_*` / `notification_credential_changed`）的触发文件含 `write_audit(` | 阻断 |
| 术语登记 | 构建器键在 `glossary.json` 登记 | 跟踪（`--strict` 升阻断） |

**触发条件为什么包含 `trigger_file` 存在性**：只检查"事件在 EVENTS 列表里"不够——实测曾有 **3 处 `trigger_file` 指向已删除的 _query_exec.py**、**3 处安全事件记为投递管道 `security_notifier.py` 而非触发端点**（后者会让审计维度误判为"安全事件无审计"）。这类失真会让"有触发点"的断言变成**假绿**，正是无门禁时基线腐化的实证。

**基线文档**：`docs/governance/notification_coverage.md`（41 事件矩阵 + 新增事件 9 步准入清单；含 `<!-- BEGIN GENERATED MATRIX -->` 标记，**禁止手工编辑矩阵行**，改代码后重跑 `--matrix` 同步）。

**起因**（2026-09-26，第 11 批收尾审计）：通知治理完成 8 个功能批次后，缺少"全局覆盖度矩阵"证明所有事件在 i18n/测试/审计三维度无遗漏；且 5 处元数据失真长期潜伏——因为没有自动化校验。

**执行方式**：`python scripts/audit_notification_coverage.py`；辅助模式 `--matrix`（输出 Markdown 矩阵）/ `--strict`（术语跟踪项也阻断）。退出码 0=无阻断缺口，1=存在缺口。
**已接入**：`scripts/check_all.sh`（紧跟 G-044，`--fast` 路径）与 `.github/workflows/ci.yml`（紧跟 G-044）。

**2026-10-03 步 B D6：事件 → 构建器的读取源由 `manager.py` 改为 `event_spec.py`**

原实现用 AST 解析 `manager._init_event_builders` 的**字面量字典**取"事件 → 构建器函数名"。步 B D2 让该注册表由事件规格派生后，源码里不再有字面量键值对，故本门禁改读**事件规格声明**：对 `event_spec.py` 的 `EventSpec(...)` 调用取 `key` 与 `builder_ref` 两个静态字面量，后者按 `模块全名:函数名` 取冒号后段即函数名。**仍坚持"门禁不 import 被检对象"**（全程只 `ast.parse` 读源文件）。改造前后逐条比对：**41 条 vs 41 条、事件→构建器函数名 0 处不一致**，键集与 `ALL_EVENT_KEYS` 一致；检查项计数与退出码不变（45/45、阻断 0）。**仍未升级为校验的字段**：无——`level`/`module`/`aggregation`/`builder_keys`（设计 §1.3 D6 的后半段）**已于同日晚间批次落地**：因 D4 完整形态让 e2e 契约由规格派生（源码不再是字面量清单），门禁改以**规格声明**为源校验这四字段（`e2e_events()` → `spec_declarations()` + `spec_field_problems()`），**判别力实证**：注入 `aggregation="bypassX"` → 门禁 exit 1 并报 `[覆盖度] notification_credential_changed: aggregation 越界 -> 'bypassX'`，还原后 SHA256 一致、exit 0。

**2026-10-03 步 A C2 扩展：新增 B1–B4 渠道派生一致性（全部阻断维度；B4 存量已随 C3 清理并归零）**

A 类管"**事件**是否齐备"（数据完备性）；B 类管"同一事实在**多个落点**是否一致"（派生一致性）。
渠道声明在步 A C1 收敛到 `channel_spec.py` 单一来源后，真正的风险从"漏登记"变成"某处没跟着派生"。

| 编号 | 检查 | 锚定对象（**必须非派生**） | 性质 |
|------|------|--------------------------|------|
| B1 | 声明类 vs 实现类 | `channels/*.py` **源码**中渠道基类的直接子类名 | 阻断 |
| B2 | spec 自洽性 | spec **自身**结构（字段非空/名唯一/形态合法/ctor 引用有效） | 阻断 |
| B3 | 后端无渠道名字面量 | `manager.py`、`docker/api/notification.py` 与 `docker/api/notification_config.py` 的 **AST**（2026-10-03 步 C 拆分后 API 侧落点迁移） | 阻断 |
| B4 | 前端硬编码棘轮 + 集合一致 | 前端**源码文本**（渠道列表字面量块内的 `key:`/`value:`） | 阻断（基线 0：任何新增硬编码当场红灯） |

**为什么必须锚定非派生对象**：若比较双方都由同一来源派生，断言会退化为"同一来源的两个视图
互相验证"（**恒真、判别力为零**）——这正是 C1 替换掉的旧锁的毛病。实现见
`scripts/_notification_spec_audit.py`（+ `_frontend_channel_scan.py`）。

**2026-10-24 裁决换算（Q9）**：通知二期原裁决要求"新增独立'声明 vs 实现'门禁"。核对发现
B1（声明类 vs 实现类）已覆盖同一语义、且每次 CI 都在跑；再拆一个独立门禁会把两条规则都做薄。
经决策者同意，**改为并入本门禁并在此留痕**——不再新增编号，Q9 视为已落地（见
`docs/records/2026-10-24-notification-phase2-decisions.md`）。

**输出格式**：A 类阻断项加 `[覆盖度]` 前缀、B 类加 `[派生]`，两类在 `❌ 阻断缺口` 列表里可区分；
正文新增 `渠道派生一致性（B1–B4，阻断维度）` 块；`[覆盖摘要]` 的 `检查项` 为
**41 事件 + 4 个 B 类检查 = 45**，`检查口径` 按 A 类 / B1–B4 **分开逐条列出**
（两类检查对象不同，合并成一个数字会让"总计/通过"不可解释）。
**⚠️ `[覆盖度]`/`[派生]` 指检查族**（A＝事件覆盖度、B＝渠道派生一致性），**不是**
`notification_coverage.md` §三 的 A/B/C 缺口分类——同名不同轴，该文档 §一-B 已显式区分。

**B4 的棘轮（已于 C3 收口为全阻断）**：C2 时点前端存量硬编码 **26 行**，当时以「棘轮」形态缓阻断（`≤` 基线警告、`>` 基线阻断）；**C3 清理完毕后基线归零**，本项现为**全阻断**——任何新增硬编码渠道键当场红灯。`≤`/`>` 语义与「基线归零但未收紧时提示收紧」的兜底逻辑均保留（该兜底在 C3 实施时确实触发过一次并据此收口）。

**受控实验（判别力）**：B1–B4 逐项在**临时假树**上注入漂移 → 对应检查阻断（19 例，
`tests/test_notification_spec_audit.py`）；并含一条**退出码**集成断言（注入 B 类阻断项 →
`main()` 返回 1）。

---

## 执行入口：`scripts/check_all.sh` 模式

> **运维脚本（非门禁，2026-11-03）**：`scripts/encrypt_config_secrets.py` —— 把 `config.json`
> 里仍以明文保存的敏感字段（`*_api_key`/`*_secret_key`/`bot_token`/`app_secret`/`webhook_url`/
> `encrypt_secret`）一次性加密写回。它**不参与任何门禁模式**，仅供部署前离线执行；
> 日常加载时的自愈由 `ConfigManager._load()` 内 `has_plaintext_sensitive()` 负责。
>
> **审计工具（非门禁，2026-11-05）**：`scripts/audit_api_matrix.py` —— 抽取后端路由/角色与
> 前端 `http.*` 调用，输出“写操作缺显式 admin 装饰器 / 前端调用 admin-only 接口 /
> 死调用 / 页面缺 `meta.permission`”矩阵（`--md` / `--json`）。仅供阶段审计使用，**不参与门禁模式**。
>

> **迁移脚本（非门禁，2026-11-21）**：`scripts/migrate_superseded_by_direction.py` —— 纠正 `announcement_record.superseded_by` 方向（默认演练；`--check-existing` 先统计目标行已有值方向；`--apply` 前建列级备份表；支持 `--rollback`）。全量执行需窗口与授权。

> **数据补抓脚本（非门禁，2026-11-20）**：scripts/backfill_announce_archive.py —— 遍历 nnouncements 表，
> 逐条 POST /api/announcements/{no}/reparse 触发重抓，让公告归档逻辑补写历史 HTML/附件到 data/announcements/；
> 断点续跑（%TEMP%/pilotstd_archive_backfill.json）、默认 1.5s/条、失败不中断。不参与任何门禁模式。

> **压测脚本（非门禁，2026-11-13）**：`scripts/stress_monitor_catchup.py` —— 本地 825 文件
> 启动补扫压测（真 parse/搬文件/写 `file_index`，查询/下载用确定命中替代），输出批次数、
> 成功/失败/解析失败、UNIQUE/locked、空目录清理。**不参与门禁模式**，仅 P3-16 取证用。
>
> **docs 同步检查修复（2026-11-03）**：`scripts/_docs_sync_io._run_git` 统一加
> `-c core.quotepath=false`。原因：git 默认把非 ASCII 路径输出成
> `"docs/guides/Docker\344\275\277..."` 的转义形式，而触发规则按字面路径比对
> ⇒ 同批改了 `docs/guides/Docker使用指南.md` 仍被判"未更新"，CI `--strict-block` 直接阻断
> （run 1250 即因此失败、docker/version 作业被跳过）。修复后同一 range 判定通过。

> **备份演练脚本（非门禁，2026-11-29）**：`scripts/ops/backup_drill.py` —— 备份可恢复性演练离线入口：
> `--dry-run` 在临时目录自造假备份（含 `file_index`/`standards`/`notification_log` 三张关键表）走与生产相同的
> 恢复/完整性/元数据/抽样校验，零网络、零生产库；不带参数则对本机 `data/` 做只读真实演练。**不参与任何门禁模式**。
> 同批把 `scripts/check_docs_drift.py` 的事实用 `pilotstd/monitor/config.py::DEFAULTS`（DB 侧 `monitor.*` 配置）补入配置键来源：
> 此前 `monitor` 命名空间未登记，历史文档里的 `monitor.*` 不会被校验；新增 `monitor.backup_drill.*` 后原会被误报，
> 补源后既覆盖真实配置又避免误报（实测 7 处历史引用归零）。
>
> **契约快照抓取脚本（非门禁，2026-11-29）**：`scripts/ops/capture_adapter_fixtures.py` —— 为
> `tests/test_adapter_contract_*.py` 生成/重抓 6 个代表站点的真实响应 fixture
> （`tests/fixtures/adapters/<site>/`）。**默认离线 dry-run，联网必须显式 `--live`**；
> 1 QPS 限速、UA 轮换、单文件 <300KB 护栏、逐站 `capture_meta.json` 记录 URL/时间/sha256。
> 本脚本**不参与任何门禁模式**，仅在站点改版时手动执行；契约测试本身随常规 pytest 在 CI 离线运行。
> 方案见 `docs/plans/2026-11-29-adapter-contract-snapshots.md`，适配器侧事实见
> `docs/architecture/modules/query.md` 的「解析契约快照」节。
>
> **能力实测脚本（非门禁，2026-12-04）**：`scripts/ops/measure_adapter_capabilities.py` ——
> 24 站 ×（3 个已知标准号 + 1 个名称查询）实测工具。**默认离线只打印计划表（零网络）**，
> 联网必须显式 `--live`（人工维护窗口执行，不接入任何流水线）。记录命中/耗时/异常/反爬信号写 JSON，
> 结果用于回填能力书 v3 的 `unknown` 字段。**产物只追加不覆盖**：命名固定
> `<name>_<run_id>_<YYYYMMDD-HHMMSS>.json`；诊断重放用 `replay_` 前缀，不得落正式产物名（2026-12-05）。样本清单与执行/回填口径见
> `docs/plans/2026-12-04-adapter-capability-measurement.md`。2026-12-07 起 artifact **顶层自带
> `started_at`/`finished_at`**（失败也尽量写），转换优先原生、缺字段才回退 inferred。
>
> **能力书测量全链路 runner（非门禁，2026-12-07）**：`scripts/ops/run_capability_measurement_round.py` ——
> 测量（`--live`）或复用 `--raw` → 转换（原生时间戳）→ upload → dry-run →（显式模式）apply。
> **默认只 dry-run、绝不 apply**；`--apply` 缺 `--confirm` → exit 2（人工确认档），
> `--apply --confirm` 才走 op 的一次性 `plan_token`（op 负责备份/回滚/审计/热加载，成功后查
> `/api/health` 核对 `book_version`）。admin 凭证只从环境变量 `PILOTSTD_ADMIN_USER`/
> `PILOTSTD_ADMIN_PASSWORD` 读取且不回显。不参与任何门禁模式；契约与「下一轮一条命令」见
> `docs/ops/capability-measurements.md`。

| 模式 | 内容 | 是否写文件 | 归属 |
|------|------|-----------|------|
| `--fast` | G-010 代码规模、**G-005 日志规范**、G-011 动态属性、G-015 相对导入、G-012 SQL Schema/注释密度、**G-048 架构文档模块计数**、**G-049 manager.py 防膨胀**、**G-039 冲突标记**、**G-040 i18n 硬编码**、**G-047 Python 侧 i18n 硬编码**、**G-058 Win 视觉字面量**、**G-043 敏感端点审计**、**G-044 术语与禁用词**、**G-045 通知覆盖度**、**G-046 通知链路审计**、vue-tsc、G-027 组件 `defineOptions`、**G-059 站点能力书一致性**、**G-060 能力矩阵文档同步**、**G-061 Win UI i18n 文案**、`_wait_worker` 防回潮 | 否 | 通用 |
| `--guards` | **治理守护（只读）**：Schema 一致性、G-032 文档健康度、G-037、G-030、G-033 | 否 | **入库产物**（CI 权威，本地 fail-fast） |
| `--local` | **本地专属**：G-031 文档联动同步 | 否 | **仅本地，禁止进 CI** |
| `--docs` | coverage.xml（缺失时生成）→ `generate_status_metrics.py` → `generate_coverage_report.py` → G-032 守护 | **是**（重写 `STATUS.md`、`docs/testing/coverage-report.md`） | 本地 |
| `--deep` | Ruff 全量、Mypy、G-020 Vulture、G-038、`--guards` | 否 | 入库产物（CI） |
| `--all` | `--fast` → `--docs` → `--deep` | 是 | 通用 |

### CI 测试分层：fast / full（2026-11-29 起）

> 分层是**执行方式**变化，不是门禁删除。CI 的 `test-backend` 仍然存在且名称不变（分支保护的
> 必需 check 依赖 job 名）；变的只是"这次 run 跑哪些测试文件"。

| 层 | 触发 | 内容 | 覆盖率门禁 |
|----|------|------|-----------|
| **fast** | PR（未打 `ci:full` 标签） | `scripts/ci_test_tiers.py --tier fast` 列出的门禁自测 + 高风险模块回归（目标 ≤6min） | 不设阈值（子集覆盖必然低于全量）；`test-backend` 内其余静态门禁全跑 |
| **full** | `main` push、每日 `schedule`、PR 打 `ci:full` 标签、`workflow_dispatch` | 与改造前逐字一致的完整后端集合（`tests/` + 原 `--ignore` 集） | `--cov-fail-under=45` + G-034（与改造前一致） |

- **清单唯一事实来源**：`scripts/ci_test_tiers.py` 的 `GROUPS`（每组写明入选依据）与
  `REQUIRED_FAST_FILES`（关键回归锚点，`--check` 强制不得移出 fast）；CI 在装依赖前先跑
  `python scripts/ci_test_tiers.py --check` fail-fast。CI 的 `--ignore` 集与该脚本常量由
  `tests/test_ci_workflow_contract.py` 逐项比对（漂移即红）。
- **2027-01-02（GOV-14 分层复核）**：新增 `release-archive-ops` 分组，把 GOV-06 历史 PDF 回填
  （API/控制单测/CLI）与 REL-01 发布记录的 4 个测试文件纳入 PR fast（本地实测累计 38.6s：
  22.5+8.1+6.4+1.6），并加入 `REQUIRED_FAST_FILES`（锚点 22→26、fast 309→313，仍在
  `FAST_MAX_FILES=320` 内）；`--check` 仍强制这些锚点留在 fast。背景见 `docs/ci-lessons.md`
  2027-01-02 条。
- **为什么 PR 可以只跑子集**：fast 层覆盖门禁自身回归与历史事故模块（下载链 / 公告解析 /
  查询路由 / DB 迁移 / 权限），全量回归由 main push（合并即跑）、夜间定时与合并前 `ci:full`
  标签补齐 —— 覆盖没有消失，只是不再在每次 PR 上重复付出 18 分钟。
- **回滚**：把 `test-backend` 的 `Resolve test tier` 步骤固定输出 `full`（或删掉该步骤与
  fast 分支）即回到改造前行为；`scripts/ci_test_tiers.py` 与契约测试可一并删除。

### 文档-only 快速通道（2027-01-02 起，P0）

> 目的：纯文档合并（发布记录、台账/文档回写）不再跑完整后端/GUI/E2E。一次 docs-only PR+main 由约 30–34 分钟降到约 3.5–4 分钟（审计与实测见 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md`）。**门禁不删除**，只是按变更范围选择执行哪些测试；代码/配置/脚本/工作流/测试任何改动仍走全量。

- **判定**：`scope`（check 名 `change-scope`）调 `python scripts/ci_change_scope.py --event/--base/--head/--labels`。只有全部变更落在 `docs/**` 或仓库根 `*.md`（含 `CHANGELOG.md`）才 `docs_only=true`；`.github/`、`tests/`、`web/` 等子目录下的 md 不算纯文档。
- **保守回退全量**：空变更、base/head 无法解析、`git diff` 失败、`schedule`/`workflow_dispatch`、PR 打 `ci:full` 标签 → `docs_only=false`。脚本永远退出 0（只读判定）；真正失败由必需 check 拦截。
- **docs_only=true 时**：`test-frontend`、`test-gui-unit`（3 分片）、`test-gui-coverage`、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 整 job 跳过（GitHub 规则：job 级 skipped 报告 Success，不会卡必需 check）；`test-backend` 只跑 **fast** 档（315 文件，含 gate-selftest 与文档/发布记录相关回归）；`lint-fast (G-038)`、`deep-gate-check`、`repo-compliance` 照常运行；`version`/`docker`/`exe` 因依赖被跳过的 job 而 skipped（纯文档不触发发版，且 `VERSION` 变更不属于纯文档）。
- **必须保持 job 名与 check-run**：不得用 `paths-ignore`/`paths` 过滤整条 workflow——整条不触发会让必需 check 一直 pending；必须让必需 job 仍产生 check-run（运行，或 job 级跳过=成功）。
- **必需检查口径（2027-01-02 起，ruleset `main-protection`）**：`change-scope`、`lint-fast (G-038)`、`test-frontend`、`deep-gate-check`、`test-backend`、`repo-compliance` 共 6 项。核心 4 项（D1）为 `test-frontend`/`deep-gate-check`/`test-backend`/`repo-compliance`；`change-scope` 与 `lint-fast (G-038)` 是前置项——若前置失败，下游 job 会被跳过并按成功计，所以前置本身必须必需，否则门会静默失效。v2.65 所写「分支保护必需 check 仍是 test-backend」与本次审计时的实际 ruleset（仅 `test-frontend` + `deep-gate-check`）不一致；本批把口径统一为 6 项并同步 ruleset。
- **回归**：`tests/test_ci_docs_only_lane.py`（路径口径、push 两点/PR 三点、改名互跨、失败回退、`ci:full`、workflow 契约）；`tests/test_ci_workflow_contract.py` 的 job 顺序与 schedule 跳过断言同步。

### P1/P2：main push 瘦身、覆盖率后置并行、GUI 分片均衡与静态检查去重（2027-01-02）

> 用户决定 **B1 + C1 + D1**（P1/P2 同批实施，门禁执行方式变化、**非删除门禁**）。P0 见上一节。

- **main push 只保留 main 独有职责（B1）**：`lint-fast` + `test-backend`（full）+ `test-gui-coverage`/`coverage-gate` + `version`/`docker`/`exe`。`test-frontend`、`test-gui-unit`×3、`test-e2e`、`e2e-coverage`、`frontend-e2e`、`security-scan` 在 push 不再重跑（PR 已验 fast 层；`if` 增加 `github.event_name != 'push'`）。`repo-compliance` 在 push 仅在**文档-only** 时运行（保留 docs-only push 的文档/治理门禁）；`lint-fast` 始终运行兜底（管理员绕过 PR 直推 main 时不自动重查 fast 层，仅 lint-fast + 次日 full 兜底）。
- **version 依赖改写（B1 必需）**：`version` 的 `needs` 改为 `[scope, lint-fast, test-backend, test-gui-coverage, coverage-gate]`。原依赖包含 push 时会被跳过的 fast job，GitHub 会把 version 一并跳过 → 发版被静默跳过；新依赖保证只有 main 独有职责成功才打 tag/构建，docs-only push 时覆盖率 job skipped → version 自动 skipped（纯文档不触发发版）。
- **合并覆盖率后置并并行（C1）**：新增 `coverage-gate` job，与 `test-backend` full 并行：`test-backend` 上传 `coverage-data`、`test-gui-coverage` 只跑 GUI 并上传 `gui-coverage-data`；`coverage-gate` 仅在 `full_tier=true` 且两者 success 时合并（`coverage combine`）并执行原阈值（51/58 与 handler 95/20），**阈值不变**。`test-gui-coverage` 改为 `needs: [scope, lint-fast]`、`if: event != 'schedule' && needs.scope.outputs.full_tier == 'true'`：PR 默认 fast 档不再重跑 Linux GUI 覆盖率（原 fast 档无后端覆盖率、51%/58% 阈值被跳过，主要只是重复执行 GUI 测试）。
- **GUI 分片按历史耗时均衡（P1）**：新增 `scripts/ci_gui_shards.py` + `scripts/ci_gui_shard_weights.json`（权重来自 2027-01-02 两次 run × 3 分片 job 日志的逐测试时间戳，113 个非 e2e 文件，平均值）；`test-gui-unit` 三组改为 LPT 贪心分配（实测权重合计每组约 7.0 分钟；原 shard 0 为 10.8–13.1 分钟、另两组 5.4–8.4 分钟）；`test_regression_architecture.py` 仍由 shard 0 追加执行。权重缺失的新文件用中位数兜底；e2e 文件不参与分片、只由 `test-e2e`（`-m e2e`）执行；单元分片命令加 `-m "not e2e"`（原 `--ignore-glob` 对显式文件列表不生效，e2e 用例被重复执行）。
- **静态检查去重（P2）**：`lint-fast` 成为 Ruff/Mypy/G-038 与 G-020 Vulture 的**唯一权威执行点**（`pip install ruff mypy vulture`；G-038 + `python -m vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`）；`deep-gate.yml` 只跑 `bash scripts/check_all.sh --guards`（G-030/G-032/G-033/G-037/G-056/schema），不再跑 `--deep`、不再安装静态工具；`repo-compliance` 移除重复的 G-038 步骤（保留 G-030/G-032/G-033/G-037 等治理项：docs-only push 不跑 deep-gate，需要它覆盖）；`test-backend` 移除 Ruff/Vulture 步骤。**检查口径不变、job/check 名不变**；`--deep` 仍可用于本地/手动全量静态检查。
- **回归**：新增 `tests/test_ci_pipeline_efficiency.py`（main push 跳过项、version 依赖、覆盖率并行/阈值、静态单一权威、GUI 分片完整性与均衡）；`tests/test_ci_workflow_contract.py` 同步 `coverage-gate` job 顺序/覆盖率步骤断言（schedule 跳过断言移入新测试）；`tests/test_ci_pr_gate_config.py` 的 deep-gate 断言改为 `--guards`。
- **实测（2027-01-02，详见 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` §6）**：纯文档 PR #322 4.22 分钟（原 13.4）、纯文档 main push #2463 4.58 分钟（原 20.6）；`ci:full` 代码 PR #321 14.33 分钟（full 后端 13.2 与 GUI 覆盖率 7.5 并行、`coverage-gate` 0.2 分钟、GUI 分片 9.2/6.6/8.6 分钟）；P1 代码 main push #2464 10.08 分钟（`test-backend` 9.0、`test-gui-coverage` 5.7 并行、`coverage-gate` 0.3、`version` 0.1 成功且 bumped=false，docker/exe skipped；fast 层全部 skipped）；Deep Gate #647 0.52 分钟。Release Record 下一次发布链路未实测。
- **未变**：每日 schedule 仍只跑 lint + 后端 full（GUI 覆盖率跳过）；`cancel-in-progress` 仍按事件+ref 分组取消旧 run（main push 变短后取消浪费相应减少）；PR fast 仍有完整静态检查、Windows GUI 单元、E2E、安全扫描；覆盖率阈值仍为 45/51/58/95/20（未放宽）。

### 检查的放置原则：**看它的输入在哪里可靠**

> 一个检查只能放在"它的输入确实存在且有意义"的那一侧。放错会得到**假绿**——
> 门禁跑着、也打印 PASS，但什么都没校验（本项目已发生过两次：docs 段被吞参、
> G-031 在直推 main 的 CI 里 diff 恒空）。

| 类别 | 判据 | 检查项 | 执行入口 |
|------|------|--------|---------|
| **本地专属** | 输入依赖本机状态或**待提交的变更集**，CI 里不存在/恒空 | **G-031**（`origin/base..HEAD` 在直推 main 的 CI 中恒为空 → 假绿） | 仅 `--local`（pre-commit 钩子） |
| **含本地产物的混合型** | 同一脚本同时覆盖本地文件与入库文档，缺失侧降级 | **G-032**（`STATUS.md` 为 gitignored 本地文件；`coverage-report.md` 入库） | 本地经 `--guards` 完整校验；CI 直接调用脚本，入库文档维度生效、`STATUS.md` 维度自动放行 |
| **入库产物** | 校验对象是提交进仓库的代码/文档 | Schema 一致性、G-037、G-030、G-033、G-038（`--deep`）、`check_module_doc_mappings.py`、`check_capabilities_sync.py` | **CI 为权威**（`deep-gate.yml` 的 `--deep`；`ci.yml` repo-compliance 的显式步骤）；本地可跑一份做 fail-fast |

| 环节 | 在哪执行 | 说明 |
|------|---------|------|
| **文档生成** | **仅本地**：`bash scripts/check_all.sh --docs` | 产物 `STATUS.md` 为 gitignored 本地文件；`docs/testing/coverage-report.md`、`docs/governance/capabilities_registry.md` 入库，人工确认后提交 |
| **本地专属检查** | pre-commit 钩子：`--fast --guards --local` | G-031 在提交前提示"改了代码要同步改文档"（已并入暂存区变更，否则提交前看不到本次改动） |

- **多模式可叠加**：`check_all.sh --fast --guards --local` 依次执行三个模式（2026-09-13 修复：
  原实现 `MODE="${1:---fast}"` 只取第一个参数，导致 pre-commit 钩子里写的
  `--fast --docs` 实际只跑 `--fast`，docs 类门禁形同虚设；未知参数现在直接报用法并退出 1）。
- **pre-commit 钩子**（`.husky/pre-commit`）执行 `--fast --guards --local`：不用 `--docs`
  （生成属本地行为，且会重写工作树并重跑带覆盖率采集的 pytest）。
- **`.husky` 是唯一活入口**（2026-10-17 入口收口，体检 A-1/A-2）：`git config core.hooksPath`
  指向 `.husky`，钩子内**从不调用 `pre-commit run`** ⇒ 根目录原 根目录原 pre-commit 配置 的
  **31 个 hook 一次都没执行过**，已 `git mv` 归档为 `docs/archive/pre-commit-config.archived.yaml`
  （顶部作废说明逐个列出 hook 去向）。
  - `.husky/pre-commit` = `check_all.sh --fast --guards --local` **成功后**再跑三项（原先只写在死配置里）：
    SEC-001 装饰器顺序（`check_decorator_order.py`）、G-013 测试联动（`check_g_013_test_coverage.py`）、
    Mixin 治理（`check_mixin.py`）；任一失败即 `exit 1`，输出前缀 `[pre-commit]`。
  - `.husky/commit-msg` = 提交信息校验（R-014 的自动化落地）：Conventional Commits +
    **兼容历史形态**（`merge:` / `merge(scope):` / 复合类型 `test+docs:` / `feat(notify)+docs:` /
    Git 生成的 `Merge …`、`Revert "…"` / AGENTS.md R-014 的 `[Test-Fix] …`），并剥离行首 BOM。
  - 本地 `--fast` 独有的 5 项（G-005 / G-012 schema / G-012 注释密度 / G-048 / G-049）已补为
    `ci.yml` 的 `repo-compliance` 显式步骤；**G-031 仍只挂本地**（见上表"本地专属"）。
- **CI 不生成文档**：`deep-gate.yml` 执行 `--deep`（不含 `--docs`、不含 `--local`），
  已移除原先空转的 pytest 采集与 artifact 上传步骤。
- **G-038 仍在 `--deep`**：它需要 PATH 上存在 `ruff`/`mypy` 可执行文件，各开发机是否安装不一致，
  故不纳入提交时门禁；CI 的 test-backend job 用 venv 内的 ruff 强制执行。
- **G-031 ≠ CI 的 check_docs_sync.py**：前者 12 条映射（多覆盖 `scripts/`、`.github/workflows/`、
  `docs/governance/`、`docs/architecture/decisions/`），**只放本地**；后者 5 条模块映射，
  校验**入库**文档，留在 CI。两者规则集不同、互补，不做替换。
- **能力矩阵同步在 CI**：`docs/governance/capabilities_registry.md` 是入库文档，
  由 `scripts/check_capabilities_sync.py`（重生成 → 剔除生成时间戳行比对 → 还原文件）
  在 `ci.yml` repo-compliance 校验；生成动作仍在本地，由 AGENTS.md 第七节要求人工重跑并一并提交。

---

### G-055：设计令牌门禁（棘轮，只拦新增）

**规则**：

- **A 类必须为 0**：值精确命中已定义令牌的硬编码（`font-size: 13px`、`color: #ef4444`、`border-radius: 8px` 等）一旦出现即阻断——说明有人写了本可映射却未映射的样式。
- **B / C 类**：必须在基线内，且**当前次数 ≤ 基线次数**；超出即阻断（新增硬编码）。
- **次数减少**：只打 `[STALE]` 提示人工同步基线，**不阻断、脚本不自动改基线**（禁止自动更新）。

**基线**：`scripts/design_token_baseline.json`（642 条目 / 20 分组；C 629 / B 156 / A 0）。
匹配键 = **文件 + 属性 + 值**（不含行号，允许格式化导致的行号漂移），计数即上限。
分组理由写在文件内 `reason` 字段：PrimeVue `RETAINED` / SVG 图表 / `var()` fallback / 布局尺寸 / 相对单位 / 计算值 / 装饰圆角与细线 / 令牌定义 / 滤镜 / B 类无令牌项 / 2 条内联白名单。

**2026-11-24 baseline 变更（P0 视觉修复所需）**：新增 6 条目 / 9 次计数，均为**无法用令牌表达的「归零」声明**（`background:transparent`×2、`border:0`×2、`box-shadow:none`×2、`outline:none`、`top:0`、`height:100vh`），落在 P0-1（日期控件单层边框）/ P0-4（侧栏 sticky）两处；经 `--suggest-baseline` 分类后人工并入，未删改既有条目。详见该次 `fix(ui)` 提交说明。

**禁止**：整文件或整目录白名单、按目录忽略、脚本自动写基线。更新基线须人工确认并单独提交（`chore:` 或 `docs:`）。

**与审计工具的分工**：分类复用 `scripts/audit_design_tokens.py` 的 `classify()`，门禁只做"基线比对 + 阻断"，避免两份判定漂移。审计工具只读不阻断；**G-055 才是阻断点**。

**受控测试**：`tests/test_check_design_tokens.py`（9 例：新增 hex / 新增固定像素 / 新增内联 height / 基线内 B / 基线内 C / 白名单需占名额 / 超次数 / 过期只提示且不改文件 / CLI 退出码）。**真实仓库三次反证**：新增 `#123456`、新增 `font-size: 15px`、新增内联 `height: 21px` 均 exit 1；还原后 exit 0。

### G-062：门禁只读源码硬规则

- **检查内容**：`scripts/check_*.py`（含 `scripts/ops/check_*.py`）不得在运行期 import
  被测业务代码（`pilotstd.*`/`docker.*`），也不得用 `importlib`/`__import__`/`runpy`/`exec`/`eval`
  间接加载；规则与例外审批见上文「门禁依赖边界（G-062 硬规则）」。
- **执行方式**：`python scripts/check_gate_ast_only.py`（`check_all.sh --fast` + CI `repo-compliance`）。
- **退出码**：0=全部只读源码；1=有违规（逐条 `文件:行: 原因`）；2=扫描根缺 `scripts/` 或门禁脚本语法错误。
- **判定实现**：`ast.parse` 全部门禁脚本 → 遍历 `Import`/`ImportFrom` 判业务包根；
  遍历 `Call` 还原点分调用路径判间接加载，实参常量性用 `ast.Constant` 判定（保守：不可静态判定即违规）。
- **同批改造的 5 个门禁**（2026-12-05，v0.270.0）：
  | 门禁 | 旧运行期 import | 新静态读取方式 |
  |---|---|---|
  | `check_docs_drift.py` | `FACTORY_DEFAULTS` / `scope` 常量 / `ALL_EVENTS` / `Status` | AST 读 `defaults.py`（含 `EVENT_SPECS` 派生订阅键）、`scope.py`、`events.py`、`status.py` |
  | `check_g_012_sql_schema.py` | `from pilotstd.core.db import Database`（临时库跑迁移） | `scripts/_schema_static.py` AST 解释迁移 DDL → 内存 sqlite3 回放 |
  | `check_schema_consistency.py` | 同上 | 同上（共享 `_schema_static.build_schema`） |
  | `check_g_025_adapters.py` | `from pilotstd.query.search_strategy import ADAPTER_TYPE_MAP` + `importlib` | AST 读 `search_strategy.py` 字典字面量 + 各适配器模块 `DISPLAY_NAME` |
  | `check_channel_schema_parity.py` | `channel_spec`/`manager`/`i18n` import + 渠道类实例化 | AST 读 `CHANNEL_SPECS` 声明、`manager._CHANNEL_CLASSES` 派生结构、渠道类 `name` 属性与 `get_config_schema()` 返回形态 |
- **等价性证据**：`tests/test_gate_ast_refactors.py` 用真实迁移链（测试侧允许 import）作 oracle
  逐表逐列比对静态 schema（45 表 / 451 列全等）；返回「硬阻断 `pilotstd`/`docker` import 的子进程」中
  5 个门禁仍 exit 0；G-052 三类事实源与运行期常量严格相等。改造前后门禁输出对比见
  `docs/onboarding/27-implementation-log.md` 对应批次。
- **受控测试**：`tests/test_check_gate_ast_only.py`（18 例）+ `tests/test_gate_ast_refactors.py`（14 例）。

---

## 版本历史

### G-064：分支意图注释门禁（全仓，阻断级）

- **目标不是注释率**：每个 non-obvious 分支说明“为何走到/正常为何不走/后果代价”。G-012 的 3% 密度保留防裸代码，不作质量判据、不调高、不做注释率考核。
- **候选口径**：复用阶段 A 盘点扫描器（Python AST + TypeScript Compiler AST）；全仓不为 diff，含未改旧行。guard / fallback_except（不含直接 re-raise）/ 注释关键词分支 / 配置开关 / 命名数字常量 / 内联数字阈值。
- **通过条件**：紧邻有 why 线索注释，或显式 `# 无需注释: <理由>`（理由不能空），或基线记录 file+代码指纹（不按行号）中 decision=C/决定不写 B 且 reason 非空。新代码无基线默认失败。
- **基线只减不增**：`scripts/intent_comment_baseline.json` 来自阶段 B 全量 triage（C 2,609 + B 1,236；同文件重复代码同指纹折叠为3,339唯一key）。相对 base-ref 新增 key 默认 exit1；维护者在 PR 明文理由、完成评审后设 `INTENT_BASELINE_APPROVED=1` 且新条目带 `review` 才允许。行内豁免同样在 PR diff 中评审，不允许空理由。
- **接入**：CI `test-frontend`（已 pnpm install，Node+TypeScript 可用）与 `.husky/pre-commit`，任一失败阻断。默认全仓结果：candidates**4,288**（原盘点4,273+门禁脚本自身15）、comment_why**1,221**、inline_exempt**0**、baseline**3,067**、violations**0**（基线未用的已写 why 项走注释通过）。新增无 why 守卫反证 exit1；受控测试 6 passed。
- **局限**：machine gate 只能检“有无 why 线索/是否评审豁免”，质量由独立抽检与 PR 评审；现有 608 条已有 why 线索不推倒重写，缺句补句。首次全量见 `docs/audits/2026-12-19-comment-governance-stageb.md`。

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| v2.93 | 2027-01-02 | **CI 优化实测回填（非门禁）**：P0 纯文档 PR #322 4.22 分钟（原 13.4）、纯文档 main push #2463 4.58 分钟（原 20.6）；P1 `ci:full` 代码 PR #321 14.33 分钟（后端 full 13.2 与 GUI 覆盖率 7.5 并行、`coverage-gate` 0.2、GUI 分片 9.2/6.6/8.6）；P1 代码 main push #2464 10.08 分钟（`version` 正常成功、docker/exe skipped、fast 层 skipped）；Deep Gate #647 0.52 分钟。详见 `docs/audits/evidence/2027-01-02-ci-pipeline-audit.md` §6；Release Record 下一次发布链路未实测。 |
| v2.92 | 2027-01-02 | **CI P2 静态检查去重（门禁执行方式变更，非删除门禁）**：`lint-fast` 成为 Ruff/Mypy/G-038 + G-020 Vulture 唯一权威执行点；`deep-gate.yml` 只跑 `--guards`（G-030/G-032/G-033/G-037/G-056/schema），不再跑 `--deep`；`repo-compliance` 移除重复 G-038；`test-backend` 移除 Ruff/Vulture 步骤；job/check 名不变；`tests/test_ci_pr_gate_config.py`、`tests/test_ci_pipeline_efficiency.py` 同步。 |
| v2.91 | 2027-01-02 | **CI P1 提速（B1/C1 + GUI 分片，门禁执行方式变更，非删除门禁）**：main push 只保留 lint-fast + test-backend full + test-gui-coverage/coverage-gate + version/build；test-frontend/test-gui-unit×3/test-e2e/e2e-coverage/frontend-e2e/security-scan 在 push 不再重跑，repo-compliance 仅 docs-only push 保留；version needs 改为 `[scope, lint-fast, test-backend, test-gui-coverage, coverage-gate]`（防依赖跳过导致发版静默跳过）；新增 `coverage-gate` 合并后端+GUI 覆盖率并保留 51/58/95/20 阈值，`test-gui-coverage` 仅 full_tier 且与后端并行；Windows GUI 分片改按 `scripts/ci_gui_shards.py` + `ci_gui_shard_weights.json` 历史耗时均衡（`-m "not e2e"` 去重）；新增 `tests/test_ci_pipeline_efficiency.py`。详见上文 P1/P2 节。 |
| v2.90 | 2027-01-02 | **CI 文档-only 快速通道（P0，门禁执行方式变更，非删除门禁）**：新增 `scripts/ci_change_scope.py`（只读 git 判定）与 `ci.yml` 首个 `scope`/`change-scope` job；全部变更落在 `docs/**` 或仓库根 `*.md` 时 `docs_only=true`：`test-frontend`/`test-gui-unit`×3/`test-gui-coverage`/`test-e2e`/`e2e-coverage`/`frontend-e2e`/`security-scan` 整 job 跳过（GitHub 将 skipped 视为成功），`test-backend` 只跑 fast 档（保留门禁自测与文档/发布记录回归），`lint-fast (G-038)`、`deep-gate-check`、`repo-compliance` 照常运行；无法判定/空范围/`ci:full`/schedule/dispatch 回退全量。**必需检查口径明确为 6 项**：`change-scope`、`lint-fast (G-038)`、`test-frontend`、`deep-gate-check`、`test-backend`、`repo-compliance`（后两项补齐 v2.65 文档已写但 ruleset 未生效的缺口；`change-scope`/`lint-fast (G-038)` 为前置防跳过漏洞）；同步 ruleset、`docs/ci-lessons.md` 与 `tests/test_ci_docs_only_lane.py`。详见上文「文档-only 快速通道」。 |
| v2.89 | 2027-01-02 | **库根标准 PDF 导入 op `root_standard_import` 的 retire AST 白名单登记（非门禁；v0.287.0）**：`root_standard_import_apply.py` 的 `_move_verified`/`_restore_files`/`_recover_items` 三处 `shutil.move` 登记理由（校验后移动、失败按意图回退、崩溃恢复；歧义交人工）；未改门禁逻辑。 |
| v2.88 | 2027-01-02 | **DEP-02 fetch_failure_timestamps 专用 admin API（非门禁；v0.287.0）**：新增 4 个 admin 端点（dry-run/apply/rollback dry-run/rollback apply；显式 `v73_offset` + plan_token + 整库备份 + manifest 精确回滚 + 域审计/任务历史）；核心拆为 `pilotstd/monitor/fetch_failure_timestamps.py` + `_rollback.py`，`scripts/repair_fetch_failure_timestamps.py` 改薄 CLI 壳（参数/退出码/备份/manifest 兼容）；路由计数 53/178→55/182、196→200；新增 `tests/test_api_fetch_failure_timestamps.py`（10 例）+ 既有脚本 8 例。 |
| v2.87 | 2027-01-02 | **GOV-12 fetch_failures.created_at 显式 UTC 写入 + 历史修复脚本（非门禁）**：新增 `time_utils.iso_now_utc()`；服务端/Win 附件归档/Docker 后台解析三个写入点显式写 `+00:00`；新增 `scripts/repair_fetch_failure_timestamps.py`（默认 dry-run；`--v73-offset`；`--apply` 备份+manifest；`--rollback` 精确恢复），副本库 apply+rollback 实测、生产未执行（DEP-02）；runbook `docs/ops/repair-fetch-failure-timestamps.md`。不改 schema/迁移版本/门禁语义。 |
| v2.86 | 2027-01-01 | **新增 Release Record 自动记录 workflow（非门禁）**：`.github/workflows/release-record.yml` 监听 `CI/CD` 完成，`scripts/release_record.py` + `release_record_render.py` 读取正式 Release/tag/VERSION/CI 作业，生成 `docs/audits/evidence/` 记录；GitHub App 令牌创建 docs-only PR 并启用 auto-merge；预发布/草稿/旧 tag/已有记录或 PR 跳过，手工 `workflow_dispatch` 默认 dry-run。触发用 `workflow_run` 而非 `release`（CI 用 `GITHUB_TOKEN` 发 Release 不触发 `release` 事件）。不新增/修改门禁语义；测试 `tests/test_release_record.py`（11 例）。真实 Release 端到端待 REL-01。 |
| v2.85 | 2026-12-19 | **新增 G-064 分支意图注释门禁（全仓阻断级）**：Python AST + TS Compiler AST 全仓 4,288 候选（原盘点4,273+门禁自身15）；why 紧邻/行内无需理由基线 file+代码指纹只减不增；CI test-frontend + precommit；coding-standards/PR模板同步；四发现只登台账不改逻辑；全仓0违规。 |
| v2.84 | 2026-12-18 | **repo-compliance 新增文本编码门禁**：git 跟踪文件 UTF-8 BOM（EF BB BF）→ FAIL；PR 标题/正文及 commit message 连续 3 个以上半角问号或 U+FFFD → FAIL；`scripts/check_text_encoding.py` 只读 git 索引/事件 JSON，无新增文件也执行；反例测试 `tests/test_text_encoding_gate.py`（含三连问号 PR 标题必须红）；清理 17 个历史 BOM 跟踪文件。 |
| v2.83 | 2026-12-16 | **retire AST 白名单跟进（0.275.5）**：归档对账的过期孤儿清理拆到 `_cleanup_expired_orphans`，白名单函数名同步；门禁仍拦截未登记删除。 |
| v2.82 | 2026-12-15 | **发版后文档合并不得重建镜像（0.274.22）**：`docker`/`exe` job 的 `if` 增加 `needs.version.outputs.bumped == 'true'`；docs-only 合并时 version job 判 `bumped=false`，两构建 job skipped，同版本 tag/镜像 digest 不被覆盖。`tests/test_ci_workflow_contract.py` 增加两条契约回归。 |
| v2.81 | 2026-12-14 | **retire AST 白名单登记（0.274.21）**：`backup_restore.restore_backup`（恢复临时目录清理）与 `retention_groups.cleanup_quarantine`（隔离区到期移除，逐条审计先行）登记理由；门禁仍拦截未登记删除。 |
| v2.80 | 2026-12-14 | **G-052 修复 P2-32**：`check_docs_drift.py` 不再把「反引号含点号」一律当配置键；仅当 token 是已知配置键/配置前缀，或在配置语境（行内“配置/config/settings/环境变量”或配置表表头“配置/默认值”上下文）中才报 `unknown_config`，代码符号（如 `module.func`）不再误判。受控测试 `tests/test_check_docs_drift.py` 增 3 例（代码符号不误报/配置表未知键仍报/已知键放行）。 |
| v2.79 | 2026-12-07 | **未结事项批次（未发版）**：① 后端 #10 反代子路径（docker/middleware.py 的 X-Forwarded-Prefix/PILOTSTD_ROOT_PATH，Web VITE_BASE_PATH，只影响 URL/不影响容器路径）与 #11 非 GB 下载出口（cqis_download，DB50 地方标准 PDF；G-060 文案由「仅 openstd」改为 openstd+cqis）；#4 GB/T 713.7-2023 只读取证=在盘未索引。② 本批运维 #1 测量全链路 runner（默认 dry-run，--apply 需 --confirm）+ 脚本原生 started_at/finished_at（P1 闭环）；#2 /api/health（capability_book 字段） 陈旧字段（30 天，参照取 book_version/measured_at 较旧者）；#3 DB 与能力书 .bak 统一保留最近 5 份（迁移快照不删）。③ Win #5/#8 主题令牌生成器扩展 legacy 回滚校验（G-058）+ 四主题逐键=Web 令牌 + 布局尺寸走生成 TOKENS；#6 路由日志写数据目录；#7 Win 能力书版本比对与 Docker 同规则；#9 文件监听落盘自动归档。受控测试同批；文档 08/27 与模块文档已回写。 |
| v2.77 | 2026-12-05 | **新增 G-062「门禁只读源码」硬规则 + 5 个门禁 AST 化（v0.270.0）**。背景：同类病第二次——G-059 import 适配器缺 `httpx`（PR #155）、i18n 完整性测试 import UI 缺 `PyQt6`（PR #159），病根都是**门禁在运行期 import 被测业务代码**。本批规矩化：① `scripts/check_gate_ast_only.py` 机械扫描 `scripts/check_*.py`（含 `scripts/ops/check_*.py`）的 `import pilotstd/docker` 与 `importlib/__import__/runpy/exec/eval` 间接加载（保守判违规；明显常量非业务路径放行），违规 exit 1、扫描根/语法错误 exit 2；② 5 个历史违规门禁全部 AST/文本化——`check_docs_drift.py`（配置键/事件/状态 AST 读，含 `EVENT_SPECS` 派生 `notification.rules.*` 复算）、`check_g_012_sql_schema.py` + `check_schema_consistency.py`（新增 `scripts/_schema_static.py`：AST 解释迁移 DDL → 内存 sqlite3 回放，零 `Database` import，45 表/451 列与真库逐列一致）、`check_g_025_adapters.py`（`ADAPTER_TYPE_MAP` + `DISPLAY_NAME` 静态读，解除 PYTHONPATH 前置）、`check_channel_schema_parity.py`（`CHANNEL_SPECS`/`manager._CHANNEL_CLASSES` 派生结构/渠道类 `get_config_schema()` 静态互证，i18n `t` 依赖消除）。新增 `scripts/_gate_ast_read.py` / `_docs_drift_facts.py` 工具模块；接入 `check_all.sh --fast` 与 CI `repo-compliance`；文档新增「门禁依赖边界（G-062 硬规则）」（定义/校验/自测/例外审批）；受控测试 `tests/test_check_gate_ast_only.py`（18 例）+ `tests/test_gate_ast_refactors.py`（14 例，含真库 oracle 与「阻断业务 import 后仍 exit 0」反向验证）；例外清单为空。边界见 `docs/onboarding/08`「门禁依赖边界」；实现记录 `docs/onboarding/27`；CI 教训 `docs/ci-lessons.md`。 |
| v2.76 | 2026-12-05 | **新增 G-061 Win UI i18n 文案门禁（v0.268.0 P1-C 收口）**：`scripts/check_win_ui_i18n_literals.py` 用 AST 扫描 `pilotstd/ui/**/*.py` 中**未被 `_()/tr()` 包裹的中文字符串**，排除 docstring/属性 docstring（G-012 强制中文）、`logger.*` 等日志调用实参（日志按 08 边界保留）、`# i18n-allow` 行；整文件豁免仅 4 个非 UI 模块（`_self_check.py`/`table_constants.py`/`themes.py`/`download_flow_engine.py`，理由在 `scripts/win_ui_i18n_baseline.json`）。同批把 `pilotstd/ui/**` UI 可见文案全部迁三语键（新增 136 键，`settings.*`/`toolbar.*`/`menu.*`/`table.*`/`dialog.*`/`status.*`/`summary.*`/`export.*`/`worker.*`），f-string 改 `.format()`；`_settings.py` 拆出 `_settings_ocr.py` 压回 G-010 警告档基线。接入 `check_all.sh --fast` 与 CI `repo-compliance`；受控测试 `tests/test_check_win_ui_i18n_literals.py`（17 例）、三语完整性 `tests/unit/test_i18n_completeness.py`（+3 例）。边界见 `docs/onboarding/08-known-boundaries.md`「Win UI i18n 边界」；实现记录 `docs/onboarding/27`。 |
| v2.75 | 2026-12-04 | **G-059 改为纯 AST 静态读取（PR #155 `repo-compliance` 假红修复）**：初版 `scripts/check_site_capabilities.py` 直接 `from pilotstd.query.adapters.registry import ALL_ADAPTERS`，而 CI `repo-compliance` 作业不装 httpx/requests → `[FAIL] 适配器注册表导入失败: No module named 'httpx'`（exit 2），门禁把「环境缺依赖」误判成「能力书不一致」。修复：registry.py 的 `ALL_ADAPTERS` 字典字面量 + 各 adapter 模块类定义的 `supports_replaces_detail` + base.py 默认值全部 AST 静态读取，脚本零 `pilotstd`/adapter/网络库 import（依赖仅标准库 + PyYAML）；静态解析失败（文件缺失/非字面量/类找不到/键重复）→ exit 2 并逐条打印，不静默放行。G-060 生成器本就只依赖 yaml，复核确认无 adapter import。测试新增「子进程阻断 httpx/requests/pilotstd 后 exit 0」+「源码无 heavy import」+ 临时源码树 6 例（26 → 36 例）；教训登记 `docs/ci-lessons.md`。 |
| v2.74 | 2026-12-04 | **新增 G-059 站点能力书一致性 + G-060 能力矩阵文档同步（v0.266.0 能力书 v3）**：`config/site_capabilities.yaml` 升 schema 3.0（`query_modes`/`supports_replaces_detail`/`supports_download`/`supported_code_systems`/`auth`/`name_search` + `rate_limit`/`concurrency`/`timeout_seconds`/`anti_crawl` + `measurement_status`/`measured_at`/`sample_size`），旧读取方（`router_v2.load_capabilities`、`platform/aggregate_factory`、`docker/api/query_aggregate`）只读 v2 旧字段仍工作。G-059 `scripts/check_site_capabilities.py`：schema 3.x、24/24 站点集、v3 必填字段齐全（值可 unknown 不许缺省）、`supports_replaces_detail` 逐站等于 `BaseAdapter` 类属性、枚举/类型/一致性校验；G-060 `scripts/gen_adapter_capability_doc.py --check`：`docs/reference/adapter-capabilities.md` 由 YAML 生成并逐字节校验。同批：实现摘要「21 个生产站点」→ 24、`query.md` 适配器计数与能力矩阵入口、`adapter-development.md` 能力书流程、`docs/onboarding/08` 能力书边界、实测计划 `docs/plans/2026-12-04-adapter-capability-measurement.md` + 非门禁实测脚本 `scripts/ops/measure_adapter_capabilities.py`。受控测试：`tests/test_check_site_capabilities.py`（26 例）、`tests/test_check_adapter_capability_doc.py`（11 例）、`tests/test_adapter_capabilities_v3_compat.py`（17 例）。 |
| v2.73 | 2026-12-04 | **新增 G-058 Win 视觉字面量门禁（v0.263.0 视觉令牌收口）**：`scripts/check_win_visual_literals.py` 用 AST 扫描 `pilotstd/ui/**/*.py` + `main.py` 字符串常量中的 hex / `rgb(a)` / `hsl(a)`（注释与 docstring 不计；允许清单仅生成产物 `tokens_generated.py`，不设基线、A 必须为 0）。接入 `check_all.sh --fast` 与 CI `repo-compliance`。同批：`themes.py` 的 4 主题 × 20 键 QSS 配色改由 `scripts/gen_win_tokens.py` 从 Web 主题令牌生成（`QSS_COLOR_SCHEMES`/`QSS_FONTS`/`QSS_DARK_THEME_NAMES`），新增 `pilotstd/ui/theme_tokens.py` 作为控件内联样式唯一取色入口；Web `themes.ts` 补 `surfaceAlt/gridline/hoverBg/logBg` 四键、`design-tokens.css` 补字体族令牌（`style.css --sans/--mono` 改别名）。受控测试：`tests/test_check_win_visual_literals.py`（13 例）、`tests/test_win_tokens_sync.py`（生成幂等/QSS 键空间）、`tests/test_win_theme_contrast.py`（四主题文字色 ≥4.5:1，20 例）、`tests/gui/test_themes.py`（生成链/回滚）。依据：`docs/architecture/modules/ui.md` §Win 视觉令牌收口。 |
| v2.71 | 2026-12-03 | **CI `exe` 作业发布形态 onefile→onedir+zip（v0.258.0）**：`desktop/PilotStd.spec` 改为 onedir（`EXE(..., exclude_binaries=True)` + `COLLECT`），`datas` 补 3 个运行时数据文件（`pilotstd/core/topic_index_data.json`、`pilotstd/core/notification/user_moments_data.json`、`pilotstd/announcement/data/source_code_corrections.json`），`hiddenimports` 显式补 `_builders_defense` 与 `ctypes.wintypes`（动态 `builder_ref`/Windows 凭据路径，onefile 用户日志实测缺失）；CI 用 PowerShell `Compress-Archive` 把 `dist/PilotStd/` 打成 `PilotStd-v<version>-win64.zip` 上传 Release（不再上传单 exe），同 zip 保留 `PilotStd-onedir-win64` artifact 7 天排障，打包步骤校验关键数据文件确实进 `_internal/`。job id/needs/if 与 tag 逻辑不变（分支保护必需 check 仍为 `exe`）。静态契约：`tests/test_ci_workflow_contract.py`（+3 例：onedir 构建+zip 打包、Release 只传 zip 且 body 写解压运行路径、artifact 校验）+ 新增 `tests/test_desktop_packaging_contract.py`（6 例：EXE/COLLECT 结构、hiddenimports、datas 源存在、event_spec 全部 builder_ref 模块存在）。排障/防 AV/回滚见 `docs/ops/2026-12-03-win-onedir-packaging.md`。 |
| v2.70 | 2026-12-02 | **G-057 基线清空（B0.6 V2 修复，v0.252.0）**：`query/defense_probe_report.py` 不再 `from docker.manager import get_manager`，改为 `manager_provider` 注入（默认 None → 离线安全跳过）；`scripts/check_arch_layers.py` 删除唯一基线豁免，基线现为空（此后新越界直接 FAIL）；受控测试 `tests/test_arch_layers_gate.py` 同步断言 `exempted == []`。 |
| v2.69 | 2026-12-02 | **新增 G-057 架构层边界门禁（B0.5 V6）**：`scripts/check_arch_layers.py` 用 AST 检查 import 方向（Core 禁 Qt/FastAPI/docker/UI/platform；ui/platform 禁 docker/FastAPI）；仅有 1 条基线豁免（`query/defense_probe_report.py → docker.manager`，B0.6 修复后清空）；受控测试 `tests/test_arch_layers_gate.py`（仓库正例 + 各层判别力 + 相对导入 + 基线失效）。同批 V1 修复（Core 聚合器去 PyQt6，桥迁 `pilotstd/platform/desktop_bridge.py`）与 V3/V4（路径/审计端口）落地，规则见 `docs/plans/2026-12-02-architecture-layer-matrix.md` §六。 |
| v2.68 | 2026-12-01 | **CI 失败可取证（`test-backend`，lane ci-failure-forensics）**：背景 —— main push 的 `test-backend` 连续失败，check-run 注解只给测试名（`::error title=Pytest failure::<nodeid>`）而无断言内容，Actions 日志 API 需 `actions:read`（本仓 token 拿不到）⇒ 无法定位。改动：① 首跑/重跑 junit 落**固定文件名** `/tmp/junit-full.xml`、`/tmp/junit-retry.xml`（重试步骤此前无 junit，重跑结果不可回读）；② 新增 `if: always()` 的 `Upload pytest junit reports (failure forensics)` 上传 artifact `pytest-junit-failures`（`if-no-files-found: ignore`，失败 run 可下载完整 traceback / 参数化矩阵 / 重跑对照；**必须排在 `Restore network` 之后**——首次 CI 验证实测 iptables 阻断窗口内 `Failed to CreateArtifact: ECONNREFUSED` 会把绿 job 判红，run 46462265574，契约测试已锁定该顺序）；③ `scripts/ci_failed_nodes.py` 新增 `failure_details()` / `format_annotation()`：junit `classname`→nodeid、`<failure message>` / `<error message>` 首行（截断 300 字符、单行化）、`file`/`line` 属性优先并以 traceback 末行兜底、GitHub workflow command 转义；`Backend failures summary` 升级为 `::error file=...,line=...::<nodeid>: <消息>`（限 20 条防刷屏），重跑仍失败→error（真失败），重跑通过→warning（flake 已消化）；④ `scripts/ci_timing_summary.py` 默认 junit 路径同步为新文件名。回归：`tests/test_ci_failed_nodes.py`（+8 例：消息/行号/traceback 兜底/截断/转义/占位）、`tests/test_ci_workflow_contract.py`（+2 例：artifact 名称+always+双报告、摘要注解契约）、`tests/test_ci_backend_flake_guard.py`（+1 例：重跑 junit 落盘）。 |
| v2.67 | 2026-11-30 | **登记受控维护操作框架 + 数据修复 op（v0.236.0）**：新增 `pilotstd/monitor/maintenance_ops.py`（`MaintenanceOp` 注册表 + 干跑计划令牌〔plan_hash 绑定 + 600s TTL + 一次性〕+ 单飞锁 + apply 前自动备份 + 包络审计 + `task_execution_history` 观测）与 `pilotstd/monitor/data_repair.py`（0.234 离线修复核心抽取，CLI 与 op 同源）；新增 3 个端点 `GET /api/maintenance/ops`、`POST /api/maintenance/ops/{op_id}/dry-run`、`POST /api/maintenance/ops/{op_id}/apply`（全部 `@require_role("admin")`，写端点 CSRF + 审计，G-051/`audit_api_matrix --check` 通过）；`scripts/ops/data_reconcile_repair.py` 改为薄壳复用同一实现（G-031 `scripts/` → 本文件同步登记）；前端「设置 → 系统管理 → 维护操作」卡片 + 三语 + vitest。错误码语义 401/403/404/409（`plan_stale`/`op_locked`/`plan_token_*`）/422（`confirmation_required`）。验证：`tests/test_maintenance_ops.py`（23 例，含 93 项同类样本、单飞并发、令牌过期/篡改/一次性、备份、回滚、审计、task history、超时看门狗）+ `tests/test_api_maintenance_ops.py`（19 例，鉴权/CSRF/错误码/端到端 apply）+ `tests/ops/test_data_reconcile_repair.py`（6 例回归）+ 前端 `MaintenanceOpsCard.test.ts`（8 例）。设计与回滚手册见 `docs/architecture/modules/maintenance.md`、`docs/ops/2026-11-30-maintenance-ops-runbook.md`。 |
| v2.66 | 2026-11-30 | **登记数据完整性修复运维脚本（非门禁）+ 对账组 4b 口径修正**：新增 `scripts/ops/data_reconcile_repair.py`（默认 `--dry-run` 零写入，`--apply` 必须 `--yes`，单事务 `BEGIN IMMEDIATE` + 逐行 `rowcount==1` 校验 + `audit_logs` 审计 + 幂等；A 类收藏路径改指唯一索引路径、B 类孤儿引用双表同事务改指存活公告行、公告类 only-observe；**不删行/不改 status/不动 file_index**）。同批修正 `pilotstd/monitor/reconcile_checks.py` 组 4b 判据：由 `(代号,编号,分部,年份)` 精确键改为与 `announcement/matcher.py::_find_in_file_index` 同口径（代号归一 + 编号，含 `superseded_by` 被代替号回退；`part`/`year` 不参与），修掉 2026-11-30 生产 450 处误报（273 分部命名差异 + 159 新版未下载 + 17 被代替号命中）并保留 1 条真实信号。按 G-031 的 `scripts/` → 本文件映射同步登记；取证与处置见 `docs/ops/2026-11-30-data-integrity-remediation.md`。验证：`tests/ops/test_data_reconcile_repair.py`（7 例）+ `tests/test_monitor_data_reconcile.py`（4b 口径 2 例 + 原四组/通知/cron/API 权限），生产只读复算 844 行 → 直接 826 / 被代替号 17 / 漂移 1。 |
| v2.65 | 2026-11-29 | **CI `test-backend` 分层执行（fast/full）+ 缓存 + 可观测性（门禁执行方式变更，非删除门禁）**：`test-backend` 拆两层而**job id/名称不变**（分支保护必需 check 仍是 `test-backend`）——PR 默认跑 `fast`（门禁自测 + 高风险模块回归，目标 ≤6min），`main` push / 每日 `schedule` / PR 打 `ci:full` 标签跑 `full`（与改造前逐字一致的完整后端集合，含 `--cov-fail-under=45`）。分层清单与依据的**唯一事实来源**是 `scripts/ci_test_tiers.py`（`GROUPS` 逐组写明入选理由，`--check` 锁定 fast⊆full、组间无重叠、关键回归锚点 `REQUIRED_FAST_FILES` 不得移出、文件数预算）；`tests/test_ci_workflow_contract.py` 把 job 名集合、full 层门禁参数、ci.yml 忽略集与脚本常量的一致性、schedule/并发组、缓存键、可观测性接线全部钉成静态契约。**门禁强度**：G-034 覆盖率阈值改为只在 full 层断言（fast 子集覆盖率必然低于全量阈值，判定会结构性假红），阈值口径与阻断时机（main push/定时/`ci:full`）不变；其余 `test-backend` 内静态门禁（G-008/009/010/011/025/028/039/051/052、vulture、G-038 ruff）两层全跑。**缓存**：setup-python 的 `cache-dependency-path` 显式列全安装入口（原先默认键不覆盖 `docker/requirements-docker.txt`）、补 `test-gui-coverage`/`frontend-e2e` 的 pip 缓存、`frontend-e2e`/`docker` 补 pnpm store 缓存并把 pnpm 安装前移到 setup-node 之前。**并行/触发**：并发组并入 `github.event_name`（避免新增的夜间 schedule 取消正在跑的 main 发布 run）；schedule 下与事件范围相关的作业显式跳过。**可观测性**：`test-backend` 加 `--durations=20` 与 `scripts/ci_timing_summary.py`（阶段耗时 / 慢测试 top20 / fast 预算判定写 `$GITHUB_STEP_SUMMARY`）。分片：保留 `-n auto`，**不引入 pytest-split**（理由见 `docs/ci-lessons.md`：单 runner 内 xdist 已并行，跨 job 分片要付重复安装 + 覆盖率合并成本，收益不抵复杂度）。教训见 `docs/ci-lessons.md` 同日节。 |
| v2.64 | 2026-11-29 | **登记数据完整性周巡检运维脚本（非门禁）**：新增 `scripts/ops/data_reconcile.py`（`--dry-run` 零写入 / `--fix-safe` 可逆低风险修复 / `--vacuum` 手动 VACUUM 守卫），实现在 `pilotstd/monitor/data_reconcile.py`、`reconcile_checks.py`、`db_health.py`；周巡检接入 `docker/scheduler.py`（`data_reconcile`，默认每周日 03:00，`monitor.data_reconcile.*` 可关）与 admin 只读/手动端点（`GET /api/monitor/data-reconcile/report`、`POST /api/monitor/data-reconcile/run`、`GET /api/monitor/db-health`、`POST /api/monitor/db-health/vacuum`）。VACUUM **不进 cron**，前置守卫＝备份存在 + 写锁探测（`BEGIN IMMEDIATE`）通过。新增通知事件 `data_reconcile_alert`（i18n 三语 + EventSpec + 构建器 + 用户时刻显式例外）。验证：`tests/test_monitor_data_reconcile.py` + `tests/test_monitor_db_health.py`（21 例，含四组正反例/通知载荷/cron/API 权限/VACUUM 成功与三条失败路径/dry-run 零写）。 |
| v2.63 | 2026-11-29 | **版本号前跳语义修复（CI `version` job，真实红）**：并行车道集成使 main 的 `VERSION` 从 `v0.215.0` 前跳到 `0.224.0`，旧 `bump_version.py --check` 只接受「按提交计算出的期望值 0.216.0」→ 合法前跳被判失败、无法打 tag/发镜像。改为**仓库 VERSION 为权威**：`scripts/version.py` 新增 `resolve_release_version()`（前跳合法/回退非法/同版本无变更不算 bump）+ `--release` 模式；`scripts/bump_version.py` 的 `--check` 改为发布三要素校验（VERSION>tag、CHANGELOG 顶部条目、`__init__.__version__` 一致）且 `--apply` 不再把前跳版本写回旧值；`ci.yml` 的 Bump/Verify/tag 三步同批改口径。回归 `tests/test_version_forward_jump.py`（纯函数 + 文件层 + CLI + workflow 静态契约）与 `tests/test_ci_version_tag_step.py` 更新；教训见 `docs/ci-lessons.md`。 |
| v2.61 | 2026-11-21 | **新增 G-055 设计令牌门禁（棘轮）**：`scripts/check_design_tokens.py` + 基线 `scripts/design_token_baseline.json`（611 条目 / 18 组；A 0 / B 115 / C 628）。规则：A 类必须为 0；B/C 类不得超过基线次数；数量减少只提示不阻断；禁止脚本自动更新基线（只能 `--suggest-baseline` 打印候选、人工提交）。接入 `check_all.sh --fast` 与 CI `test-frontend`。分类复用 `audit_design_tokens.classify()` 避免判定漂移。验证：受控测试 9 例 + 真实仓库三次反证（新增 hex / 新增固定像素 / 新增内联 height 均 exit 1，还原后 exit 0）。 |
| v2.60 | 2026-11-21 | **登记设计令牌审计工具（非门禁）**：新增 `scripts/audit_design_tokens.py`（只读，扫描 `web/src` 下 .vue/.css 的硬编码视觉字面量，A/B/C/D 分类，刷新 `docs/design-token-audit.md` 的生成区块）。按 G-031 的 `scripts/` → 本文件映射同步登记；其阻断形态为**待建的 G-055**（棘轮门禁，只拦新增，与审计工具共用分类函数）。同批交付 `docs/design-token-audit.md`（A 979 / B 115 / C 628 / D 0）。 |
| v2.56 | 2026-11-19 | **G-029 识别「仅注释变更」，不再误判缺测试**：G-029 要求 `pilotstd/ui/` 变更必须同步 `tests/gui/`｜`tests/test_ui*`，但注释/docstring 变更不改变语义，强制补测试只能产物化无意义用例。新增 `is_comment_only(path, range)`：取范围左端基线内容与工作区内容各建 AST，docstring 文本归一化为占位符后比较，两侧相同即剔除；基线取不到（新增文件/git 不可用/读失败）或语法错误一律按真变更处理。同批补 `sys.stdout.reconfigure(encoding="utf-8")`（Windows GBK 控制台打印 ❌ 明细会 UnicodeEncodeError）。起因：V-17 注释规范化批的 15 个 `pilotstd/ui/` 纯注释文件被判红。测试 `tests/test_check_g_029_comment_only.py`（5 例） |
| v2.55 | 2026-11-19 | **G-012 `[LANG]` 改为按词判定（V-17 收口，1511 → 0）**。原规则「注释里出现任意英文字母即警告」，对中文注释引用标识符 100% 误报——全仓 1511 条里绝大多数是 `PILOTSTD_API_TOKEN`、`aggregate_keys.py`、`task_id` 这类查证入口。改为：先剔除工具指令（新增 `i18n-allow`，与 `noqa` 同类）、行内代码（反引号）、引号字符串、文件名形态；剩余英文片段只拦**英文普通词**（warning/debug/def/import/dict 等），形如代码标识符的（含 `_` `.` `/` 括号连字符、数字，或含大写字母）放过。口径延续 v1.13 裁定「能中文化的一律中文，用作查证入口的标识符不意译」，区别是标识符**不再需要逐条登记白名单**。实测：1511 → 504（规则收口）→ 0（504 行分 6 批改写：叙事词译中文，裸标识符加反引号）；`--fix` 仍禁止使用（其实现是删光英文字母，见 v1.13）。 |
| v2.53 | 2026-11-15 | **P2-11 数据修复脚本扩展（非门禁）**：`scripts/repair_validity_keys_v2.py` 新增 `--source validity`（用 `standard_validity` 内部同号/同年 canonical，不再依赖已清空的 `file_index`）；同批修复 validity 键登记根因（`build_standard_number` + `register_new_standard` 守卫），生产 apply 待窗口 |
| v2.52 | 2026-11-14 | **A-37 收口（非门禁变更）**：`scripts/run_local_e2e.sh` 显式 `export PILOTSTD_RUN_NETWORK_TESTS=1`——网络 e2e 默认跳过，该脚本是唯一手动入口；**CI 不设该变量 ⇒ 网络 e2e 不在 CI 运行**（已在测试文档中明确标注为已知缺口，不是静默跳过）。同批记录：多用户主线分阶段计划（`docs/plans/2026-11-14-multiuser-mainline.md`）、A-33 查证（`docs/records/2026-11-14-a33-lazy-getters-audit.md`）、diff coverage 两步走（先只报告不阻断 + PR 模板"先补测试"）；同批 `ci.yml` 移除 `_get_mock_adapter` 的过期 grep 豁免（A-33 删除 20 个懒加载 getter 后该豁免已无对象） |
| v2.51 | 2026-11-14 | **G-052 第二阶段：计数声明全覆盖审计**：新增 `scripts/audit_count_claims.py`——用 `git log --since` 圈出近 3 个月改动的 docs，只对**含计数类声明**的文档做分母（纯错别字改动不误伤）；命中项必须登记在 `COUNT_CLAIMS`（由 G-052 校验数字）或在 `scripts/count_claims_exempt.json` 写明理由，**空理由按违规**；豁免过期（窗口内不再命中）给 WARN 提示删除。接入 `check_all --fast` 与 CI `repo-compliance`（`--strict`）；拿不到 git 历史（浅克隆）时降级 WARN 不误红。度量口径按用户裁定：**机器全量查"有没有"，人工季度抽检"理由真不真"**。测试 `tests/test_audit_count_claims.py` 9 例（含 2 例浅克隆防守）。**同日加固（评审反馈）**：① `--strict` 下拿不到 git 历史（浅克隆 `fetch-depth: 1`）直接 **FAIL（exit 2）**，不允许降级 WARN——否则门禁恒绿却不检查；`repo-compliance` 的 checkout 已确认 `fetch-depth: 0`。② 宽口径抽样 15 篇发现"`N 张`"写法未被原规则命中（文档实际写 `**43 张**`），已修正正则；同时新增第 6 类"通知事件数"（`**N 个事件**`，由 `load_facts()["events"]` 机械核对，`16-notification-matrix.md` 登记）。③ 豁免表加 `review_due=2027-02-14`，季度逐条复审（与 G-050 同节奏）。**2026-11-14 全量证据**：改用"命中位置"判定复跑 **221 篇**全窗口——18 处命中中 11 处被登记正则覆盖、6 处在豁免文档、**0 处未登记**、1 处"已登记但无法机械核对"（SQLite 实测表数，需空库跑迁移）。同批据实修正两处：`03-architecture.md` 正文复述补登记（原只覆盖表格行）、`18-schema-migrations.md` 标题的"旧快照 41 张"改写为"41 个表"（历史快照，不应跟随代码）。另记录 7 条"装不进 6 类"的数字（不扩类），见 `docs/records/2026-11-14-g052-count-claims-full-audit.md`。**G-052 第一阶段封版（2026-11-14）**：全量 222 篇 0 未登记，6 类规则冻结、不主动寻找第 7 类；仅当"新写的计数声明撞上未覆盖类型且确实需要跟随代码"时才补一类（补时须在 `audit_count_claims.py` docstring 写明机械核对方式）。7 条边界数字的处置：**1 条立项 A-43**（SQLite 实测表数，见 `../debt/03-open.md`）、**6 条明确不做**（历史快照/工时估算/无稳定事实源） |
| v2.50 | 2026-11-14 | **G-052 扩围第一步：数字声明必须写 `reason`**。`COUNT_CLAIMS` 新增 `reason` 字段并由 `check_count_claims_meta()` 校验——缺失/空白即 `claim_meta` 违规，接入 `check_docs_drift.py` 主流程。6 条声明逐条补理由（架构入口数字、Web/Win 清单基数、双口径并列、onboarding 规模、schema 权威数字、迁移模块基数）。**度量口径（"近 3 个月改动文档"的改动定义、抽检通过率 vs 全量）仍待裁定**，故本轮只落"必填字段"，不扩声明数量 |
| v2.49 | 2026-11-14 | **`check_all --local` 增加"严格模式提醒"（不阻断）**：`--local` 只跑 G-031，不跑 CI 的 `docs_sync_check --strict-block` / `check_module_doc_mappings --strict-block`，导致改 `.github/workflows/`、`pilotstd/ui/`、`scripts/`、`docs/architecture/modules/` 时"本地绿、CI 红"（2026-11-14 连踩两次）。现在 `run_local()` 检测到暂存/未暂存变更命中上述路径时打印 `[WARN]` 并提示 `bash scripts/check_all.sh --ci`；**只提醒不自动跑**（严格模式需要真实提交范围，未提交时自动跑会误判） |
| v2.48 | 2026-11-14 | **G-054 加固（评审反馈）**：① **收紧归属写死**——提升覆盖率的 PR 必须在**同 PR** 内改基线，脚本在"上涨"时直接打印 `建议基线值 X.XX`，把收紧变成照抄数字；② **`type_only` 升格规则**——纯类型文件一旦出现可执行行（`lines.total > 0`）即 FAIL，提示"移入 files 纳入棘轮或把运行时代码移出该文件"，不再软提醒；③ **改名口径**——基线文件从报告消失时提示"同 PR 更新基线路径，不加豁免"；④ **超时不再全局放宽**——移除 CI 的 `--testTimeout=60000`，改为在 `NotificationConfig.test.ts` 的单个用例上标注 `30_000`（v8 插桩下该用例慢），其余用例恢复默认 5s，避免掩盖其他慢测试；⑤ G-050 的 `_meta.review_due` 增加格式校验：非法日期打 `[WARN] review_due 非法（应为 YYYY-MM-DD）`，不静默跳过也不抛异常。⑥ **CI 调用修正**：pnpm run test -- --coverage 的 -- 会被原样传给 vitest（覆盖率未开启，G-054 因缺 summary 以 exit 2 失败）⇒ 改为 pnpm run test --coverage，本地复刻 366 passed 且生成 summary。测试：G-054 9 例 / G-050 13 例 |
| v2.47 | 2026-11-14 | **新增 G-054 GUI 单文件覆盖率棘轮（P2-08）**：`scripts/check_gui_coverage_ratchet.py` 读 `web/coverage/coverage-summary.json`，对基线 `scripts/gui_coverage_baseline.json` 登记的 3 个运行时文件做"只降不升"判定（0.5pp 缓冲）：`TaskView.vue 74.56%`、`TaskHistoryList.vue 9.09%`、`taskPipeline.ts 87.5%`；`TaskView/types.ts` 为纯类型文件（0 可执行行）列 `type_only`，只软提醒不进阈值。**不设固定阈值**（用户裁定：GUI 单文件覆盖率指示性弱，发明阈值无依据；diff coverage 为下阶段方向）。CI 落点 `test-frontend`：`pnpm run test -- --coverage` + 本门禁；`vite.config.ts` 覆盖率 reporter 增加 `json-summary`。测试 `tests/test_check_gui_coverage_ratchet.py` 8 例 |
| v2.46 | 2026-11-14 | **P2-10 批 4（`pilotstd/ui/` 28 条）**：2 条升 warning——`CleanupHandler.scan_empty_dirs`（用户点"清理空目录"时扫描失败 → 界面只显示"没有可清理目录"，看着像成功）、`RulesPage._get_rules`（`sites.rules` JSON 损坏 → 静默按空表展示，用户再保存一次就把坏串覆盖成空表）；26 条 allowlist（Qt 生命周期竞态 teardown/信号已断开、无权限子项跳过、sip 不可用回退等热路径，逐条理由见 `../debt/p2-10-silent-errors-triage.md` §九）。G-050 基线 **164 → 162**（pass 46/return 47/debug 69），`silent_errors_baseline.json` 同批收紧。测试 `tests/gui/test_ui_silent_errors_batch4.py` 2 例。**P2-10 四个批次全部完成**。同批补**基线口径自证**：`silent_errors_baseline.json` 增加 `_meta`（total / tiers / migration_frozen 40 / triaged_allowlist 122 / review_due），并由 `tests/test_check_g_050_silent_errors.py::test_baseline_meta_matches_counts` 钉住——**改计数不同步 `_meta` 即红**，避免"162 里有没有 allowlist"这类口径漂移 |
| v2.45 | 2026-11-13 | **P2-10 批 2（scripts 22 条）**：21 条 allowlist（读文件/解析失败 → 保守回退，语法错误由 ruff 兜底）+ 1 条升可见——`check_g_013_test_coverage.py` 读 commit message 失败改 stderr `[WARN]`（空消息会让"fix 必须带测试"规则失效）。G-050 基线 **165 → 164**（pass 46/return 48/debug 70）。剩余 56 条：query 19 / wechat_ip 5 / scan 4 / ui 28 |
| v2.44 | 2026-11-13 | **monitor 启动补扫（08#23 / P3-16，用户授权「默认开 + watermark」）**：`_run()` 在 observer 启动后起 `monitor-catchup` 线程，`_catch_up_existing` 按目录分批（祖先折叠）、1s 间隔、`stop` 可打断；启动补扫开关默认开启（历史键）；watermark 存 `monitor_state.catchup_watermark`（= 本次扫描开始时间，被打断不推进）；`last_processed` 落 `monitor_state.last_processed`。e2e `tests/integration/test_monitor_catchup_e2e.py` 6 例；本地 825 文件压测 62 批 / 825 搬移 / 0 UNIQUE / 0 locked。**同批**：C24 `/api/export/standards` 改 `mgr.file_index.get_status_stats()`（原调门面不存在的方法，恒 `{"ok": false}`）；P2-11 远程备份实测 **7 条**畸形键（5 条可合并到 `TSG …` + 2 条 `manual_required`）。压测脚本 `scripts/stress_monitor_catchup.py`（非门禁） |
| v2.43 | 2026-11-13 | **P2-07：G-052 增加数字声明校验**（`COUNT_CLAIMS`）——6 处写死数字必须与代码抽取一致：`03-architecture`/`19-web-win-inventory` 的「42 个 router 模块、124 个唯一 `/api` 路径」、`20-api-route-inventory` 的「124 唯一路径 / 140 route×method」、`onboarding/README` 与 `18-schema-migrations` 的「43 张表 / 32 个迁移模块」。声明被删也阻断（防绕过）。同批修正 4 处漂移数字（41→42、132→124、41/29→43/32、123/139→124/140）。测试 `tests/test_check_docs_drift_counts.py`（4 例） |
| v2.42 | 2026-11-13 | **P2-10 批 1：G-050 基线 168 → 165**（pass 46 / return 49 / debug 70）。50 条非迁移 triage：3 条升级 warning——`docker/_static_token.py`（静态令牌落库失败）、`docker/scheduler.py`（备份目录不可读 → 保留策略失效）、`pilotstd/core/config/manager.py`（`.bak` 回滚失败 → 默认值覆盖用户配置）；47 条 allowlist（回退即预期行为/热路径防刷屏），逐条理由见 `docs/debt/p2-10-silent-errors-triage.md`。新增 `tests/test_p2_10_silent_error_triage.py` 3 例。剩余 78 条：scripts 22 / query 19 / wechat_ip 5 / ui 28 / scan 4 |
| v2.41 | 2026-11-12 | **frontend-e2e Playwright 安装去 apt**：`--with-deps` 在 GitHub Runner 遇到 `azure.archive.ubuntu.com` DNS 故障会卡死并 exit 100；改为 `playwright install chromium`，Runner 已带运行库。 |
| v2.40 | 2026-11-11 | **P2-07：`check_module_doc_mappings.py` 从 `--strict`（告警）切 `--strict-block`（阻断）**；与 `docs_sync_check.py` 同口径，核心模块变更未同步文档即 fail CI。 |
| v2.39 | 2026-11-11 | **P2-06 BOM 修复**：`scripts/check_g_032_doc_health.py` 去 UTF-8 BOM；新增 `tests/test_no_bom.py` 扫描 `pilotstd/ docker/ scripts/` 全量 `.py`，防止 BOM 再让 G-010/G-050 静默跳过文件。 |
| v2.38 | 2026-11-10 | **新增 G-053 backend 测试 GUI import 守卫（U37）**：`scripts/check_backend_test_imports.py` 扫描 `tests/test_*.py` 的模块级 `pilotstd.ui` / `PyQt6` import（排除 `tests/gui/` 与 backend CI 的 `--ignore` 集）；CI 在 `Run backend tests` 前执行该守卫 + `pytest --collect-only`（同 `--ignore` 参数），把 collection error 从 5 分钟缩短到 1 分钟内。起因：`tests/test_remaining_batch3_logs.py` 顶层 import `pilotstd.ui`，backend 无 PyQt6 → 3 轮红；同文件又不在 G-029 认可路径。修复：3 条纯逻辑留在根目录，2 条 UI 测试移到 `tests/gui/test_ui_logs.py`（`importorskip`）。 |
| v2.37 | 2026-11-09 | **G-050 基线终值 + 查询/UI 5 处收口（U-3/U-4 批 3）**：`query/rotator.reset_all_cooldowns`（清冷却失败仍打印"已重置"→ warning）、`announce/notifier._fetch_announcement_titles`（标题拉取失败 → warning）、`query/adapters/base._post_search_candidates`（JSON 解析失败 → warning，带适配器名）、`ui/core/handlers/download_flow_engine.parse_download_csv`（CSV 解析失败 → warning）、`ui/main_window/parts/_export_ops._collect_folder_tree`（scandir 无权限 → warning）。**U-3/U-4 25 条未处理全部闭环**。G-050 最终基线：pass **46** / return **50**（54→50）/ debug **72**（73→72），合计 **193 → 168**（累计 −25）。测试：`tests/test_remaining_batch3_logs.py` 5 例 |
| v2.36 | 2026-11-09 | **G-050 基线重算 + 公告/通知/watcher 6 处升 warning（U-3/U-4 批 2b）**：`announcement/_attachment_parser` 两处（WPS 解码 / PDF 解析）、`announcement/_raw_store`（正文落盘）、`announcement/parser._ocr_pdf`（页数检测）、`notification/manager._channel_credentials`（单渠道凭证读取失败，轮询继续故不升 error）、`scan/watcher` 兜底 except（OSError 瞬态分支仍 debug）。累计基线：pass 46 不变，return **57 → 54**（批 2a 的 3 条因新增 warning 变多语句），debug **90 → 79 → 73**。测试：`tests/test_remaining_batch2b_logs.py` 5 例 |
| v2.35 | 2026-11-09 | **归档/索引 11 处 `debug` 升 `warning`（U-3/U-4 批 1）**：`core/config/manager.save`（写前备份失败）、`core/download_utils._parse_csv_content`、`core/file_index.validate_paths`、`core/file_utils.hash_file_content`（getsize + 读取两处）、`manager/classifier._persist_final_names`、`manager/facade/_scan` 的 `scan_directory`/`scan_directory_stream`（FILE_INDEX 缓存失效）、`manager/organize/expire.merge_expire_from_source`、`manager/organize/organizer`（去重删源 + 删旧重复件）。文案带失败后果，**控制流与返回值不变**。G-050 基线 `--emit` 重算：debug **90 → 79**（pass 46 / return 57 不变）。测试：新增 `tests/test_remaining_batch1_logs.py` 6 例 + 同步修正两条断言旧英文 debug 文案的既有用例 |
| v2.34 | 2026-11-09 | **`check_all.sh --ci`：本地复刻 CI 的文档联动口径（U34-CI-fix-2）**。新增 `--ci` 模式（默认不启用、不影响既有行为）：自动取 `DOCS_SYNC_RANGE=origin/<base>..HEAD`（无远端基点时退化 `HEAD~1..HEAD`，可用 `CI_RANGE` 覆盖），以 CI 同款命令跑 `docs_sync_check.py --strict-block` 与 `check_module_doc_mappings.py --strict`。缘起：2026-11-09 三连红中两次 `repo-compliance` 是「测试文件数大幅变化」规则在 CI 触发，而本地 `check_all` 从不跑这两个脚本（`--local` 只有 G-031）→ **本地全绿、CI 红**。验证：`bash scripts/check_all.sh --ci` 在本仓库 EXIT 0 |
| v2.33 | 2026-11-09 | **docs-sync 规则 target 审计（U34-CI-fix-2）**。审计前 **8 条触发规则**里 **5 条（5 处 target）原指「死文档」**：`docs/archive/specs/模块与功能清单.md`（2026-08-19 已 ARCHIVED）、`docs/architecture/architecture.md`（**文件不存在**，且 blocking=True）、`docs/development.md`（12 行占位，内容 2026-11-08 已迁移；被「测试文件数」与「CI 工作流」两条规则共用）、`STATUS.md`（`.gitignore:63` 忽略、由 `scripts/generate_status_metrics.py` 生成）。处理：**4 条改指活文档**（模块结构/架构模式 → `docs/architecture.md`；测试文件数 → `docs/testing/testing-baseline.md`；CI 工作流 → `docs/ci-lessons.md`）+ **1 条删除**（STATUS，生成物永远不可能与提交同批）⇒ **现余 7 条**。**触发条件一字未改**。测试：`tests/test_docs_sync_check.py` 23 passed。 |
| v2.32 | 2026-11-09 | **G-050 纳入 scripts/ 扫描（U34 E2-batch2，对应 `cc15ad85`）**：`SCAN_DIRS` 加 `scripts`，`EXCLUDE_PREFIXES` 排除 `scripts/archive/`（历史探针）。基线 `--emit` 重算：pass 43 / return 38 / debug 90 → **pass 46 / return 57 / debug 90**。增量低于「按 40 条原样纳入」的估算，因为 E-fix-scripts 已修的 9 处加了 `[WARN]`、handler 变多语句后不再被三类计入，`archive` 7 条被排除。新增 2 例测试（scripts 计入 / archive 排除），G-050 共 10 例 |
| v2.31 | 2026-11-09 | **git 失败 → exit 2；continue 跳过留痕（U34 E-fix-scripts 批 2）**。`_docs_sync_io._run_git` 与 `check_module_doc_mappings._run_git` 原先失败返回空串，调用方当「无变更」→ PASS；现改为失败返回 `None`，由 `_diff_or_exit` / `get_changed_files` 打印 `[WARN]` 并 **exit 2**（正常返回空仍 PASS，与 G-013 `--range` 同语义）。G-013 `get_content_at` 区分「ref 中无此文件 → `''`」与「git 不可用 → `None`」，后者经 `_gate_git.content_or_exit` exit 2。另 8 处门禁 `except → continue`（G-010 ×2、G-011、G-012-sql、G-028、G-013 unparse、check_relative_imports、sync_test_schema）加 `[WARN]`，`continue` 语义不变。D-17 实测结论：`func_name` 每轮循环开头已重置，`unparse` 失败**不会**复用上次值，仅少判一次 IO（已加 WARN）。测试：`tests/test_scripts_fail_loud_batch2.py`（6 例） |
| v2.30 | 2026-11-09 | **scripts 门禁「读不到文件」必须留痕（U34 E-fix-scripts 批 1）**。`_sql_schema_parser`、`check_dependencies`、`check_i18n_hardcoded`、`check_i18n_hardcoded_python`（读失败 + 语法错误）、`check_mixin` 五处在 `except` 里静默返回安全值，使「该文件没被检查」不可见；`check_docs_drift` 的可选依赖 import 失败同样静默回退空集合。现统一改为 `[WARN] … : <文件>: <异常>` 输出到 stderr，**返回值语义不变**（仍是原安全值），只为让跳过可见。验证：上述脚本在当前仓库仍 PASS、`check_all --fast --guards --local` EXIT 0 |
| v2.29 | 2026-11-09 | **G-050 裁定：except: continue 不纳入第 4 类（U34-E3）**。全库 52 处 `except → continue` 中 **73%（38/52）为批量循环合理跳过**（试下一个日期格式/候选 URL、跳过坏 JSON 行），AST 无法区分"合理跳过"与"吞错"；**B 类 8 条**（`scripts/` 门禁"读文件失败静默跳过"）单独改为 WARN（E-fix-scripts），不依赖本门禁；此后新增 `continue` 需**人工 review**。依据 `docs/.local/U34-E3-triage.md`（A38 / B8 / C6 / D0）。本条只写裁定与依据，未改任何门禁脚本或基线 |
| v2.28 | 2026-11-08 | **G-013 补 CI 形态（U34-C1）**。此前 G-013 只挂 `.husky/pre-commit`（读暂存区）+ `.husky/commit-msg`（规则 0），`--no-verify` 或直推 main 时「测试联动」维度完全失守。新增 `--range BASE...HEAD`：先取 merge-base 作基线（与 `git diff A...B` 同口径），再以 `base..head` 取变更文件、以 `base`/`head` 取新旧内容（**不能沿用 HEAD vs 工作区**——CI 里二者恒等，会永远无变更）。范围不可知仍 exit 2；范围为空（origin/main == HEAD）PASS。`ci.yml` 的 `repo-compliance` 新增一步：push 用 `before..sha`（T-27：直推 main 时 origin/main 已推进到 tip，`origin/main..HEAD` 恒空 = 假绿），PR 回退 `origin/<base>...HEAD`（T-25 同手法）；不加 `--bugfix-only`（本地已减负，CI 跑全量）。本地 husky 行为一字未改。验证：`check_all --fast --guards --local` EXIT 0、`tests/test_check_g_013_range.py` 9 例通过 |
| v2.27 | 2026-11-08 | **U34 门禁假绿修复：变更文件范围不可知时 exit 2**。G-013/G-030/G-031/G-033 原先在 git 不可用、超时或命令非零退出时返回空列表，调用方把「空」当成「本次无变更」→ PASS，属静默假绿。四条 git 查询统一收口到新增的 `scripts/_gate_git.py`（`ChangeScope` / `ChangeSetUnavailable`）：基础设施失败立即抛错、单条来源失败记账、**所有来源都失败 → exit 2** 并打印「无法获取变更文件范围」；部分来源不可用时 PASS + WARN 列出不可用来源。**刻意不把「结果为空」判失败**——干净仓库每次提交都会挂，门禁会被迫绕过（另一种假绿）。新增 `tests/test_gate_changed_files_failfast.py`（12 例：不可知→FAIL、为空→不误导、CLI 冒烟）。验证：`check_all.sh --fast --guards --local` EXIT=0、12 例全过 |
| v2.26 | 2026-11-08 | **security-scan 依赖升级**：Pillow 12.2.0 → 13.0.0、urllib3 2.7.0 → 2.8.0；pip-audit 对 `PYSEC-2026-1325`（ecdsa，无 sign 路径）/`PYSEC-2026-4298`（python-jose，仅 HS256 对称密钥）加带理由 ignore；OCR 冒烟（RapidOCR + Pillow 13）通过；本地 `pytest tests/ -k "not gui"` 6100 passed | 
| v2.25 | 2026-11-08 | **bandit 切 HIGH 阻断**：CI `security-scan` 的 bandit 步骤去掉 `\|\| echo` 与 `continue-on-error`，改为 `--severity-level high`（只拦 HIGH，MEDIUM 111 条仍不阻断）；8 条 HIGH 逐条 `# nosec`/`usedforsecurity=False` 清理，复跑 HIGH=0；`python -m bandit -r pilotstd/ ... --severity-level high` exit 0 |
| v2.24 | 2026-11-08 | **W1-U1 检查器/信号修正**：`check_property_proxy.py` 识别 `_CORE_PROXY_WHITELIST` + `__getattr__/__setattr__` 代理（11 条误报归零）；`check_signal_connect.py` 识别 `self.X.emit` callback 形式并补 Qt 内置信号（`canceled`/`finished`/`started`/`itemSelectionChanged`/`destroyed`/`objectNameChanged`，12 → 0）；`error_occurred` 接 `CleanupHandler._status` 状态栏通道并补 `tests/gui/test_cleanup_error_channel.py`；删除从未 emit 的 `MainWindow.query_result_ready` 死信号（旧 `_on_query_result_ready` 仅测试调用，03-open 已记清理候选）。验证：两脚本 exit 0、`tests/gui/` 1040 passed、`--fast --guards --local` exit 0 |
| v2.16 | 2026-10-24 | **Q9 裁决换算（通知二期）**：原要求"新增独立声明 vs 实现门禁"，核对确认 G-045 的 B1 已覆盖同语义且每次 CI 都跑 → 改为**并入 G-045 并在此留痕**，不新增编号（拆分会把两条规则都做薄）。同批记录 Q1/Q2/Q6 的核对结论（均符合裁决） |
| v2.15 | 2026-10-24 | **文档可维护性收口（G-032 由 22 warning → 0）**：① 清除本文 16 处死链引用——删除/改名路径一律去反引号（check_docs_sync.py→check_module_doc_mappings.py、trinity-gate.yml→deep-gate.yml 等），唯一仍有效的 pilotstd/core/i18n.py 更正为 `pilotstd/i18n/__init__.py`（加载器已迁）；② `scripts/generate_status_metrics.py` 改为**全量生成** `STATUS.md`（不再保留人工区，数字单一来源；无 coverage.xml 时记 n/a 而非 0）；③ 同步 AGENTS.md 中同一处死链。验证：G-032 0 warning、G-037 13 项对齐 |
| v2.14 | 2026-10-18 | **Governance Docs Check 合并进 CI**：删除独立 governance-check.yml，改为 `repo-compliance` 的步骤；脚本支持 `GOVERNANCE_DOCS_RANGE` 显式范围（push before..sha / PR base..head），修复固定 `HEAD~1..HEAD` 在多提交/PR 下只查最后一笔的问题。该检查原先只在 `docs/governance/**` 触发，直推 main 时状态易被忽略；合并后每次 CI 都跑（无变更时立即跳过） |
| v2.13 | 2026-10-18 | **精简仓库 / 退役 AI 工作流脚手架**：删除 `enforcement/`、src/types/bootstrap.py、trinity/prompt/phase1 文档与对应测试（2999 行）；trinity-gate.yml 改名 `deep-gate.yml`（功能不变）；`check_governance_docs.sh` 不再把 `gates.md` 列入"不可修改"白名单（门禁需随演进更新）。docs/development-flow.md 一并移除，AGENTS §8.1 与 `docs/index.md` 同步删除该行 |
| v2.12 | 2026-10-18 | **后端失败诊断**：`test-backend` 生成 `/tmp/backend-report.xml`；失败时 `Backend failures summary` 把失败用例以 `::error title=Pytest failure::...` 输出为 check-run 注解（Actions 日志需 `actions:read`，注解可用仓库读权限取回）。仅失败时运行，不改变测试判定 |
| v2.11 | 2026-10-18 | **A-2 G-049 扩展**：防膨胀从 `manager.py` 单文件扩到通知模块 7 个热点文件（manager 340 / aggregate_buffer 400 / _builders_batch 380 / callback_service·_builders_system·_manager_ops 350 / renderer 300），静态 `*_data.py` 不纳入；测试 `tests/test_check_g_049_notification_sizes.py`（3 例） |
| v2.10 | 2026-10-18 | **D-1 / T-16 切换阻断期**：CI `Docs sync check` 的 `docs_sync_check.py` 由 `--strict`（告警期）改为 `--strict-block`（阻断期）。依据：2026-09-27 起 176 次 push 零误报，远超"连续 3~5 次"条件。**例外（2026-10-18 实测补充）**：`CHANGELOG.md` 由 CI `version` 作业在测试通过后自动追加，不可能与 feat/fix 同批提交，规则改为 `in_repo=False`（只提示、不阻断）；其余 in_repo 文档仍照常阻断。**到期/回滚**：误报导致无法提交时，将 `ci.yml` 该行临时改回 `--strict`，在 `docs/debt/03-open.md` 记录原因与日期，修复后 7 天内重新切换；`check_module_doc_mappings.py` 仍保持告警期 |
| v2.09 | 2026-10-18 | **E-1 强制化**：`generate_capabilities.py --check` 接入 CI `repo-compliance` 与 `check_all.sh --fast`（忽略时间戳比较），能力矩阵未随批更新即阻断——AGENTS §七此前只有文字约定 |
| v2.08 | 2026-10-18 | **E-5 门禁接线**：`check_no_migrating.sh` 接入 CI `repo-compliance` 与 `check_all.sh --fast`（此前无任何调用方）；governance-check.yml 补 `push: main + docs/governance/**` 触发，直推路径不再跳过治理文档检查 |
| v2.07 | 2026-10-17 | **新增 G-050 静默吞错棘轮（体检 D-8/D-9/D-10 收口）**：AST 扫描三类"失败不可见"（`except: pass` / `except→return 空` / `except` 内 `logger.debug`），按文件 × 类别与 `scripts/silent_errors_baseline.json` 比较——超基线阻断、低于基线只告警提示收紧。基线 pass 43 / return 44 / debug 112；存量 91 处已于同日分 11 批修复（见 `docs/debt/05-audit-2026-10-17.md`）。测试 `tests/test_check_g_050_silent_errors.py`（5 例）。接入 `check_all.sh --fast` 与 CI `repo-compliance` |
| v2.06 | 2026-10-17 | **D-6 / D-7：两条测试联动门禁从"假绿"恢复判别力**。**D-6（G-013）**：① `is_business_file()` 原把 git 路径第一段与 `BUSINESS_DIRS` 比较，而仓库路径是 `pilotstd/manager/...` ⇒ 第一段恒为 `pilotstd` ⇒ **`pilotstd/` 下所有业务代码从未被检查过**（实测 `pilotstd/manager/facade/_organize.py` 判 False）；改为按 `pilotstd/<子目录>` 取第二段。② 白名单补 `docker`、`scan`。③ 测试判据由"精确推测测试路径"改为"**tests/ 下任一测试变更**"——实测近 60 次提交里精确映射命中 **0/16**（docker 0/60、23 个推导路径不存在），文件名启发式仅 3/16；粗判据 14/16 通过，剩余 2 例是真阳性。**D-7（G-029）**：① 范围原用 `origin/main..HEAD`，直推 main 时恒空 ⇒ 打印"无变更文件 PASS"；改为优先读 `G029_RANGE`（CI 传 `before..sha`），全零回退，**显式范围 0 文件 ⇒ FAIL**。② 映射收敛为 **UI**（`pilotstd/ui/` → `tests/gui/`、`tests/test_ui*`、`tests/test_windows_tray*`）——其余目录已由 G-013 覆盖，原精确映射实测 2/2 假阳性。新增 `tests/test_check_g_013_test_sync_scope.py`（4 例）与 `tests/test_check_g_029_range.py`（4 例） |
| v2.05 | 2026-10-17 | **G-013 规则 0 归位（pre-commit 假阻断修复）**：① `get_commit_message()` 原优先读 `.git/COMMIT_EDITMSG`，而 pre-commit 阶段 git 尚未写入本次消息 ⇒ 读到**上一条** `fix:`，一条纯 docs 提交被拦住（实测：docs 提交被前一条 `fix(gate):` 判为 bug 修复）；现无参时只读 `git log -1`，新增 `--commit-msg-file` 供 commit-msg 钩子传 `$1`。② 规则 0（fix/bugfix/hotfix 必须带测试）从 pre-commit 移到 `.husky/commit-msg`（`--bugfix-only`），pre-commit 传 `--no-commit-msg`。③ "带测试"判据由 `'test' in path` 改为 `path.startswith('tests/')`——原判据把 `scripts/check_g_013_test_coverage.py` 自身当成测试变更，规则 0 实际被架空。④ 新增 `tests/test_check_g_013_bugfix_message.py`（5 例） | v2.04 | 2026-10-17 | **G-034 接线 + 覆盖率报告去掉陈旧快照（体检 A-3/B-1/B-2）**：① 脚本此前**从未被任何入口调用**，本次接入两处——CI `test-backend`（pytest 加 `--cov-report=xml` → 重生成报告 → 断言）与本地 `check_all.sh --docs`（报告生成后立即断言），两者都保证"读的是本次数据"；② 阈值解析抽到 `scripts/_coverage_threshold.py`，G-034 与 `generate_coverage_report.py` 共用，生成器原写的"≥80%"行改为同源阈值；③ 明确 CI 的 45/58 为**作业级下限**、80% 为长期棘轮目标，唯一权威是 `pyproject.toml` 的 `fail_under`。实测见交付报告 |
| v2.03 | 2026-10-17 | **G-034 覆盖率门禁：修好解析 + 阈值单一来源**（体检 A-3 / B-1）：① 解析器原正则只认 `行覆盖率: 85.2%` 的冒号写法，而 `scripts/generate_coverage_report.py` 的真实输出是**表格行** `\| 行覆盖率 \| **62.5%** \|` ⇒ **永不匹配**、门禁恒报"无法解析"（它当时未接线，故长期无人察觉）；现按"表格行 → 冒号 → 英文 → `TOTAL` 兜底"补候选，实测解析出 **62.5%**。② 阈值原在本脚本硬编码 **80.0**，与 `pyproject.toml` 的 `fail_under = 51`、`ci.yml:155` 的 `--cov-fail-under=45`、`ci.yml:775` 的 `--fail-under=58` 构成**四套口径** ⇒ 改为 `resolve_threshold()` 读 `pyproject.toml` 的 `fail_under` 作**唯一权威**（读不到才退回 45），并把 **80% 降级为长期棘轮目标**。③ 新增 `tests/test_check_g_034_coverage_threshold.py`（5 例：表格行解析 / 冒号与 TOTAL 兼容 / 无数据返回 None / 阈值来自 pyproject / 读不到时兜底）。**仍不接线**（避免一开就红）：实测 exit 0（62.5% ≥ 51%） |
| v2.02 | 2026-10-17 | **两处门禁自身的判据修正**（体检批次 A/C 收尾）：① **`.husky/commit-msg` 的 scope 类放宽为 `[a-z0-9,-]`**——R-014 原文未禁止**多 scope 逗号**写法（如 `docs(plans,debt):`，历史与近期各 1 例），原 `[a-z0-9-]` 会把它判违规；受控验证：`docs(plans,debt): …` ⇒ exit 0、`docs(Plans): …`（大写）仍 ⇒ exit 1。② **`scripts/check_g_033_adr_integrity.py` 的 `parse_adr_status()` 补两条正则**：原只认 `## Status` / `**Status**:` / `状态：` / `> **状态**：`，而 ADR 的实际写法是**列表项 + 加粗** `- **状态**：✅ Accepted`——中间夹着 `**` 使 `状态[：:]` 匹配不到、`>` 分支又只认引用块 ⇒ ADR-001/009/010/017 被误判"无法解析 Status、视为无效"。补 `[-*]\s*\*\*状态\*\*` 与裸加粗两条后，**有效 ADR 13 → 16**（G-033 exit 0，5 例受控测试仍通过）。③ 两个钩子的索引模式补为 **100755**（POSIX 侧不再需要手工 `git update-index --chmod=+x`） |
| v2.01 | 2026-10-17 | **G-033 补「ADR 编号唯一性」断言 + ADR-008 重号治理**（体检 C-3）：① `scripts/check_g_033_adr_integrity.py` 在 `validate_adr()` 最前新增 `find_duplicate_adr_numbers()`——同一 `ADR-0NN` 文件名前缀出现 >1 个文件即 FAIL，且**不依赖 git diff**（原逻辑在"无架构变更"时直接跳过，重号可被静默放过）；② 重号实测：`git log --diff-filter=A` 显示 `ADR-008-*` 中 `announcement-three-column`（2026-08-19 建）晚于 `wait-worker-elimination`（2026-08-02 建），二者同号，按 R-001 把**后建**的 `announcement-three-column` `git mv` 重编号为 `ADR-017`（001~016 已占用，017 实测空闲：全库 grep `ADR-0[0-9]+` 仅 001~016），同步 `docs/adr/README.md`（008 改指 wait-worker、新增 017 行）、`docs/DOCUMENTATION_MAP.md`（ADR 速查补 011~017）、`docs/architecture.md` 的相关文档说明；③ 新增受控测试 `tests/test_check_g_033_adr_integrity.py`（5 例：真实树编号唯一 / 同号两文件被检出 / 无架构变更时重号仍 FAIL / 干净临时树通过 / 真实仓库 CLI exit 0）。**实测**：`python scripts/check_g_033_adr_integrity.py` ⇒ exit 0；`python -m pytest tests/test_check_g_033_adr_integrity.py -q` ⇒ 5 passed |
| v2.00 | 2026-10-17 | **入口收口（体检批次 A 的 A-1/A-2/A-3）：`.husky` 定为唯一活入口，死配置归档。** ① **`.husky/pre-commit` 收编三项**：在 `check_all.sh --fast --guards --local` **成功之后**追加 SEC-001 装饰器顺序（`check_decorator_order.py`）、G-013 测试联动（`check_g_013_test_coverage.py`）、Mixin 治理（`check_mixin.py`）；任一失败即 `exit 1`，输出前缀 `[pre-commit]`。三项单跑与整体钩子实测 exit 0（V-01~V-04）。② **新增 `.husky/commit-msg`**——原实现只存在于死配置的 `commit-msg-format`，且它那个正则若原样搬来会**挡掉大量历史提交**（实测 `git log` 2238 条 subject）：scope 类 `[a-z\-]+` 挡掉 31 个含数字 scope（`docs(t41):`、`fix(#40):`…）、无 `merge`/复合类型分支（历史 `merge:` 23 条、复合 7 条）、不剥行首 BOM（**240 条** subject 以 BOM 开头，PowerShell 写消息所致）。新正则另接受 Git 生成的 `Merge …`/`Revert "…"` 与 R-014 的 `[Test-Fix] …`；受控验证 6 条消息文件（合规 3 / 违规 3）退出码全部符合预期（V-05/V-06）。③ **归档**：根目录原 pre-commit 配置 → `docs/archive/pre-commit-config.archived.yaml`（顶部作废说明逐个列 31 个 hook 的去向与"不要接回 hooksPath"的约束）；`.github/scripts/check-repo-compliance.sh` 的白名单由该文件改为归档路径（`docs/archive/` 整体在黑名单，故按精确路径放行），实测 `COMPLIANCE_RANGE=HEAD` 下 PASS。④ **CI 补覆盖**：`ci.yml` 的 `repo-compliance` 新增 G-005 / G-012 schema / G-012 注释密度 / G-048 / G-049 五个**显式步骤**（本地 `--fast` 独有、原 CI 零覆盖；**G-031 按设计不加**），本地逐项 exit 0（V-07~V-11）。⑤ **同批修复（阻断项的前提）**：`scripts/check_g_049_manager_size.py` 在 GBK 控制台打印 ✅ 抛 `UnicodeEncodeError` → **判定其实通过却 exit 1**，导致 `.husky/pre-commit` 在 HEAD 上恒红；补 `sys.stdout.reconfigure(encoding="utf-8")`（与 G-048 等 20 个门禁脚本同口径）。⑥ **总览表补十行**：G-005 / G-008 / G-009 / G-011 / G-012 / G-013 / G-018 / G-025 / G-026 / G-028（状态按实测写，不照抄"待创建"），`--fast` 内容清单补登 G-005 / G-043~G-047 / G-049 / vue-tsc / `_wait_worker` |
| v1.99 | 2026-10-17 | **门禁清单自身的状态失真修正**（体检 C-1/C-2 的机械修复，不改任何门禁逻辑）：① **G-031 状态 `⏳ 待创建` → `✅ 已部署`**——脚本存在且已接 `check_all.sh --local`，实测可阻断（提交 `f312698b` 起；原状态会让读者误判该规则无强制力）；② **G-034 状态改为如实描述**——脚本存在但**未接线**且现跑必 FAIL（正则 `行覆盖率[：:]\s*([\d.]+)\s*%` 与生成器的表格行 `\| 行覆盖率 \| **62.5%** \|` 永不匹配），且**阈值四套口径并存**（`pyproject.toml:94` 51 / `ci.yml:155` 45 / `ci.yml:775` 58 / 本节 80，体检 B-1）⇒ 修解析 + 定权威阈值后才能接线；③ 修正本文 `:520` 引用的**已删除脚本** check_docs_sync.py → 现名 `check_module_doc_mappings.py`。**未做**：`:503` 的 `--fast` 清单补登（G-005/043~047/049 + vue-tsc + `_wait_worker`）与总览表补 G-005/011/012/013/025/026/028，留待批次 A 与入口收口同批处理 |
| v1.98 | 2026-10-16 | **G-005 门禁自身缺陷修复（`scripts/check_g_005_log_tags.py`）**：①`rglob("*.py")` 原样走进 `pilotstd/templates/**`（cookiecutter 模板含 Jinja 占位符，如 `class Test{{ cookiecutter.adapter_class }}(unittest.TestCase)`）⇒ `ast.parse` 抛 `SyntaxError` 直接崩掉整个门禁（输出 traceback + exit 1，**且不指出任何问题文件**）；现按**路径前缀**排除 `pilotstd/templates/`，与 `pyproject.toml` 的 `extend-exclude = ["whitelist.py", "pilotstd/templates/**"]` **同口径**；②`check_file()` 内兜住 `SyntaxError`，作为**该文件的违规项**上报（`无法解析（SyntaxError: … @ 行 N）`），不再让单文件解析失败伪装成"全库门禁崩溃"；另加 `_rel()` 使仓外路径（受控测试用临时文件）可正常展示。**同批新增受控测试** `tests/test_check_g_005_log_tags.py`（8 例：模板子树排除 + 与 pyproject 口径一致性 + "模板文件必 SyntaxError"的反证 + SyntaxError 上报不抛 + 干净文件/裸 `print()` 基本语义 + 受控树 exit 0/1）。**实测（2026-10-16）**：`python scripts/check_g_005_log_tags.py` ⇒ 不再 traceback，改为逐条报出 `pilotstd/ui/core/_self_check.py:32` 与 `pilotstd/ui/main_window/parts/_run_main.py:42` 两处 `print(..., file=sys.stderr)`、**exit 1**；`python -m pytest tests/test_check_g_005_log_tags.py -q` ⇒ **8 passed / exit 0**。**同批处置（2026-10-16 收尾，含一次方向修正）**：这两处**不是**"真实违规"，而是 `docs/architecture/modules/ui.md`「日志与诊断」节明写的**有意保留项**（2026-09-26 清理调试输出时特意留下：Qt 消息唯一出口，该节记"改成 logging 有重入风险"；自检工具按设计输出 stderr）⇒ **保留代码不动**，改为：① 门禁新增 `EXCLUDED_ALLOWED_STDERR` **具名登记**这两份文件（**不是**按目录放行——同目录同名的其它文件出现 `print(stderr)` 仍判违规；`_log()` 规则对它们照旧生效），并新增 3 例受控测试锁死清单（现 **11 passed**）；② **接线**：`scripts/check_all.sh` 的 `run_fast()`（G-015 之后）新增调用——此前 `git grep -n "check_g_005" -- scripts .github .husky` **零命中**，即它从未被任何入口调用，这正是"崩溃长期不可见"的根因；③ `docs/architecture/modules/ui.md` 该节补「G-005 与本节的关系」，声明增删例外须同步该节。**实测（终态）**：`check_g_005_log_tags.py` ⇒ **exit 0（365 个文件通过；`_core.py`/`logger.py`/`pilotstd/templates/` 已排除 + 2 处具名豁免）**；`bash scripts/check_all.sh --fast` ⇒ **exit 0**（含 `✅ [PASS] G-005 日志规范`）；`ruff` 全绿、`mypy` 442 文件 0 error。 |
| v1.97 | 2026-10-07 | **CI 可观测性修复：启用 Playwright HTML 报告与失败现场上传**（用户裁定方案 ①）。`web/playwright.config.ts` 新增 `reporter: [['list'], ['html', { outputFolder: 'playwright-report', open: 'never' }]]` 与 `outputDir: 'test-results'`（`open: 'never'` ⇒ CI 不弹浏览器；`outputFolder` 相对 config 所在目录 ⇒ 解析为 `web/playwright-report`，与工作流上传 `path` **一致**）；`use.screenshot: 'only-on-failure'` 与 `use.trace: 'retain-on-failure'` **原本已配置**（本轮核对确认，未重复添加）；`.github/workflows/ci.yml` 的 `frontend-e2e` 上传步骤由单一 `web/playwright-report/` 扩展为 **`web/playwright-report/` + `web/test-results/`**（汇总视图与单条现场齐备），因报告恒产出 ⇒ 消除每轮的 `##[warning] No files were found with the provided path` |
| v1.96 | 2026-10-07 | **G-044 术语治理：别名提示 6 → 0（按语境豁免）**。用户授权「术语表治理」后，为 `notice`/`archive` 两个术语新增 `alias_exempt_keys`（共 6 个键）——这些键的语境下「消息」（指**单条内容**）与「保存」（指**配置写入**）**本就是规范用法**（术语表 notes 有明文）。门禁新增**第四层白名单**（`alias_exempt_keys`），**仅跳过检测 3 别名提示**；检测 1/2 阻断照旧 ⇒ 不削弱门禁。**同批新增专属测试** `tests/test_check_terminology.py`（6 例，含两条不削弱证明）。实测：`check_terminology.py --report` ⇒ 别名提示 **0** 条、**0 阻断**、346 项检查全通过 |
| v1.95 | 2026-10-07 | **CI Action 版本升级（消除平台侧 Node.js 20 弃用告警）**。用户授权后，`.github/workflows/*` 共 **43 处 `uses`** 全部升级到「**首个使用 `node24` 运行时的主版本**」：`actions/checkout@v4→v5`、`setup-python@v5→v6`、`setup-node@v4→v5`、`upload-artifact@v4→v6`、`download-artifact@v4→v7`、`docker/build-push-action@v6→v7`、`docker/login-action@v3→v4`、`docker/setup-buildx-action@v3→v4`、`pnpm/action-setup@v4→v5`、`softprops/action-gh-release@v2→v3`、`actions/github-script@v7→v8`。**升级前静态校验（本项目固定流程，已写入 `docs/development.md`）**：① 逐版本读 action.yml 的 `runs.using` 确认 `node24`；② 把工作流实际传的 `with:` 与目标版本 `inputs` 逐项比对⇒ **11/11 全兼容**（无参数被移除/改名）。`ubuntu-latest → Ubuntu 26` 属平台**预告**（2026-10-19 起），多数作业已显式钉 `ubuntu-24.04` |
| v1.94 | 2026-10-06 | **T-41/5 (2/2)：`_builders_system.py` 拆分**（守 G-010）——**T-41 物理拆分收官**。安全族 4 条构建器迁至 `_builders_system_security.py`，主模块再导出 + `__all__`；对应 4 条 `builder_ref` 同批改指新模块（审计保持 **e2e 42/42、exit 0**）。**惰性导入纪律**：`_build_archive_complete_message()` 内的 `_builders_batch` 惰性导入**原样保留**，新模块**零** `_builders_batch` 依赖（AST 校验，含函数内） |
| v1.93 | 2026-10-06 | **T-41/5（1/2）：`_builders_batch.py` 拆分 + 4 条 `builder_ref` 联动**（守 G-010）。下载族构建器迁至 `_builders_batch_download.py`、共享助手迁至 `_builders_common.py`（依赖图先行确认单向无环）；主模块再导出 + `__all__`。**门禁联动要点（本批实测）**：G-045 的构建器校验**只认本模块的 `def`**，再导出不算 ⇒ 凡迁出构建器函数，必须同批把对应 `builder_ref` 改指新模块（首轮漏改致审计 `e2e 38/42`、退出码 1；改后 **42/42、exit 0**）。另固化：**再导出名必须登记 `__all__`**（`ruff --fix` 会删未登记的再导出；本批再次实测到） |
| v1.92 | 2026-10-06 | **T-41/4：`aggregate_buffer.py` 拆分**（守 G-010）。分组键语义迁至 `pilotstd/core/notification/aggregate_keys.py`，**以纯函数（组合）形态**提供（`group_key`/`events_in_group`/`group_entity`），`NotificationAggregator` 用**薄委托**调用并再导出 `_GROUP_SEP`/`agg_key_mode` + `__all__`。**三条工艺教训（本批血的教训，已纳入强制纪律）**：① **禁止新增 Mixin**——`ADR-010` 生效，护栏 `test_architecture_mixin_guard::test_no_new_mixins` 会拦下（首轮 Mixin 方案因此整批回滚）；② AST 行区间搬迁/删除带装饰器对象时**起点必须取装饰器行**，否则 `@staticmethod` 丢失或漂移到相邻成员（实测使 `_on_timer` 变静态、定时器强制发送失效）；③ 同一文件多段替换**必须逆序**执行，否则偏移失效致语法错误。实测：`aggregate_buffer.py` 退出 >400 列表，聚合/定时/Mixin 护栏等 **130 passed** |
| v1.91 | 2026-10-06 | **T-41/3：`renderer.py` 拆分**（守 G-010）。拆出 `renderer_base.py`（共享基座：`BlockRenderer` + 分段/尺寸/标签助手 + `CHANNEL_TEXT_LIMITS`）与 `renderer_telegram.py`（Telegram 渲染器 + `_TELEGRAM_*` 常量）；主模块保留 Markdown/飞书/钉钉/桌面渲染器并**再导出** + `__all__`。**工艺纪律（本批生效）**：凡向既有文件插入代码块，**禁止字符串锚点**，必须 **AST 定位 + 写盘后 `ast.parse` 即时校验**；新模块须**预先**满足 G-012 注释密度 ≥3%。实测：G-010 全绿、渲染族测试 348 passed、G-012 零阻断。另记录一条实测教训：`ruff --fix` 会删除未被 `__all__` 收录的再导出导入 ⇒ 再导出名必须登记 `__all__` |
| v1.90 | 2026-10-06 | **T-41/2：两个门禁/审计脚本拆分**（守 G-010）。`scripts/audit_notification_chain_scan.py`（586 原始行 / 464 有效行）拆出**空值护栏 AST 助手族**（`_missing_null_guards` 及其 8 个助手 + 底层 `_load_ast` + 常量 `_MESSAGE_CLASSES`）到 `scripts/_chain_scan_guards.py`；`scripts/docs_sync_check.py`（628/489）拆出 **git/IO/Claude 助手族**（16 个函数）到 `scripts/_docs_sync_io.py`、**触发规则表 `TRIGGER_RULES` 与匹配器**到 `scripts/_docs_sync_rules.py`。两个主模块均**再导出**被迁出的名字并新增 `__all__`（保持既有导入方、`inspect.getsource` 断言语义、以及「按文件路径加载主模块」的测试兼容）。实测：四处拆出后**全部退出 >400 列表**（G-010 报 PASS）；受影响测试 `test_audit_notification_chain`+ `test_gate_unregistered_routes` **50 passed**、`test_docs_sync_check` **15 passed** |
| v1.89 | 2026-10-06 | **T-41/1：事件声明拆分与门禁解析入口→双源口径**。`event_spec.py`（486 有效行，距 G-010 的 500 阻断线仅 14 行）按 `channel_spec`/`channel_spec_data` 先例拆分：42 条声明迁至 `pilotstd/core/notification/event_spec_data.py`，主模块保留数据类/工厂/值域闭集并按声明原位置**延迟导入** `EVENT_SPECS`（解初始化期循环），对外 API 不变。**门禁解析入口**：`scripts/_notification_spec_read.py` 新增 `EVENT_SPEC_SRC`（声明，=数据模块）与 `EVENT_SPEC_MAIN_SRC`（值域闭集，=主模块）**双源常量**，`spec_meta()` 读前者、`spec_closed_sets()` 读后者；`audit_notification_coverage.py` 与 `_notification_spec_audit.py` 同步跟随。实测教训：仅把解析源整体指向数据模块会让闭集读空 ⇒ 审计误报 `e2e 0/42`（已在函数 docstring 固化口径）。测试侧 `SPEC_FILE` 指向数据模块，并新增 `MAIN_SPEC_FILE` 使「零重依赖」护栏**强化为双模块断言**（非放宽） |
| v1.88 | 2026-10-06 | **P6/P7 甲案：事件「声明式可验证性」+ 按需运行时地图工具**。用户裁定三条：①**不要求 42/42 运行时覆盖**（凭证轮换、库损坏类告警等极难触发者显式声明即可，禁止为凑数构造脆弱 mock）；②**不预设 P7 条目**（待基线清晰后按业务优先级挑选）；③**防漂移门禁必须声明式**（注册即必填字段）**而非过程式**（不必每次跑全量插桩）。落地：`EventSpec` 新增 **`verify`（无默认值 ⇒ 漏填在 import 期直接 `TypeError`，声明式兜底）** 与 `verify_reason`（机器可读枚举码，非 `e2e` 时必填）；`scripts/_notification_spec_read.py` 增闭集校验（`VERIFY_VALUES` / `VERIFY_REASON_CODES`），并入 `audit_notification_coverage.py` 的既有规格字段维度；新增**按需**诊断工具 `scripts/audit_notification_trigger_map.py`（三层插桩 + 精简/全量两档，**不进快闸、不阻断 CI**）。分类实测：**e2e 12 / manual 28 / ui_only 2**。测试：`tests/test_event_verify_declaration.py`（10 例：注册期必填、真实树自洽、审计函数四类反例必报错） |
| v1.87 | 2026-10-06 | **阶段 3 · Step 4 ③：G-045 的 B 类审计改读"渠道声明模块"**。因双形态声明使 `channel_spec.py` 越过 G-010 的 500 有效行上限，声明块迁至 `pilotstd/core/notification/channel_spec_data.py`（数据类留在 `channel_spec.py`，文件末尾**延迟导入**声明以解开循环；`channel_spec.py` 仍**再导出** `CHANNEL_SPECS`/`spec_for`/`channel_class` 等 ⇒ 对外 API 不变）。`scripts/_notification_spec_audit.py::_spec_calls()` 的 AST 解析路径相应改为声明模块；`tests/test_notification_spec_audit.py` 的假树同步写 `channel_spec_data.py`。同一批还含：飞书企业应用形态（token/发送/`PATCH` 编辑，见 `core.md`）与企微模板卡片（Step 4 ①） |
| v1.86 | 2026-10-05 | **阶段 4 · P6 · 4d（脚本侧维度扩展）：G-045 新增 B5「类别层一致性」**。`scripts/_notification_spec_audit.py` 增 `check_b5()`——静态核验（只读源码 + `ast.parse`，不 import 被检对象）三件事：①`event_spec.py` 每个 `EventSpec(notify_event=...)` 的取值必须落在 `mapping.NOTIFY_EVENTS` 内（否则该事件永不被类别订阅命中 ⇒ **静默漏投**）；②除 `manual_test`（设计例外）外**每类至少一个事件承接**；③类别清单**无重复**。`B_RULE_COUNT` 4 → **5**；覆盖摘要实测 **检查项 47/47、阻断 0**。与 `tests/test_notification_class_layer_contract.py` 互补（那边验信号源一致性，这边验集合自洽）。红旗未提交记录：`tests/test_notification_spec_audit.py::test_real_tree_all_passed` 的 B 类计数断言 4→5 同批更新 |
| v1.85 | 2026-10-05 | **阶段 4 · P6 · 4d（第一增量）：新增"类别层契约一致性"门禁级测试** `tests/test_notification_class_layer_contract.py`（4 例）——①前端负载的类别清单与 `mapping.NOTIFY_EVENTS` **同序同集**；②事件→类别映射与 `EVENT_MAPPINGS` **逐项相等**；③每类至少一个事件承接（`manual_test` 例外，设计如此）；④**`spec_hash` 对层级结构敏感**（增删类别/改映射必致哈希变化 ⇒ 前端内容级缓存必失效）。它补的是 G-045 事件级四维度之外的**层级结构维度**；`audit_notification_coverage.py` 的脚本侧维度扩展另行排期 |
| v1.84 | 2026-10-05 | **阶段 4 · P6 · 4c：`desktop_toast` 正式登记（方案 A）+ 审计摘要改写**。`scripts/audit_notification_coverage.py` 的「未覆盖说明」由"方案 B 显式声明未覆盖"改为"方案 A 已登记"（含新构建器 `_builders_system._build_desktop_toast_message`、三语键 `notification.system.desktop_toast.*`、以及 e2e 的平台层例外 `PLATFORM_EVENTS_BY_DESIGN_UNTRIGGERED`）；同时 G-046（`audit_notification_chain.py`）实测由 **1 项 P2** 收敛为 **问题总数 0**——新构建器的空值守卫按 AST 判定口径改写为"读取表达式本身带守卫"（`data.get("f", "") or ""` 三重保护），此口径已写入构建器注释备查 |
| v1.83 | 2026-10-05 | 新增 **G-049**（`manager.py` 防膨胀门禁：有效行 ≤ 340，口径与 G-010 一致）；来源 `04-refactor-P.md` §3.1 **P4 判据**（P2 步 C 收口）。阈值余量：实测有效行 **287** ⇒ 余量 **53** 行 |
| v1.82 | 2026-10-03 | **G-045 脚本按 G-010 压缩**：`audit_notification_coverage.py` 有效行 **408 → 314**（曾越 400 警告线，源于步 B D6 后半段新增的规格读取助手）——四个助手（`spec_declarations` / `spec_closed_sets` / `_builder_defs` / `spec_field_problems`）抽为兄弟模块 `scripts/_notification_spec_read.py`（109 有效行），门禁行为不变（仍只 `ast.parse` 不 import 被检对象，检查项 45/45、阻断 0）|
| v1.81 | 2026-10-03 | **步 B D4 完整形态 + D6 后半段：e2e 契约由规格派生，G-045 四字段升为校验**。① `tests/test_notification_e2e.py` 的 `EVENTS` 由 439 行手写元数据改为**由 `event_spec.EVENT_SPECS` 派生**（8 字段直取 + 构建器反射），逐条比对 41×7 字段零不一致；② G-045 的"契约"维度改以**规格声明**为源（`spec_declarations()`/`spec_field_problems()`，仍只 `ast.parse` 不 import 被检对象）：校验 `levels` 升序、`module_key` 三语齐备、`aggregation` 闭集、`payload_keys` 形态、`builder_ref` 指向真实构建器函数 + `trigger_file` 物理存在；③ 检查项仍 **45/45、阻断 0**（沿用途维度行不新增计数的做法），「未覆盖说明」同步改为"四字段已由规格侧校验"；④ 判别力实证：注入越界 `aggregation` → exit 1 并点名该事件 |
| v1.80 | 2026-10-03 | **步 B D6：G-045 的"事件 → 构建器"读取源由 `manager.py` 的字面量字典改为 `event_spec.py` 的 `EventSpec(...)` 静态字面量（`key` + `builder_ref` 取冒号后段）** —— 为步 B D2（manager 注册表派生）解除门禁侧阻塞；**仍不 import 被检对象**（只 `ast.parse`）。改造前后逐条比对 41 条一致、键集与 `ALL_EVENT_KEYS` 一致、检查项仍 45/45 阻断 0。同批背景：步 B D1（`mapping.EVENT_MAPPINGS` 派生）、D3（`defaults` 订阅规则派生 + `pilotstd/core/notification/__init__.py` 惰性化切断反向耦合） |
| v1.79 | 2026-10-03 | **步 A C3：前端 schema 驱动改造（渠道端到端收敛收口）+ B4 基线归零转全阻断 + 门禁前缀改名**。**① 前端**：`NotificationConfig.vue` 的 **4 个渠道模板块 → 1 个 spec 驱动动态表单**（字段渲染按 `field.type` 选 `InputText`/`Password`/`InputText type=password`；标签走"前端 locales → `label` 字面量"、徽标走 `badge_key`、分段走 `divider_key`、渠道提示走 `hint_key`）；渠道清单/折叠态/字段集/敏感清单/状态判定（`status_rule` 通用解释器）**全部由 `GET /api/notification/channels` 派生**，`CHANNELS`/`channelOpen`/`SENSITIVE_FIELDS`/`chStatus`/`chSeverity`/按渠道 if-else 分支**全部删除**；`NotificationLogsView.vue` 的筛选下拉与显示名同样改为 API 派生——**顺带修复其漏 dingtalk 的既有漂移**。**② 门禁**：B4 前端硬编码由 **26 → 0 行**，本项由"缓阻断"转**全阻断**；输出前缀 `[A]`/`[B]` 改名 **`[覆盖度]`/`[派生·B?]`**（避免与 `notification_coverage.md` §三 的 A/B/C 缺口分类同名混淆）。**③ 三层一致性**：spec == API == 前端源码结构位（前端结构位已归零 ⇒ 该半检查自动转为"不得出现未知渠道"）。**验证**：全量 pytest 与前端 vitest（**314 例**）均 exit 0；`--fast`/`--deep` exit 0；G-045 B4 输出 `0 行 / 基线 0`。**判据 1（加渠道 ≤2 处）实测演练**：临时新增假渠道 `mock_channel`（spec 一条 + 类文件一个）⇒ 前端/API/manager **零改动**，改动代码文件数 **2**；演练后已完全回滚。 |
| v1.78 | 2026-10-03 | **步 A C2：G-045 就地扩展 B1–B4（渠道派生一致性）+ 新增 `GET /api/notification/channels` 元数据接口（含 `spec_hash`）**。**① 接口**：返回 `{spec_hash, channels:[{name,label_key,icon,enabled_default,hint_key,fields,status_rule}]}`——**不含** `ctor`/`ctor_required`/`cls_name`/`module`/`legacy_label_key` 等实现细节，也不含任何凭证值（凭证视图仍由 `GET /config` 提供）；`spec_hash` = 对负载本体的**规范化 JSON**（键排序、去空白）做 SHA-256 取前 16 位，**放在响应体**、后端不缓存，供前端做**内容级缓存失效**（故不引 URL 版本号）。**② G-045 扩展**：新增 B1（声明类 vs `channels/*.py` 源码实际子类）、B2（spec 自洽性）、B3（后端 AST 无渠道名比较）、B4（前端硬编码**棘轮** + 三层集合一致）——四项**全部锚定非派生对象**（同源比对会恒真，正是 C1 替换掉的旧锁的毛病）；A 类阻断项加 `[覆盖度]`、B 类加 `[派生]`；`[覆盖摘要]` 的 `检查项` 由 41 → **45**（41 事件 + 4 个 B 类检查），`检查口径` 按 A/B 分开逐条列出。**③ B4 缓阻断**：前端存量硬编码渠道键 **26 行**（C2 实测），`≤` 基线警告、`>` 基线阻断；基线归零未收紧时提示"请收紧为 0"防"只缓不清"；**过渡期截止点 = C3 落地时**，清理方案逐项列在 `notification_coverage.md` §一-B。**④ T2 补回**：三层一致性（spec == API == 前端源码）由 `tests/test_notification_api.py` 4 例断言，跨层而非同源。**受控实验**：B1–B4 逐项注入漂移 → 阻断（19 例，含退出码集成断言）；`spec_hash` 判别力（注入字段 → 哈希变）1 例。**同批修正**：前端扫描器原把 4 个渠道键**写死在正则里**（新增第 5 渠道即盲区）、结构位扫描原**未限定渠道列表块**（把日志状态 `success`/`failed` 误判为未知渠道）——两处均已修正并各有回归用例。 |
| v1.77 | 2026-10-03 | **工具调用收口（终）：G-020 的 vulture 同样改用 `python -m vulture`（独立 commit）**。**背景**：v1.75/v1.76 已修好 ruff/mypy/G-038 的 PATH 调用，但 `check_all.sh` 的 G-020 仍以裸 `vulture` 调用（本机 `python -m vulture --version`＝2.16 可用，可执行文件不在 PATH）→ 报 `vulture: command not found` → **G-020 误报 FAIL、`--deep` 整体红灯**。**改动**（仅调用方式）：`if vulture …` → `if python -m vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`，扫描范围、阈值与 `whitelist.py` 参数**均不变**；并在该段补成因注释（防回退）。**至此 `check_all.sh` 内再无裸工具调用**（ruff／mypy／vulture 三处全部 `python -m`）。**受控实验（判别力）**：修复后 vulture **真的执行**并检出 **2 处真实问题**（`tests/test_notification_stage2b_enable_grey.py:165` 与 `:523`：`unused variable 'tz' (100% confidence)`，退出码 3）→ `--deep` 的 G-020 以**真实检出** FAIL（**不再是"命令不存在"**），证明该门禁**会因真实问题阻断**。同批 `✅ Ruff 全量检查`、`✅ Mypy 类型检查`、`✅ G-038 历史遗留错误清零`。**遗留（未修，另立）**：上述 `tz` 是**为匹配被覆写的 `datetime.now` 签名而故意保留**的参数（作者已用 ruff 行内抑制，而 vulture 不读该注释）——属"抑制机制缺口"而非代码缺陷；修复须走项目既有的 `whitelist.py` 机制或改名，**需另行裁决**（本轮只改调用方式）。 |
| v1.76 | 2026-10-03 | **新增 G-048（架构文档模块计数一致性）＋ `core.md` 计数修正（74/75 → 86）**。**背景（实测口径溯源）**：`core.md` 的「子模块数」自 `8ccc8b85`（2026-10-01）写下 **74** 后**连续漂移**——在同一口径（`pilotstd/core/` 递归全部 `.py`，含 `__init__.py`）下，该提交实测恰为 **74**（口径一致、非口径歧义），此后 2 天内新增 12 个文件（5 个迁移实现 + 7 个通知模块，含步 A C1 的 `channel_spec.py`）至 **86**，全程无门禁察觉（G-031 只校验"文档存在 + 映射齐全"，不校验内容数字）。**改动**：① `docs/architecture/modules/core.md` 的「子模块数」改为 **86**，并**显式写明口径 + 截至日期 + 顶层构成**（3 个包 config/db/notification + 22 个直属模块），删除与实际不符的旧括注「安全 / 工具」；② 新增门禁脚本 `scripts/check_g_048_core_module_count.py` 并接入 `check_all.sh --fast`（pre-commit 与 CI 的 `--fast` 路径同时覆盖），**统计文件系统而非 `git ls-files`**（后者看不见未纳入版本控制的文件，判别力更弱）；③ 本文件补 G-048 表行、详述节与 `--fast` 模式行。**判别力（受控实验）**：临时新建一个包内 `.py` 而不改文档 → **EXIT=1**（`文档声明: 86 / 实际统计: 87`）；删除后复跑 → **EXIT=0**；探针已清理（`git status` 无残留）。**同批修正（自检发现）**：v1.75 行文中把探针写作一个**不存在的文件名**，被 G-032 交叉引用检查判为"引用了不存在的文件"（警告 16 → 17）——已改写为"影子模块"描述，不再产生该噪声。 |
| v1.75 | 2026-10-03 | **工具调用收口（续）：G-038 的 ruff/mypy 同样改用 `sys.executable -m` 调用（独立 commit）**。**背景**：v1.74 只修了 `check_all.sh` 的 L1/`--deep` 两处调用；`scripts/check_g_038_legacy_errors.py:31,49` 仍以裸 `["ruff", …]`／`["mypy", …]` 调 `subprocess`，`:40,:59` 捕获 `FileNotFoundError` 后返回**失败**（非跳过）→ 本机 `--deep` 的 G-038 以「ruff 未安装，请执行: pip install ruff」**误报红灯**（与 `--fast` 的 L1 已修好的状态不一致，deep/fast 口径分裂）。**改动**（仅调用方式）：两处命令列表改为 `[sys.executable, "-m", "ruff"|"mypy", …]`，扫描范围/参数/超时/裸 noqa 检查**均不变**；并在常量区补成因注释（防回退）。**语义不变**：模块真缺失时 `python -m` 以非零码退出 → `returncode == 0` 为假 → `main()` 仍 `return 1` **阻断**（不是跳过）。**受控实验**：① 正常运行 `python scripts/check_g_038_legacy_errors.py` → `✅ G-038 通过` EXIT=0；② 判别力——用 `PYTHONPATH` 加载一个**抛导入错误的影子模块**（模拟"模块不可用"，探针在仓库外临时目录创建）→ **EXIT=1** 且打印 `Ruff 检查失败` + traceback（**证明确实阻断而非跳过**）；③ 复原 → EXIT=0。**`--deep` 实测**：`✅ Ruff 全量检查`、`✅ Mypy 类型检查`、`✅ G-038 历史遗留错误清零` 三项均 PASS（`--deep` 整体仍 EXIT=1，原因见下条）。**同批次发现（未修，另立）**：`scripts/check_all.sh:334` 仍以裸 `vulture` 调用（本机 `python -m vulture --version`＝2.16 可用但不在 PATH）→ `--deep` 的 G-020 报 `vulture: command not found` 而 FAIL，**同类 PATH 缺陷的第 3 处**，建议按同一方式收口。 |
| v1.74 | 2026-10-03 | **工具调用收口：L1/L2 快速 lint 的调用方式由 PATH 可执行文件改为 `python -m`（修复"已安装却被判未安装"的静默漏检）**。**现象**：`run_lint_fast` 以 `command -v ruff`／`command -v mypy` 探测，而本机两工具**确已安装**（`python -m ruff --version`＝0.15.17、`python -m mypy --version`＝2.1.0），只是**可执行文件不在 PATH** → 判定「未安装」并降级 WARN 跳过，**所有改 `.py` 的提交都漏检 lint**（2026-10-03 步 A C1 批次靠人工补跑才发现并修掉 1 个真实 `F401`）。**改动**（仅调用方式；扫描范围、参数、判定分支与"模块真不可导入时仍只 WARN 不阻断"的既有语义均不变）：`scripts/check_all.sh` 的 4 处调用点 `ruff check …` → `python -m ruff check …`、`mypy …` → `python -m mypy …`，探测改 `python -m ruff --version` / `python -m mypy --version`；`run_deep()` 的同两处同步改（否则 `--deep` 与 `--fast` 的 lint 口径会分裂）。**受控实验**：`bash scripts/check_all.sh --fast --with-lint` 由「⚠️ 未安装 → 跳过」变为 `✅ L1 ruff check`（`All checks passed!`）＋ `✅ L1 mypy`（`no issues found in 404 source files`）；提交钩子同验（commit `02aa9288` 的 pre-commit 已实际执行上述两项）。**同批次发现（未修，另立）**：`scripts/check_g_038_legacy_errors.py:31,49` 以裸 `ruff`／`mypy` 调 `subprocess`，`:40,:59` 捕获 `FileNotFoundError` 后返回**失败**（非跳过），故本机 `--deep` 的 G-038 会以「ruff 未安装」**误报红灯**——同类 PATH 缺陷，建议按同一方式收口。 |
| v1.73 | 2026-10-01 | **R16：清空候选池 P0~P3（门禁受控测试自动化 + schema 门禁提示 + T-30 收口）**。**P0**：`scripts/check_all.sh` 新增 `run_gate_selftests` —— `--fast` 下暂存变更命中 G-040 基线或其门禁脚本（含**删除**，`--diff-filter=ACMRD`）即自动跑 `tests/test_check_i18n_hardcoded.py`；`--deep` **无条件**跑一遍（CI 的 `deep-gate.yml` 会执行 `--deep`，故 CI 侧同样兜住）。**受控实验**：删基线文件并暂存 → `--fast` FAIL(1 failed/19 passed)、`--deep` FAIL；无门禁变更则跳过（`--deep` 除外）。**P2**：`scripts/check_schema_consistency.py` 的 MISSING 分支补两行指引（中性表名 + `ALTER TABLE … RENAME TO`）。**P3**：T-30 按「队列效应消除」收口（指标重定义为「首个作业启动 ≤20s 且旧组同窗 ≥100s」）并归档。**P1**：scripts/check_docs_sync.py → `scripts/check_module_doc_mappings.py`（`git mv`；两脚本头部互指职责边界），同步 `ci.yml`／受控测试／本文件历史行的反引号引用（去反引号以保 G-032 13 不增）；**T-16 计数按既定口径归零重算**（仪器已换）。观察项活跃 **12 → 10**（T-30 + T-25 残留先后归档），全部保留项仍带状态标签。 |
| v1.72 | 2026-10-01 | **R14-5：适配器模板状态字典同步 + 技术债台账归档整理与存续项校准**。**任务一**：`pilotstd/templates/adapter/**` 状态字面量改引 `Status.*.value`（归一方向不变）；新增生成物契约测试 `tests/unit/test_adapter_template_generation.py`（10 例，覆盖四种 `response_type` 分支的渲染 + `ast.parse`/`py_compile` + 零裸字面量扫描 + import 行 `exec` 验证），并当场修复模板 **3 类缺陷**（3 处伪占位符／48 处 `-%}` 吞缩进／1 处死条件片段——默认配置此前会生成**不可编译**的适配器）。**任务二**：台账版本 v1.43.0 → **v1.44.0**；「一、已清理」改为历史归档区并补 4 条归档；「二、剩余台账」明写**存续 0 条**；「三/四/五」加状态标注；「六、观察项」**16 条逐条加状态标签 + 新增状态汇总表**，并**补登 4 条 R14 复盘的隐性债务**（SQL 内嵌状态字面量／cookiecutter CLI 未入依赖／本地网络用例挂起／schema 一致性门禁约束无提示）；内部链接死链 **0**。 |
| v1.71 | 2026-10-01 | **R14-4d：#32-D 测试侧收敛 + 哨兵机制（#32 正式闭环）**。`tests/` 中文状态字面量 **513 → 25 处**（替换 456 处／67 文件，AST 口径排除 docstring）；刻意保留 **5 处哨兵**（`tests/unit/core/test_status.py` 字典 9 值／`tests/unit/core/test_status_convergence.py` 扫描基准／`tests/unit/core/test_status_contract.py` API 历史中文入参／`tests/test_format_utils.py` 解析层外部输入／`tests/unit/core/test_migrate_v61.py` DB 历史 DDL），均带 `# Sentinel: 确保枚举 value 与现网中文契约一致` 注释与断言。**纯测试侧改动**：生产代码／DB 迁移／前端零改动，未删除任何用例。**验证**：全量测试 **4356 passed / 6 skipped**；ruff/mypy 全绿；`--fast --guards --local` 与 `--deep` EXIT=0；CI 13/13。**#32 由「二、剩余台账」移入「一、已清理」（A→D 四阶段闭环）。** |
| v1.70 | 2026-10-01 | **R14-4c：#32-C 贯通 API 契约 + 落库迁移 + 前端 i18n 映射**。**API**：`pilotstd/core/status.py` 新增 `status_key()`／`resolve_status_filter()`；`/api/standards/status`、`/api/query/results`、`/api/pending/requery` 新增 `status_key`（中文 `status` 保留，**向后兼容**）；`/api/wechat-ip/status` 新增 `current_ip_known`。**DB**：新增 v61 迁移（`_migrate_v61_enum_status_defaults.py`）把 `file_index.status`／`standard_validity.status` 列默认值收敛到字典——无漂移**不重建**（零数据搬动）、漂移时 12 步重建修复；**未改历史迁移源码（P-106）**；`CURRENT_SCHEMA_VERSION` 60 → 61。**前端**：新增 `web/src/utils/stdStatus.ts` 为状态比较唯一事实源，13 处中文状态比较 → **0**（`i18n-allow` 状态项清零）；筛选下拉提交英文键（后端双口径兼容）。**测试**：契约 25 例／迁移 6 例／前端 4 例；核心+迁移回归 506 passed；前端 vitest 301 passed；`vue-tsc -p tsconfig.app.json` 零错误；i18n 三语对齐 PASS；schema 一致性 PASS。**验证**：`--fast --guards --local` 与 `--deep` 均 EXIT=0；CI 13/13。 |
| v1.70 | 2026-11-25 | **方向 B 真实自检暴露的探针缺陷：`scripts/ops/probe_health.py` 在受限/沙箱环境下崩溃**。**现象**：首次真实生产部署后 `probe_all.py` 在 `version.deployed_commit` 处 `AttributeError`（`stdout=None`）——受限环境**禁止为子进程创建管道**，`subprocess.run(capture_output=True)` 拿不到输出（读线程 `UnicodeDecodeError`）。**修复**：新增 `_run_git()` 双通道（内存捕获失败 → 临时文件重定向），并区分「`git` 不可用（127）」与「commit 不存在」；补 `tests/ops/test_probe_health_git_runner.py`（5 例，含沙箱管道失败的两种情况）。**收益**：自检脚本在**开发者沙箱与 CI** 两种环境都能跑通；本次生产自检 44 项自动检查全绿。 |
| v1.69 | 2026-10-01 | **R14-4b：#32-B 后端业务字面量大收敛（199 处，5 个原子 commit）**。按域分批：B1 `pilotstd/core`+`announcement`+`pipeline`(27) → B2 `pilotstd/query`(96) → B3 `pilotstd/manager`(32) → B4 `pilotstd/ui`(39) → B5 `docker`(5)；统一改为 `Status.<MEMBER>.value`（API/DB/日志/SQL 参数处严格 str，**API 契约零变化**）。**计数（tokenize）**：生产 **220 → 21 处**＝9 处枚举定义（`pilotstd/core/status.py`，字典本身）+ 12 处 cookiecutter 适配器模板（`pilotstd/templates/adapter/**`，含 Jinja 占位符、非运行时代码）→ **运行时业务代码 199 → 0** ✓。**新增守卫** `tests/unit/core/test_status_convergence.py`（AST 扫描生产目录断言零裸字面量／`ValidityChecker` 行为断言／枚举 round-trip）。**文档联动**：core.md／announcement-pipeline.md／query.md／manager.md／ui.md 补字典引用说明（按批次同 commit，G-031）。**验证**：分批回归 393/284/381/1829 passed；ruff+mypy 每批全绿；`--fast --guards --local` 与 `--deep` EXIT=0；CI 13/13。 |
| v1.68 | 2026-10-01 | **R14-4a：#31 正式闭环（P3 降级观察）＋ #32-A 状态字典落地（零行为变化）**。**#31**：用户裁定 P3（跨进程文件锁）**降级为观察项 T-35**——P2+P1 后单批查询写盘 126→2、构造 133→1，跨进程同毫秒写冲突概率可忽略，文件锁跨平台语义/边缘情况维护成本高于防范收益；**#31 由「二、剩余台账」移入「一、已清理」**（核心闭环），台账「二」现只列 #32。**#32-A**：新增 `pilotstd/core/status.py`（`Status` 枚举 9 值，value 与现网中文**逐字一致**；`STATUS_I18N_KEYS`/`STATUS_EN_KEYS` 映射脚手架；`normalize_status()` 归一 `废止`→`已废止`；5 组命名集合），并把 **9 处容器定义**（`pilotstd/manager/classifier.py`、`pilotstd/manager/facade/_organize.py`／`pilotstd/manager/facade/_query.py`／`pilotstd/manager/facade/_query_subsystem.py`、`pilotstd/organizer/mover.py`、`pilotstd/core/notification/_format_utils.py`、`pilotstd/ui/core/handlers/auto_flow_engine.py`／`pilotstd/ui/core/handlers/query_flow_engine.py`、`docker/api/standards.py`）改为引用该字典，**取值逐一等价**；**未替换业务字面量、未改迁移脚本、未改 API 返回**。**字面量计数（tokenize）**：生产 **248 → 220 处**（−37 容器字面量 +9 枚举值；其余业务 198 处未动，9 个容器文件内另 13 处业务字面量未动）；测试 456 → 504（新增用例基准；D 阶段收敛）。**新增用例** `tests/unit/core/test_status.py` **16 例**（其中 UI 侧容器断言用 `pytest.importorskip("PyQt6")` 环境守卫——后端作业不装 GUI 依赖，无 PyQt6 时为 15 passed + 1 skipped；CI 首跑红灯 `ModuleNotFoundError: PyQt6` 即由此修正）；受影响模块回归 768 passed（4 例 aggregator 失败经 HEAD worktree 对照证实为既有顺序干扰）；**架构文档** `docs/architecture/modules/core.md` 补状态字典设计意图（G-031 强制同步）。**验证**：`--fast --guards --local` 与 `--deep` 均 EXIT=0；CI 13/13。 |
| v1.67 | 2026-10-01 | **R14-3b：#31-P1 落地——共享 ConfigManager 实例 + 显式配置失效通知**。**改动**：`pilotstd/core/config/manager.py` 新增 `get_shared_config()`／`invalidate_shared_config()`／`register|unregister_invalidation_listener()` 与 `save()` 写盘后的失效发布（`_SHARED_LOCK`＝**可重入锁**，首次运行写盘会重入）；消费方 `query/routing/scorer.py::get_profile`、`query/site_config/_loader.py::_load_site_overrides`、`pilotstd/core/config/service.py` 改从共享实例取；站点配置模块注册清缓存监听者。**受控矩阵**：`test_parallel_batch_query` `__init__` **133 → 7**（热路径 **1**＝共享实例冷启动；另 **6** 为一次性 DB 迁移读配置、落在 `@migration` 函数体内受 **P-106** 保护）、**稳态 50 次 `get_profile` 构造 1 → 0**、`save()` **保持 2**（P2 未破坏）、`get_profile` 耗时 **577 → 5 ms**（单次 0.04 ms）。**新增用例 12 例**（共享/失效 8 ＋ 热路径端到端 4，含“无 TTL”与“GUI 写盘后热路径读到新值”）；回归 **826 passed / 1 skipped**；**架构文档** `docs/architecture/modules/core.md` 补失效通知数据流（G-031 强制同步）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；CI 13/13。**未触** P3（跨进程锁）与 P2 dirty 语义，未改任何函数签名。 |
| v1.66 | 2026-10-01 | **R14-3a：#31-P2 落地——`_load()` dirty 写盘（消除热路径整份覆盖写）**。**改动**：`pilotstd/core/config/manager.py::_load()`“文件已存在”分支改为**快照内存态 → 补默认值 + 迁移旧键 → 仅内容变更才 `save()`**（原无条件写回）＋新增 `import copy`；**未触 P1（缓存/注入）与 P3（跨进程锁）**。**四条契约保持**：①首次创建写盘 ②补默认值/迁移有变更写盘一次 ③`set()`+`save()` 持久化 ④损坏文件先备份 `.corrupted.<ts>` 再写。**受控矩阵（同探针前后）**：`test_parallel_batch_query` `save()` **135 → 2**（−98.5%）、`get_profile` **577 → 153 ms**（单次 4.58 → 1.21 ms）、`__init__` 133 不变；对照用例 26 → 1；单批无谓覆盖写 **≈519 KiB → ≈7.7 KiB**。**新增用例** `tests/unit/core/config/test_manager_dirty.py`（7 例：首建写盘／完整零写盘／补默认值写一次／旧键迁移写一次＋幂等／`set()` 不写盘而 `save()` 落盘／损坏备份／`reload` 零写盘）。**回归**：20 个引用 ConfigManager 的文件集 **697 passed / 1 skipped**；Ruff/Mypy/G-020/G-038 全 PASS。**文档联动**：`docs/architecture/modules/core.md`「配置」条目补写盘语义与量化收益（G-031 强制同步）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；CI 13/13。 |
| v1.65 | 2026-10-01 | **R14-2（阶段一）：#31／#32 原挂窗项盘点与攻坚方案（只出调查与方案，不动业务代码）**。**盘点**：两项窗口（原定第十二轮、锚 `v0.119.x→v0.120.0`）**均已逾期**（当前 `v0.120.2-2-gcf70b6ad`）；按用户裁定**推翻 #32 行的“自动转已接受”条款**并**窗口重锚**（#31→R14-3、#32→R14-4，仅此一次）。**今日只读复测**：#31 `test_parallel_batch_query` 实测 `ConfigManager.__init__=133`／`save()=135`／`get_profile=126`（577 ms，4.58 ms/次；对照 25／26／21）→ 单批 ≈0.58 s＋≈519 KiB 写盘；生产构造点 21 处、引用测试 31 文件、`save` 相关测试断言 57 行／`_get_fernet` patch 39 行／`save.*assert` 33 处。#32 生产字面量 **248 处／50 文件**、测试 **456 处／65 文件**、容器 **9 处／5 名**、前端 `i18n-allow` 27 行（状态值比较 13 处）、DB 默认值 3 处（与 R11-2 逐项一致）。**拆分**：#31 → R14-3a（P2 dirty 标记，1 周期）／R14-3b（P1 实例复用+失效通知）／R14-3c（P3 跨进程锁，可转观察）；#32 → R14-4a（A 枚举落地，零行为变化）／R14-4b（B 后端收敛）／R14-4c（C 契约+迁移+前端）／R14-4d（D 测试收敛）；**合计 8~13 周期**。**裁定**：先 #31（活的数据丢失+性能缺陷），#32 紧随；两者无前置依赖，可按需对调。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.64 | 2026-10-01 | **R14-1：T-27 修复——入仓合规检查「新增文件」在推送路径上恒空（假绿）闭环**。**根因**：`.github/scripts/check-repo-compliance.sh` 用 `git diff --diff-filter=A "origin/<base>..HEAD"` 取“本次新增文件”，而**推送事件**触发时 CI 已把 `origin/<base>` 推进到本次 tip（`origin/main == HEAD`）→ 范围恒空 → 恒 `PASS: 无新增文件`，白名单/黑名单/根目录可疑文件判定**从未在推送路径生效**（CI 日志实证 run 36304263963 / 36306033918）。**修复**（与 docs-sync 的 T-25/R11-3b 同一手法）：① `.github/workflows/ci.yml` 的 `Run repo compliance check` 步骤新增 `COMPLIANCE_RANGE: ${{ github.event.before }}..${{ github.sha }}`；② 脚本优先使用该范围，`before` 为空/全零时回退 `origin/<base>...HEAD`（三点＝merge-base）；③ **假绿防护**：显式范围“变更文件数 == 0” → FAIL（拒绝静默 PASS）；④ `--diff-filter=A` → **`AR`**（改名后的目标路径同样受检，堵住改名绕过）；⑤ 新增诊断行 `范围: …（变更 N 个文件，其中新增/改名 M 个）`。**受控矩阵（临时 bare 远端忠实复刻推送态）6/6 通过**：假绿复现 → 修复后拦截、白名单不误拦、仅修改不误触防护、显式 0 变更 FAIL、`before` 全零回退不硬失败、改名命中黑名单 FAIL。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；CI 13/13。 |
| v1.63 | 2026-10-01 | **R13-2：T-33 + T-34 合并收口（`tests/` 永久 skip 归零 + 本地 G-020 口径对齐 CI）**。**① T-33**：删除 `tests/gui/` 下的 `test_e2e_settings` 与 `test_e2e_settings_io` 两个空壳文件（二者均为 `def test_x(): pass` **空壳 skip 占位**，自述已由 `test_settings_announce.py`／`test_settings_dialog.py` 覆盖）→ 静态普查 **`mark_skip` 2 → 0**；`tests/test_skip_census.py` 受控基线 `== 2` → **`== 0`**（新增永久 skip 必须登记并同步主簿）；同步引用文档：`docs/testing/e2e-test-manifest.md`（两行 → R13-2 说明）、`docs/guides/settings-io-engine-pattern.md:178`（改写为“空壳已删除”）、《技术债主簿》「四、已跳过测试」T-10 两行 + 更正注记。**② T-34**：`scripts/check_all.sh` 的 G-020 命令由 `vulture pilotstd/ --min-confidence 80` 对齐为 **CI 完全一致**的 `vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`（并加注释说明 R13-1 的成因：本地口径窄 → `tests/` 内 100% 置信度死代码本地不可见）。**依据**：本地绿灯必须等价于 CI 绿灯，否则 `--deep` 失去“提交前最后防线”意义；代价＝本地 vulture 增加 3 个目录，耗时 +<2s。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0（含对齐后的 vulture）；`mark_skip == 0`。 |
| v1.62 | 2026-10-01 | **R13-1b：CI 首跑红灯修正 + 新观察项 T-34（本地 G-020 口径窄于 CI）**。**失败**：run `36795410642`（sha `0d501ee6`）`test-backend` failure → 下游 `test-gui-coverage`／`version`／`docker`／`exe` 连带 skipped。**根因**：`tests/unit/manager/facade/test_query_subsystem_snapshot.py:186` 的 `def _engine(tuples, …)` 未用参数被 CI 的 `vulture … tests/ … --min-confidence=100` 判为 100% 置信度死代码；**本地 `--deep` 的 G-020 只扫 `pilotstd/`、阈值 80** → 口径差导致“本地绿、CI 红”。**修正**：参数改名 **`_tuples`**，本地按 CI 原命令复跑 **EXIT=0**，受影响三文件 **40 passed**。**新观察项 T-34**：建议一行对齐本地 vulture 口径与 CI 一致（待用户放行；P-103／P-107 不越界改门禁）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.61 | 2026-09-27 | **R13-1：T-29 清零——`tests/` 8 处永久 `@pytest.mark.skip` 全部转为真实用例**。**改动**：`tests/unit/manager/facade/test_query_subsystem_snapshot.py`（4 处 → 5 个真实用例：公告缓存四分支／缓存优先+引擎降级回填／`_finalize_query` 统计与通知（含空结果 `query_empty`+`record_pending`）／`query()` 缓存分支+进度接线）与 `tests/unit/query/engine/test_batch_dispatch.py`（4 处 → 4 个真实用例：`_init_batch_state` 心跳与计数／`_bucket_worker` 双路径／`_dispatch_queries` 并行编排+溢出汇总／`_finalize_batch` 组装与状态复位）；全部用 mock/monkeypatch 驱动真实逻辑（不触网、不起真实组件）；**0 xfail、0 删除**。**关键发现**：原 8 处**函数体均为 `pass` 空壳**（skip 掩盖的是“从未写过的测试”）。**测试侧同步**：`tests/test_skip_census.py` 基线 `mark_skip >= 8` → **`== 2`**，并新增“T-29 两文件零永久 skip 且无 `pass` 空壳”断言（新观察项 **T-33** 登记余下 2 处 GUI 空壳）。**证据**：两文件 **26 passed+8 skipped → 34 passed（0 skipped）**；静态普查 `mark_skip` **10 → 2**；后端全量 **4033 passed/14 skipped → 4040 passed/6 skipped**（+7／−8 自洽）；GUI 全量 **1022 passed** 不变；`test_skip_census.py` 6 passed。**后端 6 处 failed 与本次改动无关**：已在 `HEAD` 独立 worktree 复跑对照（修复前同样失败 4 处 test_manager，均为本地网络/worker 环境所致，CI 以 iptables 屏蔽外网）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.60 | 2026-09-27 | **R12-8②：#34 ✅ 已修复——内部锁换 `threading.Lock`，三重回归门全绿**。**门①探针有效性**：`scripts/probe_mutexlocker_race.py --lock qt` **37/100 崩（37.0%）**；**门②对照**：`--lock python` **0/100 崩**；**门③CI 端到端**：`gui-race-probe` run `36725863997`（sha `b3dc567a`）**`2026-09-30T15:29:39.1821302Z === RESULT: loops=50 failures=0 ===`**（结论 `success`）；**附加本地端到端**：`scripts/probe_race_minimal.py` 修复后 **0/100 崩**（修复前 47/100）。**测试**：`tests/gui/test_event_bus_integration.py` 19 passed。**#34 由「二、剩余台账」移入「一、已清理」**，候选池 **P6 关闭**，T-26 观察项关闭；保留两个诊断脚本与 `gui-race-probe.yml` 作回归工具，R1 测试侧兜底保留（纵深防御）；**新哨兵**＝任何 GUI 作业再现 access violation 即重跑探针（loops=50）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.59 | 2026-09-27 | **R12-8①：EventBus 内部锁 `QMutex`+`QMutexLocker` → `threading.Lock`（#34 根因消除）**。**改动**（仅锁相关代码，未动业务逻辑/订阅者管理/世代号/reset 协议）：`pilotstd/ui/core/event_bus.py` —— 类级 `_lock = QMutex()` → **`threading.Lock()`**；3 处 `with QMutexLocker(cls._lock):` → `with cls._lock:`、4 处 `with QMutexLocker(self._lock):` → `with self._lock:`；移除 `QMutex`/`QMutexLocker` 导入、新增 `import threading`；模块文档与注释同步说明 R12-8 根因（其余说明保留）。**未引入任何第三方依赖**，**未保留 QMutex 备选路径**。**依据**：R12-7 二分（变体 C：Qt 锁 + 线程 churn 6/14 崩；变体 D：仅换 `threading.Lock` 0/14 崩，p≈0.007）+ WER 转储原生证据（`PyWeakref_NewRef+0x114`，READ @ 0x8）。**本地验证**：`tests/gui/test_event_bus_integration.py` → **19 passed / 103.6s**；Ruff/Mypy 通过。**三重回归门**：本地 ① `probe_mutexlocker_race.py --lock qt`（探针有效性）、② `--lock python`、③ 修复后端到端 100 轮——结果与 CI `gui-race-probe -f loops=50` 结果记入 R12-8②（主簿 7.22）。 |
| v1.58 | 2026-09-27 | **R12-7：最小化复现 + 根因二分定位（#34）**。**新增两个诊断脚本**（均不参与 pytest 收集）：`scripts/probe_race_minimal.py`（复刻并发订阅 + reset 流程，脱离 pytest）与 `scripts/probe_mutexlocker_race.py`（**纯 PyQt6**，不含本项目代码，`--lock qt|python` 切换锁实现）。**阶段一**：`probe_race_minimal.py` 单轮 **0.92~1.4s**、**100 次运行 47 崩（47.0%）**，全部 `0xC0000005`，落点 `event_bus.py:127`/`:86` 的 `with QMutexLocker(...)`。**阶段二**：PageHeap（`gflags`/`appverif`）需写 HKLM IFEO，本会话**无管理员权限**（实测拒绝）、WinDbg MSIX 无 `cdb.exe` → 改用 **HKCU WER LocalDumps + minidump/pefile 离线解析**：`ExceptionAddress=python312.dll+0x54484 → PyWeakref_NewRef+0x114`、**READ @ 0x8**。**决定性二分**（`probe_mutexlocker_race.py`）：长寿命线程 0/12 崩 → **线程 churn + `QMutexLocker` 6/14 崩** → **仅换 `threading.Lock` 0/14 崩**（p≈0.007）⇒ **根因＝PyQt6 Qt 锁 × 线程反复创建/销毁的 sip 弱引用记账竞态，与 EventBus 业务逻辑无关**。**R12-8 候选（未实施）**：`EventBus` 内部锁改 `threading.Lock`，并以上述两探针作回归门。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.57 | 2026-09-27 | **R12-6：本地 CI 同口径复现（Python 3.12.10 + PyQt6/Qt 6.11.2）**。**做法**：per-user 安装官方 Python **3.12.10** + 隔离 venv（仓库外 `C:\Temp\pilotstd-probe\venv312`），按 CI 真实口径装 `PyQt6==6.11.0` + **`PyQt6-Qt6==6.11.2`**（`qVersion()` 校验）+ sip 13.12.0 + pytest 9.1.1，仓库零改动；按 `gui-race-probe` 等效方式跑 `tests/gui/test_event_bus_integration.py` **50 轮**（逐轮独立进程 + `PYTHONFAULTHANDLER=1` + 逐轮日志）。**结果**：**failures=3**（单轮 min=48.5s / max=114.7s / 均=100.5s）——✅ 本地复现成功，崩溃现场已存档，按用户裁定不自行修复，等 R12-7 裁定。 **验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.56 | 2026-09-27 | **R12-5 结果：环境 pin 校正（Qt 运行库 6.11.2 确认）+ `reset()` 保活单例 + 回归门**。**① pin 校正**：`gui-race-probe.yml` 改 `shell: pwsh` + 严格错误处理（原先 `pip install PyQt6==6.11.2`（PyPI 无此版本）静默失败）、改钉 **`PyQt6-Qt6==6.11.2`** 并断言 **`qVersion() == 6.11.2`**；快检 run `36428298369` 指纹通过。**口径纠正**：`QT_VERSION_STR` 是 PyQt6 编译期常量，运行库版本须看 `qVersion()`；**崩溃率随 Qt 运行库从 4%（2/50 @6.11.0）升到 ≈33%（1/3 @6.11.2）**，落点回到历史用例 `test_concurrent_subscribe`。**② 保活单例**：`pilotstd/ui/core/event_bus.py` 的 `reset()` 不再销毁 QObject（只清状态 + 世代号 + 有界排空）；删除 `_accepting`／`_drain_barrier`；契约改为「同一实例 + 状态清零」（`test_reset_creates_new_instance` → `test_reset_keeps_instance_and_clears_state`，不删除用例）。**本地**：崩溃点文件 20 轮全绿（每轮 19 passed @Qt 6.11.2）；全量 GUI 套件 1022 passed / EXIT=0。**③ 回归门**：`gui-race-probe` run `36431925613`（loops=50）→ **failures=2**（❌ 未通过：按用户裁定停止自行尝试方向 2／4，上报待裁） **验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.55 | 2026-09-27 | **EventBus `reset()` 改为「保活单例」——永不析构 QObject（第十二轮 R12-5 ②，用户裁定方向 1）**。**改动**：`pilotstd/ui/core/event_bus.py` —— ① `reset()` 只做「关门（`_resetting`）→ 清订阅者表 + `_generation += 1` → 有界排空 → 复位」，**不再 `cls._instance = None`、不再 `deleteLater()`**；② 删除实例级 `_accepting` 门闸（“退役实例”状态随销毁路径一并消失）与已无调用方的 `_drain_barrier` 槽；③ 新增**世代号** `_generation`：`publish()` 随事件入队世代号、`deliver(event, data, generation)` 丢弃陈旧世代的事件——用「逻辑重置」替代旧实现「换新实例」的隔离效果。**契约修正（用户指导）**：`reset()` 不再保证 `instance() is not old`（**该旧契约正是 use-after-free 缺陷本身**），改为保证 **`instance() is old` 且 `_subscribers == {}`**；用例 `test_reset_creates_new_instance` **不删除、只修正语义**（重命名为 `test_reset_keeps_instance_and_clears_state`，断言同一实例 + 状态清零），另补 `test_reset_is_idempotent_and_keeps_object_alive` 与 `test_publish_after_reset_with_stale_reference_is_discarded`。**禁止项遵守**：未删除/跳过 `test_publisher_thread_during_reset_does_not_raise`；未引入线程安全代理；未改与事件总线生命周期无关的代码。**本地实测**：`tests/gui/test_event_bus_integration.py` → **19 passed / 103s**。**同批证据（R12-5 ① 的连带发现）**：环境 pin 校正后的快检探针（Qt 运行库 **6.11.2**，run `36428298369`）在 **3 轮里第 2 轮即崩**（退出码 `-1073741819 = 0xC0000005`，`........` 后中断＝第 9 项 `TestThreadSafety::test_concurrent_subscribe`）——即**换到正确的 Qt 运行库后，崩溃率从 4%（2/50 @ Qt 6.11.0）升到 ≈33%（1/3 @ Qt 6.11.2），且落点回到历史崩溃用例**，证明方向 3 对复现能力至关重要。 |
| v1.54 | 2026-09-27 | **R4 探针环境 pin 校正（第十二轮 R12-5 ①）**。**口径纠正（自查发现）**：此前探针指纹只打印 `QT_VERSION_STR`——它是 PyQt6 的**编译期**常量（`PyQt6==6.11.0` → 恒为 `6.11.0`），因此 R12-4d 记的「实测 Qt 6.11.0」**并未反映实际加载的 Qt 运行库**；真身须看 `PyQt6.QtCore.qVersion()`（本地实测同为 6.11.2）。**改动**：`.github/workflows/gui-race-probe.yml` 的依赖安装步骤改为 `shell: pwsh` + **严格错误处理**（每个 pip 后 `if ($LASTEXITCODE -ne 0) { throw … }`——原先 PowerShell 默认不因非零退出码失败，正是它让 `pip install PyQt6==6.11.2`（**PyPI 上不存在该版本**，PyQt6 最新为 6.11.0）静默失败）；把该行换成 **`pip install "PyQt6-Qt6==6.11.2"`**（Qt 运行库真身）；并新增**指纹断言步骤**：打印 `python`／`QT_VERSION_STR(build)`／`qVersion(runtime)`／`PYQT_VERSION_STR` 并断言 **`qVersion() == '6.11.2'`** 且 `PYQT_VERSION_STR == '6.11.0'`，不满足即 `throw` 失败。与 `test-gui-unit`（`desktop/requirements-win.txt` 钉 `PyQt6==6.11.0`）保持同口径。**验证**：派发 3 轮探针确认「安装严格失败检测 + 指纹断言」通过（结果记入主簿 R12-5 ③）。 |
| v1.53 | 2026-09-27 | **R4 探针结果入账：R2 未完全覆盖根因，#34 维持 P6 并启动 R12-5（第十二轮 R12-4d）**。**工具**：`gui-race-probe.yml`（仅 `workflow_dispatch`；`windows-latest` + Python 3.12 + PyQt6 pin）循环跑 `tests/gui/test_event_bus_integration.py`。**实测**（run `36313158979`，sha `0404cea4` 含 R2）：**`loops=50 → failures=2`**（第 2、43 次），两次均 `..................F`（18 passed 后第 19 项失败）+ 退出码 **-1073741819 = 0xC0000005（STATUS_ACCESS_VIOLATION）**；单轮 ≈109s、整作业 ≈121 min。**失败落点**＝新增冒烟用例 `TestResetQuiescenceProtocol::test_publisher_thread_during_reset_does_not_raise`（工作线程首建单例 + 主线程并发 reset）→ **R2 的静止协议未覆盖该路径**。**环境指纹实测 Qt 6.11.0 / PyQt 6.11.0（pin 6.11.2 未生效）**，需在 R12-5 校正。**裁定（用户预设条件表第三行）**：❌ R2 未完全覆盖 → **#34 维持 P6 强制项，立即启动 R12-5 深挖**（候选：`reset()` 不再销毁实例／禁止非主线程首建 QObject／跨线程 `deleteLater` 与线程亲和性专项／必要时 ASan）；**回归门**＝`gui-race-probe` loops=50 → failures=0（当前 4%）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.52 | 2026-09-27 | **R2 验证数据入账（第十二轮 R12-4c）**。**本地**：`tests/gui/test_event_bus_integration.py` 连跑 **20 轮**，每轮 **19 passed / exit=0**（单轮 101.6~103.9s、累计 ≈34 分钟）→ **0 次 access violation**；**CI**：R12-4b 的 run `36313155232`（`0404cea4`）**13/13 作业 success（含 `test-gui-unit`）**；**R4 探针**：修复前（`a7c7e265`，30 轮）in_progress、修复后（`0404cea4`，50 轮）pending（同并发组串行），结果记入主簿 R12-4d。**#34 终局**待探针数据落定后裁定（候选：升级为「已修复（R2）＋ 继续观察」或维持「转已接受」并记 R2 为额外缓解）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.51 | 2026-09-27 | **#34 的 R2 静止协议落地（第十二轮 R12-4b，事件总线）**。**改动**：`pilotstd/ui/core/event_bus.py` —— ① 关门：类级 `_resetting` + 实例级 `_accepting=False`（`publish`／`subscribe`／`unsubscribe` 在 reset 窗口与退役实例上一律无副作用直接返回）；② 有界排空：仅当实例属本线程时 `processEvents()`，**移除无界 `BlockingQueuedConnection`**（实测其在“实例线程亲和性无事件循环”时永久挂住 teardown——R12-4 新冒烟用例暴露）；③ `deleteLater()` 延迟销毁，不同步析构 QObject；④ 复位 `_resetting`；并把 `publish()` 入队动作移入临界区（reset 拿锁即无 in-flight publish 入队）、`deliver()` 对退役实例直接丢弃。**受控用例 +6**（`tests/gui/test_event_bus_integration.py::TestResetQuiescenceProtocol`）；**本地实测 19 passed / 101s**（原 13 + 新 6，含 CI 曾失败的 `test_concurrent_subscribe`）。**R4 取证**：`gui-race-probe`（Windows + Python 3.12 + PyQt6 6.11.2）对修复前（`a7c7e265`）与修复后分别循环跑，结果记入主簿 R12-4c。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0（Ruff/Mypy/G-038 全 PASS，G-032 保持 13）。 |
| v1.50 | 2026-09-27 | **L1 触发式纳入 `.pyi/.pyw`（T-32 CLOSED）＋ R4 探针工作流立项（第十二轮 R12-4a）**。**T-32 修复**：`scripts/check_all.sh:303` 的 L1 触发式由 `^scripts/` 或 `.py$` 改为 **`^scripts/` 或 `.py[wi]?$`**（覆盖 `.py`／`.pyi`／`.pyw`），文案与注释同步；**双向受控验证**：修复后暂存 `pilotstd/_t32_probe.pyi`（142 字符行）→ L1 触发 → `E501` → `❌ [FAIL] L1 ruff check`（EXIT=1）；修复前同一探针可正常提交（R12-3b 的受控失败实验即借该缺口做到“不绕过钩子”）。**T-32 ✅ CLOSED** → 由「六、观察项」移入「一、已清理」。**R4 立项**：新增独立工作流 `.github/workflows/gui-race-probe.yml`（仅 `workflow_dispatch`，默认 loops=30）——`windows-latest` + **Python 3.12 + PyQt6==6.11.2**（与 `test-gui-unit` 同口径）循环跑 `tests/gui/test_event_bus_integration.py`，用于 #34 的 access violation 取证（修复前捕获／修复后 N 次 0 崩溃）；独立文件避免 `workflow_dispatch` 连带跑完整流水线。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；两个 workflow 文件均经 PyYAML 解析。 |
| v1.49 | 2026-09-27 | **方案 C 受控失败实证 + G 数据点 3 + #34 哨兵触发（第十二轮 R12-3b）**。**受控失败**（PR #8 一次性分支注入 `pilotstd/_r12_3_probe.pyi` 142 字符行，main 未受影响，用后关闭 PR + 删分支）：run `36310949966` **总时长 19.0s**（基线 828s，−97.7%），`lint-fast` failure 16.0s（`E501 Line too long (142 > 120)`），**下游 12 个作业全部 skipped** —— 方案 C 三条判据（快闸快失败／下游不启动／≤60s）全部达成。**G 数据点 3**：R12-3 的 run `36310444541` 首个作业启动 **+16.0s**（原始值超 ≤10s 阈值；同窗旧组对照 R12-1 `36309485009` +198s；门控落地后该指标已含 runner 分配与快闸时长两层）→ **收口判定待用户裁定**。**方案 C 绿灯代价实测**：快闸启动 +16.0s、时长 14.0s，下游首个作业 +32.0s（≈ +30s）。**取消语义再现**：R12-2／R12-2b 被后继同 ref 推送取消，旧组 R12-1 success 不受影响。**⚠️ #34 哨兵触发（T-26）**：同 run 的 `test-gui-unit` 报 `test_concurrent_subscribe FAILED` + `Windows fatal exception: access violation`（与历史逐行同构，R1 未拦住）→ 按 T-26 预先约定 **R2（`reset()` 静止协议）+ R4（CI/本地环境对齐复现）为第十二轮强制项**，计划见主簿 7.18。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；YAML/依赖图经 PyYAML 复核。 |
| v1.48 | 2026-09-27 | **新增 `lint-fast` 快闸作业并门控 9 个下游作业（第十二轮 R12-3，方案 C）**。**改动**：`.github/workflows/ci.yml` 新增 **`lint-fast`**（checkout `fetch-depth: 1` → `setup-python` 3.12+cache → `pip install ruff mypy` → `python scripts/check_g_038_legacy_errors.py`，**命令与范围零改动**），并给 `test-backend`／`test-gui-coverage`／`e2e-coverage`／`security-scan`／`test-frontend`／`test-e2e`／`frontend-e2e`／`test-gui-unit`／`repo-compliance` 共 **9 个作业**加 `needs: [lint-fast]`（保留各自原有依赖）；`version`→`docker`／`exe` 由原 `needs` 链**传递性**门控。**预期收益**：lint 失败 → 下游**根本不启动**，失败 run 时长 **828s → ≤60s**；绿灯路径代价 ≈ **+20s**（快闸自身时长）。**未改动**：G-038 脚本、ruff/mypy 范围、`repo-compliance` 内同名步骤（保留作纵深防御）、任何测试逻辑。**受控失败实验**：在一次性分支以 `.pyi` 长行触发（ruff 检查 `.pyi`，而本地 L1 触发式漏 `.pyi` → 无需 `--no-verify`），验证「快闸快速失败 + 下游 skipped + 主线不受影响」；该 L1 缺口另登记 `docs/technical-debt.md`「六、观察项」**T-32**。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；YAML 经 PyYAML 解析复核 `needs` 依赖图（13 作业）。 |
| v1.47 | 2026-09-27 | **方案 G 首个数据点入账 + `-rs` 覆盖全部 pytest 调用（第十二轮 R12-2b）**。**补充改动**：`-rs`（跳过明细）由 `test-backend` 一处扩到**全部 5 处** pytest 调用——`tests/`（test-backend）、`tests/gui/`（test-gui-coverage，xvfb 包裹）、`tests/e2e/`（e2e-coverage）、Windows GUI E2E（`tests/gui/`，参数 `-m e2e`）、test-gui-unit（`tests/gui/` 与 `tests/test_regression_architecture.py`）；复核脚本列出 **5/5 均含 `-rs`**。**G 首个数据点（R12-2 推送后实测）**：R12-2 的 run `36309693229`（组 `ci-cd-refs/heads/main`）**作业启动延迟中位 +2.0s**（2.0~4.0，n=7）；**同时间窗对照**旧组 run `36309485009`（R12-1，组 `ci-cd`）**中位 +198s**（197~257）→ 按 ref 分组已把新 run 与旧组 backlog 解耦（基线：未被挡 +3s／被挡中位 ≈300s／被挡比例 33%）。**T-28 ✅ CLOSED**（CI 实证：`test-backend` 日志输出 44 条 `SKIPPED [n] path:line: reason`，此前仅汇总行；用户裁定 1 行修复与 T-30 同批）→ 由「六、观察项」移入「一、已清理」。**路线确认**：R12-3＝方案 C（lint-fast + `needs` 门控）；D/E（缩短关键路径）挂后。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；YAML 经 PyYAML 解析（concurrency＝`ci-cd-${{ github.ref }}`／`True`）。 |
| v1.46 | 2026-09-27 | **CI 并发模型改为按 ref 单组 + 取消旧 run（第十二轮 R12-2，方案 G）＋ pytest 加 `-rs`（T-28）**。**改动**：`.github/workflows/ci.yml` 顶层 `concurrency` 由 `group: ci-cd` + `cancel-in-progress: false` 改为 **`group: ci-cd-${{ github.ref }}` + `cancel-in-progress: true`**（检查逻辑零变更）；`test-backend` 的 `Run backend tests` 步骤 pytest 命令加 **`-rs`**（跳过明细进日志，供 `tests/skip_census.py` 解析）。**依据（R12-1 归因，78 run）**：全局单组使 **26/78 = 33%** 的 run 被前一个 run 挡住（等待中位 ≈300s、最长 1340s），而 run 中位时长 828s（关键路径 `test-gui-unit` 467s）→ 连续推送必然互撞。**新模型**：① 同 ref 内新推送取消被取代的旧 run（排队≈0，代价＝旧 run 无完整结论，其提交由下一次 run 覆盖验证）；② 分支/PR 推送改用独立组，不再占用 main 槽位。**观察口径**：作业启动延迟（`job.started_at − run.run_started_at`）；基线＝未排队 +3s / 被挡中位 ≈300s，目标＝连续 3 次 run 中位 ≤10s，据此决定是否进 R12-3（方案 C）或 D/E。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；YAML 经 PyYAML 解析复核。 |
| v1.45 | 2026-09-27 | **第十二轮候选池立项 + T-30 排队归因（R12-1，纯只读分析，CI 零改动）**。**候选池**：用户批准 P0~P6 优先级（P0 T-30 CI 排队瓶颈／P1 T-29 8 处永久 skip／P2 T-28 CI pytest 缺 `-rs`／P3 T-27 新增文件检查盲区／P4 #32 中文状态值分阶段偿还／P5 #31 ConfigManager 交错写／P6 #34 竞态 R2+R4），登记于 `docs/technical-debt.md` 新增「〇 · 0.2 第十二轮候选池」。**T-30 归因（78 run 全量 + 10 run 关键路径）**：① **自串行**为主因——本仓库 `concurrency: group: ci-cd` + `cancel-in-progress: false` 使 **26/78 = 33%** 的 run 被前一个 run 挡住，等待 1~1340s（被挡中位 ≈300s）；② **runner 分配不是瓶颈**（未被挡时作业启动 +3s）；③ **放大因子是一次 run 太长**——run 中位 **828s**，关键路径 `test-gui-unit` **467s** → `version` 8s → `docker`/`exe` ≈176s；④ 「bump 提交产生额外 run」**证伪**（`GITHUB_TOKEN` 推送不触发 workflow，78 run 中 bump 类型 0 个）→ 新观察项 **T-31**。**方案对比 A~F 与推荐路线**（R12-2 先落“按 ref 单组 + cancel-in-progress”再观察）见主簿 7.15；本轮**未改任何 CI 配置**。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.44 | 2026-09-27 | **T-24 L3 落地：CI lint 步骤前移（第十一轮 R11-5，CI 效率优化条目）**。**改动**：`.github/workflows/ci.yml` 的 `repo-compliance` 作业中，`G-038 — 历史遗留错误清零（Ruff+Mypy+裸noqa）`**由末位前移到最前端**（紧跟 checkout）——检查逻辑、命令、范围一字未改，纯步骤顺序调整（PyYAML 解析复核顺序：checkout → G-038 → compliance → G-026/029 → Docs sync → Capabilities → G-030/032/033/037 → G-015）。**数据（11 次 run 实测）**：该步骤原在作业内 **+13s** 完成（其前面 10 个步骤合计仅 ~3s），前移后 ≈ **+12s** → 顺序收益 ≈ **1s**；对照组 `test-backend` 的 Ruff 步骤作业内 **+30~34s**（前置 `Install dependencies` 独占 23~29s）。**结论更正**：真正主导红灯暴露时间的是 **runner 排队**（11 次 run 作业启动相对 run 开始＝中位 **154s**、最长 **471s**，源于 `concurrency: group: ci-cd` + `cancel-in-progress: false` 使连续推送串行）；三次 E501 事故 run 的 lint 红灯本就在作业内 **+12~14s** 报出，“等 3 分钟”是排队而非步骤顺序。故 L3 的实质收益＝让 lint 成为作业内**首个**信号；真正的杠杆（并发组按 ref 拆分／下游重作业 `needs` 门控）登记 `docs/technical-debt.md`「六、观察项」**T-30**，挂第十二轮。**同批入账**：**T-20 ✅ CLOSED**（用户裁定方案 A：R11-4 实测证伪原假设 + 交付 fixture 基线/普查工具，0/43 需治理）→ 按本节纪律由「六」移入「一、已清理」；其剩余可治理项拆为 **T-29**（8 处永久 `@pytest.mark.skip`，可偿还候选、预估 ≤2 commit，挂第十二轮）；T-28 维持挂窗。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；推送后 `repo-compliance` 作业首个实质步骤即 G-038。 |
| v1.43 | 2026-09-27 | **T-20 口径更正 + fixture 基线（第十一轮 R11-4，纯新增测试资产）**。**实测三口径**：静态 `self.skipTest` **60 处 / 10 文件**（其中 43 处 `Fixture not found` 守卫）；本地运行期（`pytest tests/ -q -rs --ignore=tests/gui/`）**4290 passed / 14 skipped**（含 R11-4 新增 10 例）；CI 运行期（run `36306309371` 的 `test-backend`）**3997 passed / 44 skipped**。**更正**：43 个 fixture 守卫依赖的 15 个 fixture 文件**全部已入库**（`tests/fixtures/`）→ 运行期**一次也不触发**，「因缺 fixture 而跳过」= **0 处**；T-20 原「60 处会让跳过数长期偏高」是把**静态调用点**当成运行期跳过数（口径误用）。**本批只新增测试资产、不改既有测试逻辑、不删除/替换任何 skip**：`tests/fixture_baseline.py`（fixture 基线登记 15 项 + `uncovered_guards()` 守卫覆盖率判定）、`tests/skip_census.py`（运行期／静态双口径普查，按 fixture／random／platform／network／dependency／other 分类，`--json` 可机读）、配套受控测试 10 例（`tests/test_fixture_baseline.py` 5 + `tests/test_skip_census.py` 5）。**剩余可治理候选**：8 处 `@pytest.mark.skip`（`test_query_subsystem_snapshot.py` ×4 + tests/unit/query/engine/test_batch_dispatch.py ×4，依赖真实 HTTP／ThreadPoolExecutor／daemon 线程）→ 挂第十二轮；新登记 `docs/technical-debt.md`「六、观察项」**T-28**（CI pytest 未开 `-rs`，跳过明细无法从 CI 日志获得）。**验证**：新测试 10 passed；`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.42 | 2026-09-27 | **T-25 补丁之二（第十一轮 R11-3b）：遗漏补修 + 浅克隆根因**。**① 自曝遗漏**：R11-3 首次提交（`30de04e4`）因编辑工具在 CRLF 文件上锚点失配，**`.github/workflows/ci.yml` 的 YAML 修改未落盘**（重做时的补丁脚本只覆盖了两个 .py）；CI 日志自证——run `36306033918` 的步骤环境仍为 `DOCS_SYNC_RANGE: 409a5be1…92..`（右端为空）。**② 第二层根因**：回退候选 `origin/main...HEAD` 在推送 main 时因 `origin/main == HEAD` 恒空。**③ 第三层根因（本轮新查明）**：同一作业更早的 `.github/scripts/check-repo-compliance.sh` 执行 `git fetch origin main --depth=1`，**在 tip 建立浅边界**（`.git/shallow`）→ `HEAD~1` 不可用（实测 `fatal: Needed a single revision`）、`git log -n2` 只剩 1 条 → 兜底范围 `HEAD~1..HEAD` 亦失效。**修复**：`.github/workflows/ci.yml` 右端改 `${{ github.sha }}`；`check-repo-compliance.sh` 去掉 `--depth=1`（不再截断历史，行为等价——checkout 本已 `fetch-depth: 0`）；scripts/check_docs_sync.py（R16 改名为 check_module_doc_mappings.py） 与 `scripts/docs_sync_check.py` 新增 `_is_shallow_clone()`，浅克隆下必须声明“历史被截断”而非谎称“该范围无变更”。**验证（本地按 actions/checkout 流程端到端复刻浅克隆）**：右端为空 → 输出带浅克隆提示；**显式 `409a5be1..30de04e4` → 真实评估 8 个文件**（证明修复在浅克隆下有效）；受控测试 **23 passed**。**连带发现**：`check-repo-compliance.sh` 的“新增文件”检查在推送 main 时 `origin/<base>..HEAD` 恒空（白名单/黑名单从未生效）→ 登记 `docs/technical-debt.md`「六、观察项」**T-27**，挂第十二轮。**盲区谱系**：① G-040 受控测试不在本地门禁路径；② ruff/mypy 不在 `--fast`；③ `tests/` 受控测试路径缺口；④ 脚本名形近（T-25）；⑤ 环境变量取值陷阱（T-25）；⑥（同族，待修）范围恒空的新增文件检查（T-27）。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.41 | 2026-09-27 | **T-25 补丁：CI 范围取值陷阱（第十一轮 R11-3，第五个 CI 盲区实证）**。**事故**：`Docs sync check` 步骤的环境变量写成 `DOCS_SYNC_RANGE: ${{ github.event.before }}..${{ github.event.sha }}`，而 **push 事件载荷没有 `event.sha`**（正确为通用上下文 `github.sha`，push 时即本次推送 tip；push 专有字段是 `github.event.after`）→ 右端展开为空 → 该候选被脚本判为非法 → 回退 `origin/main...HEAD`；**推送到 main 时 `origin/main` 与 `HEAD` 指向同一提交、diff 恒空** → 步骤仍以 `PASS: 无变更文件` 空转，即 T-25 此前属“接线对了但范围算错”的半修。**实证**：GitHub 在步骤日志中直接打印该变量——run `36304263963`（`b2a8717c`）为 `DOCS_SYNC_RANGE: 27a39d6102c4d076a05f960100668acc08ef9c93..`（左端正确、右端为空）；本地以同形态复现出与 CI 逐字相同的 `变更来源: origin/main...HEAD（BASE_BRANCH=main）｜模式: 告警期` + `PASS: 无变更文件`。**修复**：① `.github/workflows/ci.yml` 右端改 `${{ github.sha }}`；② scripts/check_docs_sync.py（R16 改名为 check_module_doc_mappings.py） 与 `scripts/docs_sync_check.py` 的回退链新增“**候选必须确实含变更文件**”校验（**严格模式生效**，非严格模式保持旧行为以免本地误抓历史提交触发自动改文档）——空 diff 的候选继续回退到 `HEAD~1..HEAD`，全部为空时以“该范围无变更”显式说明收场，绝不静默通过；`--range` 硬指定不受该过滤影响。**受控验证**：右端为空 → 两脚本均回退 `HEAD~1..HEAD` 并输出真实判定；`--range 27a39d61..b2a8717c` → 正确报出 `docs/development.md` 未同步（工作流变更规则）且 EXIT=0（告警期）；`--strict-block` 语义未变。**反证**：新增 11 例受控测试（tests/test_check_docs_sync.py（R16 同名改名） 6 例 + `tests/test_docs_sync_check.py` 5 例），对修复前脚本 **6 failed**、修复后 **19 passed**。**盲区谱系（五个实证）**：① G-040 受控测试不在本地门禁路径；② ruff/mypy 不在 `--fast`（T-24）；③ `tests/` 受控测试路径缺口；④ 脚本名形近 → 接线错（T-25）；⑤ **本条的“环境变量取值陷阱 → 范围恒空 → 假绿”**。**连带**：T-16 观察计时器再次归零（自 R11-3 起重新计时）；`docs/governance/README.md` 索引版本 v1.41；能力矩阵按 AGENTS §七 重生成。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0。 |
| v1.40 | 2026-09-27 | **三债终局裁定（第十一轮 R11-2，纯文档；门禁逻辑零变更）**：#31／#32／#34 的**裁定书**逐条写入 `docs/technical-debt.md`「二、剩余台账」对应行（四要素：现状量化／偿还方案+成本／转已接受的代价／终局结论），判决＝**#31 [挂窗第十二轮]**、**#32 [挂窗第十二轮起分阶段偿还]**（附四阶段路线图 A~D，合计 7~12 commit、跨 ≥3 轮）、**#34 [转已接受+代价]**（保留 R1；哨兵＝复发 ≥1 次即当轮做 R2+R4）。**本轮只出裁定书、不做全量偿还**（用户指定），未改 `scripts/` 与 `.github/workflows/` 任何内容，故无门禁行为变化；本行仅登记**裁定过程**以留痕：① **取数方式**——#34 走 GitHub Actions API（`/actions/runs` 全量 73 run + 逐 run `/jobs`）、#31 走运行时打点 + pytest 插件探针、#32 走 AST + `tokenize` 口径，全部记入主簿「七、操作记录 **7.10**」；② **数据更正两处**——#32 容器定义点由“7 处”更正为 **9 处／5 个名字**（原探针未解包 `frozenset(...)`，漏计 EXPIRED_STATUSES／_EXCLUDED_FROM_OVERRIDE），#31 单位成本本轮复测 **4.28／4.27／4.28 ms**（每次恰 1.00 次构造 + 1.00 次 save）；③ **口径与观察项联动**——「〇 · 0.1 轮次口径」的当前轮次更新为**第十一轮（债务终局裁定轮）**，「六、观察项」新增 **T-26**（#34 复发哨兵：R1 后 14 run／`test-gui-unit` 14-14 success，基率 ≈1／40 下零复发概率 ≈70%，故不足以证明根除）。**G-031 联动**：本节仅记录裁定过程，**门禁规则与同步映射零变化**；`docs/governance/README.md` 索引版本同步 v1.40、能力矩阵按 AGENTS §七 重生成。**验证**：`check_all.sh --fast --guards --local` 与 `--deep` 均 EXIT=0；G-032 告警保持 13（无新增）；G-030 PASS。 |
| v1.39 | 2026-09-27 | **T-25：CI docs-sync 步骤"形近脚本接线事故"（第十一轮 R11-1）——第四个 CI 盲区实证**。**事故**：第十轮把 `ci.yml` 的 `Docs sync check` 步骤写成 `python scripts/check_docs_sync.py --strict`，而 `--range`/`--strict` 的实现全在 **`scripts/docs_sync_check.py`**（两脚本仅差 `check_` 前缀）→ ① CI **从未执行过严格模式**；② 被实际执行的 check_docs_sync.py 当时只做 `git diff --name-only origin/<base>..HEAD`——**推送到 main 时 `origin/main` 与 `HEAD` 相同、浅克隆下甚至取不到** → 恒 `[docs-compliance] PASS: 无变更文件`、恒 `exit 0`。**证据**：6/6 run 该步骤 `success` 且日志仅一行 `[docs-compliance] PASS: 无变更文件`（run `36301687032` 第 223 行）；`git grep docs-compliance` 只命中 check_docs_sync.py。**后果**：T-16 的 6 次「告警期观察」**全部无效**（观察对象为空转脚本）→ 观察计时**归零重置**，自 R11-1 起重新计时。**修复**：① `ci.yml` 该步骤**依次跑两个脚本**（`set -e`）：`docs_sync_check.py --strict` + `check_docs_sync.py --strict`（后者 5 条映射**比 G-031 更宽**，含 `pilotstd/query/`、`pilotstd/ui/`，不可删）；② check_docs_sync.py 补齐**范围回退链**（`--range` → `DOCS_SYNC_RANGE` → `--base`/`BASE_BRANCH`（`origin/<base>...HEAD`）→ `origin/main...HEAD` → `HEAD~1..HEAD`；三点范围与全 0 SHA 正确处理）与**告警期语义**——未同步时打印 `[docs-compliance] WARN(告警期) … **未阻断**（exit 0）`（**绝不静默 PASS**），`--strict-block` 才 `exit 1`，不带标志保持历史行为（`exit 1`）；③ 修其自身缺陷：Windows GBK 控制台打印 `❌` 抛 `UnicodeEncodeError` → **假性 exit 1**（本该 exit 0 的告警期），已补 `sys.stdout.reconfigure(encoding="utf-8")`。**受控验证**：`--range a7225689^..a7225689`（历史提交：改 `pilotstd/ui/` 未同步 `ui.md`）→ 告警期 WARN + **EXIT=0**；`--strict-block` **EXIT=1**；无标志 **EXIT=1**；干净范围 PASS + EXIT=0。**盲区谱系（四个实证）**：① G-040 受控测试不在本地门禁路径；② ruff/mypy 不在 `--fast`（T-24）；③ `tests/` 受控测试路径缺口；④ **本条的"脚本名形近 → 接线错、步骤空转"**。 |
| v1.38 | 2026-09-27 | **T-24 裁定入账 + L1/L2 落地（`.py` 变更的快速 lint）**：**用户裁定**——`.py` 变更的强制本地门禁目标不变（`--deep` 的 ruff/mypy/G-038），但须解决耗时，故**分层落地**。**根因回指**：ruff/mypy 只在 `--deep` 与 CI 执行、不在 `--fast`（pre-commit 口径），且各机 PATH 不保证存在 → 归档件 4 行 E501 未被本地拦住，CI 连红三次（`36300484047`/`36301031251`/`36301267833`）并连带 skipped 4 个 job。**L1 ✅ 已落地（即时生效）**：`check_all.sh --fast` 新增 `run_lint_fast()`——**暂存变更含 `scripts/` 或 `*.py`** 时自动增跑 `ruff check pilotstd/ docker/ tests/ scripts/` 与 `mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports`（**与 G-038 完全同口径**，实测 <5s）；工具缺失时**降级 WARN 不阻断**（沿"各机 PATH 不一致"的既有理由）。**L2 ✅ 已落地**：新增 `--with-lint` 标志显式强制增跑（不依赖暂存区，供自查）。**L3 ⏳ 挂第十一轮**：评估把 G-038 的 ruff/mypy 提前到 CI `repo-compliance` job 最前端（`test-backend` 之前），让红灯 1 分钟内暴露；需单独 PR（属 CI job 结构变更）。**受控反证**：向 `scripts/` 注入一条 150 字符行并暂存 → `--fast` 输出 `E501 Line too long (150 > 120)` 且 `❌ [FAIL] L1 ruff check`、EXIT=1（即 L1 能复现并拦住本次事故根因）。**自证（用户要求）**：改完钩子口径后跑 `check_all.sh --deep` → EXIT=0（Ruff/Mypy/Vulture/G-038/Schema 全 PASS），钩子自身通过 ruff/mypy。 |
| v1.37 | 2026-09-27 | **第十轮 CI 事故修复（E501 / G-038）**：`scripts/archive/update_docs.archived.py`（T-15 归档件）头部"各函数替代方案"原写成 **Markdown 表格**，其中 4 行超过 ruff `line-length=120`（实测 362 / 256 / 201 / 185 字符）→ CI 的 **`test-backend`「Ruff check (blocking) — G-038」** 与 **`repo-compliance`「G-038 历史遗留错误清零」** 双双失败，并连带 skipped `docker`/`exe`/`version`/`test-gui-coverage`（run `36300484047` / sha `e94f8ddb`；run `36301031251` / sha `73a35ed5` 同因）。**修复**：该表格改为**按 ≤120 列宽折行的清单**（内容零删减，仅排版变化）。**验证（CI 同口径本地复跑）**：`python -m ruff check pilotstd/ docker/ tests/ scripts/` → All checks passed；`python scripts/check_g_038_legacy_errors.py` → ✅ Ruff/Mypy 零错误；`check_all.sh --fast --guards --local` 与 **`--deep`**（含 Ruff/Mypy/Vulture/G-038/Schema 一致性）均 EXIT=0。**流程补记（同类缺口第二实例）**：ruff/mypy 只在 `--deep` 与 CI 中执行、不在 pre-commit 的 `--fast` 口径内——本轮 T-16 观察项已记录"CI 独有检查不在本地门禁路径"这一类缺口，本次为其**实证第二例**，故改脚本类提交应增跑 `check_all.sh --deep`。 |
| v1.36 | 2026-09-27 | **T-22 章节编号收敛 + 本轮收尾入账（第十轮第五批，纯文档）**：① **技术债主簿编号收敛**——「六-B、观察项」→ **「六、观察项」**、「八、操作记录」→ **「七、操作记录」**（含其 `8.x` → `7.x` 八个子节），消除"六-B → 八"空档；**全库引用同步**：本文件 v1.31/v1.33 行（原"刻意保留不改名"的说明改注"已在 v1.36 收敛"）、归档存根 `docs/architecture/technical-debt-registry.archived.md` 的内容去向表、`docs/ci-lessons.md:217`；所有历史提及一律加「编号收敛前为…」限定（残留检查：`git grep 六-B` 仅剩 **4 处**、`git grep 八、操作记录` 仅剩 **2 处**，**全部为带限定的历史叙述**）。② **本轮收尾入账（主簿）**：已清理补登 **T-14**（删死脚本 check_docs_sync.sh）/ **T-15**（归档 update_docs.py → `update_docs.archived.py`）/ **T-17**（G-032/G-033 排除 `*.archived.*`）/ **T-19**（删两个空章节）——按用户裁定用「根因 + 处置 + 验证 commit」三要素，不填窗口与代价（注：两个删除/归档前的路径此处不加反引号，以免触发 G-032 交叉引用告警）；观察项新增 **T-16**（`docs_sync_check.py` 严格模式**告警期**：切换阻断条件 = 连续 3~5 次提交误报为 0，切换方式 = `ci.yml` 中 `--strict` → `--strict-block`）/ **T-20**（`tests/` 运行期 `self.skipTest` 60 处 → 挂第十一轮）/ **T-21**（本地 `vitest` 偶发汇总全绿但 exit=1 → 挂起观察，复发时保存完整日志）。③ 连带 `docs/governance/README.md` 索引版本与能力矩阵重生成。**验证**：`check_all.sh --fast --guards --local` EXIT=0；G-032 保持 **13 warning 无新增**；G-031 两条映射 OK。 |
| v1.35 | 2026-09-27 | **T-15 归档 update_docs.py + T-17 归档件排除（第十轮）**。① **T-15**：scripts/update_docs.py（**归档前路径，不加反引号以免 G-032 交叉引用告警**）→ **`git mv` 为 `scripts/archive/update_docs.archived.py`**（**停止维护**，头部注释列出五个函数各自的现行承担者与历史取回方式）。依据：**全库 0 调用点**（`git grep update_docs` 排除自身打印后仅剩文档叙述；不在 `.husky/pre-commit`、`check_all.sh` 任何模式、CI 任何步骤）；五个功能已被取代——测试数同步 → `scripts/generate_status_metrics.py`（写 STATUS.md AUTO-METRICS 区块）+ G-032 维度4；聚合器描述 → `pilotstd/core/notification/aggregate_buffer.py` 常量 + `docs/architecture/modules/core.md`（G-031）；技术债条目 → **T-02 已惰性化**（旧簿归档、主簿人工维护）；模块清单 → 目标文档自身 2026-08-19 即 ARCHIVED，现由 `docs/architecture/modules/*` + G-030/G-031/G-037 承担；自动 `git add` → 废弃。连带更正两处过时指针（`docs/DOCUMENTATION_MAP.md`、`docs/archive/specs/模块与功能清单.md` 头部"生成脚本仍引用"）。② **T-17（预防性加固）**：`check_g_032_doc_health.py` 与 `check_g_033_adr_integrity.py` 新增统一的 `is_archived()`（文件名含 `.archived.` 即归档件）——G-032 的**维度2 人工层新鲜度**与**维度3 交叉引用**跳过归档件（归档件 mtime 必然落后、内部链接可能指向历史路径，检查只产生无行动价值的噪音）；G-033 的**架构变更文件**列表排除归档件。**受控反证**：`is_architecture_change("docs/architecture/technical-debt-registry.archived.md")=True` 而 `is_archived(...)=True` → 计入=False；对照 `docs/architecture/modules/core.md` 与 `scripts/check_g_032_doc_health.py` 均仍计入=True（**未过度排除**）。**验证**：`check_all.sh --fast --guards --local` EXIT=0；G-032 告警 **13 个（无新增）**；G-033 实跑"无架构变更，跳过检查"、EXIT=0；`python -c ast.parse` 三个改动脚本语法 OK。 |
| v1.34 | 2026-09-27 | **T-16：docs_sync_check 严格模式告警期（第十轮）**。**深挖结论（原判断需加强）**：该脚本此前**不仅 CI 空转，而且 8 条触发规则全部是死代码**——`_match_trigger_rules` 用字典字面量做 arity 分派（`{3: fn(a,b,c), 2: fn(a,b), 1: fn(a)}.get(n)`），Python **先求值三个调用**，参数个数不符者抛 TypeError 被 `except` 吞掉（对照实验：旧写法 8/8 规则 TypeError；新写法 2 条规则正常触发）；叠加 ① 只读 `git diff --cached`（CI 全新检出恒空 → `无暂存区变更，跳过`）、② `main()` 所有路径 `return 0`（永不阻断）、③ 设计动作是调用 `claude` CLI 自动改文档（`AUTO_FIX_DOCS` 默认 true）。**本次改动**：① **修复 arity 分派**（按 arity 只调一次，不再吞异常）；② **变更来源回退链**：`--range A..B` → 环境变量 `DOCS_SYNC_RANGE` → `--base`/`BASE_BRANCH`（`origin/<ref>...HEAD`）→ 暂存区（本地默认，保持旧行为）→ `origin/main...HEAD` → `HEAD~1..HEAD`；三点范围与全 0 SHA（新分支）均正确判定为无效并回退；③ **严格模式**：`--strict` 只判定、**不改文档**（强制 `auto_fix=False`，满足 CI 离线前提），对 `in_repo=True` 目标未同批更新时逐条列出并 **仍 exit 0（告警期）**；`--strict-block` 才 exit 1；④ **CI 接线**：`ci.yml` 的 `Docs sync check` 步骤改为 `--strict` + `AUTO_FIX_DOCS=false` + `DOCS_SYNC_RANGE=${{ github.event.before }}..${{ github.event.sha }}`（PR 场景回退 `BASE_BRANCH`）。**告警期→阻断期**：观察若干次提交误报为 0 后，把该步骤的 `--strict` 改为 `--strict-block`（一行）即可开启阻断。**验证**：`--strict --range 5b859064..71e70054` 正确报出 `CHANGELOG.md`（feat: 规则、in_repo）而 exit 0；同范围 `--strict-block` **exit 1**；无参数默认回退 `origin/main...HEAD` 且"无变更，跳过" exit 0；新增受控测试 `tests/test_docs_sync_check.py`（**8 例**：arity 分派回归守卫 / 源码+feat 规则触发 / in_repo 标记 / 已同批更新则跳过 / 参数解析 / 二点三点范围切分 / 非法范围拒绝 / `--help`），修复前该文件必失败。 |
| v1.33 | 2026-09-27 | **P1 清理（第十轮，T-19 + T-14）**：① **删除死脚本 scripts/check_docs_sync.sh**（归档前路径，**不加反引号以免 G-032 交叉引用告警**）——该脚本自述"渐进式部署，仅提醒不阻断"、**全库 0 调用点**（`git grep check_docs_sync` 排除自身后无命中；未被 `check_all.sh` 任何模式与 CI 任何步骤调用），其"源路径 → 文档"提醒映射功能已由 CI 侧的 check_docs_sync.py 覆盖；本文件 v1.31 行内对它的引用同步去除反引号（原文保留说明其历史作用）。② **技术债文档删除两个空章节**「六、待决策」「七、清理项」（**旧编号**，两节已删除；唯一内容已于同轮移入「五 · 归档并入」与「一、已清理」），**「六-B、观察项」标签当批刻意保留不改名**（被本文件 v1.31 行、归档存根与主簿共 11 处历史引用）；该标签已在 **v1.36（T-22）** 统一收敛为「六、观察项」。**验证**：`check_all.sh --fast --guards --local` EXIT=0；G-032 告警数不变（13，无新增）；git grep 该脚本名全库 0 命中（仅本行以非反引号形式叙述其删除）。 |
| v1.32 | 2026-09-27 | **G-030 候选路径去幽灵（第十轮·架构优化与债务清算轮，T-13）**：`scripts/check_g_030_tech_debt.py` 的 `DEBT_REGISTER_PATHS` **删除** docs/governance/tech-debt-register.md（归档前候选路径，**此处不加反引号以免触发 G-032 交叉引用告警**）——该路径经 git log --all 核实**从未在仓库中存在过**（注释"存在任一即可"使门禁未因此失败，属脚本卫生缺陷）；候选现为**唯一一份** `docs/technical-debt.md`（SSOT，同轮确立）。脚本 docstring 同步改写（记录删除原因与核查方式）。**验证**：`python scripts/check_g_030_tech_debt.py` 仍 PASS（"未检测到新增技术债标记"），失败分支的提示文案随候选列表自动收敛为单一登记簿；`git grep tech-debt-register` 全库仅剩「文档说明性提及」2 处（本行与主簿变更记录），无功能性引用。**同批联动**：`docs/governance/README.md` 索引版本 v1.30 → v1.32、`docs/governance/capabilities_registry.md` 重生成（AGENTS §七）、`docs/technical-debt.md` 登记 T-12 的三条（AppLayout 兜底删除 / Tech-Debt #8 编号悬空补登 / 2 类代码 TODO 观察项），并同步 `web/src/components/AppLayout.vue`（删兜底 + 过期 TODO）与 `AppLayout.test.ts`（fixture 补 meta）。 |
| v1.31 | 2026-09-27 | **技术债数据源唯一化（第十轮·架构优化与债务清算轮，T-01/T-02）**：旧登记簿 docs/architecture/technical-debt-registry.md（归档前路径，**不再以反引号引用以免 G-032 交叉引用告警**）**废止并 `git mv` 归档**为 `docs/architecture/technical-debt-registry.archived.md`（归档存根仅保留归档原因 + 内容去向表 + `git show ba9af616:…` 历史取回方式），技术债**唯一数据源＝`docs/technical-debt.md`**。① **归档判定依据（实测）**：旧簿「六、G-010 警告基线（Backlog，9 文件）」与实测不符——`check_g_010_code_size.py` 现为**警告档 3 个 / 阻断档 0 个**（旧簿列的 6 个 >450 文件已被第八轮拆分）；且旧簿与主簿各自一套编号、需手工互指（原文"本登记簿编号 #21 = docs/technical-debt.md 第二节 #15"）。② **内容按"有价值即并入、过期即废弃"逐节处理**：13 条已跳过测试明细 → 主簿「四」；#6 JWT_SECRET、#7 内存会话存储 → 主簿「五」#6/#7；#6 WebSocket 广播无用户级路由 → 主簿「五」#8；#3 `_batch.py` 溢出部分内联、#4 迁移链顺序依赖 → 主簿「六、观察项」（编号收敛前为「六-B」；标注"并入留痕、无新增行动"）；`test_migration_runs_pending` patch 路径、PyInstaller `_SafeStream` 回退 → 主簿「一」；旧簿「四、Mypy 豁免项」→ 主簿「一」并**判定作废**（其"mypy 不阻断 pre-commit / `--no-verify`"与 G-038 + P-104 冲突）；「五、处理流程图」与「四、已跳过的环境依赖（`pytest-asyncio`，实测 `tests/test_health.py` 已无 async 测试且未在任何 requirements 声明）」废弃。③ **门禁脚本联动（G-031 同步点）**：`scripts/docs_sync_check.py` 的触发规则「架构模式变化（Handler/Mixin）」目标由旧簿**改指 `docs/technical-debt.md`**（保持"Handler/Mixin 变化须同步技术债登记"的规则意图），其 `prompts` 键名同步改为 `technical-debt.md`；`scripts/update_docs.py::update_tech_debt_entries` 目标改为归档文件并注明**惰性空操作**（正则不再匹配 → 恒 False，不会复活第二数据源）。④ **轮次口径立项**：主簿新增「〇、0.1 轮次口径」——**当前＝第十轮（架构优化与债务清算轮）**，自 v0.110.0 起算至 P0/P1 清零或降级为止；#31/#32 窗口"最迟第十轮"＝**本轮到期**，#34 的"第十轮最终判断"同步适用；**后续轮次一律按季度或大版本号（如 v0.120.0）表述，禁止"第 N 轮"无锚点写法**。⑤ **全库引用清理**：`git grep technical-debt-registry` 的 21 处引用全部处理（角色/索引类 12 处改指主簿；历史快照类 4 处改指 `.archived`；脚本 3 处见③；主簿自身 2 处改为归档说明）。 || v1.30 | 2026-09-27 | **批 6 登录/注册/收藏/通用 i18n 化（16 文件 83 行）→ 存量 83 → 0（基线清零，i18n 主线收尾）**：清零 `FavoritesView` 19、`RegisterView` 10、`RouteDebugPanel` 9、`BackupView` 6、`LoginView` 5、`LogBar` 5、`TableLoadFooter` 5、`QueryHistory` 4、`StandardTable` 4、`SystemResources` 4、`useFavorite` 3、`UnifiedFilterBar` 3、`api/http` 2、`router` 2、`useQueryAdapters` 1、`LegacyRedirect` 1。① **`router.ts` 两处中文 `meta.title` 兜底删除**：`/announce/:source/:announceNo` → `titleKey: 'announce.detail.route_title'`、`/announce/:announceNo` → `titleKey: 'legacy.redirecting'`——复用既有 `titleKey` 机制（不新造），删前 `git grep meta.title` 确认消费方只有 `AppLayout`（`r.meta.titleKey ? t(...) : r.meta.title`）与 `QuickActionsCard`，且这两条路由均非 `showInSidebar`/`showInQuickActions`。② **模块级表存 key**：`FavoritesView.typeTabs` → `labelKey`、`STD_TYPE_LABEL` → **`STD_TYPE_LABEL_KEY`**（值改为 key）、`UnifiedFilterBar.types` → `labelKey`（模板 `{{ t(type.labelKey) }}`），理由同批 2/5：模块作用域只能求值一次 `t()`。③ **非组件模块走 `i18n.global.t`**（批 4 建的实例）：`api/http.ts` 断网/超时提示、`useQueryAdapters.ts` 站点列表失败、`useFavorite.ts` 收藏 toast 与「操作失败 ({code})」。④ **复用**：`login.password`（10 个新键中唯一逐字同值者，复用既有键而非另建）。⑤ **未复用（声明为后续合并候选）**：新 `announce.type_long.{gb,hb,db}`（「国家标准公告/行业标准公告/地方标准公告」）与既有 `dashboard.announce_adapter.type.{gb,hb,db}` **值完全相同**，但前者是筛选条类型名、后者是公告适配器统计域，按“不为复用而扭曲语义”新建。⑥ **C-2/B 类豁免零改动**：`api/http.ts` 的 `['未登录','认证失败','会话已过期']` 判定、`QueryHistory.vue` 的 `r.status === '现行'`、`LoginView`/`useFavorite`/`useQueryAdapters` 的 `console.warn` 行全部保持原样。**三语**：12 个新顶层命名空间 + `login` 4 键 + `announce.type_long.*` 3 键 + `announce.detail.route_title`，叶子键 **772 → 860**，`check_i18n_key_count.py` 三语对齐 PASS。**受控测试**：新增 `views/CommonI18n.test.ts`（6 例，覆盖原本无测试文件的 `RegisterView`/`RouteDebugPanel`/`TableLoadFooter`/`UnifiedFilterBar`/`LegacyRedirect` + `router.ts` 的 titleKey 三语可解析且无 `meta.title` 兜底）；6 个既有测试文件（`LoginView`/`BackupView`/`QueryHistory`/`SystemResources`/`LogBar`/`StandardTable`）补 i18n 插件（原先不带 messages 挂载，组件内 `useI18n()` 会抛 `Need to install with app.use`）+ 语言切换断言；`FavoritesView.test.ts`/`useFavorite.test.ts`/`http.test.ts` 各补 1 例切换（后两者验 `i18n.global.locale` 切换后 toast/提示语跟随）。前端 **41 文件 / 297 测试全绿**，`vue-tsc` 0 错误。**G-010 复核**：警告文件数与批前同为 **3 个、无新增**（`AppLayout` 434 / `NotificationConfig` 438 / `_migrate_v16_v49.py` 438，三者均未被本批触及）；16 文件有效行合计 +29（`useFavorite` +4，`api/http` +1，`FavoritesView`/`router` +0，其余各 +2），最大增幅 4，无文件逼近 490。**过程事故（已闭环，提交前发现）**：批量替换脚本再次触发 PowerShell 数组塌缩，`useQueryAdapters.ts`（`e`→`r`）与 `LegacyRedirect.vue`（`<`→`p`）被误改，`git diff` 复核时发现并 `git checkout --` 还原后用 edit 工具重做；全库 corruption 扫描（逐文件 `<` 计数比对 HEAD）0 命中。**观察项（本批未处理，留待技术债复核）**：本地自定义规则 `custom/no-raw-i18n-key` 对「表里存 key、渲染期 t()」这一既有模式**误报**——`HEAD` 上 `useDashboard.ts`(13)/`themes.ts`(4)/`TaskView.vue`(5)/`QuickActionsCard.vue`(6) 共 28 处已存在同类报错，本批按同模式新增 `FavoritesView`(5)/`UnifiedFilterBar`(3)；该规则**不在 `check_all.sh` 与 CI 任何 job 中执行**（`.lintstagedrc.mjs` 未被 `.husky/pre-commit` 调用，钩子只跑 `check_all.sh --fast --guards --local`），故不影响门禁与 CI 结果，是否修规则（放行对象字面量中的 `labelKey`/`titleKey`）留待决策。 || v1.29 | 2026-09-27 | **批 5 仪表板/布局 i18n 化（15 文件 93 行）→ 存量 176 → 83**：清零 `AppLayout` 7、`AppHeader` 4、`AppSidebar` 2、`useDashboard` 9、9 个 widget（11/9/9/9/8/7/5/6/4）+ `PlaceholderWidget` 2 + `StatsCard` 1。① **模块级表改 `labelKey`**：`useDashboard.ts` 的 `CARD_REGISTRY` 由 `label`/`zhName` 改为 **`labelKey`/`titleKey`**（存 key、渲染期翻译），三处消费方同批跟随——`AppLayout` 悬浮菜单 `t(card.labelKey)`、`HomeView` 改传 `:title-key`、`AdapterStatusQueryCard` 的 prop 由 `zhName` 改 `titleKey` 并 `t(props.titleKey || 'dashboard.card.queryAdapterTitle')`。② **`QuickActionsCard` 的两套来源统一**：路由 meta 派生项原本在 computed 里就地 `t()` 出 `label`，静态兜底项则写死中文——现统一为 `labelKey`（路由项取 `meta.titleKey`，静态项取常量 key），模板 `a.labelKey ? t(a.labelKey) : a.label`；顺带 −5 有效行。③ **复用**：`common.no_data`（2 处「暂无数据」逐字一致）、`nav.task/organize/pending/announce`（快捷操作 4 个导航目的地名与侧边栏同源，属同一导航目标，长时一致优于另建）；`dashboard.common.normal` 一处收口 3 个「正常」。④ **未复用**：`home.current/expired/pending/upcoming` **已复用**（标准库构成图例与首页统计同语义同值）；`dashboard.common.loading`（'加载中...' 带省略号，与 `common.loading` '加载中' 不一致）新建。**G-010 复核**：警告文件数与批前同为 **3 个、无新增**；`AppLayout.vue` 434 → **434（+0，改动行中性）**，距 490 仍有 56 行余量；`QuickActionsCard` 149 → 144（−5），其余 +2（i18n import + 解构）。**过程事故（已闭环）**：批量替换脚本一处 PowerShell 数组塌缩导致 `StatsCard.vue` 内 `<` 被误替换为 `s`，**提交前**发现并 `git checkout --` 还原后改用 edit 工具重做，全库 `sspan` 残留为 0。受控测试：新增 `views/DashboardI18n.test.ts`（13 例，覆盖原本无测试文件的 12 个组件；含 `StatsCard` 的「不出现 key 回显」断言）+ `AppLayout` 补 1 例切换；前端 40 文件 / 282 测试全绿。 |
| v1.28 | 2026-09-27 | **批 4 公告/标准状态 i18n 化（4 文件 72 行）→ 存量 248 → 176**：清零 `StandardsStatusView` 24、`AnnounceDetail` 20、`composables/useAnnounceDetail` 18、`AnnounceView` 10。① **非组件模块首次落地**：**新建 `web/src/i18n.ts`** 把全局 i18n 实例从 `main.ts` 抽出（`main.ts` 有效行 123 → 107，`app.use(i18n)` 与 locale watch 不变），composable 内用 `i18n.global.t` 读 **toast** 文案（一次性、无需响应式）；而**模板渲染用的状态标签改为返回 key**（`parseStatusLabel` → `parseStatusLabelKey`、`parseButtonLabel` → `parseButtonLabelKey`、`statusLabel` → `statusLabelKey`），由组件 `t()` 翻译——因为 `i18n.global` 在单测里是**另一个实例**（各测试自建 createI18n），返回 key 才能既响应式又可测。② **`announce.type.*` 判定为不可复用**：现有值是「国家公告/行业公告/地方公告/其他公告」（`RecentAnnounceCard` 用），而本批需要的是页面/字段/列名（「公告」「标准清单」「发布日期」…）与统计缩写「国标/行标/地标」——文案不一致，新建 `announce.view.*` / `announce.detail.*`。③ **C-2**（决策 2：只豁免）：`StandardsStatusView` 筛选项的 3 个 `value`（`'现行'`/`'已废止'`/`'未知'`）是**提交给后端的查询参数**，只有 `label` 走 i18n，value 加 `i18n-allow`；`statusSeverity()` 的 3 行既有豁免未动。④ **循环变量遮蔽 `t` 复查**：4 文件均无。**G-010 复核**：警告文件数与批前同为 **3 个、无新增**；4 文件有效行各 +2（`useAnnounceDetail` +10：`t` 包装 + key 映射注释）。受控测试：新增 `views/AnnounceStandardsI18n.test.ts`（3 例：StandardsStatusView 切换 + AnnounceDetail 字段标签切换 + composable 的 labelKey 经 `t()` 翻译无 key 回显；`useIncrementalScroll` 与 `useAnnounceDetail` 按需 mock）+ `AnnounceView` 补 1 例切换；**动态拼接 key 自检**：`parse_status.*` / `btn_*` / `record_status.*` 共 12 个 key 三语齐全（静态探针 + 专用探针双查）；前端 39 文件 / 268 测试全绿。 |
| v1.27 | 2026-09-27 | **批 3 任务/下载/整理 i18n 化（8 文件 140 行）+ `settings.tasks` 键迁移 → 存量 388 → 248**：① **键迁移**（独立 commit）：`settings.tasks.save/saved` → 批 2 已建的通用键 `settings.save_config` / `settings.saved`，删除 tasks 域重复（`SettingsTabSchedule.vue` 2 处调用点；`git grep settings\.tasks\.save` 零残留），叶子键 471 → 469。② **8 文件清零**：`TaskView` 42、`TaskManager` 35、`DownloadImport` 15、`OrganizeView` 14、`PendingView` 11、`QualityView` 10、`SchedulerStatus` 9、`DownloadQueue` 4。**模块级字面量**：`TaskView` 的步骤表 `StepState.label` → **`labelKey`**（模板 `step.labelKey ? t(step.labelKey) : step.label` 回退，兼容 localStorage 里**旧版运行记录**只有 `label` 的情形，避免老数据取不到 key）；`TaskManager` 的状态/步骤映射改 `t()` + `computed`（`statusOptions`）。**复用既有 key（实测确认）**：`pending.importResult/importEmpty/importFailed` 与 `PendingView` 三行文案**逐字一致**，直接复用（这 3 个 key 此前三语已定义但**全库无引用**，本批首次落地）；`task.step.*` 被 `TaskView` 与 `TaskManager` 共用。**未复用**：`download.status.*`（值为「已入队/下载中/归档中/已归档…」，与本批的步骤/任务状态语义不同）、`download.import*`/`normalize.load*`（文案分别是「已导入 {n} 条可下载标准」「已加载 {n} 条查询结果」，8 文件中无此文案）、`action.scan_index`（「扫描索引」未出现）——均按"不为复用而扭曲语义"新建。**循环变量遮蔽 `t` 复查**：8 文件均无 `v-for="t in …"` 遮蔽（批 2 的 `SettingsTabAppearanceMixed` 是唯一一处，已在批 2 改名）。**G-010 复核**：警告文件数与批前同为 **3 个、无新增**；8 文件有效行各 +2/+3（import + 解构），`TaskView.vue` 397 → **399**（距 400 仅 1 行但**未越线**，故无新增警告）。受控测试：新增 `views/TaskDomainI18n.test.ts`（4 例，覆盖原本无测试文件的 TaskManager/DownloadImport/OrganizeView/PendingView）+ `TaskView`/`QualityView`/`SchedulerStatus`/`DownloadQueue` 各补 1 例切换；同时给这 4 个既有测试补 i18n 插件（否则 `useI18n()` 直接抛错）；前端 38 文件 / 264 测试全绿。 |
| v1.26 | 2026-09-27 | **批 2 设置页 i18n 化（14 文件 239 行）+ 通知事件名统一 → 存量 627 → 388**：① **事件名统一**（批 1 遗留决策，用户选 A）：同一后端事件的显示名在两页措辞不同（6 处），现合并为单一命名空间 `notification.event.<type>`（36 项，取配置页措辞），删除 `notification.config.event.*` 与 `notification.logs.event.*`（不留别名）；两处 `eventLabel()` 的派生 key 与 `t()` 守卫不变。② **设置页 14 文件清零**：`SettingsTabUsers/Token/Validity/Circuit/System`、`SettingsView`、`ValidityConfig`、`WechatTrustIP`、`FileMonitor`、`CacheManager`、`SettingsTabSchema`、`SettingsTabAppearanceMixed`、`DynamicSettingField`、`config/themes.ts`。**模块级字面量按 `router.ts` 的 `titleKey` 机制改**：`ThemeConfig.label` → **`labelKey`**（存 key、渲染期翻译；`SettingsTabSchema` 的 `LABELS` 同样改 `LABEL_KEYS` + computed），避免模块作用域 t() 只求值一次。**复用既有 key**：`common.cancel` / `common.save` / `common.saved` / `common.save_failed` / **`date.weekday.prefix` + `date.weekday.short.*`**（`ValidityConfig` 的周几词表直接复用，不再自造「周一…周日」）；新增 `settings.saved`（配置已保存）/`settings.save_config`（保存配置）两个 settings 域通用键。**C-2 处理**（决策 2：只豁免）：`WechatTrustIP.vue` 第 173 行（`current_ip !== '未知'`）保持既有 `i18n-allow` 不动；本批**新发现同类一行**——第 229 行 `config.cookie_status.includes('已配置')`（后端中文状态值比较）按同口径加 `i18n-allow`，已并入技术债 #32 范围。**G-010 复核**：警告文件数与批前同为 **3 个、无新增**；`ValidityConfig.vue` 有效行 387 → **390**、`WechatTrustIP.vue` 242 → **246**（二者**均未进入 400 警告区**，阶段 1 报告把「A 类行数 53/43」误记为「有效行/警告区」）；反而是 `SettingsTabValidity` 111 → 101、`SettingsTabCircuit` 92 → 82（4 个阶梯输入改 `v-for="i in 4"` 复用参数化 key）。受控测试：新增 `views/settings/SettingsTabsI18n.test.ts`（11 例，覆盖 11 个组件的 zh↔en 切换）+ `SettingsView`/`ValidityConfig`/`FileMonitor` 各补 1 例切换；前端 37 文件 / 256 测试全绿。 |
| v1.25 | 2026-09-27 | **批 1 通知域 i18n 化 → 存量 786 → 627**：`NotificationConfig.vue`（77 行）、`NotificationLogsView.vue`（72）、`NotificationBell.vue`（8）、`settings/SettingsTabNotification.vue`（2）共 **159 行 A 类文案**全部改走 `t()`，基线 **61 → 57 文件、786 → 627 行**。新增 `notification.*` 命名空间（`channel` / `settings` / `config` / `logs` / `bell`），三语各 +175 行，叶子键 129 → **307**（`check_i18n_key_count.py` 三语对齐 PASS）。两个设计决定：① **事件类型 → key 用命名约定派生**（`notification.config.event.<type>` / `notification.logs.event.<type>`，配 `te()` 存在性守卫、未知类型原样回显），而非 35/36 条字面量映射表——省 36 行样板，`NotificationLogsView.vue` 有效行 **400 → 390** 未被推入 G-010 警告区（若用字面量表会是 428）；② **不在批内统一事件文案**：同一次后端事件的显示名在两页措辞不同（6 处，如 `公告抓取完成` vs `公告抓取`、`定时扫描异常` vs `扫描异常`），本批按"保持既有可见文案"处理，两套 key 并存，是否统一留待决策。`NotificationConfig.vue` 有效行 **425 → 438**（G-010 警告区，未逼近 490 → 不触发当轮必拆）。复用既有 key：`common.cancel`、`common.save_failed`。 |
| v1.24 | 2026-09-27 | **删除 C-3 死代码 → 取消 `EXEMPT_DEAD_CODE`**（决策 1）：删 `web/src/types/dashboard.ts` 整文件（24 行中文）与 `web/src/constants/sourceMapping.ts` 的 `SOURCE_LABEL`（3 行中文，文件保留——`SOURCE_TO_URL` 被 `AnnounceView`/`LegacyRedirect` 使用）。删除前 `git grep` 全库确认零消费方（`WIDGET_LIBRARY`/`createDefaultWidgets`/`DashboardWidget`/`WidgetDefinition`/`DashboardLayoutV1`/`WidgetType`/`SOURCE_LABEL` 均只有定义行；无 `import()`/`require()`/barrel 再导出）。`EXEMPT_DEAD_CODE` 与 `exemption_reason()` 的对应分支一并删除，路径级豁免只剩语言包本体 `EXCLUDE_FILES`；同时删掉 B0 引入但**全仓库无调用方**的 `collect_files(keep_exempt=…)` 形参（其 docstring 声称供 `--report`/`--update-baseline` 使用，实际两处都未传）。受控测试仍 19 例（`test_path_exempt_files_are_skipped` 改为只遍历 `EXCLUDE_FILES`）。**基线不变**：786 行/61 文件——被删的两文件因豁免从不进基线；按含豁免文件计的真实存量 829 → **802**。 |
| v1.23 | 2026-09-27 | **G-040 注释口径修复 + 路径级豁免**：`strip_comments()` 由「只认行首 `//` + 非字符串感知的 `/*…*/` 正则」改为**字符串状态机**——修复两类错误：① **误报 48 行**（行尾 `//` 注释里的中文被当成文案，19 个文件，如 `config/themes.ts` 16 行、`useThemeSync.ts` 7 行）；② **漏报 3 行**（`accept="image/*"` 的 `/*` 与后面任意 `*/` 配对，把中间真实文案整段抹平，实测 `SettingsTabAppearanceMixed.vue:78/82/107`）。新增**路径级豁免** `EXCLUDE_FILES`（语言包本体 `lib/primevueLocale.ts`，16 行）与 `EXEMPT_DEAD_CODE`（零外部引用死代码 `types/dashboard.ts` 24 行 + `constants/sourceMapping.ts` 3 行，R-003 不擅自删）。受控测试 14 → **19 例**（新增：尾随注释不报 / 字符串内 `//` 仍报 / `/*` 不吞代码 / 路径豁免生效且不波及其它文件）。存量基线 **897 → 786**（−111）。 |
| v1.22 | 2026-09-26 | 新增 **G-040 i18n 硬编码检查**（`scripts/check_i18n_hardcoded.py`）：`web/src/**/*.{vue,ts}` 去掉注释后出现中日韩统一表意文字即记一处，只拦**超出基线**的新增（基线 `scripts/i18n_hardcoded_baseline.txt`，格式 `<路径>::<行数>`：新文件有中文全报、存量文件只报多出来的行、变少仅 `[STALE]` 提示）。豁免=注释 + 行内 `i18n-allow`（本行或上一行）。起因：`SettingsTabSchedule.vue` 整页 0 处 `t()`、文案全硬编码中文，而此前**无门禁**可拦——`check_i18n_key_count.py` 只比 locales 顶层 key，与组件是否用 i18n 无关。同批把该脚本升级到 **v1.1.0**：新增**叶子键路径**对齐（顶层一致 ≠ 三语一致；实测曾存在 9 个叶子漂移而该脚本仍 PASS），叶子不一致即阻断，空对象 `{}` 记为一个叶子；连带把 `tests/test_i18n_key_count.py` 中固化旧语义的 1 例改写为“深层键漂移必须报错”并补 3 例。已接入 `check_all.sh --fast`（G-039 之后）与 CI `test-frontend` 步骤；配套 14 例受控测试 `tests/test_check_i18n_hardcoded.py`。存量：**76 个文件 / 897 行**（最高 `NotificationConfig.vue` 77 行），仅建基线不要求一次清完。 |
| v1.21 | 2026-09-26 | 新增 **G-039 冲突标记检查**（`scripts/check_no_conflict_markers.py`）：禁止带 `<<<<<<<` / `=======` / `>>>>>>>` 的内容入库。起因是一次合并产生了带冲突标记的提交却通过了全部门禁（解析脚本断言失败后 `git add`/`git commit` 仍执行）。扫描范围=显式路径 > 暂存区 > 全库已跟踪文件；`=======` 只在成块时判违规（Markdown Setext 下划线不误伤）；白名单仅限测试本门禁自身的 fixture。已接入 `check_all.sh --fast`（G-012 之后）与 CI `repo-compliance`；配套 8 例受控测试 `tests/test_check_no_conflict_markers.py`。 |
| v1.20 | 2026-09-26 | 修正版本历史表的既有格式缺陷（技术债 #27）：v1.16 与 v1.15 两行原被写在同一个物理行上（**拼接处两个管道符相邻、缺的是换行符**，非缺行首 `|`；单行 879 字符）→ 在 `||` 之间补一个换行，拆为两个独立表行（471 + 408 = 879 字符）；内容一字未改，仅恢复渲染。 |
| v1.19 | 2026-09-26 | G-031 补第三条缺口映射（技术债 #24）：`pilotstd/download/` → `docs/reference/download-pipeline.md`（新建文档），映射总数 11 → **12**，无死映射。`pilotstd/download/` 此前不在表里，改下载适配器不触发任何文档同步——#21 的三处流程变化（hcno 权威来源＝openstd 搜索页、端点族 `/bzgk/std/*`、新增全文下载页 `showGb?type=download`）只写进了代码 docstring。**受控验证**（与 TD-13 同款手法）：仅暂存 `pilotstd/download/adapters/openstd_download.py` 末尾一行注释 → 脚本 **FAIL** 并输出 `[G-031] FAIL: pilotstd/download/ 已变更，但 docs/reference/download-pipeline.md 未同步更新`、`EXIT=1`；`git restore --staged` + 还原文件后 `git status` 干净、脚本回到 `PASS: 无变更文件` / `EXIT=0`。 |
| v1.18 | 2026-09-26 | 修复 `check_all.sh` 前端类型检查步骤的**两个**缺陷（#11 收尾时发现）：① 裸命令 `(cd web && npx vue-tsc --noEmit)` 在 `set -euo pipefail`（L6）下失败即中止整个门禁，紧随其后的 `log_fail` 分支**永远不可达** → 表现为"没有任何 FAIL 行、退出码 1"，把"工具缺失/类型错误"误报成"门禁挂了"（三条并行分支的提交者各自撞到同一现象）；改为把命令写进 `if` 条件。② 更严重：`web/tsconfig.json` 是**方案式配置**（`"files": []` + 仅 `references`），**不带 `-p` 时 vue-tsc 不检查任何文件、恒返回 0** → 这一步长期是**假绿**（注入真实 `TS2322` 后仍输出 PASS），而 CI 的 `test-frontend` 跑的是 `pnpm run type-check`＝`vue-tsc -p tsconfig.app.json --noEmit`；已改为与 CI 同口径。**验证**：正常 `EXIT=0`；注入类型错误 → `❌ [FAIL] vue-tsc 类型检查` 出现、脚本**继续跑完**后续门禁、`EXIT=1`；还原后 `EXIT=0`。全仓 `scripts/*.sh` 扫描 `$?` 仅此一处，无同类模式。 |
| v1.17 | 2026-09-26 | G-012 **注释检查**脚本按 G-010 拆解（技术债 #11）：`scripts/check_g_012_comment_density.py` 有效行 457 → **311**，其中近 200 行是纯数据（`TOOL_DIRECTIVES` 工具指令前缀、`LANG_WHITELIST` 中文注释白名单、`_LANG_WHITELIST_PATTERN`、`TERM_TRANSLATIONS` 术语对照表）→ 整体搬到 `scripts/_comment_lang_data.py`（159 有效行），脚本以 `from _comment_lang_data import ...` 复用，判定逻辑一行未动。**门禁行为零变化**：拆解前后用同一份显式文件清单（464 个 `.py`，`pilotstd/`+`docker/`+`scripts/`）分跑，输出各 80 行、逐行一致（含 `[LANG]` 警告项）。 |
| v1.16 | 2026-09-26 | G-012 检查脚本按 G-010 拆解（技术债 #11 紧急项）：`scripts/check_g_012_sql_schema.py` 有效行 497 → **139**，SQL 文本解析层（`SQL_KEYWORDS`/`PYTHON_BUILTINS`/`_SQL_FUNCTIONS` + 13 个纯函数）整体搬到 `scripts/_sql_schema_parser.py`（370 有效行），脚本以 `from _sql_schema_parser import ...` 复用；**门禁行为零变化**——拆解前后脚本自身输出逐行一致（各 36 行，diff 为空），仍 PASS（0 处不一致 / 73 条 SQL）。同批：`docker/auth.py` 490 → 394（拆出 `docker/_static_token.py`），G-010 警告区 10 → **8**，无文件 ≥490。本次一并确认 G-012 的 `--fast` 位置未变（见「执行入口」表） |
| v1.15 | 2026-09-25 | G-031 补齐两条长期缺口映射（技术债 #13/#14）：`pilotstd/core/` → `docs/architecture/modules/core.md`、`pilotstd/announcement/` → `docs/reference/announcement-pipeline.md`，映射总数 9 → **11**，无死映射（自检：源前缀与目标文档均存在）。验证方式为受控功能测试——仅暂存 `pilotstd/core/audit.py` 一处改动时 G-031 会 FAIL 并要求同步 core.md。修复过程中连带发现并修正 `core.md` 自身过时内容（schema 版本 v53→v59、文件数 50+→70、补 config/service.py 与 notification 子文件、门禁编号 G-032→G-031） |
| v1.14 | 2026-09-21 | G-027 纳入本地 `check_all.sh --fast`：该门禁原先只在 CI `test-frontend` 跑，本地 pre-commit 覆盖不到 —— 新增 Vue 组件漏写 `defineOptions` 时"本地全绿、CI 红"，且它会连带阻断 `version`/镜像构建 job，代价是多跑一整轮 CI 与一次镜像缺席（2026-09-21 实测事故：`FavoriteStatusTag.vue`）。同时补登 G-027 到门禁总览表 |
| v1.13 | 2026-09-21 | G-012 注释语言（[LANG] 警告，不阻断）清理并明确保留口径：67 项告警逐条手工改写为中文（**禁用 `--fix`** —— 其实现是"先替换术语、再删除所有英文字母"，会把注释改成病句）；**跨文件查找键保留英文并登记清单**，共 9 处：门禁编号 `G-038`、ADR 编号 `ADR-007`、提交哈希 `57f58a6c`（3 处）、文档路径 `docs/governance/gates.md` 与 `docs/adr/README.md`、表名 `app_preferences` 与 `user_favorites`（迁移索引需点名真实表）。判据：注释要"可读且信息完整"，能中文化的一律中文，用作查证入口的标识符不意译。仅注释改动已用 token 级比对证明（29 文件 token 流与 HEAD 完全一致） |
| v1.12 | 2026-09-21 | G-010 / G-012 改为**只评判入库产物**：新增 `scripts/_gate_paths.py`（`git ls-files --others --ignored --exclude-standard --directory` 计算忽略集合），两个门禁经 `is_git_ignored()` 跳过 `.gitignore` 声明的本地草稿。起因：全量扫描把 `logs/*.py` 一并判定，产生 G-012 22 项假阳性阻断 + G-010 2 项超长函数阻断，使与之无关的提交无法通过。判据与落地同时写入 `governance-principles.md` §3.4「只评判入库产物」 |
| v1.11 | 2026-09-13 | 按"事实归属"判据重定 G-031 映射并列出缺口：目标文档必须**承载该源路径的事实**，每个变更文件按最长匹配前缀归属唯一文档 —— 修正两处配对错（`pilotstd/announcement/parser.py` 曾指向只描述 `pilotstd/scan/parser/` 的 parser.md；`pilotstd/manager/facade/_scan.py` 曾指向只描述 `pilotstd/scan/` 的 scan.md 且与 manager 规则重复），改为 `pilotstd/scan/parser/` → parser.md、`pilotstd/scan/` → scan.md，manager/facade/_scan.py 归 manager.md；`docs/adr/` 目标改为真正的 ADR 索引 `docs/adr/README.md` 且仅新增/删除/重命名时联动；登记缺口 `pilotstd/core/`→core.md、`pilotstd/announcement/`→announcement-pipeline.md 未覆盖 |
| v1.10 | 2026-09-13 | 修复 G-031 四条**死映射**：源前缀 pilotstd/core/parser.py、pilotstd/core/_scan.py、pilotstd/ui/main_window.py、`docs/architecture/decisions/` 在仓库中均已不存在（模块已迁移，ADR 迁至 `docs/adr/`），导致这 4 条永不触发、门禁实际只守 5 条。脚本前缀对齐真实路径（`pilotstd/announcement/parser.py`、`pilotstd/manager/facade/_scan.py`、`pilotstd/ui/main_window/`、`docs/adr/`），9 条全部生效；同时修正"不存在时告警不阻断"的错误描述（`block` 模式下目标文档缺失同样是阻断） |
| v1.9 | 2026-09-13 | G-031 新增机器生成产物豁免：`docs/governance/capabilities_registry.md` 单独变更不再要求同步 README（重生成只改时间戳，AGENTS.md §七 又强制其随代码提交，否则每次重生成都被迫做装饰性改动或绕过门禁）；豁免命中打印 `[G-031] SKIP`，同批含人工文档变更时仍阻断 |
| v1.8 | 2026-09-13 | 确立检查放置原则"看输入在哪里可靠"：新增 `--local` 模式（本地专属），G-031 从 `--guards` 移出、**严格只挂本地**（本仓库以直推 main 为主，CI 中 `origin/base..HEAD` 恒空 → 假绿，属"放 CI 就是错的"）；`--guards` 明确为"入库产物"类（CI 权威 + 本地 fail-fast）；文档补"放置原则"判据表与三类划分 |
| v1.7 | 2026-09-13 | 按"检查跟随产物位置"定案两处放置：G-031 放**本地**（并入暂存区变更，提交前即生效；CI 侧保留 check_docs_sync.py 校验入库文档）；能力矩阵同步放 **CI**（新增 `scripts/check_capabilities_sync.py` 并接入 repo-compliance，重生成后忽略时间戳行比对入库内容）；「生成与守护的分工」表随之更新 |
| v1.6 | 2026-09-13 | 明确"生成在本地、守护分两处"的分工；G-032 纳入 `--guards`（本地守护本地产物，CI 复用同一实现守护入库文档）；`deep-gate.yml` 改回 `--deep`（CI 不生成、不上传 artifact），清理空转步骤；登记 G-031 与 capabilities_registry 同步两处缺口 |
| v1.5 | 2026-09-13 | 修复 `check_all.sh` 参数解析（支持多模式叠加，未知参数报错退出）；新增 `--guards` 只读治理守护模式并接入 pre-commit 钩子（原 `--fast --docs` 的 docs 部分从未执行）；补充"执行入口"章节 |
| v1.4 | 2026-08-24 | G-010 升级 v2：>500 行阻断新增拆分验证（拆分证据 + 原文件 ≤500 行，缺一不可）；警告档（400-500 行）行为不变 |
| v1.3 | 2026-08-20 | 移除 G-016（与 G-011 重复）；补齐 G-015 脚本并接入 `check_all.sh --fast`；G-032 补充 CI 行为说明 |
| v1.2 | 2026-07-19 | 新增 G-037（触发条件对齐）、G-038（历史遗留错误清零） |
| v1.1 | 2026-07-18 | 新增 G-035（测试联动）、G-036（文档联动） |
| v1.0 | 2026-07-14 | 初始版本，收录 10 项门禁 |


## 2026-10-23 Node 安全基线

- CI NODE_VERSION 固定为 22.23.4，覆盖 2026-10-21 Node.js 安全公告；生产镜像无 Node 运行时。

> **渠道 schema 互证（A-3，2026-10-29）**：CI `test-backend` 增加 `python scripts/check_channel_schema_parity.py`（spec 派生 schema ↔ 各渠道 `get_config_schema()`，校验键集合/required/secret）；失败阻断。
> **i18n 基线（A-31，2026-10-30）**：模板 hook 已无中文硬编码命中，从 `scripts/i18n_hardcoded_python_baseline.json` 移除该文件条目；hook 回归同步为“三处注册面”。
> **A-28 迁移脚本（2026-10-30）**：scripts/migrate_notification_scope.py 默认 dry-run；--apply 先备份 config 与 user_preferences/notification_policy；静音键保留 config 原键。
> **A-28 失败路径（2026-10-30）**：迁移脚本备份/写入失败返回 1 且不写标记；`--reset` 只删标记、`--force` 重跑；未知键告警一次。
> **A-28 阶段二 B（2026-10-31）**：`/test-event` 系统关/用户关分别拦截；迁移脚本 `--rollback` 先导出全部 `notification%` 偏好再删迁移键与标记。

> **A-6 统计脚本（2026-10-31）**：scripts/notification_429_baseline.py 按渠道统计 total/failed/429；本地库结果仅作参考。


> **2026-11-02 契约门禁**：CI 新增 check_response_model_coverage.py（全部 /api 路由必须声明 response_model，流式/文件端点按脚本豁免清单）。**2026-12-27**：新增本地 PDF 内联打开端点 `/api/query/local-pdf/{lineage_id}`（FileResponse），已加入豁免清单并同步测试/文档。
> **2026-11-05 增补**：`GET /api/backup/download/{name}` 为 FileResponse 流式端点，加入豁免清单（第 6 个）。


> **2026-11-02 修正**：response_model 覆盖检查改为 AST 静态扫描，避免 repo-compliance 作业未装运行依赖导致误红。

> **2026-11-22 维护**：`scripts/check_design_tokens.py` 两处注释按 G-012 语言规则改为全中文（逻辑未变），
> `[LANG]` 警告清零；同批新增 `scripts/` 变更记录以通过 G-031。

> **2026-11-22 P5-3 基线收敛**：新增 `--size-4/6/8/12` 后 `B 107→90`、`C 627→619`，当前口径
> `A=0 / B=90 / C=619 / D=0`，`[STALE]` 0 条。

> **2026-11-22 P5-4 口径收紧**：`100%` 由 C 类移入 B 类（新增组 `b-percent`），`B 90→140`、`C 619→569`，
> 当前口径 `A=0 / B=140 / C=569 / D=0`；受控探针验证“新增 100% 会阻断”。

> **2026-11-22 P5-5 口径收紧**：`100vh/100vw/1fr/fit-content` 由 C 类移入 B 类（新增组 `b-layout-unit`），
> `B 140→150`、`C 569→559`；当前口径 `A=0 / B=150 / C=559 / D=0`。

> **2026-11-22 DS 阶段一**：新增 `scripts/gen_win_tokens.py`（跨端令牌生成/校验，已接入 `check_all.sh --fast`）；
> `scripts/check_g_012_comment_density.py` 的密度豁免加入代码生成产物（`tokens_generated.py`），
> 理由：产物无手写逻辑，正确性由 `tests/test_win_tokens_sync.py` 的「产物与源一致」保证。
> 同时新增 ESLint 规则 `custom/no-raw-button`（阶段一 warn）。

> **2026-11-22 DS 批次 1**：`design_token_baseline.json` 的 `ds-skeleton` 组补齐 `AppButton` 的修饰样式结构值
> （transparent / border-width:0 等，非可令牌化视觉值）；`C 563→566`，`A=0 / B=151 / C=566 / STALE=0`。
> 同批 `custom/no-raw-button` 存量 142→128。

> **2026-11-22 DS 阶段二完成**：Web 端 142 处（18 原生 + 124 PrimeVue）与 Win 端 46 处按钮全量替换；
> ESLint \custom/no-raw-button\ 由 \warn\ 升级为 **\error\**（探针验证会阻断）。
> G-055 基线 C=577（AppButton 的 bare 结构性值入 ds-skeleton）。


> **2026-11-22 DS 阶段三 · 模块一完成**：Web 端输入控件 138 处（原生 input/select/textarea 与
> PrimeVue InputText/InputNumber/Textarea/Password/Select/Dropdown/Checkbox/ToggleSwitch/DatePicker/SelectButton）
> 全部替换为 App* 封装（新增 AppInput/AppSelect/AppSelectButton/AppCheckbox/AppToggle/AppDatePicker）；
> custom/no-raw-input 由 warn 升级为 **error**（探针 4 error / exit 1 反证阻断）。
> 新增令牌 --input-height-lg/md/sm 与 --input-textarea-min-height；A-53 的 disabledBg/disabledText 已接线。
> G-055 基线：AppSelectButton 的结构性字面量登记进 ds-skeleton 组、SettingsView 的 min-width 登记进 layout-dimension 组。

> **2026-11-22 DS 阶段三 · 模块二完成**：Web 端 36 处表格/弹窗（PrimeVue DataTable/Dialog/ConfirmDialog 与 6 处手写原生 table）全部替换为 AppTable/AppDialog/AppConfirmDialog；custom/no-raw-table 由 warn 升级为 **error**（探针 5 error / exit 1 反证阻断）。Win 端 QTableWidget 2 处与 QDialog 子类 6 处全部对齐 BaseTable/BaseDialog。


> **2026-11-22 DS 阶段三 · 模块三完成**：Web 端 29 处卡片（<Card> 20 + import 9）全部替换为 AppCard，8 个 views 外层容器归一到 PageContainer（同时删除 8 段重复的 .page/.page-title CSS）；custom/no-raw-card 由 warn 升级为 **error**（探针 2 error / exit 1 反证阻断）。

> **2026-11-23 DS 阶段三 · 方向A（微交互）完成**：Web 端 23 处 `toast.add()` 与 6 处
> `ProgressSpinner` 全部收口到 `useAppToast`/`AppToast`/`AppLoading`；页面过渡补 `mode="out-in"`，
> `collapsible` 过渡去重（删除 NotificationConfig 本地副本）；`custom/no-raw-toast` 由 warn 升级为
> **error**（探针 3 error / exit 1 反证阻断）。
> G-055 基线：AppToast/AppLoading/App.vue 的结构性字面量登记进 ds-skeleton / b-percent /
> decorative-radius / layout-dimension / hairline 组（`B 152→155`、`C 586→621`）。

> **2026-11-23 DS 阶段三 · 方向B（部署验证）完成**：新增 `scripts/ops/` 只读探测套件
> （health / pending_paths / credentials / db_counts / probe_all）+ `tests/ops/` 29 例
> + `docs/ops/deploy-selfcheck.md`。全部只读（端点存在性用 OPTIONS 判，绝不发 POST；
> 写操作白名单仅 login 与只读 query）。
> 实测发现 3 个真实生产问题：pending 挂载保护误报（61/61 全缺失导致 mark_missing 整轮跳过）、
> favorite_downloads 3 条孤儿行、飞书凭证未配置。

> **2026-11-23 方向C 批次3（门禁/健壮/安全）**：G-050 补 `except: continue|break` 识别
> （原只认 pass/空 return，26 处吞错从未受保护）；`silent_errors_baseline.json` 新增
> continue/break 两档冻结存量（tiers: pass=46/return=47/continue=27/break=2/debug=69）。
> 同批修复迁移锁死循环（`except OSError: continue` 跳过超时判断）、SVG 上传存储型 XSS
> （原仅校验前缀，`<svg onload=...>` 可绕过）、台账 5 项状态互斥（A-43/A-44/A-45/A-40/T-42）。

> **2026-11-23 方向C 批次5（后端性能）**：
ecord_pending N+1 消除（500 条从 500 次 SELECT
> 降到 1 次）、
alidate_paths 全表 stat 改按父目录 scandir（万级记录从万次 stat 降到
> 目录数次）、update_container 的同步 subprocess 包进 run_in_threadpool
> （原会阻塞事件循环最长 300s）。capabilities_registry.md 同批重新生成。

> **2026-11-23 方向C 批次6（异常静默 + 无主 TODO）**：修复 7 处后端静默吞错
> （附件解析器全失败无痕、energy fallback 吞异常、jjg/energy JSON 解析失败静默 break、
> main.py 三处崩溃日志写盘失败无提示、备份删除失败静默）；3 个前端组件 6 处用户操作
> 失败补 `appToast.error`；`stores/app.ts` 的 matchMedia 监听器改为可 dispose；
> 3 个无主 TODO 全部认领（A-55 新债号 / V-10 / A-52）。
> G-050 debug 档 69→66。

> **2026-11-23 方向C 批次7（文档死链）**：新增 **G-056 文档死链扫描**（markdown 相对链接；
> G-032 只查反引号里的全路径引用）。实现要点：排除代码块/行内代码/归档目录，
> 双解析口径（相对当前文件 或 相对仓库根）。基线 `doc_deadlinks_baseline.json` 当前 **0 条**。
> 修复 529→0 条死链（478 条在归档目录不修、49 条是解析口径误判、1 条真死链指向已归档文档）。
> 已接入 `check_all.sh --guards`。

> **2026-11-23 方向C 批次8（资源泄漏 + 安全）**：修复 5 类资源泄漏（Session 未关闭 ×2、
> Qt QThread 未回收、QTimer 未停止、DB 线程连接累积）+ CSP 移除 `'unsafe-eval'`
> （实测生产包 38 个 js 文件 `new Function` 计数为 0，Vue 3 预编译不需要 eval）。
> NEW-41 关键约束：`sqlite3.Connection` 不可弱引用，finalize 必须锚在 `threading.local`。

> **2026-11-24 方向C 批次5续（后端性能）+ 批次4（台账收口）**：4 处批量/并发改造
> （`matcher` executemany、`expire` 单条 UPDATE、`mark_logs_read` IN 批量、
> `upload` 走线程池、`detect_ip` 并发+总预算）；G-27 把 `scan_and_index` 的
> skipped 拆成三类可定位计数并记录首条未匹配样本（根因待生产复跑，已证伪
> 「std_name 漂移」假设）；A-42 关闭、V-3 迁入 02-accepted、12 条 V-* 保留观察
> 并订正 8 处文档漂移；V-16 补 `TaskManager.test.ts` 6 例。

> **2026-11-24 方向C 批次8（NEW-45）**：G-010 警告档（>400 且 <=500）加**棘轮**——
> 原只提示不阻断，实测 20 个文件在 400~500 区间全部 PASS（最高 496），
> 文件可从 401 涨到 500 无人拦。现登记 scripts/g010_warn_baseline.json：
> 新进入警告档 → FAIL、存量增长 → FAIL、存量减少 → WARN（可收紧）、
> >500 阻断档不受影响。基线用门禁自身计数函数生成，路径键统一 posix。

**2026-11-29 G-018 兼容 mask_secret**：密钥治理后 OCR 敏感字段统一走 `mask_secret()` 助手，G-018 静态检查同时接受字面量 `"***"` 与 `mask_secret(` 调用。

**2026-12-03 G-050 基线经审计 +1（debug 档）**：`pilotstd/core/validity_checker_support._fetch_name` 的单来源名称查询失败属**非致命富化降级**（继续回退下一来源，不阻断有效性判定），按 08 边界保持 DEBUG、不得升 INFO/WARNING 刷屏；已登记 `scripts/silent_errors_baseline.json` debug 65→66 并附理由，测试 `test_c2_log_levels` 锁定。

**2026-12-03 security-scan B324（sha1）**：`pilotstd/platform/single_instance.py` 的锁名摘要由 `hashlib.sha1` 改 `sha256`（非安全用途，避免 Bandit B324 阻断；锁名长度不变/无持久化兼容要求）。

**v2.72（2026-12-03）Win 打包崩溃防线（v0.260.0）**：G-031 `scripts/` 同步登记——新增**非门禁**打包校验工具
`scripts/verify_win_bundle.py`（解析 onefile exe 内嵌 CArchive → PYZ，断言 14/14 `_builders_*` +
`pilotstd/platform/win_required_modules.py` 关键动态模块；缺失 exit 1），由 CI `exe` job 在构建后、本地
打包后运行。同批新增构建期自证：`desktop/PilotStd.spec` 用 `SPECPATH` 定位 repo 根、`collect_submodules(pilotstd)`
数量 0 或 <400 直接 `SystemExit`、从 `event_spec_data.py` 构建期解析 14 构建器并断言、并入
`pilotstd/platform/win_required_modules.py` 显式清单；`main.py --selfcheck` 在 Qt 初始化前做打包产物冒烟
（14 构建器/4 个数据文件/`settings_manager`/`ctypes.wintypes`，失败 exit 2）。门禁本体不变
（G-010/G-013/G-031/G-047/G-049 口径未改）；契约测试同步 `tests/test_desktop_packaging_contract.py`
与 `tests/test_ci_workflow_contract.py` 第 9 节（onefile 发布 + onedir 仅调试 artifact）。
> 2026-12-03：G-050 基线 _meta 口径拆分同步（	riaged_allowlist 139→140，随 debug 档 +1），与五档计数自洽。
> 2026-12-03：`scripts/verify_win_bundle.py` 启动强制 stdout/stderr UTF-8（GitHub Windows runner cp1252 下打印中文 `[VERIFY]` 标签会 UnicodeEncodeError，导致 exe job 红）；CI exe job 增加 `PYTHONIOENCODING=utf-8`。

## 0.274.14 运维脚本登记（2026-12-12）

- `scripts/ops/repair_27414.py`：0.274.14 生产 repair 的 runbook 单命令入口；默认 dry-run，
  `--apply` 才写库；不新增门禁规则，仅登记 scripts→gates 联动。

> **PR6 233 修复脚本（2026-12-13）**：`scripts/ops/repair_233.py` 默认 dry-run；`--apply` 只写 pending reason/file_missing 与 favorite 123 abandoned，均先写审计；不删行、不移动文件。

> **PR2b retire/AST 门禁（2026-12-13）**：`scripts/check_retire_ast.py` 按 ast.Call 扫描；白名单 `scripts/retire_ast_whitelist.json` 按文件+函数+理由；PR3/PR5/PR6 后 violations=0。
> **2026-12-21 法规合规 P1**：白名单新增 `pilotstd/legal/repository.py::replace_versions` / `replace_clauses`（法规域版本/条款按 document_id 整体重建；不是文件保留期删除，审阅快照另行保存）；其余门禁规则未改。

> **PR1 P2-29（2026-12-13）**：`scripts/ops/backfill_attachment_url.py` 默认 dry-run；`--apply` 前导出逐行 JSON，仅 UPDATE attachment_url。

> **2026-12-14（0.274.19）**：G-013 判定顺序改为“先看 diff 是否纯文档/版本文件，再看 fix 关键词”；GUI 单测拆 3 个 matrix job，单用例 120s、job 25min 超时。

## 2026-12-19 注释治理阶段 B B4 注释同步

- scripts/manager/docker的130条A注释批次（仅补why注释；本批先同步门禁文档，后续另PR新增意图注释门禁G-063）。仅补分支意图 why 注释（说明触发/正常不进入/代价）；未改逻辑、格式化或重排。

### Win 收尾：G-047 过期豁免清理（2026-12-19）

- 移除 `pilotstd/ui/core/handlers/_announce.py` 的旧互斥提示后，该文件不再命中硬编码中文；同步从 `scripts/i18n_hardcoded_python_baseline.json` 删除 1 条过期基线（只减不增）。`tests/test_check_i18n_hardcoded_python.py` 24 passed，仓库命中集合与基线一致。

### G-065：tests/unit/ui PyQt6 导入守卫（2026-12-20）

- 事故：v0.276.0 PR 的 pull_request test-backend 走 fast 子集，未收集新放 tests/unit/ui 的两个 PyQt6 测试；合并后 main push/schedule full test-backend 在 collection 阶段 `ModuleNotFoundError: PyQt6`，导致 coverage/version/docker/exe 连锁 skipped、Release 缺失。
- 修法：两条 PyQt 用例折入既有 `tests/gui/test_main_window_core.py` 与 `tests/gui/test_worker_lifecycle.py`（`test-gui-unit` 真收集执行；不新增文件避免改排序取模分组导致无关 test_table 列宽用例状态漂移）；新增 `scripts/check_g_065_ui_test_imports.py`：AST 扫描 tests/unit/ui 全部 .py，PyQt6 import 前必须在更早行有 `pytest.importorskip("PyQt6", ...)`，无 GUI 依赖的普通单测不误报。接入 `check_all.sh --fast`（pre-commit）与 CI `lint-fast` 步骤（pull_request/push/schedule 全事件）。门禁受控测试 `tests/test_check_g_065_ui_test_imports.py` 4 例；当前仓库 PASS。
- OBS-01 补 CI 可跑回归，合入既有 `tests/gui/test_main_window_core.py`（不新增 tests/gui 文件，避免打散 test-gui-unit 的排序取模分组）：用真实 `MainWindow.toolbar`，同机同 style 对比 compact/regular English sizeHint（compact 至少省 8px×10按钮），将 toolbar 设为 compact sizeHint 后断言10按钮几何都在 toolbar rect 内；再切简/繁/English 实时重排。绝对1252真机证据仍由 Windows 1250×789 截图+JSON承担，避免 runner Fusion/OpenThemeData 字体度量差异假红。

### 退役 AST SQL DELETE 白名单随 WG-03 调整（v0.277.0）

- 新增 `pilotstd/announce/local_management.py:remove_local_favorite` 白名单：用户主动取消本机收藏只删标准号收藏行，不删公告记录；理由登记为业务删除非retention。WG-02按补充指令未上移附件解析，Docker原删除白名单/路径不变。

- WG-06新增 `pilotstd/query/local_history.py:record_local_query_history` SQL裁剪白名单：仅删除超过最近200批的本机历史旧快照，新查询保留，非公告/下载/审计数据retention。

### workflow_dispatch full复验：repo-compliance仅push/PR（2026-12-20）

- 手动dispatch main用于复验schedule等价full层；repo-compliance的G-029/版本/文档范围依赖push或PR载荷，dispatch无before/base会假红。`.github/workflows/ci.yml`该job条件改为同时排除schedule与workflow_dispatch，push/PR合规校验范围与阻断不变；详见ci-lessons。

### T1 Win OCR 修复的 CI 例外登记（2026-12-23）

- `.github/workflows/ci.yml` pip-audit 增 `--ignore-vuln CVE-2026-137940`：Pillow 13.0.0 截至 2026-12-23 无修复版本；仅 ImageMath INT32_MIN/-1 路径，项目未用 ImageMath；待修复版发布后复查/pin。与 P5 整合分支同口径显式登记理由，不绕过其它扫描。
- 证据 `.txt` 树/日志摘要按 repo-compliance 规则改 `.md`；`docs/ci-lessons.md` 已同步；仅为 T1（fix/win-local-ocr，基于 main）独立 PR 的 CI 修复，无运行时行为变更。
### P3 LLM 接口门禁联动（2026-12-23）

- `scripts/check_arch_layers.py::CORE_PACKAGES` 新增 `llm`（新纯逻辑包受 G-057 禁 PyQt6/FastAPI/docker/pilotstd.ui/pilotstd.platform 约束）；无新基线豁免。
- `scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 新增 `PUT /api/settings`：LLM API Key/OCR/通知等敏感设置写入必须可达 `write_audit`（只记键名/类别，不记值）；原设置端点已审计，本轮纳入门禁防回退。
- 配套：`tests/test_secrets_governance.py` 增 LLM 掩码/加密/审计三例；`scripts/check_g_064_intent_comments.py` / G-010 / G-012 / G-047 / G-048 / G-052 回归保持；不改变其它门禁语义。
### P4 合规审查 MVP 门禁联动（2026-12-23）

- `scripts/check_arch_layers.py::CORE_PACKAGES` 增 `compliance`（纯逻辑包 G-057 约束）；`scripts/check_sensitive_endpoint_audit.py::SENSITIVE_ROUTES` 增 6 个 `/api/compliance/*` 写端点（制度上传/审查启动/重试/人工复核/依据反查/年度建单）；对应路由均 `@require_role("admin")` + 直接 `write_audit`（只记 ID/hash/动作/数量，不记原文/密钥），满足 G-051/G-043。
- 配套测试：`tests/unit/compliance/` + `tests/test_compliance_api.py`；`docs/architecture/modules/core.md` 199→200；schema v100 9 表，文档计数 76/78/56 由 `check_docs_drift` 核对；Task0 证据 `docs/audits/evidence/2026-12-23-legal-p4-task0/`；不注册调度、不改 P1/P2 抓取表/写入。
### P5 入口与收尾门禁联动（2026-12-23）

- P5 新增 `scripts/compliance_e2e_server.py`、`scripts/compliance_cli_evidence.py`（仅 e2e/证据夹具，临时 PathSet/DB/MockProvider；不改门禁脚本逻辑）；`scripts/` 变更按 G-031 在 gates.md/README 同步登记。
- 新增 Web `/compliance` + 3 个 admin 只读 GET；未新增写端点（P4 6 个敏感写端点登记不变）；G-051 全量 admin=0 缺口；路由计数 171→173、route×method 188→191、views 22→23、API modules 16→17；`check_docs_drift` 0。
### P5 整合 PR CI 修复登记（2026-12-23）

- `scripts/retire_ast_whitelist.json` 增 `pilotstd/llm/cache.py::evict_cache`：仅删除本地 LLM 响应缓存中损坏/非法条目（缓存命中必复验；非法规/标准/审计/审查证据，不属 retention）；G-063 `violations=0`。此为 P3 既有缓存清理的治理登记，不改 P3/P4 语义。
- `.github/workflows/ci.yml` pip-audit 增 `--ignore-vuln CVE-2026-137940`（Pillow 13.0.0 截至 2026-12-23 无修复版本；漏洞仅在 ImageMath 的 INT32_MIN/-1 除模；项目仅用 Pillow 加载/缩放/缩略图，不调用 ImageMath、不向用户暴露 ImageMath；待修复版发布后复查/pin）。属外部新披露 advisory 的显式记录，不绕过其它漏洞扫描；Bandit HIGH 仍阻断（P2-A SAMR SHA1 改 `usedforsecurity=False` 保持摘要值）。
- 证据 `.txt` 过程文件按 repo-compliance 规范改名为 `cli-transcript.md`；内容不变。
### T3 真实 LLM 冒烟（准备）门禁联动（2026-12-23）

- 新增 `scripts/compliance_llm_real_smoke.py`（仅冒烟准备夹具：临时 PathSet/DB、固定合成 fixture、默认零网络、无凭据 run=blocked；不接生产/不开调度/不新增设置键/迁移）；新增 `tests/cli/test_llm_smoke_script.py` 覆盖 blocked/mock/防泄漏；不改任何门禁脚本逻辑，`scripts/` 变更按 G-031 在此与 README 登记。
- 步骤文档 `docs/onboarding/34-llm-real-smoke.md`、证据 `docs/audits/evidence/2026-12-23-llm-real-smoke/`；T3 只准备，真实 LLM 调用未执行（等用户凭据）。
### 2026-12-27 归档 PDF 数据模型骨架（schema v101）

- `scripts/check_arch_layers.py::CORE_PACKAGES` 增 `archive_pdf`（纯逻辑包，G-057）；新增 `pilotstd/archive_pdf/ids.py`、`state.py`；不改禁 import 清单、不新增基线豁免；`tests/test_arch_layers_gate.py` 通过。
- 新迁移 `pilotstd/core/db/_migrate_archive_pdf.py`（v101，`archive_pdf_*` 五表）与 `_constants.py`/`migrations.py` 注册；`tests/unit/archive_pdf` 10 passed；迁移回归 145 passed；`check_all.sh --fast --guards --ci` exit 0。
- 文档：`docs/architecture.md`、`architecture/modules/core.md`（200→201）、`docs/onboarding/18-schema-migrations.md`（81 表/57 迁移模块）、`27`、`testing-baseline`、`docs/plans/2026-12-27-*`。本批仅 schema 骨架，未碰真实库/DB、未做 A/B/OCR/检索。


### 2026-12-30 合并后：本地门禁对齐、证据 .txt 定向例外与发布门禁标注

- **本地门禁对齐（流程债）**：`scripts/check_all.sh --guards` 现调用 `scripts/check_g_064_intent_comments.py`（G-064）与 `.github/scripts/check-repo-compliance.sh`（入仓合规，与 CI `repo-compliance` 同脚本）；`bash scripts/check_all.sh --fast --guards --ci` 即可在本地预检此前只在 CI 跑的这两项。起因：合并后 CI 发现 G-064 111 候选与 165 个证据 `.txt`，本地旧 gate 未覆盖，造成“本地绿、CI 红”；本次补齐，之后本地与 CI 同口径。验证结果见 `docs/testing/testing-baseline.md` 2026-12-30 晚增量。
- **发布门禁（release gate）**：`.github/workflows/ci.yml` 的 `version` job 显示名改为 `version (release gate)`，并在 job 内注释说明：VERSION/CHANGELOG 未按发布准备 bump 时该项失败是预期拦截；**不得为让 CI 变绿单独补版本号**（会触发 tag/docker/exe/release）。发布暂缓期间保持红；进入发布准备时与 exe 重建复验、指标落盘路径确认、生产回填记录归档一起规划。
- **证据 `.txt` 定向例外**：`.github/scripts/repo_compliance_exceptions.txt` 为显式登记（批准人 `leanmore`、批准日期 2026-12-30、decision_ref、scope、reason、165 条精确历史路径）；仅既有 `docs/audits/evidence/` 历史 `.txt`；**新增过程文件必须使用合规扩展名（.log 等），新 `.txt` 不在例外、仍被拒绝**；不扩面、不作先例。`check-repo-compliance.sh` 校验元数据/范围/重复并按精确路径放行，未登记 `.txt` 继续走文件名黑名单。测试 `tests/test_repo_compliance_tempfile_blacklist.py::test_historical_evidence_txt_exception_is_explicit_and_bounded` 锁定 165 条边界；新增例外须显式评审并同步测试。
- **增量与全量口径**：增量 = PR/push 实际范围（PR 默认 `origin/main...HEAD`；main push 由 CI 传 `COMPLIANCE_RANGE=before..sha`）；全量 = 本次合并整体范围 `7ed26b18..<treated-tip>`（覆盖 165 个历史 `.txt`）。两者均由同一脚本与同一例外清单判定；验证结果见 testing-baseline。后续全部变更走 PR，不再直推 main。
- **本地门禁前置（干净 worktree）**：在 `D:\PilotStd-main` 等未安装前端依赖的 worktree 跑本地门禁前，先 `cd web; pnpm install`，或设置 `INTENT_TS_PATH` 指向已安装的 `typescript.js`（如另一 worktree 的 `web/node_modules/typescript/lib/typescript.js`）；否则 G-064 的 Web 扫描与 `vue-tsc` 会因缺 TypeScript 报错，属环境准备而非代码失败。合并后的临时 PR worktree 已清理，`D:\PilotStd-main` 为 main 的常规检出。
- **发布准备原则**：进入发布准备窗口时，版本号 bump、CHANGELOG、exe 重建复验、便携版指标落盘路径确认、生产/真实库全量回填记录归档**作为一次完整 PR** 规划与执行，不拆成孤立小任务逐个“修绿”；原则与清单登记见 backlog「发布准备规划原则（2026-12-30 用户指示；发布暂缓中）」。


### 2026-12-31 阶段四补充：check_all.sh 收尾只读 tmp 体积告警

- **挂载**：`scripts/check_all.sh` 在主调度收尾（`exit $EXIT_CODE` 前）调用 `report_pilotstd_tmp_size`，以只读方式递归统计 `D:\PilotStd-tmp` 并打印当前 GB 值；`>=10GB` 输出 `WARNING` 提示先按 `docs/ci-lessons.md` 阶段四回收命令人工回收。仅统计与打印，不执行任何删除、不改 `EXIT_CODE`、不引入计划任务或系统清理设置。
- **跨环境**：默认探测 Git Bash `/d/PilotStd-tmp` 或 `D:/PilotStd-tmp`，也可用 `PILOTSTD_TMP_DIR` 覆盖；目录不存在（如 CI Linux）时打印跳过信息并返回 0。
- **文档**：匹配边界与 `pytest-of-` 归属、tag 锚点约定见 `docs/ci-lessons.md` 阶段四补充 B/D 节；AGENTS.md 仅保留指针。


### 2026-12-31 阶段三：pnpm esbuild 构建授权与 CI 死导出检查调整

- **构建授权固化**：新增 `web/pnpm-workspace.yaml`（`packages: ['.']` + `onlyBuiltDependencies: [esbuild]` + `allowBuilds: {esbuild: true}`），替代 `web/package.json` 旧 `pnpm.ignoredBuilds: [esbuild]`（2026-06-29 策略）；契约测试 `tests/test_pnpm_build_authorization.py` 锁定。pnpm 11 读取 `allowBuilds`，pnpm 9（CI）要求 `packages` 字段；两版本安装与 `pnpm run build` 均实测 exit 0。背景见 `docs/ci-lessons.md` 2026-12-31 构建链路条。
- **CI 调整（`.github/workflows/ci.yml`）**：`test-frontend` 的 `Check dead TypeScript exports` 步骤移除冗余 `pnpm add -D ts-prune`（web 成为 workspace 根后该命令报 `ERR_PNPM_ADDING_TO_ROOT` 且需 `-w`；`ts-prune` 已在 devDependencies 并由 lockfile 安装），保留 `pnpm ts-prune --error`（本地 pnpm 9 实测 exit 0）。无门禁放宽、无 job 名/依赖变更。
