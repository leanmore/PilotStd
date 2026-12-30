# P2-06 收口补充（2026-12-29 闭环）

- 本文件为 `p2-06-backfill-report.md` 的收口补充；原报告保留为历史（其“当前 UI 提示仍为旧口径”的描述在本次收口后已更新）。
- 原实施/证据结论不变：`b_backfill.py` + `archive-pdf-backfill` CLI；全新临时历史库 30 样本**全量回填 30/30 候选**；28 COMPLETED + 2 PARTIAL；619 文本行/514,226 字符；失败页 S25 p5、S28 p2/p4；墙钟 1575.428s；复跑 0 候选/already_indexed=30；源/库 SHA 不变、integrity ok；`tests/unit/archive_pdf tests/cli` 229 passed（新增 17 例）。**临时实例，不是生产/真实用户库。**

## 1. 收口时新增的验证与口径

1. **UI 覆盖提示更新（Win + Web 三语）**：`aggregate_search.local.scope_hint` 更新为“本地正文检索覆盖已处理及已回填文件；未回填的历史文件不会出现在结果中”（zh_CN/zh_TW/en），Win `aggregate_local_pdf.py` 与 Web `AggregateLocalPdfHits.vue`/locales 同步；旧 2026-12-27/28 历史证据中的旧提示不改。
2. **Win 真实入口（CUA，回填 30 样本库）**：`管道材料` 本地 5 条（HG/T 20646.4-1999，页 4/5/3/1/2）、状态“现行”；覆盖率“已索引 30/30 份 PDF（619 页）·B 作业：完成 28、部分 2、跳过 0、失败 0、待处理 0、处理中 0”；打开首条→SumatraPDF 进程目标为该回填库 HGT PDF；刷新后仍 5 条且外部未重跑（`win-final/04-*`、`win-cua-report.md` §A）。环境 `C:\Temp\pilotstd-win-envs-20261229\env-backfill30`，临时 DB 为回填库副本，配置仅临时路径。
3. **Web 真实浏览器（回填 30 样本库副本）**：`web-e2e/` 以回填库为数据（`管道材料`=5、`压力容器`=12、`GB/T 9019`=6、`吊车`=1、`ZZZ不存在的检索词`=0），真实登录/聚合/本地命中/打开/覆盖率/状态/刷新全部通过；数据 SHA/行数运行前后不变（`web-e2e/README.md`、`raw/*`、`data/post-run-check`）。
4. **恢复/回滚**：回填只写五表；无自动删除命令；生产回滚按运行前 DB 备份/副本恢复；M1/M3 原临时库未被写入。

## 2. 披露（保持透明）

- 构建 harness 初版曾仅更新真实 `data/config.json` 的 mtime 并生成 `.bak`；内容一致、已恢复 mtime/删 `.bak`；真实 `pilotstd.db` 未打开/修改。原报告 §4.7 已记录，本次收口复核再次确认。
- 回填验证为**临时 30 样本库全量**；真实生产/用户库历史全量回填**未执行**（需按上线流程备份并申请窗口）。
- 回填不重试既有失败页（S25 p5、S28 p2/p4 保留 B 既有页级失败语义）；崩溃于单文件事务中可能留下 `PROCESSING`，需既有 B 恢复/对账；未新增跨进程锁（与 B worker 并发依赖既有 job_key/状态幂等）。
- 新覆盖提示/新字段/新 CLI 的契约见 `docs/plans/2026-12-27-archive-pdf-data-model-contract-v0.1.md` v0.8 §11；方案 v1.29 §5.12；清单 v1.2 P2-06；总报告 §3/§4.5。

## 3. 证据

- `p2-06-backfill-report.md`、`p2-06-backfill-result.json`、`rerun-report.json`、`dry-run-report.json`、`backfill-report.json`、`backfill-log-excerpt.txt`（原实施证据）
- `win-final/04-local-hits-backfill30-redacted.png`、`win-cua-report.md` §A（Win 真实入口）
- `web-e2e/README.md`、`web-e2e-result.json`、`raw/*`、`data/data-source-manifest.json`、`data/post-run-check.json`（Web 真实浏览器）
- `docs/plans/2026-12-29-archive-pdf-win-aggregate-local-hits-closure-report.md` §4.5/§4.1/§4.3
