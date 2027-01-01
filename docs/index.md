# PilotStd 文档索引

> **这是入口**：只列“动手前必读”的关键入口。
> 新人入门：见仓库根的新人入门入口；本索引不重复列 29 份 onboarding 文档。
> 开始任务前先跑 `python scripts/find_docs.py "<关键词>"`，再按命中结果读 1~3 篇。
> 工作流闸门与红线见 AGENTS；详细步骤见 onboarding/00。
> **找全部文档** → [`DOCUMENTATION_MAP.md`](DOCUMENTATION_MAP.md)（2026-11-10 活跃 **155 篇**；MAP 表为 2026-10-24 的 117 篇快照，待全量重建）；
> **看接下来做什么、什么时候做** → [`ROADMAP.md`](ROADMAP.md)。

## 治理文档（docs/governance/）

| 文件 | 内容 | 触发条件 |
|------|------|----------|
| `gates.md` | 门禁规则 G-005~G-054 完整清单 | 涉及门禁配置变更 |
| `task-lifecycle.md` | 生命周期阶段判定与完整阶段×领域矩阵、承载物、边界归属、动态演进、运行循环（跑/看/记/改）、总—分—总 | 新增/改功能、入口或治理规则前；批次收口 |

## 参考文档（docs/reference/）

| 文件 | 内容 | 触发条件 |
|------|------|----------|
| `announcement-pipeline.md` | 公告解析入库流程、状态机、字段规范 | 涉及公告解析/入库 |
| `download-pipeline.md` | openstd 下载流程：hcno 权威来源、端点族 `/bzgk/std/*`、完整步骤链、历史事故、防回归测试 | 涉及下载链/下载适配器 |
| `announcement-sources.md` | 公告来源标识映射表 | 涉及公告来源判断 |
| `ui-components.md` | 前端组件规范、状态展示、布局原则 | 涉及前端 UI |
| `ui-system.md` | 跨端设计系统（按钮层级/尺寸/圆角/图标/令牌同步） | 涉及按钮或视觉规范 |
| `coding-standards.md` | Python/TS 编码规范详细版 | 编写新代码时 |
| `ui-surface-map.md` | Web 与 Win 能力/入口地图（唯一主入口、重复面） | 新增/改页面、卡片或对话框前 |
| `pre-commit-checklist.md` | 提交前自检命令清单 | 提交代码前 |
| `health-check.md` | `/api/health` 状态码（200/207/500）、磁盘/调度器心跳/数据库读写指标 | 涉及健康检查/部署排障 |
| `adapter-development.md` | 适配器开发指南、站点架构差异表 | 开发新适配器时 |
| [adapter-capabilities.md](reference/adapter-capabilities.md) | 24 站能力矩阵（由 config/site_capabilities.yaml 生成：查询模式/支持体系/下载/替代补查/认证/限流/超时/测量状态） | 查站点能力 / 改能力书 / 新适配器登记 |

## 架构文档

| 文件 | 内容 | 触发条件 |
|------|------|----------|
| `architecture.md` | 架构决策与跨模块契约（Handler/公告模型/回调/状态契约） | 涉及数据库/Schema |
| `ci-lessons.md` | CI/CD 踩坑记录与最佳实践 | 涉及 CI/CD 或门禁 |

## 决策与债务

| 文件 | 内容 | 触发条件 |
|------|------|----------|
| `adr/` | 架构决策记录 | 涉及架构决策 |
| `technical-debt.md` | 技术债登记表 | 涉及技术债 |
| `DECISIONS.md` | 决策记录：决策/理由/被否决方案（唯一真相） | 查历史决策或改判时 |

## 规划

| 文件 | 内容 | 触发条件 |
|------|------|----------|
| `ROADMAP.md` | 路线图：已排期事项、里程碑、未排期清单 | 不确定下一步做什么 / 查排期 |

## 适配器解析契约快照（2026-11-29）

站点改版信号第二道防线（第一道是 `defense_probe` 的在线 `schema_drop`）：

| 入口 | 内容 | 触发条件 |
|------|------|----------|
| [plans/2026-11-29-adapter-contract-snapshots.md](plans/2026-11-29-adapter-contract-snapshots.md) | 6 站解析契约方案、fixture 生成方式、失败信号、维护流程、遗留风险 | 站点改版排查 / 扩容契约覆盖 |
| [reference/fixture-schema.md](reference/fixture-schema.md) | 适配器 fixture 约定（单条样本 + 整页/整响应壳两种） | 开发或修改适配器、改 fixture |

## 生产验收记录（2026-11-30）

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-11-30-production-acceptance-v232-v235.md](ops/2026-11-30-production-acceptance-v232-v235.md) | v0.232→v0.235 生产只读验收：版本/schema、A-27 菜单真机、通知正文颗粒度前后基线、聚合与能力表、Web 包证据、461 处数据修复 dry-run 结论 | 发版验收 / 复盘 / 运维交接 |

## 颗粒度审计（2026-12-01）

系统性审计"功能齐全但颗粒度不够"：查询输入形态/结果分类、通知级别与正文、下载/归档逐条状态、
任务链路指标；含 31 条缺陷（全量必做 + 排期批次 + 文件冲突点）与近 30 天生产只读证据。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [plans/2026-12-01-granularity-acceptance-matrix.md](plans/2026-12-01-granularity-acceptance-matrix.md) | 颗粒度验收矩阵（功能 × 输入形态/状态阶段 × 结果分类 × 通知文案 × 测试 × 缺口）、31 条缺陷清单（证据/修法/可量化验收）、5 批次排期与依赖图、文件冲突点、测试矩阵建议；**§九 收口状态**（31 条逐条已修复版本/测试证据/生产复核下一步，21 ✅ / 9 🟡 / 1 ⚠️） | 修复排期 / 收口验收 / 代码评审 |
| [ops/2026-12-01-production-notification-30d-evidence.md](ops/2026-12-01-production-notification-30d-evidence.md) | 近 30 天生产只读证据：通知 body 空率/标题重复/level 分布/投递失败聚类、任务与管道指标、下载/归档状态、只读自证；**§11 历史 vs 新数据可统计口径边界**（字段可信度/分界版本/只读 SQL 与 API level 筛选） | 复盘 / 基线对比 / 运维取证 / 统计口径 |

## 运维操作卡（2026-12-01）

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-12-01-telegram-token-rotation.md](ops/2026-12-01-telegram-token-rotation.md) | Telegram Bot Token 轮换 3 步操作 + 7 项验证清单 + 回滚 | 安全事件处置 / 凭据轮换 |

## v0.245 生产验收与数据修复记录（2026-12-01）

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-12-01-v245-acceptance-and-repair.md](ops/2026-12-01-v245-acceptance-and-repair.md) | v0.245 生产只读验收（查询四分类/聚合/通知/任务）+ 数据修复 apply 结果（11 项/12 行/备份/审计/归零）+ 遗留与下一步 | 发版验收 / 数据修复复盘 |

## 颗粒度审计闭环报告（2026-12-01）

- README「里程碑与验收」小节同步挂载本报告与生产验收记录（仓库首页可见入口）。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-12-01-granularity-closure-report.md](ops/2026-12-01-granularity-closure-report.md) | 31 条缺陷/5 批次闭环总结、生产验收、数据修复结果、机制沉淀与遗留决定项 | 阶段收口 / 最终结算 / 交接 |

## Win × Web 对齐评估（2026-12-01）

评估 Web 颗粒度战役（0.236~0.246）之后 Win 桌面端（PyQt6，`pilotstd/ui/`）与 Web（`web/src/`）的能力/体验
代差：查询四分类、聚合搜索、通知展示、状态与逐条数据映射、设计系统、可观测与维护；含能力矩阵、
B0~B5 批次拆分与"不做/暂缓"边界。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [plans/2026-12-01-win-web-alignment-assessment.md](plans/2026-12-01-win-web-alignment-assessment.md) | 四轴逐项对比（能力/现状/证据文件:行/差距等级 P0/P1/P2/建议动作）、32 行能力矩阵、Win 现代化小战役 B0~B5（范围/依赖/风险/验收）、不做/暂缓清单、7 个顺带发现的真实 bug（含复现与修法） | Win 现代化立项 / 排期 / 评审 / 复用边界确认 |
| [plans/2026-12-01-win-privilege-decoupling.md](plans/2026-12-01-win-privilege-decoupling.md) | Win 本地权限与 Web 鉴权解耦方案（DesktopOperator/DesktopOps/DPAPI/本地审计/路径隔离 + B0.5 清单） | Win 现代化 / 权限专项 |
| [plans/2026-12-01-win-crossplatform-alignment-whitepaper.md](plans/2026-12-01-win-crossplatform-alignment-whitepaper.md) | **Win 跨平台架构与体验对齐白皮书 v1**：权限/网络/生命周期/文件系统/凭据/崩溃 6 底座 + 7 BUG 归属 + 战役排期 | 总纲 / Win 现代化 |

| [plans/2026-12-01-win-permission-model-assessment.md](plans/2026-12-01-win-permission-model-assessment.md) | Win 端权限模型/文件系统回退链/危险操作审计矩阵 + B0 权限热修与验收方式 | Win 现代化 / 权限排障 |

| [plans/2026-12-01-win-network-foundation-design.md](plans/2026-12-01-win-network-foundation-design.md) | Win 网络底座设计（B0.6）：三态状态机/离线策略/retry drain/stale 缓存/错误分类 + 验收与拍板点 | Win 现代化 / 网络底座 |
| [plans/2026-12-02-architecture-layer-matrix.md](plans/2026-12-02-architecture-layer-matrix.md) | **架构矩阵**：Core Engine / Server Host / Desktop Host 三层边界、零跨宿主 import、端口契约、便携版路径策略、现存越界与门禁草案 | 顶层设计 / 所有端开发 |

## 待确认数据关联与 Web 卡片（2026-12-02）

待确认清单（`pending_lookup`）的进入/核销链路、`file_index` 同号判据、生产 811 pending
（688 未知来源 / 434 本地已有）取证与漂移处置策略；Web「抓取待处理」卡片行为变更。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-12-02-pending-linkage-analysis.md](ops/2026-12-02-pending-linkage-analysis.md) | 数据关系图（写入/核销/关联表）、读侧富化字段契约、434 漂移分类与可复现 SQL、三种候选策略（展示标记 / 批量标记 / 人工确认）与推荐、卡片改前/改后、遗留风险（批量核销待批） | 待确认清单排查 / 卡片口径 / 数据治理排期 |
| [plans/2026-12-02-pending-linkage-lane-analysis.md](plans/2026-12-02-pending-linkage-lane-analysis.md) | 本批任务包分析：问题归属、类别聚合、改动面/依赖、串并行、验收判据、门禁预检（G-010/012/013/031/047/052/055） | 评审 / 复盘 / 后续批次排期 |
| [ops/2026-12-03-pending-drift-inventory.md](ops/2026-12-03-pending-drift-inventory.md) | 待确认「本地已有仍 pending」分类清单（v0.256 权威字段：719 漂移 / 安全子集 391；CSV 明细） | 数据核销审批 / 待确认治理 |
| [ops/2026-12-03-pending-resolve-local-runbook.md](ops/2026-12-03-pending-resolve-local-runbook.md) | 维护 op pending_resolve_local 运行手册：契约/安全判据、dry-run 预期计数（391/分类/排除）、apply（备份+审计）、状态分布与周巡检验证、一条 SQL 回滚、错误码处置 | 生产 dry-run/apply 执行 / 回滚 / 交接 |

## Win 便携配置收口（2026-12-04，v0.264.0）

便携版数据目录/下载目录、网络探测目标与超时、`.env` 来源三类硬编码收口；含企业网封端口
误判离线的可配置解与排障手册。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [ops/2026-12-04-win-portable-config-runbook.md](ops/2026-12-04-win-portable-config-runbook.md) | 便携配置运行手册：数据/下载目录定位与排障、网络探测目标/超时/周期改法与验证、环境文件来源与优先级、自更新边界、一键回归 | 现场排障 / 企业网配置 / 升级迁移 |
| [plans/2026-12-04-win-portable-config-analysis.md](plans/2026-12-04-win-portable-config-analysis.md) | 本批任务包分析：问题归属、类别聚合（同类复核范围）、改动面/依赖、串并行、验收判据、门禁预检 | 评审 / 复盘 / 后续批次排期 |

## Win 端硬编码数据审计（2026-12-04）

对 pilotstd/ui/**、pilotstd/platform/**、main.py、desktop/spec 的硬编码数据（视觉令牌第二色源、便携路径、i18n 漏网文案、默认值第二真相源、业务 URL/常量的、布局 magic number、打包清单）做审计与分类，给出优先级、文件:行证据、并行/串行拆分与门禁预检。

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [plans/2026-12-04-win-hardcoded-data-analysis.md](plans/2026-12-04-win-hardcoded-data-analysis.md) | 6 类硬编码清单（实测计数/位置/sample）、Web↔Win 语义色漂移对照、5 条修复 lane 与依赖图、验收与 G-010/013/031/047/055 预检 | Win B5 视觉收口 / i18n / 便携路径 / 默认值治理 |

## 盘点 v2（2026-12-12）

| 文档 | 内容 | 适用场景 |
|---|---|---|
| [audits/2026-12-12-inventory-v2.md](audits/2026-12-12-inventory-v2.md) | 9 对象 × 8 动作 × 2 列（跨表一致/引用可信），36 个合法组合 / 72 格；分布 有68/无4/不适用0；P2-22/P2-23 明确列入 | 账本一致性盘点 / P3 修复排序 / 审计复核 |

| [audits/2026-12-12-entrypoints.md](audits/2026-12-12-entrypoints.md) | 五类写入口清单：84 HTTP 非 GET / 12 job / 7 op / 17 scripts / 10 worker+36 handler；W2 12 域边界 | 入口盘点 / W3 矩阵前置 |
