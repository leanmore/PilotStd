# M1 · Win 端真实入口验证报告（方案 A）

- 日期：2026-12-28；基线 `e516c7ee`；任务包 v1.0（v1.1 待回写）；执行规格 M1 v1.0→v1.1
- 环境：开发机隔离临时 worktree `C:\Temp\pilotstd-m1-win-20261228`（detached `e516c7ee`；`data/`、`logs/`、`m1-library/`、`m1-inbox/` 全部在临时 worktree 内）；`STANDARD_ROOT=<wt>/m1-library`；临时 `SUPERUSER`；CUA 操作真实 GUI；**不是目标生产部署验证**。
- 范围（2026-12-28 用户确认方案 A）：启动 → GUI 导入扫描 → GUI 归档 → B 入队 → worker → DB/index 终态。本地检索/打开 PDF 不在 M1（归 M2 Web）；Win 本地命中区/打开回调缺口另立待排期任务，不计 M1 失败。

## 1. 结论

**M1 方案 A 通过**：真实 `main.py` GUI 启动成功；CUA 在工具栏“导入”选择 `m1-inbox` 后扫描 2/2；**未查询**直接点工具栏“归档”；“保存完成”对话框显示 **“已归档 2 个文件，跳过 0 个。”**；归档日志显示 `archive_pdf 入队 ... created=2 existing=0 errors=0`；worker 在终态前持续运行，最终 2 个作业全部 **COMPLETED/B/INDEXED**、attempt=1；索引 11 行、3,911 字符；文件/元数据/源 SHA 均核对通过。等待终态后才关闭 GUI；无残留 PENDING/PROCESSING。

CUA 本次**授权成功、全程使用 CUA**，未降级 pytest-qt。

## 2. 隔离与预检

- 临时 worktree：`C:\Temp\pilotstd-m1-win-20261228`，HEAD `e516c7ee`；`m1-inbox` 有 S08/S12 冻结副本（原始文件名）；`m1-library` 运行前为空；临时 `data/config.json` 设 `appearance.skip_welcome=true`、网络探测仅 `127.0.0.1:9`（避免真实外网探测）；未复制/读取真实 `.env`。
- 运行前：无运行中 PilotStd；样本 SHA 与 manifest 一致（S08 `c1e75b03...`、S12 `968c4749...`）；启动使用 `D:\PilotStd\.venv\Scripts\python.exe main.py`。
- 启动：`12:37:10` 单实例锁、启动自检通过；`12:37:16` `PilotStd 启动完成`；`12:37:23` `archive_pdf worker 已启动: poll=5.0s batch=10`。界面显示“离线模式（只读）”（因探测目标为 loopback；不影响本地归档/队列）。

## 3. 真实 GUI 链路与时间线

| 时间（2026-12-28） | 事件 | 证据 |
|---|---|---|
| 12:37:10 | 启动自检通过、单实例锁获取 | `m1-run.log` |
| 12:37:16 | `PilotStd 启动完成`；窗口标题 `PilotStd — 标准文件管理工具` | 日志 + CUA 窗口树 |
| 12:37:23 | B worker 启动（poll=5s、batch=10） | 日志 |
| 12:37:44 | CUA 在“选择文件夹”对话框选 `m1-inbox`；扫描 2/2 成功，0 无法识别；表格显示 2 行“已扫描” | 截图 `screenshots/m1-01-scan-complete.png` |
| 12:37:57 | 直接点工具栏“归档”；`archive_pdf 入队 ... created=2 existing=0 errors=0`；“保存完成: 2 个文件, 跳过 0 个” | 截图 `screenshots/m1-02-archive-complete.png` |
| 12:38:16–22 | DB 观察到 worker 已认领（1 PROCESSING + 1 PENDING）、此时 text_index 0 行（入队不 OCR） | 只读 DB 轮询 |
| 12:38:25 / 12:38:26 | 两个 B 作业先后 `B 索引结束 ... status=COMPLETED` | 日志 |
| 12:41:15 | 终态后通过 CUA 关闭窗口；进程退出（background job exit code 0） | 日志 + 进程检查 |

**未先查询**：按调研建议扫描后直接归档，避免空结果/站点失败把行置 pending 而跳过归档；本次成功 moved=2。

## 4. 数据库/文件结果

| 样本 | 标准号 | 目标文件（临时库根） | 页 | 索引行 | 字符 | 作业终态 | attempt |
|---|---|---|---:|---:|---:|---|---:|
| S12 | GB/T 9019-2015 | `GB 国家标准/GBT 9019-2015 压力容器公称直径.pdf` | 6 | 6 | 2,173 | COMPLETED/B/INDEXED | 1 |
| S08 | HG/T 20646.4-1999 | `HG 化工/HGT 20646.4-1999 化工装置管道材料控制专业提出的设计条件.pdf` | 5 | 5 | 1,738 | COMPLETED/B/INDEXED | 1 |
| **合计** | — | — | **11** | **11** | **3,911** | **2/2** | — |

- DB 计数：`archive_pdf_job=2`、`archive_pdf_lineage=2`、`archive_pdf_attempt=2`、`archive_pdf_text_index=11`、`file_index=2`；作业全部 `COMPLETED/B/INDEXED`，无 PENDING/PROCESSING；attempt 均 `COMPLETED/B/INDEXED`、attempt_no=1。
- `file_index` 元数据：S12 → `GB/T, 9019, 2015, part=-1, 压力容器公称直径, 现行`；S08 → `HG/T, 20646, 1999, part=4, 化工装置管道材料控制专业提出的设计条件, 现行`。
- 索引版本 `b-text-v1:dfeda4fb8c2fe7dc`；配置快照 `dfeda4fb8c2fe7dca7b6112fdcae67e71f3382c5970bd64933e2c3ec49c19bbf`。
- `m1-inbox` 清空；2 个目标 PDF 存在；目标 SHA 与冻结原件一致（S08 `c1e75b03...`、S12 `968c4749...`）；冻结原件未变；源/目标 SHA 复核通过。

## 5. 聚合搜索入口与快捷键核查

- 入口确实存在且 manager 就绪后启用：工具栏 **“聚合搜索”** 按钮、**“工具 → 聚合搜索”** 菜单项；CUA 通过工具菜单成功打开窗口标题 **“聚合搜索”**。
- 窗口实际只有 **“合并结果 / 站点明细”** 两个页签；列头为外部站点 7 列（标准号/名称/状态/置信度/来源站/可下载能力/排序理由）；**没有本地正文命中区、没有本地 PDF 打开动作/回调**；本次未点搜索（避免网络动作）。截图 `screenshots/m1-03-aggregate-dialog.png`。
- **快捷键核实结果**：当前源码未发现 `QShortcut`、`QKeySequence`、`setShortcut`；工具栏按钮与工具菜单项未设置快捷键；工具菜单展开后“聚合搜索”项无快捷键标注。若把窗口内输入框 **Enter** 视为快捷键，其行为是（`returnPressed → start_search`）触发**外部站点聚合搜索**，不触发本地检索、不打开本地 PDF。
  - 结论：**未发现已绑定的键盘快捷键**；实际入口为按钮/菜单；如产品预期有快捷键，需后续确认/补绑（记入缺口）。
- 已确认缺口（不计 M1 失败）：Win 聚合窗口缺本地正文命中区、`search_local_pdf_text` 接线、打开本地 PDF 回调；待排期记录 `docs/plans/2026-12-28-archive-pdf-win-aggregate-local-hits-backlog.md`。

## 6. 关闭与残留

- M1 遵守“等终态再退出”：12:38:26 两个作业完成后，12:41:15 才关闭窗口；关闭后 DB 无 PENDING/PROCESSING，进程退出码 0，无遗留临时 worker。
- 已确认的 Win 缺口 **关闭流程未停止 B queue worker** 仍存在（本窗口未触发脏数据）；**并入 M4 范围**，在 M4 实现 worker 停止/lease 回收后验证。
- 退出日志出现 `atexit` 中 `LogHandler` 已销毁的 `RuntimeError`（`logging.shutdown`）；这是 PyQt6/测试环境已知的日志销毁时序问题（见 `tests/gui/conftest.py` 同名兼容处理），**进程退出码 0、无业务数据/状态残留**，不影响 M1 链路，记为非阻断残余。
- 离线期间通知聚合产生大量 `通知聚合续期` 日志；无业务影响。

## 7. 验证与门禁

- 无生产代码/schema/契约/配置变更；`git diff --name-only e516c7ee -- pilotstd docker web scripts` 为空。
- 既有测试/门禁：`tests/unit/archive_pdf` **99 passed** + `tests/test_query_aggregate_local.py` **5 passed**（合计 104 passed）；`check_all.sh --fast --guards --ci` **exit 0**（仅 2 条既有 LANG 警告）。
- 本事项未新增生产测试；M1 为真实入口验证，产出脱敏结果 JSON、日志摘录与截图。M3/M4 将补各自测试。

## 8. 限制与未验证

- 开发机真实入口 + 隔离临时实例；**不代表目标生产部署或打包 exe 验证**。
- 只验证了 S08/S12 两份冻结样本、本地库/本地队列；未验证查询/下载/外部聚合搜索（离线、未点）；未验证 Win 本地正文检索/打开 PDF（缺口，M2 Web 覆盖）。
- CUA 可访问窗口；右键/托盘未验证；网络探测被指向 loopback，未验证真实网络状态。
- 关闭时 worker 停止缺口留待 M4。

## 9. 产物

- `m1-win-entry-result.json`（脱敏结构证据）
- `m1-win-entry-report.md`（本报告）
- `m1-log-excerpt.txt`（脱敏日志摘录）
- `screenshots/m1-01-scan-complete.png`、`m1-02-archive-complete.png`、`m1-03-aggregate-dialog.png`、`m1-04-after-archive-main.png`
- 临时 worktree `C:\Temp\pilotstd-m1-win-20261228`（保留供复核/续跑；清理前确认）
