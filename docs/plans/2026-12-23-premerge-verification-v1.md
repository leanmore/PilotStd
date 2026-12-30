# 合并前验证批 V1 任务包分析（2026-12-23）

> 用户已批准：T1 Win 本地 OCR 查实/修复（疑似已发布缺陷）、T2 制度文件 OCR 接通（P4 补口，先红后绿 + 质量门）、T3 真实 LLM 冒烟准备。PR #271 保持 open，不合并、不 tag、不 Release、不部署、不写生产、不开调度。
> 本文件只做建图/口径留痕；不替代各线证据。能力地图回写：`docs/plans/2026-12-23-capability-map-v1.md`（L5-01 / L4-28 / L4-21）。

## 1. 节点/依赖/隔离

| 线 | 基线/分支 | worktree | 依赖 | 关键路径/交付 |
|---|---|---|---|---|
| T1 Win OCR | `origin/main@4d55d4ef` → `fix/win-local-ocr` | `D:\PilotStd-wt\win-local-ocr` | 只依赖 Release v0.281.0 exe + 本地重打包 | 先做：实测 exe → 证缺陷 → 补 Win 依赖/spec → 本地重打包 → 真 exe 重测 → 文档 → push + 独立 PR + CI 绿（停合并前） |
| T2 制度 OCR | `feat/legal-p5-entry@438642c9` → 提交回该分支 → 合入整合分支 | `D:\PilotStd-wt\legal-p5-ocr` | 复用公告域 OCR 工厂；不依赖 T1 先完成；Win 行为依赖 T1 是否发布 | 先红后绿测试；扫描 PDF OCR 质量门（结构恢复率/逐字引文/表格公章页眉页脚/耗时）；通过才接通，不通过维持 unverifiable；推 P5 → 合入整合 → PR #271 更新；质量证据 |
| T3 真实 LLM | `ba0c2dba` → `feat/legal-llm-smoke` | `D:\PilotStd-wt\legal-llm-smoke` | 仅需已有 P3/P4/P5；无凭据不阻塞 | 冒烟脚本 + 步骤文档 + 临时库/合成样例/低预算/llm_call_log；无凭据标“等用户提供”，不伪造真实结果 |

**并行/串行**：T1 与 T2/T3 文件/worktree 完全隔离；T2 与 T3 各用独立 worktree/branch，由 root 负责合入整合分支并复跑 CI；能力地图由 root 统一回写。

## 2. 不变量/红线

- PR #271 不合并不发布；T1 PR 停合并前等放行；T3 云端只允许合成样例，不得发真实制度文件/密钥；所有临时 DB/路径隔离，不写生产、不注册调度。
- 不替用户做减法：质量不达标写不达标；OCR 质量门全过才“接通”；未验证标未验证。
- T2 不新增迁移/设置键/调度；不放松 quote 逐字硬校验；不另写 OCR；不改 P1–P4 已验证语义（若发现缺陷另列）。
- T1 若 exe 体积增量 >200MB 或打包不可行 → 停下带方案回报；本轮实测按预期先证伪再修。
- 既有门禁/文档联动：scripts/CI 变更需 gates/README/ci-lessons；G-052 计数；PR CI 必绿。

## 3. 验收/证据

- T1：Release 资产 SHA256 对页；真实 exe 启动 + Settings→OCR→本地优先 + 扫描 PDF 解析/provider 状态/日志（截图/日志）；缺陷证据 → 修复分支 → 新 exe 体积增量 + 真 exe OCR 出文本证据；文档同步；PR CI 绿。
- T2：新增/改测试先红后绿；扫描 PDF OCR→条款结构恢复率实际数字；OCR 文本支撑 quote 逐字子串校验证据；表格/公章/页眉页脚干扰；单份耗时；通过/不通过结论；证据路径；PR #271 更新。
- T3：脚本/步骤文档；无凭据则明确阻塞项；有凭据才跑真实审查并记录调用日志、预算消耗、硬校验结果、人工评一条；全程仅合成样例。
- 结论与未验证边界回写能力地图三行与各线证据文档。


## 4. 执行结果（2026-12-23 收口）

- **T1**：证实 v0.281.0 已发布 Win exe 本地 OCR 不可用（模型可装、运行库缺）；修复分支 `fix/win-local-ocr` → PR #272（head f0f516eb，v0.282.0，+61.2MiB）；旧 exe 公告域扫描 PDF 0 条、新 exe `OCR complete 1/1 110 chars`→`announcement_record=1`；CI 全绿（run 51340377418），**停合并前**。
- **T2**：`feat/legal-p5-entry@112eb193` 合入整合 `4b2aae90`；真实 RapidOCR 2 页 300dpi 合成扫描制度质量门通过（结构 6/6、逐字 6/6、干扰 0、中位 11.74s）；`parse_policy` 无文本层分支接通、短码/结构闸/回退；无新设置键/迁移/调度；随 PR #271。
- **T3**：`feat/legal-llm-smoke@332567b3` 合入整合 `65926334`；脚本/步骤/单测/证据就绪；无凭据阻塞（Ollama 不可达、无 key），未执行真实调用；mock 自检仅逻辑验证；真实质量未验证。
- **PRs**：PR #271（head `22dfa4f9`）CI **success**（run 51337229368，全绿）；PR #272 CI **success**（run 51340377418）；均 open、未合并；main 未动；无 tag/Release；两 PR 同为 0.282.0，合并需先合一方后 rebase 另一方并合并 CHANGELOG，且遵守 main push CI 并发纪律；最终放行后再合并/发布。
- **能力地图**：`docs/plans/2026-12-23-capability-map-v1.md` L5-01/L4-28/L4-21 已按实测回写；证据 `docs/audits/evidence/2026-12-23-premerge-v1/README.md` + T1/T2/T3 分目录。


## 5. 放行执行（2026-12-24）

- Step1：无并发 push run → 合并 PR #272 (`dc394796`) → main CI `51463381653` success（version/exe/docker）→ Release **v0.282.0** 可见，资产 sha256 `f9bd925d…f58e`。
- Step2：DeepSeek 真实冒烟（合成样例、key 仅 env）→ r2 2/2 invalid_output 诊断 v1 prompt 缺 `policy_clause_id` → prompt v2 修复（未放宽硬校验）→ r4 completed、2/2 finding、0 invalid、预算 2/1643、cached=false；人工质量评 AI-assisted；无金集真实质量 unverified。
- Step3：#271 rebase 到 `dc394796`，bump `0.283.0`（CHANGELOG 按版本重排）；PR CI `51468970803` 全 success。
- Step4：无并发 push run → 合并 PR #271 (`7ed26b18`) → main CI `51471074959` success（version/exe/docker）→ Release **v0.283.0** 可见，资产 `PilotStd-v0.283.0-win64.zip` 246,461,804 bytes，sha256 `4368a2b8…6876`；生产仍 v0.279.0 未部署；未开调度/不跑全量。
- 文档批：v1.0 修正 L4-18 残留；v1.1 三轴（发布/质量/范围）+证据/验证日期/commit + YAML SSOT + 四张清单；T1/T2/T3 逐行回写，v0.282.0 发布后改 L5-01、v0.283.0 发布后改 T2/T3 相关行；`check_capability_map.py` 仍缓。
