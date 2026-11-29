# 任务包分析：v0.226 收口 + 剩余推荐项（2026-11-29）

> 依据 AGENTS.md §0.0：多问题清单先出分析（归属/聚合/改动面/并行判定/验收/门禁预检），再执行。
> 当前处于「集成收口」阶段，本文件用于把剩余工作按 DAG + 限 WIP 排程，避免主线再次被并行写者阻塞。

## 1. 问题归属

| # | 事项 | 归属模块/目录 | 端点/文件 |
|---|---|---|---|
| A1 | 假红修复（scan 用例被 CI 全局 `STANDARD_ROOT` 覆盖） | tests | `tests/test_scan_and_index_diagnostics.py`（PR #81） |
| A2 | main push version job 前跳失败（0.224 vs 期望 0.216） | `.github/workflows/ci.yml` + scripts | `fix/ci-version-forward` lane |
| A3 | 通知颗粒度治理合并 | 通知模块 | PR #80 `pilotstd/core/notification/*` + announce |
| A4 | 数据对账 + SQLite 治理合并 | monitor/db | PR #73 `pilotstd/monitor/*` + 迁移 |
| A5 | 下载能力表 DB 三表（用户已批） | download + 聚合页 | lane `feat/download-capability`（C:\Temp\wt-cap） |
| A6 | 推荐#5 后台任务可观测性 / #6 下载链失败分类 / #7 聚合打磨 / #8 密钥治理 / #9 CI 提速 | 多模块 | 未启动，待 A1-A5 合并且当前无写者冲突后启动 |

## 2. 类别聚合

- **集成/发版类**：A1（假红）+ A2（version job）→ 直接决定「能否出 v0.226 镜像」；
- **已实现待合并类**：A3、A4（PR 都在合并队列，共同阻塞点＝CI 假红 A1）；
- **新实现类**：A5（lane 进行中）；
- **后续推荐类**：A6（按依赖顺序排队，不提前开 WIP）。

## 3. 改动面与依赖（DAG）

```
A1 (test fix, PR #81) ──┬──> A3 (notif PR #80 合并)
                        └──> A4 (data PR #73 合并)
A2 (ci version job) ─────────> main push CI 绿 ──> tag v0.226 + docker 镜像
A5 (download capability lane) ──> 独立 PR（依赖无，可与 A3/A4 并行）
A6 ──> 以 A3/A4/A5 合并且无共享写者为前置
```
- **关键路径**：A1 → A3/A4 → A2 → 发版 → 部署验证；
- 共享文件冲突点：A3/A4 都改 `event_spec_data.py`/`defaults.py`（但 A4 已 rebase 过 main 且仅剩自身事件注册，冲突概率低）；A5 独立（download/db/web 聚合页）。

## 4. 并行/串行判定

| 单元 | 判定 | 理由 |
|---|---|---|
| A1 | 串行先行 | 是所有 test-backend 假红的共同根因，必须先合 |
| A3/A4 | 串行合并 | 两者都触碰通知事件注册表 + 文档计数，避免互相 rebase 反复 |
| A2 | 与 A3/A4 并行 | 只改 ci.yml/version 脚本，与业务代码不冲突 |
| A5 | 并行 | 独立 worktree（download/db + 聚合页），与 A3/A4 写域不重叠 |
| A6 | 暂不启动 | WIP 上限已满（主线合并队列 + A2/A5 两个 lane）；等 A1-A5 收口 |

## 5. 验收方式

| 项 | 验收证据 |
|---|---|
| A1 | 模拟 CI 环境（`STANDARD_ROOT` 指向空目录）下 `pytest tests/test_scan_and_index_diagnostics.py -q` 5 passed；PR CI test-backend 绿 |
| A2 | 单测：前跳通过 / 版本回退失败 / CHANGELOG 缺失失败 / init 不一致失败；合并后 main push CI 的 version job 绿并产 tag |
| A3 | 通知回归 1169 passed；生产 7 日通知条数对比（合并前后）；`pytest tests/test_notification*.py` 绿 |
| A4 | 数据对账 43 passed + 通知 e2e 234；`check_all --ci` 绿 |
| A5 | 迁移幂等 + resolve 矩阵测试 + API 契约 + 聚合页 badge vitest；现有下载测试零回归 |
| 发版 | main push CI 全绿 → tag `v0.226.x` → docker 镜像构建成功 → `/api/health` 版本一致 |

## 6. 门禁与约束预检

- **G-013**：A1/A2/A5 都改测试/脚本 → 每个 fix 提交必须带测试变更（已遵守）；
- **G-031**：A2 改 `scripts/` → 同步 `gates.md`/`README.md`；A5 改 `pilotstd/download` → 同步模块文档；
- **G-047**：A5 新增 API 文案/日志按 i18n 规则；**G-051**：A5 只读 GET 端点不触发；**G-010**：A5 拆模块控制行数；
- **G-052**：每次合并后跑 `check_docs_drift.py --fix`（已实装），禁止手改计数；
- **版本纪律**：A3=0.225、A5=0.227、A4 合并时按 main 递增（0.226 或并入 0.225 之后），A2 为 `fix(ci)` 免 bump；
- **并发纪律**：同一时刻只允许 1 个写者做全量门禁/提交（Worktree 分支隔离；本阶段主线只做合并与 rebase）。

## 7. 执行顺序（本轮）

1. 合 A1（PR #81）→ 2. rebase/合 A3（#80）→ 3. rebase/合 A4（#73）→
4. 合 A2 → main push CI 绿 → 出 tag/镜像 → 5. A5 交付 → 合 → 6. 部署 + 验证 → 7. 启动 A6 队列。
