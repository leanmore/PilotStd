# 任务包分析：法规合规扩展 P1-A（法规域基础表 + flk 官方正文采集核心）

> 2026-12-21 00:25（Asia/Shanghai）｜ 依据方案 v5.1 与最新 `AGENTS.md`
> 起点：`origin/main@04105a65`（2026-12-20 21:48 拉取实测，`CURRENT_SCHEMA_VERSION=94`，已有 v93/v94 Windows 收藏/查询历史迁移）
> 本文件为开工前产物；在本文件完成前不写业务代码。临时留痕：`%TEMP%\legal-compliance-p1a-task-package-v2.md`，建分支后纳入 `docs/plans/`。

## 0. 范围、前提与已做取证

- 用户已确认：自动采集是主线（flk robots 风险由用户知情并承担）；依据范围包含部门规范性文件（通知、办法等）与强制性国家标准；部门规章/规范性文件先分批入库，后续按发布日期定时增量。token 不受限；现在（00:25）开始。
- 本批 **P1-A**：只做法规域基础：新增 `legal_*` 表迁移（版本在分支/整合时按最新 main 动态分配）＋ `pilotstd/legal/` 纯逻辑包（规范化、flk HTTP 客户端、官方 DOCX 正文解析、SQLite 持久化、顺序采集器）＋离线测试＋真实 HTTP 小样本。**不含** LLM/合规审查、API、UI、部委源、标准依据（后续 P1-B/P2/P3/P4）。
- 方案 v5.1 关键口径：flk 详情 `content.children` 仅目录无正文；正文必须走 `/law-search/download/pc?format=docx&bbbs=...` → 签名 `data.url` → DOCX → python-docx 解析；`content=null` 不参与失败判定；`ossFile` 只有对象路径没有哈希（比对路径，哈希本地算）；flk 不注册进 `ALL_ADAPTERS`/能力书/标准路由；不复用 `DailyQuotaTracker`（1000 上限）；G-018 仅前端 UI 掩码，G-043 管敏感端点审计接线；OCR 公告域已有 RapidOCR+pypdfium2 但制度扫描件复用待验证；不写死版本/计数。
- 已做只读预检（最新 main 的临时只读快照 `%TEMP%\pilotstd-ref-04105a65`，非任务分支）：`git fetch origin main` 得 04105a65；读 `AGENTS.md`、方案 v5.1、`scripts/find_docs.py`（法规/数据库迁移/编码规范）、`docs/architecture.md`（DB/迁移部分）、`docs/reference/adapter-development.md` §5–§6、`docs/onboarding/18-schema-migrations.md`、`docs/onboarding/31-scheduling-model.md` §五、`docs/reference/coding-standards.md`（含 G-064 分支意图注释）、`docs/reference/pre-commit-checklist.md`、`docs/governance/gates.md` G-010/012/018/031/034/043/048/052/057/064 与 `scripts/check_arch_layers.py`。
- 现有 WIP：`%TEMP%\legal-compliance-wip-20261219-150136.patch` 仅是历史草稿，未复用到工作区；旧分支/worktree 已删除；主工作区 `D:\PilotStd` 仍在 `docs/inventory-v2` 且有别人未提交改动（不碰）。

## 1. 归属（模块/目录/端点）

| 产出 | 归属目录/文件 | 入口/说明 |
|---|---|---|
| 法规域迁移（5 张 `legal_*` 表） | `pilotstd/core/db/_migrate_legal_domain.py` | `@migration(N)`，N 在分支/整合时取最新 main 的下一个可用版本；经 `migrations.py` 导入注册 |
| schema 版本常量 | `pilotstd/core/db/_constants.py` | `CURRENT_SCHEMA_VERSION` 只在整合/分支基线上加 1；旧值不写死进测试 |
| 数据模型 | `pilotstd/legal/models.py` | dataclass；纯逻辑 |
| 规范化/状态映射 | `pilotstd/legal/normalization.py` | 复用 `pilotstd.core.status.Status` 既有限面值 |
| flk HTTP 客户端 | `pilotstd/legal/flk_client.py` | 仅 httpx；列表/详情/下载签名/文件下载；事件型留痕钩子、QPS 门 |
| 官方 DOCX → 条款 | `pilotstd/legal/docx_clauses.py` | 仅 python-docx/标准库；无网络；表格/续段/回退 |
| 持久化 | `pilotstd/legal/repository.py` | 只写 `legal_*` 新表 |
| 采集编排 | `pilotstd/legal/collector.py` | `FlkCollector` / `build_flk_collector`：逐条采集、重试、日配额、快照留痕 |
| 架构扫描登记 | `scripts/check_arch_layers.py` | `CORE_PACKAGES` 增 `legal`（立即受 G-057 完整禁 import 清单约束） |
| 本批不新增 | 不新增 API/router/CLI/Web/Win/事件/标准适配器；不改标准链 | — |

## 2. 类别聚合（同类还有多少）

- 迁移：最新 main 已有 v2..v94；`MIGRATIONS` 连续注册。旧迁移 v1–v94 一个字节不改（P-106）；本批追加 1 个 `@migration` 版本（当前下一个可用号=95，但记录为“分支临时分配”，合入前若 main 再推进必须 rebase 重新分配并同步常量；测试不得写 `== 95`）。`_migrate_legal_domain.py` 文件名不带版本号，减少 rebase 重命名冲突。
- 新目录：`pilotstd/legal/` 一个纯逻辑包（约 8 个模块，单文件≤500 有效行、函数≤80 行）；同批后续的 `llm`/`compliance` 不在本批。同类的既有标准适配器 24 个、`ALL_ADAPTERS` 等不动（不触碰其计数）。
- 表：方案 v5.1 的法规域 5 表本批新建：`legal_document`、`legal_version`、`legal_clause`、`legal_validity`、`legal_source_snapshot`；`legal_sync_run`/`legal_ingest_job` 及 compliance/llm 表留后续批次（不在本批伪造字段）。
- 新测试：`tests/unit/legal/`；不改任何既有 query adapter 测试/能力书。

## 3. 改动面与冲突点

| 文件 | 动作 | 冲突/风险 |
|---|---|---|
| `pilotstd/core/db/_constants.py` | 当前 94→95（仅本分支基线；合入前重查最新 main） | **最高**：并发迁移（v93/v94 已在隔夜出现）会抢同号/同常量；开工、提交、合并前都须重取最新 main，冲突时按最新版本号重排，不覆盖他人 |
| `pilotstd/core/db/migrations.py` | 末尾追加 `_migrate_legal_domain` 导入 | 中：他人也可能同处追加；最小一行，rebase |
| `pilotstd/core/db/_migrate_legal_domain.py` | 新增 5 表+索引 DDL（IF NOT EXISTS，幂等） | 低；文件名无版本号 |
| `pilotstd/legal/*.py` | 全新包 | 低；需进 CORE_PACKAGES |
| `scripts/check_arch_layers.py` | `CORE_PACKAGES` 追加 `"legal"` | 低；不写豁免 |
| `tests/unit/legal/` | 新增测试/fixture | 低 |
| `docs/architecture.md`、`docs/architecture/modules/core.md` 等 | 完成时按最新文档/G-031/G-052 回写（新模块文档、表名/迁移实况） | 中：文档中有 COUNT_CLAIMS 等动态数字，须按当时脚本事实更新，不照抄旧数字；G-048 只统计 `pilotstd/core/` 递归 .py，本批不新增 core 下 .py（除 _migrate_legal_domain.py 在 core/db，会增加 core 模块计数，须实测并回写对应文档） |
| `docs/governance/README.md`/`gates.md` | 仅在门禁脚本/规则变更时按三级联动；本批不改门禁脚本规则 | 低 |

保护的不变量：
1. 旧迁移源码/校验和不变；只追加新增迁移；不写历史 v1–v94。
2. 不动 `standards`/`file_index`/`standard_validity`/`standard_number` 唯一键与标准查询链（不注册 `ALL_ADAPTERS`、不改能力书）。
3. 不把详情目录当正文；不把 `content=null` 判无正文；正文只信官方 DOCX 解析，解析失败绝不造文本、不改文档状态为成功。
4. 不把网络缺失/未知/未生效/已废止/已修改状态当现行；不记录/输出密钥。
5. 不碰 `D:\PilotStd` 主工作区（docs/inventory-v2 脏树）和他人分支；本批只在独立 worktree 改。
6. 不把临时探测脚本/数据写入仓库（仅 `%TEMP%`）；不 push、不写生产。

## 4. 并行串行与关键路径

所有改动集中于共享热文件（`_constants.py`/`migrations.py`）+ 新包测试，协调成本高、审查带宽=1 → **单写者串行**，不开并行写手；只读侦查已先行完成。

关键路径（节点→依赖）：

```
本任务包分析(7项) → 基线核对(最新main/schema/gates) → 写失败测试(先红)
  → 迁移+模型/规范化(仅新增表) → DOCX 解析（真实官方 DOCX fixture）
  → 文档高亮/标题清洗已验证字段 → flk_client (httpx.MockTransport 离线)
  → repository (真实 Database 临时库) → collector (重试/配额/快照)
  → 离线测试全绿 → ruff/G-064/目标门禁 → 真实 HTTP 小样本(临时库、个位数请求、1 QPS)
  → 副本库 v94→v95 apply + 备份恢复 rollback 验证 → 文档回写 → 全量目标门禁 → 自审/提交(不push)
```

分支决定：需要隔离（改共享迁移文件+新包多文件、并发主分支持续变化）→ 在最新 `origin/main@04105a65` 创建新 worktree + 新 `feat/legal-compliance-p1` 分支（旧同名分支已删除，不复用旧 worktree）。若开工时 main 已前进：以最新为准重新核对后再建。

## 5. 验收方式（必须真实路径 + 数据类 apply/rollback）

1. **先红后绿**：测试先写，基线上失败（模块不存在/表不存在），实现后通过；不跳过/不 xfail 掩盖。
2. **迁移副本库**：用临时库走 `Database` 完整迁移到当时最新（当前 94）→ 备份副本 → 应用本批迁移 → 断言 5 表/列/索引与 `schema_version`=CURRENT_SCHEMA_VERSION；然后用迁移前备份还原到 94 并断言新表不存在/旧表数据未变（rollback 用备份恢复，不改旧迁移）；新空库全链也须通过。不写死具体版本号，用 `CURRENT_SCHEMA_VERSION` 推导。
3. **纯逻辑**：`sxx` 映射（1/2/3/4、3+未来生效→即将实施、空→待确认、未知→未知）；列表行字段（12 字段、title 高亮标签剥离/`titleHightLightList`、`xgzlHighLight`）；`lsyg` 当前版自身识别且不把旧版当现行；DOCX 按“第X条”（含之一）聚合续段、章节标题不单独成条、表格文本归属当前条、无“第X条”决定类回退；`content=null` 不失败（用采集/可用性函数测试）。
4. **真实入口/真实 HTTP**：临时库 + 真实 flk 客户端跑通“标题查列表 → detail → download/pc → 下载 DOCX → parse → 入库”，用个位数请求、1 QPS；断言 `legal_document`/`legal_validity`/`legal_clause`/`legal_source_snapshot` 有数据；核对真实 DOCX 的条号/首尾条与 `ossFile.ossWordPath`→下载对象路径一致；记录命令与结果到交付（不把目录 children 当正文）。
5. **失败/边界**：httpx.MockTransport 模拟 307/空/5xx 重试、非法 JSON 协议错、下载链接/对象路径不一致拒绝、日配额耗尽显式停；没有静默跳过。
6. **目标门禁**（整合点再跑全量）：pytest `tests/unit/legal/` 与相关迁移测试；ruff check/format 目标文件；`scripts/check_arch_layers.py`；G-010 有效行、G-012 SQL 列/注释、G-064 意图注释、G-047 i18n 中文日志对新增代码、G-031/G-048/G-052 文档计数；全量 `python scripts/check_all.sh --fast --guards --local`（以最新脚本为准）。测试/门禁失败不进下一闸门。

## 6. 门禁预检（当前已识别，待逐项实跑）

- **G-010**：每新增 `.py` 有效代码行 ≤500（>400警告），函数≤80；超限按 `legal/` 子模块拆分；本批每个文件控制在明显低于上限。
- **G-012 SQL/注释**：迁移 DDL 可被 `scripts/_schema_static.py` 静态复算（使用 `@migration(int)` 字面量与可静态 eval 的常量；勿用复杂动态 SQL/变量导致不可解析）；注释/docstring 中文、密度达标；repository SQL 列名与 schema 一致。
- **G-057**：`CORE_PACKAGES` 加入 `legal`；禁 import 完整清单 `PyQt6/PySide6/fastapi/starlette/docker/pilotstd.ui/pilotstd.platform`；不得用 `BASELINE_EXEMPTIONS` 豁免。
- **G-064 分支意图注释**：新增兜底/重试/条件/配置开关/魔法阈值等候选必须紧邻中文 why 注释（何时触发、正常为何不走、后果）或 `# 无需注释: <理由>`；先跑 `scripts/check_g_064_intent_comments.py` 目标文件；不修改基线 `intent_comment_baseline.json`。
- **G-047**：新增 Python 中文字面量（日志/异常）按基线扫描；内部日志可英文/带 `# i18n-allow`，不降低门禁基准；docstring 中文是注释规范要求。
- **G-013/G-034**：新增公开 API 有测试；整体覆盖率不降（本批不引入额外包/依赖；不改 pyproject fail_under）。
- **G-031/G-032/G-037/G-048/G-052**：改 schema 必须回写 `docs/architecture.md`（并考虑模块文档/索引）；`pilotstd/core/db/_migrate_legal_domain.py` 使 `pilotstd/core/` 文件数 +1 → 跑 `scripts/check_g_048_core_module_count.py` 按实际更新 `docs/architecture/modules/core.md` 的“子模块数”；新表名/配置键不得在 docs 中被 `check_docs_drift` 判假；`COUNT_CLAIMS` 相关数字用脚本事实重算（本批不加 router，故 router/路径数不变；模块数/迁移模块数可能变，须实测）。
- **P-106**：迁移 checksum；不改旧迁移；新增只追加。
- **G-001? / 其他**：实施时 `check_all.sh --fast --guards --local` 以最新输出为准，不预设全部绿灯。
- 基线预检命令（建分支后先跑、留存输出）：`python scripts/check_all.sh --fast --guards --local`（Windows 用 venv Python/对应 shell 调用方式，以实测为准）。

## 7. 发版口径

- 本批是**内部基础批次，不可单独交付用户，不单独发版、不单独 push**；按 AGENTS“默认攒批”，攒到 P1 可通过真实入口完成一次法规同步并有可见验证结果时再评估发布。
- 在途可合并项：本批 P1-A；后续 P1-B（入口/断点/增量调度）另立任务包。无“生产正在造成损失”四项证据 → 不拆版、不单独发布。预计版数不承诺；提交用 Conventional Commits（`git commit -F`，提交消息写临时文件），合并前 rebase 到最新 main 并重跑目标门禁。用户未同意前不 push。
