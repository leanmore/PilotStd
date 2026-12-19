# 注释治理阶段 B（2026-12-19）：全量 triage、375 A 分批与 G-064 全仓门禁

> 基准：`origin/main @ 858d897f82152e4fdcf850949428d1c8e74c7ef8`（阶段 A 清单/报告头已补记）。
> 本页随 G-064 门禁 PR 入库；分模块注释 PR：A1a #252、B1 #253、B2 #254、B3 #255、B4 #256。
> **只改注释 + 门禁/规范文档，不改可执行逻辑**；四发现仅登记台账（OBS-04..07），本批不修。

## 1. Step 0 全量 triage（4,273/4,273）

- 4 个只读子智能体按模块逐条判（G1 1,148 / G2 1,078 / G3 997 / G4 1,050），A 必须给 base 代码行/文档/测试
  依据与具体 why 建议；机器 `one_line_why_draft` 未输入、未进代码。
- 首轮 A156/B1508/C2609。复核 B 边界（真实业务/数据代价）升级 272 条（G1+88/G2+114/G3+45/G4+25）。
- **最终 A=428 / B=1,236 / C=2,609**；428 A 全部有依据/建议，B/C 逐条带理由。

## 2. Step 1 只写 A：375 条余量分四批（A1a 试刀已完成）

| 批次 | PR | 范围 | A | 文件 | 首轮独立抽检 | 重写后 |
|---|---|---|---:|---:|---|---|
| A1a（试刀） | #252 | core/db+config | 53 | 15 | 18抽：14属实/2泛泛/2编造=22.2% 打回 | 二轮5.56%；4条终检4/4属实 |
| B1 | #253 | core 其余 | 60 | 26 | 15/0/3=16.7%；must CG-0993、CG-1329、CG-1060 | 重写，3/3复核属实，0% |
| B2 | #254 | query/monitor/platform/wechat_ip/scan | 89 | 48 | 16/1/1=11.1%；must CG-2436、CG-1979 | 2/2复核属实 |
| B3 | #255 | announcement/announce/download/ui/web/tasks等 | 96 | 52 | 15/0/3=16.7%；must CG-3942、CG-2966、CG-4192 | 3/3复核属实0% |
| B4 | #256 | manager/docker/scripts/run_batch_tests | 130 | 68 | 17/0/1=5.56%；must CG-0263 | 复核属实 |

- A1a/B1..B4 合计 **53+60+89+96+130=428 A**（A1a已在v05后续PR审过并合并；余375即上表）。
- 每批写作建议由子智能体先按上下文产出（不署名/不提交），执行岗应用；首轮抽检打回/保留意见逐条重写：
  删除与代码矛盾的动机（如“新库已有列”“无保存按钮却称点保存覆写”“读接口命中旧缓存”等），改为真实触发、
  正常路径与代价；无依据的阈值写“依据待作者确认”。没有把泛泛/编造留入代码。
- 每批改动文件 Python raw `ast.dump(include_attributes=False)` before==after；Web 仅新增/改 `//`（检查 diff）；
  `ruff check` 改动 Python 0；A1a 相关 config/db/migration 54 文件 **459 passed**，其余各批全仓 CI 绿后合并。
- 仅注释之外的必要同步：各模块架构文档、announcement/download pipeline、gates/README、capabilities registry
  的自动生成行号同步（E-1/G-031 门禁要求，非逻辑变更）。B4 与 B3 的 registry 冲突以重新生成解决。

## 3. 四发现（只登记台账，本批不动逻辑）→ OBS-04..07

| 编号 | 发现 | 依据/影响 | 处置 |
|---|---|---|---|
| OBS-04 | 迁移锁无心跳：锁文件写入 PID 即关闭，无 utime/心跳刷新；`STALE_LOCK_SECONDS=30` 与等待 timeout 同值，>30s 长迁移锁可能被后来者当陈旧锁删除并接管 | `pilotstd/core/db/database.py:58-80`；v57 分批回填可能超过30s。并发迁移互斥存在误接管风险（根治需心跳） | 本批仅用注释如实披露；不改逻辑不排期 |
| OBS-05 | `config/migrate.py` 删除明文备份失败仍报“plaintext backup removed”且 `migrated=True` | `pilotstd/core/config/migrate.py:85-97`：`os.remove` except 仅 warning，report.error 文案却称已删除；磁盘可能残留明文备份，安全风险被掩盖 | 登记；本批只写注释点出残留，不改逻辑 |
| OBS-06 | `retry_drain.py:174` 条件 `snapshot is not None and not is_online` 与同文件152-153 docstring“快照未知(None)=不消费”相反：None 时仍消费失败队列 | CG-3012；代码/docstring矛盾，原因待作者确认，可能离线失败任务在状态未知时被消费 | 登记；不擅改条件，注释标待作者确认 |
| OBS-07 | 前端改密只校验 `<4` 位，后端要求 `≥8` 且字母+数字（前端宽松预检，真正拒绝在后端） | `web/src/views/settings/SettingsTabUsers.vue:102` vs `docker/users.py:23,162-169` / CG-4267；可能误导用户以为4位即可 | 登记；不改逻辑 |

## 4. G-064 全仓意图注释门禁（阻断级）

- 新增 `scripts/check_g_064_intent_comments.py` + `scripts/_intent_comments_web.cjs`（TypeScript Compiler AST）：
  复用阶段 A 候选口径，Python 829 + Web 161 生产文件，全仓不为 diff（未改旧行也扫）。
- 候选须①紧邻 why 线索或显式 `# 无需注释: <理由>`（非空）；或②命中 `scripts/intent_comment_baseline.json`
  的 file+代码指纹（**不按行号**）且记录 decision=C/决定不写 B + reason。
- 基线由全量 triage C 2,609 + B 1,236 生成；同文件相同代码指纹折叠为 **3,339 唯一 key**（506 折叠；
  仍只含 C/不写 B，每条带理由）。**只减不增**：相对 base-ref 新增 key 默认 exit1；PR 书面理由+评审后
  维护者设 `INTENT_BASELINE_APPROVED=1` 且新条目带 `review` 才放行；行内豁免在 PR diff 评审。
- 强度：阻断级，接入 CI `test-frontend`（有 Node+TypeScript 依赖）与 `.husky/pre-commit`；接线见 gates.md。
  G-012 3% 密度保留防裸代码，明确不是质量指标、不调高、不做注释率考核。
- 全仓实跑（含新门禁自身 15 个候选，均写 why）：**candidates=4,288 / comment_why=1,221 / inline_exempt=0 / baseline=3,067 / violations=0**
  （基线中已写 why 的项优先走注释）。原盘点 4,273（428 A 100% 有注释；B/C 留 triage 结论/基线；Web 348 + Python 生成本轮一致）；门禁脚本自身亦受同一 why 规则约束。
- 受控测试 `tests/test_check_g_064_intent_comments.py` 6 passed（候选/why/行内豁免需理由/B,C基线/
  fingerprint稳定性/只减不增+approved+review）；反例：新增无注释守卫 exit1，加 why 或豁免后 exit0。
- 规范/模板：`docs/reference/coding-standards.md` 新增“分支意图注释（G-064）”三句规则；gates.md 新增
  G-064 行/详情/变更记录；`.github/PULL_REQUEST_TEMPLATE.md` 新增 why 勾选；governance README/ISSUE_LEDGER 同步。

## 5. 验收状态

- A 清单 428：100% 已写 why（或审计指出后改判 B/C 重新留理由：本轮没有 A 改判，只修正错误注释）。
- 4,273 每条有 A/B/C 结论；基线仅 C/不写 B 带理由；新增门禁上线全仓 0 违规、阻断级。
- 只动注释（各批 AST 全等 + Web仅//）；全仓测试由各 PR/main CI 结果留痕（已知 `test_query_four_kinds_ui`
  为既有偶发 flaky：PR #252 两次 coverage 仅此项红，其余 1370 passed；以重跑/main CI 为准）。
- 文档：coding-standards / gates.md / PR 模板 / 任务记录与台账齐；base_commit 已回写阶段 A 清单与报告。
