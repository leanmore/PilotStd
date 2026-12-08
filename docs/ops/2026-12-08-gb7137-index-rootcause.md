# GB/T 713.7-2023 未入 `file_index` 根因核查（只读，2026-12-08）

> 状态：只读核查，**未移动文件、未重扫、未写生产库**。对象：
> `Y:\standards\GBT 713.7-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf`
> （1,547,184 B，SHA256 `F1D6B7BC0A6AC4502D50E36387C67A38914DB6A18AF83E60FA413309879FFB8A`）。

## 结论

**不是“扫描根没覆盖”或“解析器拒绝”**：

1. **扫描根覆盖**：生产 `storage.root_dir=/standards`，`auto_scan` 每日 03:00 调
   `ScheduledService.scan_and_index()`；`os.walk(/standards)` 会包含库根散件，扩展名 `.pdf`
   在 `scan.extensions` 内。
2. **解析器不拒绝**：用实际文件名离线调用 `StandardParser(build_code_mapping())` 得到
   `logical_code=GB/T`、`GB/T 713.7-2023`、名称/part=7/year=2023。
3. **真正根因（两段）**：
   - **A. `auto_scan` 不写 `file_index`**：`scan_and_index()` 只按「code+name+size+sha256」
     精确匹配并 `UPDATE standards`（仅 `scan_status='pending'` 的行），**从不 INSERT/UPDATE
     `file_index`**；`file_index` 只由归档/文件监听路径 `organizer.py` / `watcher.py` upsert。
     因此直接放在库根的散件即使被扫到，也不会因“重扫”进入 `file_index`。
   - **B. 当前盘上文件与 `standards` 记录已不一致**：`standards id=1169` 记录
     `code=GB/T`、`name=承压设备用钢板和钢带 第7部分-不锈钢和耐热钢`、`size=1547184`、
     `scan_status=indexed`、`local_path=/standards/GB 国家标准/GBT 713-2023 …pdf`，
     但其 `sha256=e3427219…`；该 `local_path` 现在**不存在**；盘上根文件同名同大小但
     `sha256=f1d6b7bc…`。扫描按 code/name/size 会命中该行，随后 hash 不匹配
     → `skip_no_match`，不会写 `file_index`，旧 `standards` 行仍指向不存在路径。

## 现场证据（只读）

### 1. 扫描配置/日志
- `/api/settings`：`storage.root_dir=/standards`、`scan.extensions=[".pdf",".doc",".docx",".txt"]`、
  `tasks.auto_scan_enabled=true`、`tasks.auto_scan_cron="0 3 * * *"`。
- 轮转日志 `app.log.3` / `app.log.9`（03:00）：
  `scan_and_index done: indexed=0, skipped=5009(parse_failed=3291/no_match=617/not_pending=1101), failed=0`；
  首条未匹配样本是另一文件（TSG docx），**日志没有逐文件列出 713.7**，所以不能从日志直接点名；
  按代码/数据复算它落在 `skip_no_match` 类。

### 2. `standards` 与盘上文件
- `standards id=1169`：`sha256=e3427219acc9994b140c2ea47f83bbd046565b849a5f4eb38000a53488d40fc6`，
  `local_path=/standards/GB 国家标准/GBT 713-2023 承压设备用钢板和钢带 第7部分-不锈钢和耐热钢.pdf`，
  `scan_status=indexed`。
- 该 `local_path` 在 `Y:\standards\GB 国家标准\` 下**不存在**（同目录只有 28713 等其他文件）。
- 盘上根文件存在（`Y:\standards\GBT 713.7-2023 …pdf`），大小同为 1,547,184，但
  SHA256 为 `f1d6b7bc…`，**与 standards 记录的 hash 不同**。
- 根目录还有 713.1~713.8 的同类散件；`standards` 仅见 713.7/713.8 的旧记录，
  713.1~713.6 无对应记录（属“无候选 → skip_no_match”）。

### 3. `file_index`
- `file_index` 中 `file_path LIKE '%GBT 713-2023%'` **无行**；
- `file_index` 全表 `/standards/` 行有 830 条，但都不是当前 713.7 根文件；
- 代码事实：`pilotstd/manager/scheduled_service.py::_index_one_file` 只 UPDATE `standards`；
  `file_index` 的写入只在 `organizer.py::upsert` 与 `scan/watcher.py::upsert` 路径。

## 为什么“移文件+重扫”不能直接修好

- 仅重扫：仍会因 hash 不匹配 `skip_no_match`（除非先修正 standards 记录）；
- 仅移动文件：没有归档/监听事件，仍不会写 `file_index`；
- 因此正确动作要么走**归档入口**（生成 `file_index` + 更新 standards），要么提供
  **库根导入/对账 op**（解析 → 核对/更新 standards → 同事务 upsert file_index），不能只手搬。

## 待决策（需用户拍板）

1. 以哪份为准：盘上 `f1d6…` 文件，还是 `standards` 里 `e342…` 的旧记录？（需要判断是否为同一版/不同副本）
2. 若盘上文件为准：走归档入口还是新增受控“库根导入 op”？
3. 是否同时处理 713.1~713.6 等同类库根散件（同类问题，不只这一个文件）？

在拍板前**不动生产文件/不重扫**。
