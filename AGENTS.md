# AGENTS.md — PilotStd 执行约束

> 启动时自动加载。L0 必读；L2 按任务类型触发；L3 需要时查。7.1/7.2 是 G-037 硬依赖，勿删勿移。

## L0-0 元规则：先理解，再建模，再动手

**先理解再执行**：收到指令先弄清目标、输入内容与预期结果，再选择处理方式；关键信息不清或有歧义时，先向用户确认关键细节，不得自行假设后直接生成。

任何任务包到手，第一动作是建图：节点 / 依赖 / 关键路径 / 并行组，据此定顺序与隔离（分支 + worktree）。凭感觉开干 = 违规。
三个判据：主线自己串、不停等；同类问题扫全类、不只修样本；看关键路径、不看忙碌程度。
转串行：协调成本 ≥ 并行收益；同文件 / 同门禁窗口 / 同审查人 → 串行。
**完成 = 执行 + 验证 + 撤销 + 留痕**；缺“撤销”的动作不算动作。适用范围：动数据/动生产的动作需四段；只读动作需执行、验证、留痕三段。
**先守不变量再修现象**：每次改动先说清它保护或破坏了哪条不变量。

**记录层 / 执行层**：`main` 是记录层，支线是执行层。执行层临时产物只需有记录可查：结论汇入 `main` 后，过程稿可随支线清理，不做全量保全，也不逐项登记不可恢复删除。
**全集范围**：治理之后，“本地是全集”只对 D 盘主目录（`D:\PilotStd`，含其未提交工作）成立；其他工作树是加工区，内容以 `main` 为准。新建工作树统一放在 `D:\PilotStd-wt`，不得建在 `%TEMP%`（`C:\Temp` 会被系统临时清理周期抹除）。
**临时目录**：用户级 TEMP/TMP 已迁至 `D:\PilotStd-tmp`（不再受系统自动清理管辖）。测试/构建临时目录按 `docs/ci-lessons.md`「2026-12-31 阶段四：D:\PilotStd-tmp 的回收责任与 10GB 告警线」的回收命令定期清理（仅 `pilotstd_*` / `pilotstd-*` / `pytest-of-*` 且早于 7 天）；总体积 ≥10GB 时先回收再继续。（匹配边界与 `pytest-of-` 归属见同节；`scripts/check_all.sh` 收尾会只读打印当前体积）
**版本锚点**：版本追溯锚点一律以 tag 承载，不依赖分支存续；长期保留分支的收尾与历史锚点说明见 `docs/ci-lessons.md`「2026-12-31 阶段四补充 D：tag 锚点约定（自动删头分支之后）」。

## L0 红线（违反即事故）

1. **生产**：不写生产库、不重启服务、不改容器；要窗口。
2. **门禁**：不绕过；不用 `noqa`/`skipif`/`continue-on-error` 掩盖失败。
3. **凭证**：不打印、不写文件、不提交；GitHub token 用 `git credential fill` 读。
4. **推送**：未经用户同意不 push。
5. **结论**：无证据不下根因；不凭记忆、不脑补项目历史与代码。
6. **发布口径**：“已发布” = Release 页可见；流水线在跑只写“已触发，预计 X 分钟”。
7. **计划不是事实**：定时任务、未合并 PR、未完成验证，不得写成“已完成”。
8. **未验证标注**：无独立证据写“未验证”，不写“可能 / 应该”。
9. **不替用户做减法**：不擅自暂缓、降级、“后续观察”；优先级只排序。
10. **边界**：分析岗不写码、不部署；执行岗不替决策岗拍板。
11. **版本**：只信 `/api/health` 的 `version` / `schema_version`；本地 tag、`VERSION` 不作部署证据。

## L1 流程（每个任务必走）

**接包第一动作**：写《任务包分析》，7 项缺一不开工——归属（模块/目录/端点）/ 类别聚合（类内还有多少同类）/ 改动面与冲突点 / 并行串行与关键路径 / 验收方式（必须含“在真实路径跑通一次”：走 HTTP 路由或真实入口；数据类在副本库跑通 apply + rollback）/ 门禁预检 / 发版口径（本批是否完整、可合并的在途项、预计几版；单独发必须给出“正在造成的损失”；细则见 `docs/onboarding/31-scheduling-model.md` 第五节）。
**执行契约**：分析先行 → 建图排程 → 同类复核 → 排期并入（不暂停、不推后）→ 全量不暂缓 → 汇报按颗粒度。
**6 闸门**：G0 分诊 → G1 取证（1 文档 + 1 运行证据）→ G2 假设（可证伪）→ G3 变更（最小 diff；逻辑/数据先写失败测试；先搜再建）→ G4 验证（命令跑过、输出看过）→ G5 收口（回写 08/26/27）。
**停止条件**：无证据不下结论；生产写/重启要窗口；需求有歧义只问最关键的一个；跨 3 模块或改 schema 先出方案；测试失败不进下一闸门；文档未回写不算完成。
**开工前**：`python scripts/find_docs.py "<关键词>"`，读命中 1~3 篇；交付写明“已查阅：路径 + 章节”。
**交付**：差异表（假设 vs 实测）/ 改动文件清单 / 验证结果 / 自审（红线·测试·文档·无关改动）；Conventional Commits 分组提交；临时文件写 `%TEMP%`，提交消息用 `git commit -F`。
**汇报颗粒度**：批次级（总数/失败数）→ 阶段级（卡点/耗时）→ 条目级（逐条 reason_code）。

## L2 场景表（命中才展开）

| 任务类型 | 必做 |
|---|---|
| 改任何源码 | G-010 行数档位：400~500 不许增长，>500 阻断 |
| 改 `web/` | 四件套：type-check / lint / test / build；新增/修改可见文案先定 key 再写模板，同提交补 `zh-CN`/`zh-TW`/`en`；Schema 字段的 `settings.<key>`/`_help`/`_placeholder`/`_options.<value>` 不直接依赖后端中文元数据 |
| 改 `scripts/` | `docs/governance/gates.md` → `docs/governance/README.md` 三级联动 |
| 改 `pilotstd/core\|manager` | 模块文档同批 + `generate_capabilities.py` |
| 改 DB/schema | `docs/architecture.md` + 迁移与回滚 |
| 改中文文案 | i18n 或 `# i18n-allow`（G-047）；新视觉字面量走 G-055 基线 |
| 发版 | 版本三处一致、tag 是 main 祖先、Release 页可见 |
| Win 打包 | spec hiddenimports + `scripts/verify_win_bundle.py` 产物校验 |
| 生产数据修复 | dry-run → plan_token → 备份 → 审计 → 单事务；副本库先跑通 apply + rollback 再上生产 |
| 文档引用 API | 路径必须真实存在（`tests/test_check_docs_drift.py` 校验 dead_api） |

## L3 参考（需要时查）

- 排期模型：`docs/onboarding/31-scheduling-model.md`
- 执行授权（三档）：`docs/onboarding/32-execution-authority.md`
- 按问题查文档：`docs/onboarding/00-how-to-use.md`
- 边界 / dossier / 实施记录：`docs/onboarding/08-known-boundaries.md` / `26-fix-dossiers.md` / `27-implementation-log.md`
- 编码规范 / 提交前清单 / CI 教训：`docs/reference/coding-standards.md` / `docs/reference/pre-commit-checklist.md` / `docs/ci-lessons.md`
- 门禁细节：`docs/governance/gates.md`
- 环境四档：开发（本地 + Mock）/ 验证（本地 + Vite + 局域网 Docker）/ 复现（旧 commit + 同 Docker）/ 生产（只读；写要窗口）

---

## 附：文档生命周期（G-037 依赖，勿删勿移）

### 7.1 读取侧（G-037 依赖，勿删）

本节是 G-037 的硬依赖：从下面这张“读文档触发条件表”提取路径，并与 `docs/index.md` 双向对齐。

| 触发条件 | 必须读取的文档 | 文档性质 |
|----------|---------------|---------|
| 涉及数据库/Schema | `docs/architecture.md` | 代码说明书 |
| 涉及公告解析/入库 | `docs/reference/announcement-pipeline.md` | 代码说明书 |
| 涉及公告来源判断 | `docs/reference/announcement-sources.md` | 代码说明书 |
| 涉及下载链/下载适配器 | `docs/reference/download-pipeline.md` | 代码说明书 |
| 开发或修改适配器 | `docs/reference/adapter-development.md` | 人的指引 |
| 涉及前端 UI 组件 | `docs/reference/ui-components.md` | 人的指引 |
| 涉及按钮/视觉规范 | `docs/reference/ui-system.md` | 人的指引 |
| 涉及健康检查/部署排障 | `docs/reference/health-check.md` | 人的指引 |
| 涉及 CI/CD 或门禁 | `docs/ci-lessons.md` | 人的指引 |
| 涉及门禁配置变更 | `docs/governance/gates.md` | 索引（G-031 强制同步） |
| 涉及架构决策 | `docs/adr/` | 索引 |
| 涉及技术债 | `docs/technical-debt.md` | 索引 |
| 查历史决策 / 准备改判 | `docs/DECISIONS.md` | 索引（唯一真相） |
| 编写新代码时 | `docs/reference/coding-standards.md` | 人的指引 |
| 提交代码前 | `docs/reference/pre-commit-checklist.md` | 人的指引 |
| 不确定下一步做什么 / 查排期 | `docs/ROADMAP.md` | 索引 |
| 不确定该读什么 | `docs/index.md` | 索引 |

### 7.2 回写侧

| 文档 | 对应代码范围 |
|------|-------------|
| `docs/architecture.md` | DB/Schema/API/整体架构 |
| `docs/reference/announcement-pipeline.md` | `pilotstd/announcement/` 状态机/流程 |
| `docs/reference/announcement-sources.md` | 来源/字段 |
| `docs/reference/download-pipeline.md` | `pilotstd/download/` 下载链路 |

---

> 长度预算：正文 ≤120 行、≤5500 字符。超了把步骤移进 playbook，本文件只留判据与入口。
