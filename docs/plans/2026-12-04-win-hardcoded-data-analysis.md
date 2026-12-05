# Win 端硬编码数据审计（2026-12-04）

> 范围：`main.py`、`desktop/PilotStd.spec`、`pilotstd/ui/**`（103 个 .py）、`pilotstd/platform/**`，
> 基于 `origin/main@45e986b4`（v0.261.0）。只读扫描，未改代码。
> 方法：AST 字符串字面量扫描 + 正则分类；颜色/px 只统计字符串字面量（排除注释里的 `#17a` 类债号），
> 生成物 `tokens_generated.py` 与 QSS 文件 `themes.py` 单独统计。

## 一、结论摘要

Win 端大部分基础已经令牌化/端口化（Base* 控件从 `tokens_generated` 取尺寸颜色、路径有 `StoragePathsPort`、
`tr()` 调用约 656 处），但仍存在 **6 类硬编码数据**，按用户可感知与风险排序：

| 优先级 | 类别 | 规模（实测） | 代表风险 |
|---|---|---|---|
| **P0** | 视觉令牌第二色源 | `themes.py` QSS **76 hex / 75 px / 4 rgba**；控件字面量颜色 **约 22 处 / 14 处 setStyleSheet** | 四主题色值与 Web 漂移；语义状态色仍是旧 RGB；改主题/换肤无法全局生效 |
| **P0** | 便携路径硬编码 | 2 处实质问题（下载目录、更新写入目录） | 只读/U 盘场景 `makedirs`/写入可能失败（违反便携三级回退契约） |
| **P1** | i18n 未覆盖的中文 UI 文案 | **72 处 UI 上下文**（25 文件），另有日志 85 处（按规范 allow） | zh_TW/en 切换后仍显示简体中文；`table_constants` 中文列名仍作数据键 |
| **P1** | 默认值第二真相源 | UI `SettingsConfigIOEngine.DEFAULT_*` 30 键与 `FACTORY_DEFAULTS` 重叠，**3 键值漂移** | 设置页默认值与核心出厂值不一致，保存后可能反向覆盖 |
| **P1** | 业务数据/URL 硬编码 | 站点 URL 4 条、默认后端地址 2 处、GitHub 仓库/资产命名、中文列名数据键 | 站点/后端变更要改多处；UI 与适配器站点知识双份 |
| **P2** | 布局 magic number | 窗口尺寸 10、列宽/固定宽 7、间距/边距 9 处 | 换分辨率/DPI/统一视觉调整成本高（无用户可见错误） |

## 二、总览数据（精确口径）

| 指标 | 数值 | 说明 |
|---|---:|---|
| 生成令牌文件 `pilotstd/ui/tokens_generated.py` | 274 行 | 由 `scripts/gen_win_tokens.py` 从 Web `design-tokens.css` + `themes.ts` 生成（不要手改） |
| 主题 QSS `pilotstd/ui/themes.py` | 76 hex / 75 px / 4 rgba | **最大第二色源**：`COLOR_SCHEMES` 4 主题 × 20 键 |
| Web 生成 `THEME_COLORS` | 43 键/主题 | 与 QSS 20 键仅 **5 键重名**；4 主题实测 **5 处色值漂移** |
| 非生成/非主题文件的字面量颜色 | **约 22 处**（14 文件 `setStyleSheet`，20 次调用） | 详见 §三-A |
| 中文 UI 上下文文案 | **72 处 / 25 文件** | 未走 `tr()`/`_()`；日志类 85 处按规范需 `# i18n-allow` |
| `tr()`/`_()` 调用 | 约 656 处 | 说明 i18n 体系已存在，缺口是"漏网文案"而非体系缺失 |
| 路径类 | 22 条命中；**实质 2 条**（P0） | 其余为便携路径 docstring/打包资源路径 |
| URL 类 | 10 条 | 站点 API 4、默认后端 2、GitHub 2、帮助链接 2 |
| 尺寸 magic | 26 处 | 窗口 10、列宽 7、间距/边距/高度 9 |
| 配置键字面量 | 171 处 | 多数为设置表单 mapping；含默认值第二源问题 |

**语义状态色对照（最直观的视觉漂移）**：

| 语义 | Web 生成令牌（light） | Win 硬编码（`query_flow_engine.py:29-32`） |
|---|---|---|
| success 现行 | `#22c55e` | `#008000` |
| danger 废止族 | `#ef4444` | `#ff0000` |
| warning 待确认 | `#ad4f08` | `#808000` |
| info 即将实施 | `#3b82f6` | `#0000ff` |

## 三、分类明细

### A. 视觉令牌第二色源（P0）

1. **`pilotstd/ui/themes.py`（285 行）**：`COLOR_SCHEMES` 仍是手写 QSS 模板（经典白/暗夜黑/护眼绿/科技蓝）。
   - 与 `tokens_generated.THEME_COLORS` 重叠键仅 5 个，4 主题实测差异：经典白 `primary #6366f1 vs #5c5ef2`、
     暗夜黑 `primary #6366f1 vs #818cf8`、护眼绿 `text/primary` 2 处、科技蓝 `border` 1 处；
   - 非 `Base*` 控件（菜单栏/工具栏/原生 Qt 控件）只受这份 QSS 影响 ⇒ 换肤与 Web 优化不同步。
2. **控件字面量颜色/尺寸（约 22 处）**：
   - `query_flow_engine.py:29-32` 语义色常量（上表）；
   - `core/handlers/_query.py:46-49` 旧色→Qt 颜色映射、`:317/340` 保存状态色 `#e74c3c/#2a7d2a`；
   - `widgets/network_banner.py:23-28` 网络三态横幅 `#fef3c7/#f59e0b/#92400e/#fee2e2/#ef4444/#7f1d1d`；
   - `pending_query_dialog.py:152/166` `#999/#2a7d2a` + `9pt`；
   - `core/handlers/_settings.py:162/295/303` `#888/#666/#856404/#fff3cd`；`_settings_resilience.py:25` `#b00020`；
   - `pages/settings/_core.py:27` `#ddd`；`_ui_setup_ops.py:375` `#dcdcdc/10pt`；`main_window/__init__.py:380` 进度条 `#ef4444`。
3. **正向基线**：`BaseButton/BaseInput/BaseTable/BaseDialog` 已从 `TOKENS` 取尺寸，出现 px 字面量集中在 docstring 与 QSS 模板，不是新的硬编码源。

### B. 便携路径硬编码（P0）

| 位置 | 问题 | 影响 |
|---|---|---|
| `pilotstd/ui/main_window/parts/_run_main.py:58` | 启动预创建下载目录：`os.path.join(os.path.dirname(sys.executable), "downloads")` | 只读 exe 目录/U 盘场景 `makedirs` 可能 `PermissionError`；未走 `StoragePathsPort` 解析后的 data 目录 |
| `pilotstd/ui/workers/update_download.py:50` | 更新写入以 exe 目录为基准并做写入试探 | 属更新机制约束（已提示不可写），但应在文档/端口上明确"更新需可写 exe 目录" |
| `_theme_ops.py:26/73` | 资源走 `_MEIPASS`/exe 目录 | 资源路径语义正确（assets 随包），与数据目录区分即可 |
| `platform/aggregate_factory.py:46-60` | config 搜索 exe 同级→`_MEIPASS`→源码树 | 源码树回退仅 dev，建议注释/测试锁死 |
| `desktop/PilotStd.spec:150+` | datas 显式文件清单 | 构建清单，属预期硬编码（已有 selfcheck 14/14 保障） |

### C. i18n 未覆盖 UI 文案（P1）

72 处 UI 上下文中文串（按文件 top）：

| 文件 | 数量 | 典型 |
|---|---:|---|
| `pilotstd/ui/core/handlers/_settings.py` | 26 | 占位符"默认为当前用户文档目录"、`QCheckBox("启用 Web 端公告缓存")`、`addRow("Web 端公告服务地址",...)`、`API Key（用于 Web 端认证）` |
| `pilotstd/ui/main_window/parts/_ui_setup_ops.py` | 20 | 工具栏/菜单 `setToolTip("选择单个标准文件并导入项目")` 等 |
| `pilotstd/ui/main_window/parts/_table_ops.py` | 7 | 右键菜单/tooltip |
| `pilotstd/ui/dialogs.py` | 3 | "导出文件列表"/"源文件夹: " |
| `pilotstd/ui/core/handlers/_query.py` | 3 | "查询中..."/"已保存: "/"保存失败: " |
| `pilotstd/ui/pending_query_dialog.py` | 2 | 重试确认句（f-string 片段） |
| 其他（`_file_tree_ops`、`_export_ops`、`_announce`、`_query_summary`、`_settings_io`、`main_window/__init__` 等） | 11 | 窗口标题、导出提示、状态文案 |

另有两类"半数据"：
- `pilotstd/ui/table_constants.py`：`WORK_COLUMNS` 10 个中文列名既作显示名来源，又被 `_table_io.py:105`
  用作**行字典键**（`row_data[WORK_COLUMNS[c]]`）与导出列 key；`WORK_COLUMN_KEYS` 才是 i18n 键。
- `settings_io_flow_engine.py:20-40`：`ICON_OPTIONS` 中文显示名、`OCR_CREDENTIAL_FIELDS` 中文占位提示，未走 i18n。
- 日志类中文（85 处）按现有边界保留（需 `# i18n-allow`），不算用户数据。

### D. 默认值第二真相源（P1）

`pilotstd/ui/core/handlers/settings_io_flow_engine.py` 注释自称"默认值常量（配置项唯一真相源）"，
但核心已有 `pilotstd/core/config/defaults.py::FACTORY_DEFAULTS`（185 键）。实测：

- UI `DEFAULT_GENERAL/APPEARANCE/LIBRARY/ADVANCED` 共 30 键，**全部与核心重叠**；
- **3 键值漂移**：
  - `storage.root_dir`：核心 `os.path.expanduser("~/标准")` vs UI `""`；
  - `storage.downloads_dir`：核心 `None` vs UI `""`；
  - `scan.skip_folders`：核心 6 项 vs UI 仅 `["过期作废"]`；
- `query.announcement_url` 默认 `http://localhost:9028` 同时出现在核心默认值与 UI 默认值/输入框；
- 设置页保存路径以 UI 默认值回填，用户未改也可能用旧默认覆盖核心默认。

### E. 业务数据/URL 硬编码（P1）

| 位置 | 内容 | 问题 |
|---|---|---|
| `pilotstd/ui/pages/rules_page.py:207-218` | `csres.com`、`njbz365.cn`、`openstd.samr.gov.cn` 4 条 URL | UI 内复制站点知识，站点变更需改 UI + 适配器 |
| `pilotstd/ui/core/handlers/_settings.py:196/213` | `http://127.0.0.1:8080`、`http://localhost:9028` | 默认后端地址硬编码；端口/主机不可配置化 |
| `pilotstd/platform/updater.py:19-20` | GitHub API/Release URL、资产命名 `PilotStd-*.zip`、update.bat | 品牌/仓库 fork 需改代码；无配置来源 |
| `pilotstd/ui/core/handlers/settings_io_flow_engine.py:66-90` | `过期作废`、`征求意见稿`、`培训课件` 等业务目录名 | 与核心默认值重复且子集不一致 |
| `pilotstd/ui/table_constants.py` | 中文列名作 data key | 加列/改列名需同步多处，且无法只切显示语言 |

### F. 布局 magic number（P2）

- 窗口尺寸 10 处：`dialogs.py:26`、`welcome_dialog.py:47`、`main_window/__init__.py:237`、`aggregate_search.py:100`、`rules_page.py:238`、`task_page.py:222`、`settings/_dialog.py:25`、`_dialog_ops.py:75`、`_auto.py:242`、`_query_summary.py:298`；
- 列宽/固定宽 7 处：`rules_page.py:47-48`、`_cleanup.py:259-262`、`settings/_core.py:25` 等；
- 间距/边距/高度 9 处：`settings/_core.py:21`、`_query_summary.py:144/321`、`task_page.py:146`、`_auto.py:252` 等。
- 正向：按钮/输入/圆角/字号/间距档位已走 `TOKENS`；剩余多为"窗口/业务列宽"类，建议集中到 `ui/layout_constants.py` 或扩展 Web 尺度令牌，不必进四主题。

## 四、改动面与依赖（冲突点）

| 类别 | 主要文件 | 共享/冲突点 |
|---|---|---|
| A 视觉令牌 | `pilotstd/ui/themes.py`、`scripts/gen_win_tokens.py`、`pilotstd/ui/widgets/*`、`pilotstd/ui/core/handlers/query_flow_engine.py`、`_query.py`、`network_banner.py` | `themes.py`/`tokens_generated` 生成链；G-055 基线、`test_win_tokens_sync`；与 C 在 `_settings.py` 可能同文件（样式 vs 文案） |
| B 便携路径 | `_run_main.py`、`pilotstd/platform/*`（端口注入） | 与 A/C 无文件交集；需只读目录测试 |
| C i18n | 25 个 UI 文件 + `pilotstd/i18n/*.json` + `table_constants.py` | `_settings.py`（451 行，G-010 警告档，**不允许增长**；需拆文件）；i18n 三语 JSON |
| D 默认值单源 | `settings_io_flow_engine.py`、`core/config/defaults.py` | 与 C 在设置页文件交集；改 core 需 `core.md` |
| E 业务常量 | `rules_page.py`、`_settings.py`、`updater.py`、`table_constants.py` | 与 C 在 `_settings.py`/table_constants 交集；站点知识需与 `config/site_capabilities.yaml`/适配器对齐 |
| F 布局常量 | 10+ UI 文件 | 与 A/C 大量文件交集 ⇒ 必须排在其后 |
| G 打包清单 | `desktop/PilotStd.spec`、`pilotstd/platform/win_required_modules.py` | 已有 selfcheck/verify 守卫，独立低优先 |

## 五、并行 / 串行判定

```
P0-A 视觉令牌 ─┐
P0-B 便携路径 ─┴─(可并行，文件不冲突)
        │
        ▼
P1-C i18n 收口（含 table_constants 显示文案）──► P1-D 默认值单源（设置页同文件，C 后做）
        │
        ▼
P1-E 业务常量集中（站点 URL/后端默认/GitHub/列名数据键）
        │
        ▼
P2-F 布局 magic 集中（依赖 A/C 后的文件稳定）
P2-G 打包清单守卫（随时可做）
```

关键路径：A → C → D → E。B/G 可并行；F 必须最后（文件冲突最大）。

## 六、验收方式

| 类别 | 验收 |
|---|---|
| A | `python scripts/gen_win_tokens.py --check`；`tests/gui/test_theme_follow.py`；新增"Win 视觉字面量扫描"门禁（允许清单仅 `tokens_generated.py`/生成 QSS），四主题色值与 Web 逐键一致；关键界面截图对比（偏好设置/表格/网络横幅） |
| B | 单测：模拟只读 exe 目录（`C:\Windows` 级 ACL 或 mock 不可写）启动，下载目录落在解析后的 data 目录且启动不崩溃；`logs/crash_log.txt` 不出现 |
| C | 三语 key 集一致测试；UI 文件中文串扫描（白名单仅日志 `# i18n-allow`）；zh_TW/en 启动后抽查设置页/工具栏/对话框无简体中文 |
| D | 测试断言 UI DEFAULT_* ⊆ `FACTORY_DEFAULTS` 且值相等；设置页"恢复默认"与核心默认一致 |
| E | 站点 URL/默认后端地址/GitHub 常量单源测试；`WORK_COLUMNS` 数据键改英文后导出/会话恢复回归迁移测试 |
| F | 布局常量模块单测/快照；不同 DPI（125%/150%）下窗口最小尺寸不破版 |

## 七、门禁与约束预检

- **G-010**：`_settings.py` 451 行（400~500 警告档，**禁止增长**，需拆 `_settings_*.py`）；`_query.py` 407 行同档；`themes.py` 285 行安全；
- **G-013**：`fix:` 必须带测试；每类均需补针对性用例；
- **G-031**：改 `pilotstd/ui/` → `docs/architecture/modules/ui.md` 同批；改 `pilotstd/core/` → `core.md`；改 `docker/` 无（本批不涉及）；
- **G-047**：中文日志/文案需 i18n 或 `# i18n-allow`；新增/改动文案必须同步三语；
- **G-048**：若新增 UI 辅助模块（layout_constants 等），`core.md` 子模块数同步（注意本批 UI 模块不计 core；走 `ui.md`）；
- **G-055**：Web 侧视觉字面量基线不变；Win 侧新增扫描门禁需登记 gates.md + governance/README（三级联动）；
- **docs drift / dead_api**：本批不改 API；文档引用路径必须真实；
- 生成物：改 `scripts/gen_win_tokens.py` 需重生成 `tokens_generated.py` 并提交，`--check` 绿。

## 八、建议排期（待拍板）

1. **P0（先做，用户可感知/有崩溃风险）**：A 视觉令牌收口（含语义状态色对齐 Web）+ B 便携路径修复；
2. **P1（第二批）**：C i18n 收口（先做设置页/工具栏/对话框高频文案）→ D 默认值单源 → E 业务常量集中；
3. **P2**：F 布局常量集中 + G 打包守卫加强（可选）。

> 本文为分析件，未修改任何代码；完整扫描数据（JSON/明细）在 `%TEMP%\win_hardcode_audit.json` 与
> `%TEMP%\win_chinese_audit.json`（本机临时文件，不入库）。
