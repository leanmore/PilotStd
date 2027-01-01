# 治理运行观察记录 · 第三轮（2027-01-01）

> 使用 `docs/templates/governance-review.md` 填写。窗口：PR #293（GOV-01/02）、#294（Release Record）、#295（GOV-03a）、#296（GOV-04）及 Release Record 首次真实自动触发。不含 GOV-06（进行中）与最终发版。

## 基本信息

| 项 | 内容 |
|---|---|
| 记录日期/窗口 | 2027-01-01；PR #293–#296；Release Record run `53149207691` |
| 覆盖任务 | 本地任务历史时间与运行维护标签 query；发布后自动记录；Win 日期显示本地化；缓存配置/维护归属拆分 |
| 记录人 | 本轮执行/复核（含子代理实现与 root 复核） |
| 适用范围 | Web 任务/监控/设置、Win UI 日期显示、CI 自动化、文档/治理；不含生产写与部署 |

## 1. 运行了什么

- **事前**：四项各有设计说明：`2027-01-01-web-history-and-monitor-query.md`、`2027-01-01-release-record-automation.md`、`2027-01-01-win-datetime-display.md`、`2027-01-01-cache-ownership.md`；GOV-03 先做只读审计（20+ 显示点），GOV-04 按入口地图原则先做 IA 决定，GOV-06 另开只读/实现轮次。入口地图无新增页面/路由；GOV-05 做了平台边界判断。
- **事中**：i18n 三语同提交；声明式布局/复用组件；Win 日期用共享 `datetime_format` 并保留原始 ISO；缓存拆分沿用 `/api/cache/*`、admin 与审计；Release Record 用 `workflow_run`（`GITHUB_TOKEN` 发 Release 不触发 `release` 事件）和 GitHub App 短期令牌。
- **事后**：目标单测/全量 vitest（#296 报告 189 文件 1626 例）/GUI 回归/`ruff`/`mypy`/`vulture`/G-010/G-012/G-031/G-050/G-055/G-061/G-064/docs_sync_check/完整本地门禁/PR CI；#294 对 `v0.284.0` 真实 GitHub API dry-run；#294 合并后 Release Record 自动触发并跳过。
- **没有样本**：真实正式 Release 触发的记录 PR 与 auto-merge（REL-01）；生产回填/部署（窗口）；#295/#296 的真实浏览器/真实后端点击路径；Win 打包产物收集新模块。

## 2. 观察到的事实（带证据）

| 观察 | 事实/证据 | 影响 |
|---|---|---|
| 事前 intake 连续被使用 | 4 个设计说明均在实现前存在；GOV-04 明确“拆分为 CacheConfig + CacheMaintenance”，GOV-03 先审计再限定显示层，GOV-05 先做边界判断；GOV-01/02/04 有测试/门禁约束 | 事前模板不只用于“新页面”，也用于 CI 自动化、跨端显示、IA 拆分；但未做对照，不能证明减少返工 |
| 事后门禁抓到真实问题 | #293：G-064 抓到 `historyTime.ts` 新 guard 缺 why；#294：G-050 抓到 `except → return None`、G-012 抓到两个函数缺注释、docs_sync_check 抓到新 workflow 未同步 `docs/ci-lessons.md`；#296：删除旧组件后 G-055/G-064 基线需只减不增清理 | 门禁有效；但“改 workflow/scripts 需先想 docs_sync/G-012/G-050”未被事前清单显式提示，导致多轮修正 |
| 范围误判被审计修正 | GOV-03 原登记“Win 日期未审计”；审计发现不是 0 处而是 20+ 处用户可见时间；最终拆成 GOV-03a（显示层）+ GOV-09..GOV-12；另发现 2 项无关 GUI 基线失败（GOV-13） | 没有把“审计”写成“修复”，也没有把剩余项静默丢掉；全量 Win 回归仍需后续 |
| Release Record 触发/身份链路真实运行 | 首次自动 run **`53149207691`**：App token 生成成功、job 结束 `Token revoked`，脚本输出 `status=skipped ... tag v0.284.0 指向 6d17740d9542，不是本次提交 5b1219c2cd39`；另一 run `53150936588` 因触发 CI 被后续 push 取消而 job 条件跳过 | 触发、Secrets/安装、skip 幂等已真实验证；**PR 创建/auto-merge 仍待真实 Release（REL-01）**，dry-run 不能代替 |
| 真实浏览器/后端路径缺失 | #296 子代理明确未启动后端，真实 `/settings`、`/monitor/tasks` 点击/清理未跑；#295 未做人工视觉/打包收集；#293 未在真实浏览器跑切换语言（由组件测试覆盖） | 只能写自动化与构建验证通过，不能写“真实路径已验证” |
| 平台边界（GOV-05） | Win 是本地独立应用：有本地 `TaskScheduler`（轮询本地队列）、任务中心、备份/清理；Web 的调度/健康/维护操作依赖服务端 DB/APScheduler 与 Web 管理员会话，Win 无远程连接/认证模型 | 决定不把服务端运维面复制到 Win；在入口地图与台账写明边界与本地对应能力，避免伪造对齐 |
| 基线只减不增可执行 | #296 删除旧缓存组件后：G-055 C 567→565、G-064 基线 3066→3064；G-031 登记了基线联动；无新门禁 | 删除旧组件/旧实现可以减少维护负担，但必须先查基线引用 |

## 3. 判断：问题出在哪一层

- [x] **承载物缺口（事前清单不完整）**：feature-intake/任务流程没有提醒“新增/修改 workflow 先看 docs_sync_check 的 `docs/ci-lessons.md` 要求”“新脚本函数先看 G-012/G-050/G-064”。门禁最后拦住了，说明自动安全网有效。
- [x] **规则没有被执行/没有被读到**：新 guard 缺 why、新函数缺注释、`except → return None` 都是已有规则；按门禁修正即可，不新增规则。
- [x] **范围/边界判断变化**：Win 日期审计把“小审计”扩大为 20+ 显示点并拆项；GOV-05 由“能力缺口”明确为“平台边界决定”。
- [x] **已按规则执行且有效**：事前说明、入口地图检查、i18n/Schema/共享组件复用、PR CI 必需检查、App 令牌/auto-merge 设置均实际生效。
- [ ] 外部环境/任务类型变化：CI 自动化是新任务类型，暴露了 docs_sync 额外联动；已按本条记录前移。

## 4. 修正决定

| 观察/根因 | 修正动作 | 改变的承载物 | 负责人/触发条件 | 证据 |
|---|---|---|---|---|
| 新 workflow/scripts 多次门禁返工 | 前移环境前置：.github/workflows 改动同时看 `docs/ci-lessons.md`；新脚本先跑 G-012/G-050/G-064 | `docs/governance/task-lifecycle.md` 环境细则 + 治理 README（G-031） | 本轮；每次改 workflow/scripts | 本记录与 review-03 PR |
| GOV-05 能力缺口 | 决策为平台边界：Win 不复制服务端调度/健康/维护面；本地任务中心/备份/清理为本地对应；如要远程运维需另立远程连接/管理员认证设计 | `docs/reference/ui-surface-map.md`、开放项台账（GOV-05 关闭） | 本轮；用户若要求 Win 远程运维时重开 | 本记录与 review-03 PR |
| GOV-03 剩余项 | 拆为 GOV-09..GOV-13 并保留触发条件；不把显示层修复写成“Win 日期全清” | 开放项台账 | 本轮 | 本记录、PR #295 |
| REL-01 真实端到端 | 保持开放；下一次正式 Release 后核对自动 PR/CI/auto-merge；失败按 reference 排查 | 开放项台账 | 下一次正式 Release | 本记录、首次自动 run |
| review-02 main CI 记录时仍在运行 | 回写为最终 success（13 success / 2 skipped） | `docs/plans/2027-01-01-governance-review-02.md` | 本轮 | main run `53140509137` |
| 不调整 | 不新增门禁；不改 G-064/G-050/G-012 扫描逻辑；不为 Win 增加服务端 API 客户端；不绕过真实浏览器验证缺口 | — | 观察/触发时再评估 | 本记录 |

- 本轮不调整的项及理由：不把 dry-run 当真实发布验证；不把子代理报告的全量测试当真实浏览器/生产验证；不把 GOV-06/GOV-05 混入本批结论。
- 仍开放项：GOV-09..GOV-13、REL-01、GOV-06（进行中）；GOV-14? 若未来需要 Win 远程运维，按新增能力另立 intake。
- 下一次观察重点：GOV-06 回填 Web 控制/监控安全性（dry-run/单飞/审计/后台线程）；正式 Release 的 REL-01 端到端；生产部署窗口授权；真实浏览器路径是否补跑。

## 5. 结论

- **规则是否在真实任务中被使用**：是。四项任务均有事前 intake；GOV-03 有真实审计、GOV-04 有 IA 决定、GOV-05 有平台边界判断；Release Record 用真实 GitHub API dry-run 与真实 Actions 触发验证了触发/身份/跳过，未把 dry-run 写成真实 Release PR。
- **是否减少同类问题/提前发现时点**：门禁抓到多处真实缺口（G-064/G-050/G-012/docs_sync_check），说明事后安全网有效；但“减少返工”仍无可量化对照，不能写“治理有效”总体结论。新 workflow 引发的 docs_sync 返工已前移为环境前置。
- **什么情况下需要重新审视本框架**：GOV-06 出现权限/审计/并发问题；正式 Release 的自动 PR 失败；真实浏览器/生产验证暴露自动化测试未覆盖的行为；同类门禁返工再次出现（GOV-07）。
