# Win 端跨平台架构与体验对齐白皮书（2026-12-01）

> 版本：v1（替代 `2026-12-01-win-web-alignment-assessment.md` 作为**总纲**；后者保留为首版评估，
> 本白皮书在其上补齐 6 个跨平台底层维度，并纳入已查出的 7 个真实 bug）。
> 目标：回答"Win 与 Web 到底是两端的同一系统，还是两个系统？"——**共享后端引擎（约 90% 业务代码），
> 两端必须是两套运行时/权限/网络/生命周期模型**；不能把 Web 的 Linux/RBAC/HTTP 假设带进 Win，也不能
> 让 Win 停留在"只有一个表格的单机工具"。
> 关联文档：`2026-12-01-win-permission-model-assessment.md`（权限范式与缺陷清单）、
> `2026-12-01-win-privilege-decoupling.md`（B0.5 权限解耦方案）、
> `2026-12-01-win-web-alignment-assessment.md`（首版四轴评估与 7 BUG 详单）。

## 〇、执行摘要

| 维度 | Win 现状 | 差距等级 | 结论 |
|---|---|---|---|
| 1. 权限与鉴权解耦 | 共享核心无鉴权，Win 直接进程内调用；但缺本地身份、审计、只读状态、单实例锁 | **P0** | 方案已出（B0.5），待拍板后实施 |
| 2. 生命周期与线程模型 | 已有 scan/query/download/archive/normalize/auto/announce/update 8 类 QThread worker；但无统一任务状态机/取消/看门狗，通知仍走托盘气泡（非原生 Toast） | **P0** | 需统一 TaskRunner + 原生 Toast |
| 3. 网络感知 | 下载引擎有指数退避重试；**Win 无 retry drain 消费者**；无网络状态/离线横幅；缓存只做查询前命中、无失败降级；无后端健康检查 | **P0** | 网络底座必须与权限并列先做 |
| 4. 本地文件系统特权 | 核心有长路径 `\\?\` 处理；**UI 无 explorer 打开/定位**；路径展示与 UNC/只读/共享盘无统一策略 | P1 | 增 ExplorerService + 路径策略 |
| 5. 凭证与安全加密 | Fernet 加密配置；密钥 `{DATA_DIR}/.fernet_key` 用 `chmod 0600`（Windows 无效）；无 DPAPI | **P0（安全）** | DPAPI 分支 + 迁移 |
| 6. 运行日志与防崩溃 | `sys.excepthook`/`threading.excepthook` 写 `crash_log.txt`；**冻结模式关闭 faulthandler**；无用户提示、无轮转、无 Qt 原生崩溃兜底 | **P0** | 崩溃处理 2.0 |
| 7. 可观测与诊断（我补充） | Win 有导出诊断/文件清单；无任务历史/链路视图/维护 ops 入口；无"支持包"一键导出 | P1 | B4 统一 |
| 8. 高 DPI/多屏/可访问性（我补充） | Qt6 默认 DPI；无高对比度/无障碍/多屏还原专项 | P2 | B5 收口 |
| 9. 数据/配置生命周期（我补充） | DB 迁移随启动执行（共享迁移链 v81）；无升级前备份/回滚预案、无 portable 模式 | P1 | B4/B5 |

**最高优先级（用户拍板项）**：维度 1（权限）与维度 3（网络）为**底座**，方案先评审再写代码；
维度 5（凭据）与维度 6（崩溃）与之同批（安全/稳定性 P0）；B0 五个功能热修已开工（独立于方案评审）。

## 一、方法、证据与判定口径

- 只读代码审查 + 现有 GUI/单元测试 + 运行行为推断；每条结论给 `文件:行`；无法本地复现的标"待环境验证"；
- 参考 Web 侧同能力实现（`web/src/**`、`docker/api/**`），只做**语义对齐**，不复制实现；
- 判定：P0=会导致数据/安全/稳定性事故或核心任务不可用；P1=显著体验/效率/可观测缺口；P2=打磨项。

## 二、维度 1：权限与鉴权解耦（P0，方案已出待拍板）

**事实**：`require_role`（RBAC）与 JWT/CSRF 仅在 `docker/api/**`；`pilotstd/` 共享核心无鉴权，
`maintenance_ops.dry_run/apply`、`write_audit` 均不依赖 Request；Win 直接调用 `self._mgr.*` 天然绕过 HTTP 鉴权。

**差距**：无本地操作者身份、无危险操作审计、无目录只读状态、无单实例锁；`chmod 0600` 在 Windows 不构成
访问控制（`core/config/crypto.py:87` 等）。

**方案**（详见 `2026-12-01-win-privilege-decoupling.md`）：DesktopOperator + DesktopOps 薄封装 +
DPAPI 密钥 + 本地 `audit_logs` + `_safe_dir` 回退 + QLockFile + 设置页目录权限诊断。
**不做**：Win 内建 RBAC/用户表、JWT、本地 HTTP 服务；不改 Web 鉴权。

**拍板点**：危险操作是否"仅本地管理员"；DPAPI 用 `ctypes` 直调 `crypt32.dll` 是否可接受。

## 三、维度 2：生命周期与线程模型（P0）

### 现状（已核验）
- 8 类 QThread worker：`pilotstd/ui/workers/{scan,query,download,archive,normalize,auto,announce,update_download}.py`；
  主窗口部件通过信号回收，`_common.py` 有基类；
- 聚合/一键处理走 `workers/auto.py`（不阻塞 UI）；归档/规范化走 worker；设置页 OCR 模型下载走 QThread；
- 通知走 `platform/notify.py::NotifyService` → **`QSystemTrayIcon.showMessage` 气泡**（Win10/11 不是原生 Toast、
  无 Action Center 持久化、无点击动作路由、无重要级别/静音策略联动服务端聚合器）；
- 无统一"任务生命周期"抽象：取消语义分散、无超时看门狗、无任务完成后 UI 一致性校验；`_register_task`
  写本地 `task_queue` 与 Web 任务中心不同源；
- 退出时 `QThread.wait()` 与 `shutdown` 混合（`_window_lifecycle.py`），长任务退出体验无保证。

### 方案
1. **TaskRunner 统一任务层**（`pilotstd/ui/runtime/task_runner.py`）：QThreadPool + 任务对象
   （id/name/status/progress/cancel_token/result/error/retryable），统一信号：started/progress/done/failed/cancelled；
   所有长任务（聚合、大归档、批量查询、下载、规范化、公告抓取）迁移到该层，**禁止 UI 线程直接调用可能 >200ms 的业务**；
2. **取消与超时**：worker 内协作式 `cancel_token`（每批/每条检查），超时看门狗（默认按任务类型），取消后回滚/清理临时文件；
3. **原生 Toast**：Windows 走 `winrt.windows.ui.notifications`（或 `winotify`/PowerShell 降级），带
   `AppUserModelID`、标题/正文/动作按钮（打开任务中心/查看失败明细），失败回退现托盘气泡；保留服务端
   NotificationManager 作为**业务事件源**，Win 只做"展示端适配"，不重复实现去重/聚合（复用共享聚合器）；
4. **UI 一致性**：任务结束统一刷新表格/汇总/任务中心；失败任务进"可重试列表"；
5. **退出安全**：有运行中任务时提示"任务进行中，退出将中断"，允许等待/强制退出；shutdown 顺序固定。

### 验收
- 大归档/聚合期间 UI 事件循环延迟 <100ms（QTimer 探针测试）；取消按钮 2s 内生效；
- 原生 Toast 在 Win10/11 出现于通知中心且点击可回主窗口（打包 exe 实测）；
- 8 类任务全部登记到 TaskRunner（清单测试）；退出/取消无残留线程（复用现有 leak 测试）。

## 四、维度 3：网络感知（P0，**与权限并列最高优先**）

> **实施状态（v0.252.0，2026-12-02，Win B0.6）**：三态网络状态服务/离线策略/离线排队/Win retry drain/stale 缓存回退/统一错误分类/V2 越界修复已落地；差异与证据见 `docs/plans/2026-12-01-win-network-foundation-design.md` §十。

### 现状（已核验）
- 下载引擎有重试：`pilotstd/download/engine.py:163-167`（`requests.Timeout/ConnectionError` → retry_count+1）、
  `:205-224` 指数退避 2s/4s；`failure_queue.py` 定义可重试 reason 与 `next_retry_at`；
- **但 retry drain 只有 Web 有**：`docker/scheduler.py:399/447` 每分钟 `download_retry_drain` 调
  `download_engine.retry_pending()`；**Win 端无任何调用** → Win 的失败队列只写不执行（P0 行为缺口）；
- 查询缓存：`query/engine/_single.py:48-53` 仅在请求**前**查缓存（use_cache=true 且非 force_refresh）；
  网络失败后**不回退**旧缓存（无 stale 兜底）；
- 站点冷却/轮转：`query/rotator.py` 有冷却；UI 无"当前站点不可用/整体离线"状态展示；
- **无网络状态检测/离线模式**：`pilotstd/ui` 无 `QNetworkInformation`/`internet` 探测；断网时用户只看到零散失败；
- "后端重启"：Win 为本地引擎，不依赖 NAS 后端；但如果 Win 作为 Web 客户端（未来）或共享库在 NAS 上，
  当前无健康检查/重连语义；
- 通知/错误文案：`core/notification/_format_utils.py:49` 有 connection_refused 文案，但 Win UI 无统一网络错误映射。

### 方案（网络底座）
1. **NetworkStateService**（`pilotstd/platform/network_state.py`）：Windows `QNetworkInformation`/`NetworkListManager`
   COM 或 `socket` 探测 + 站点失败信号，状态机 `online / degraded / offline`；全局广播（UI 状态栏/横幅/任务暂停）；
2. **离线模式语义**（明确定义，避免"一半联网一半不联网"）：
   - offline：暂停发起新网络任务；查询走本地缓存 + 文件索引（"离线查看"升级为全局模式）；下载任务排队；
   - degraded（部分站点不可用）：继续可用站点，UI 显示"部分站点不可用/冷却中"及原因；
   - online：正常，自动恢复排队任务（带回退）；
3. **Win retry drain**：Win 进程内调度器（QTimer 60s 或复用 tray 定时器）消费 `download_engine.retry_pending()`；
   与 Web 同源失败队列口径；离线时不消费；
4. **缓存兜底**：查询失败时回退缓存（stale-while-revalidate）：命中旧缓存 → 返回并标注"缓存时间/可能过期" +
   后台刷新；缓存 TTL/强制刷新入口保留；文件索引作为"离线查看"第二层数据源；
5. **网络请求统一策略**：超时/重试/代理/UA 统一来自 config（`network.timeout` 已有），连接失败/超时/403 分类映射到
   用户可读原因 + 是否可重试（复用 `failure_queue` reason）；请求合并/去重避免批量查询放大；
6. **可选远端后端健康检查**（若未来 Win 接 Web API）：`GET /api/health` 探测 + 断线重连 + 离线只读；
   当前 Win 本地引擎不引入后端依赖，避免"为对齐而制造依赖"。

### 验收
- 断开网络：UI 显示离线横幅，长任务快速失败/排队，不崩溃；恢复网络 5s 内自动回到在线并消费积压；
- 站点 A 超时、站点 B 正常：返回 B 结果并标注 A 失败原因（不判整体失败）；
- 查询命中旧缓存后网络失败：返回缓存结果 + `cached_at` 标注（stale fallback）；
- Win 失败下载在 1 分钟内被 retry drain 重试（日志/任务中心可见）；与 Web 同 reason 口径。

## 五、维度 4：本地文件系统特权（P1）

### 现状
- 长路径已有：`core/file_utils.py:181-185`（>240 加 `\\?\` 前缀）、`MAX_PATH_LENGTH=240` 截断策略；
- 路径打开/定位：**无 explorer 集成**——`_file_dialog_ops._on_open_file/_on_open_folder` 仅弹文件/文件夹选择
  对话框并触发扫描；`_table_ops` 只有"离线查看"弹 QMessageBox；`_actions_ops.py:281` 的 subprocess 只用于更新 bat；
- UNC/网络盘/只读/保留文件名：无统一 UI 提示；`_cleanup.py` 清除只读属性（`chmod S_IWRITE`）有实现；
- 拖拽导入/另存为路径选择存在（需核对 DnD 事件）但无统一路径校验层。

### 方案
1. **ExplorerService**：打开文件（默认程序 `os.startfile`）、打开所在目录（`explorer /select,<path>`）、
   复制路径、在库根中定位；统一走 `subprocess`/shell API，禁止 UI 内手拼命令；
2. **路径策略层**：统一 `PathPolicy`（长路径前缀、UNC、中文/空格、保留名 CON/PRN/AUX、只读属性、符号链接、
   网络盘断开）；展示时中间省略号（保留盘符/文件名）；
3. **失败可读**：映射 `WinError 5/32/112/2` → 中文提示（复用 `ui/errors.py::format_ui_error` 并补路径上下文）；
4. **文件操作安全**：移动/覆盖前目标存在检测（已有部分）、只读/占用重试（0bf3dbfc 已做部分）。

### 验收
- 任意结果行右键"打开/定位"可正确打开（含 >260 路径、UNC、中文路径）；
- 只读/被占用文件操作给出可读提示且不崩；路径展示不截断关键信息。

## 六、维度 5：凭证与安全加密（P0 安全）

### 现状
- 配置加密：`core/config/crypto.py` Fernet；主密钥 `{DATA_DIR}/.fernet_key`，Linux 写 `0o600`；
- Windows 上 `os.chmod(…, 0o600)` 仅影响只读位，**不构成访问控制**（`crypto.py:87`、`manager.py:108`、`migrate.py:25`）；
- 无 DPAPI；若配置目录在 Program Files/共享目录，其他本机用户可能可读密文+密钥；
- 日志脱敏：0.242 `redact_secrets` 在通知链路；Win 导出诊断/日志未统一过脱敏。

### 方案（详见权限解耦方案 §五）
1. Windows 分支：DPAPI（`CryptProtectData`）保护 fernet key 或 token 字段；旧明文自动升级，保留 `.bak` 回滚；
2. 目录 ACL：`%APPDATA%/PilotStd` 收紧为仅当前用户（icacls）；配置/日志/备份同策略；
3. 导出前统一 `redact_secrets`（诊断包/日志/配置快照）；
4. 敏感字段 UI 掩码 + 保存时加密；凭据变更写审计；
5. Linux 行为不变（同模块分支）。

### 验收
- Windows：`.fernet_key` 文件为 DPAPI 密文（他用户不可解）；旧配置自动迁移且可回滚；
- 导出诊断包扫描 0 明文 token/密码；Linux CI 行为不变。

## 七、维度 6：运行日志与防崩溃（P0 稳定性）

### 现状
- 已有：`main.py:31-71` 全局 `sys.excepthook` + `threading.excepthook` 写 `crash_log.txt`（exe 目录/源码目录）；
  日志 `LoggerManager` 有轮转（256KB、14 天）；
- **缺口**：
  1. 冻结模式 `faulthandler` 被禁用（`main.py:19-25` 仅非 frozen 启用）→ Qt/原生崩溃无 Python 栈；
  2. 崩溃后无**用户可见提示**（只写文件），用户看到"闪退"；
  3. `crash_log.txt` 无轮转/上限；无崩溃上下文（版本/数据库 schema/最近操作/网络状态）；
  4. Qt 事件循环异常（槽函数抛错）在 PyQt6 默认打印到 stderr（exe 无控制台）→ 可能静默；
  5. 无"安全模式"（崩溃后禁用插件/自动任务）/无看门狗/无 minidump。

### 方案
1. **CrashHandler 2.0**（`pilotstd/platform/crash.py`）：
   - 采集：Python 异常/线程异常/`faulthandler`（frozen 也启用，写 exe 目录 crash 文件）/Qt 消息处理器
     （`qInstallMessageHandler` 捕获 critical/warning）/未处理 COM；
   - 上下文：版本、OS、schema、最近 N 条日志、当前任务、网络状态、最近审计；
   - 输出：`crash-YYYYMMDD-HHMMSS.log`（保留 10 份）+ 可选 `minidump`（Windows `MiniDumpWriteDump` 通过 ctypes，
     低优先级）；**崩溃弹窗**（"程序遇到问题，已保存诊断信息，是否打开日志/重启？"）；
   - 安全模式：崩溃 2 次后询问是否以安全模式启动（禁用自动任务/托盘通知），避免循环崩溃；
2. Qt 槽函数统一异常包装（`event_bus`/Signal 辅助装饰器）→ 错误进 CrashHandler 而不是丢失；
3. `crash.log` 位置策略：可写目录（复用 `_safe_dir`），路径在"关于"中展示；
4. 日志关联：崩溃时把最近日志 tail 一并写入，支持一键导出支持包。

### 验收
- 模拟槽函数异常/后台线程异常/fatal 信号（测试子进程）：崩溃文件生成 + 用户提示出现 + 不阻断后续启动；
- 冻结 exe 手工触发异常：crash 文件包含 Python 栈；连续两次崩溃出现安全模式询问；
- 支持包一键导出（含日志 tail + 版本 + schema + 脱敏）。

## 八、维度 7（我补充）：可观测与诊断对齐（P1）

- Win 任务中心读本地 `task_queue`，与共享 `task_execution_history`/`pipeline_runs`/`pipeline_items` 未打通（B3/B4 统一）；
- 无维护 ops 入口（数据修复/备份校验/演练），Web 已有 dry-run/plan_token/审计；Win 应复用 `DesktopOps`（B0.5）；
- "支持包"（支持诊断）：版本、环境、配置摘要（脱敏）、日志 tail、崩溃记录、任务历史摘要、网络状态；
- 验收：Win 能查看最近任务执行历史/链路摘要；支持包一键生成并经脱敏扫描。

## 九、维度 8（我补充）：高 DPI / 多屏 / 可访问性（P2）

- Qt6 默认高 DPI；但固定像素尺寸（`setFixedWidth` 等）和图标尺寸存在，需专项核对 100%/125%/150%/200% 与多屏迁移；
- 高对比度模式/系统字体缩放/键盘导航（Tab 顺序/快捷键）/屏幕阅读器标签（`setAccessibleName`）无专项；
- 方案：DPI 适配清单 + 布局弹性（比例/最小尺寸）+ 主题对比度校验（复用 DS tokens）+ 可访问性名称补齐；
- 验收：125%/150% 下无截断错位；键盘可完成核心流程；对比度达 WCAG AA（关键文本）。

## 十、维度 9（我补充）：数据与配置生命周期（P1）

- 共享迁移链当前 v81；Win 启动执行迁移（与 Web 同源）→ 需保证**升级前自动备份 + schema 兼容窗口 + 失败回滚**；
- 配置版本/迁移：`config.migrate` 已有（`ui.*`→`appearance.*`）；需补"配置损坏回退工厂默认 + 保留坏文件"；
- 升级路径：旧 exe 打开新 DB（降级）应拒绝并提示；新 exe 打开旧 DB 自动迁移；便携版/多用户目录策略；
- 验收：v0.248 → 新版本 DB 升级自动备份且可回滚；降级启动给明确提示；配置损坏可恢复。

## 十一、7 个真实 Bug 与本白皮书的批次归属

| BUG | 级别 | B 批 | 状态 |
|---|---|---|---|
| BUG-1 归档 `on_result` 未调用（汇总恒 0） | P0 | **B0** | 实现中 |
| BUG-2 Base* 主题恒 light / 切主题不跟随 | P1 | **B0** | 实现中 |
| BUG-3 状态着色缺 SUPERSEDED/EXPIRED | P2 | **B0** | 实现中 |
| BUG-4 归档任务显示「扫描」（type_map 缺标签） | P2 | **B0** | 实现中 |
| BUG-5 下载汇总把"已存在/采标跳过"计为失败 | P2 | **B0** | 实现中 |
| BUG-6 `determine_status_label` 即将实施/过期归「现行」 | P2 | B1 | 待 |
| BUG-7 单文件扫描即写 `file_index=现行` | P3 | B1 | 待 |

## 十二、战役排期（修正版）

```
B0 功能热修（0.249）                    ── 进行中（5 bug）
B0.5 权限底座（待拍板）                  ── 最高优先，与网络并行
B0.6 网络底座（本白皮书新增，最高优先）
B1 查询语义对齐（含 BUG-6/7）            ── B0.5/B0.6 方案确认后并行
B2 聚合搜索窗口
B3 逐条状态/任务链路/下载队列
B4 通知原生 Toast + 维护 ops + 支持包（与维度2/7联动的部分提前到 B0.6 之后）
B5 DS/微交互/高DPI/可访问性/生命周期收口
```

**依赖**：B0.5/B0.6 是底座（任何 UI 深化前必须完成）；B1 可与之并行（不同文件）。
**冻结项**：Win 内建 RBAC/HTTP 服务/复制 Web 用户体系——不做。

## 十三、结论

- Win 不是"Web 的缩水版"，而是**同一引擎的第二个宿主**：共享业务语义，但权限、网络、生命周期、
  文件系统、凭据、崩溃六个底座必须按 Windows 原生模型重做；
- 首版评估只覆盖"能力/状态/UI/可观测"，本白皮书补齐**权限与网络两个 P0 底座**以及 4 个我主动识别的
  跨平台维度（文件系统/凭据/崩溃/生命周期），并把 7 个真实 bug 归入批次；
- 下一步：B0 收尾 → 你确认权限/网络两方案 → B0.5/B0.6 并行实施 → B1 查询语义。
