# Win 端权限模型与安全审计评估（2026-12-01）


> **架构更正（2026-12-02，重要）**：Win 端是**单文件便携版（Portable Exe）**，没有安装目录、无需 UAC/管理员、
> 不写注册表/服务；用户可放在任意有读写权限的目录运行。路径解析必须为
> `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd` 逐级静默探测，全部失败才弹窗拦截并退出。
> 本文中任何"安装目录/Program Files/管理员提权"假设一律作废；三层边界以
> `docs/plans/2026-12-02-architecture-layer-matrix.md` 为准。

> 定位：`docs/plans/2026-12-01-win-web-alignment-assessment.md` 的**权限轴补充**。
> 原四轴（核心能力/状态映射/UI-UX/可观测）未单列"权限与安全审计"，本报告补齐，
> 并作为 Win 现代化 **B0 热修 / B1 查询语义**之前的硬前提。

## 零、前提：Web 是 Linux 权限模型，Win 是 Windows 安全模型（不可照搬）

用户明确要求：**Web 端按 Linux 权限管理（设置页有权限/用户设置），Win 端权限管理方式与 Web 不一致，必须区别对待。** 本文档以此为第一前提。

| 维度 | Web / Linux（Docker 容器） | Win 桌面（Windows） |
|---|---|---|
| 身份载体 | 容器进程 uid/gid + 应用层用户表（JWT/角色） | Windows 账户 SID（当前登录用户） |
| 资源授权 | 文件属主 + POSIX mode（0644/0600）+ volume 属主；应用层 RBAC + CSRF | NTFS ACL/DACL + 共享权限 + UAC 完整性级别 |
| 权限设置入口 | 设置页「用户/权限」Tab（`web/src/views/settings/SettingsTabUsers.vue`） | **不应有 Web 式用户/角色页**：单机单用户，身份即 Windows 用户 |
| 提权方式 | root/sudo、容器 capabilities、compose user | UAC 提权（`Start-Process -Verb RunAs`）、管理员组 |
| 敏感数据保护 | 文件权限位 + 加密配置 + 环境变量注入 | 每用户目录 ACL + DPAPI（`CryptProtectData` 绑定用户）+ 加密配置 |
| 文件锁语义 | `flock`/POSIX 建议锁 | Windows 共享/独占打开语义（占用即 Errno 32），SQLite WAL 行为不同 |
| 配置/数据位置 | `/app/data`、volume 挂载点（可 chown） | `exe_dir/{config,data}` → 不可写时回退 `%APPDATA%/PilotStd`；Program Files 安装不可写 |
| 防误删/合规 | 审计表 + 维护 ops plan_token + 自动备份 | 确认弹窗 + 本地审计（当前缺失）+ 自动备份（当前静默失败） |

**由此得出三条设计约束（写进 B0/B1）**：

1. **不得把 `chmod 0600` 当 Win 端安全边界**：Windows 上 `os.chmod` 只影响只读属性，不构成访问控制。现有 `config/crypto.py:87`、`config/manager.py:108`、`config/migrate.py:25` 的 `0o600` 在 Win 端是"Linux 假设"——需改为 **DPAPI 加密主密钥** 或 **对 `%APPDATA%/PilotStd` 收紧 ACL**（`icacls`），同时保留 Linux 路径行为不变；
2. **Win 设置页不要新增用户/角色/权限 Tab**（那是 Web/Linux 的权限管理）；Win 需要的是 **"本机数据目录权限诊断 + 只读状态"**（能否写 config/data/logs/库根/备份目录），把权限问题变成可见状态；
3. **危险操作的 Win 审计走本地 SQLite `audit_log`**（OS 用户名 + 动作 + 对象 + 结果），与 Web 审计表结构对齐、但身份字段记录 Windows 账户，不伪造 Web 角色。

## 一、两端权限模型对照

| 维度 | Web（Docker） | Win（PyQt6 桌面） | 判定 |
|---|---|---|---|
| 身份 | 登录 + JWT + 角色（admin） | **无登录**：本机用户即操作者 | 设计如此（本地单用户信任模型），但需边界约束 |
| 授权 | `@require_role("admin")` 覆盖敏感端点；CSRF | **无 RBAC**：任何本机登录用户可执行全部操作 | 风险：共用电脑/远程桌面场景下无隔离 |
| 审计 | 写审计表（`audit_log`）+ 结构化留痕 | **无审计**（`pilotstd/ui` 全仓无 `write_audit` 调用） | 缺口：归档/清理/更新等不可追溯 |
| 凭据 | 环境变量 > 加密配置；落库前脱敏（0.242） | 配置加密（Fernet），主密钥 `{DATA_DIR}/.fernet_key` | 密钥与密文同目录同权限（见 §四） |
| 危险操作确认 | 维护 ops 需 plan_token + confirm + 自动备份 | 清理/归档/更新等有 `QMessageBox.question`（确认 UI） | 有确认但无留痕、无统一二次确认契约 |
| 多实例 | 服务端单进程 + 单飞锁 | **无单实例锁**（未发现 mutex/QLockFile） | 风险：双开同库并发写 |

## 二、文件系统权限：现状与缺口（重点）

冻结（exe）模式下目录选择与回退链（`pilotstd/core/config/paths.py`、`pilotstd/core/logger.py`）：

| 目录 | 首选 | 回退 | 现有保护 | 缺口 |
|---|---|---|---|---|
| 配置 | `exe_dir/config`（写探测失败回退 `%APPDATA%/PilotStd`） | APPDATA | 写测试 + `except OSError` | **回退分支的 `os.makedirs(appdata)` 在 except 块内且未再保护**（PATHS-1，P0） |
| 数据/DB | `exe_dir/data` | APPDATA | `try os.makedirs` | 同上回退链无二次兜底；DB 不可写时的启动错误对用户不可读（PATHS-2，P0） |
| 日志 | `exe_dir/logs` | `%APPDATA%/PilotStd/logs` | `try/except` 回退 | 回退同样无二次兜底（PATHS-3，P1） |
| 标准库根 | `storage.root_dir`（默认 `~/标准`） | — | 不存在则 makedirs（失败仅日志）；存在但不可写**仅日志**（`paths.py:81-82`） | **不可写不阻断、不提示**：后续移动/归档报错难定位（PATHS-4，P0） |
| 备份 | `data/backups`（DB backup 路径） | — | 退出时 `db.backup()` 失败**仅 debug 日志**（`_window_lifecycle.py:62`） | 备份失败静默 = 用户误以为有备份（PERM-1，P1） |
| OCR 模型 | `models/ocr`（exe 同级 `models`） | — | 下载失败有 worker 错误信号 | 安装目录只读时下载失败提示依赖弹窗（P2） |
| 更新包/替换 exe | 下载到临时目录，`Start-Process -Verb RunAs` 解压到 exe_dir（`updater.py:174-200`） | — | 已用 UAC 提权 + 写测试（`update_download.py:47-51`） | Program Files 安装时依赖 UAC 弹窗被拒：当前仅状态栏提示，需明确"未更新"结论（PERM-2，P2） |

**用户反馈的「偏好设置打不开」与权限的关联**：候选根因之一就是上述冻结目录回退链在无写权限环境
（如 Program Files 安装、受控文件夹访问/OneDrive 重定向）二次抛错。0.248.1 已把设置对话框构造
失败改为**逐 Tab 隔离 + 可读弹窗 + traceback 落日志**，若确为权限错误，弹窗会直接显示
`PermissionError/WinError 5` 与路径；再按 evidence 做根治（统一 `_safe_dir` + 只读模式）。

## 三、危险操作的确认/审计矩阵（Win 端）

| 操作 | 入口 | 确认 | 审计 | 可回滚 |
|---|---|---|---|---|
| 归档/移动标准（含覆盖冲突确认） | `_archive.py:256` | ✅ | ❌ | 文件可手工搬回 |
| 清理空目录/过期目录 | `_cleanup.py:147/156` | ✅ | ❌ | 不可回滚（删目录） |
| 批量下载队列 | `_download_ops.py:25` | ✅ | ❌ | 可重下 |
| 检查更新并替换 exe | `_actions_ops.py:232/274` + UAC | ✅（两次） | ❌ | 不可回滚（旧 exe 被替换） |
| 退出时自动备份 | `_window_lifecycle.py:62` | 自动 | ❌ | — |
| 本地库根/配置变更 | 设置页保存 | 无二次确认 | ❌ | 配置有 `.bak` |
| 导出诊断/文件清单 | `_export_ops.py` | 选目录 | ❌ | — |

结论：**"有确认、无审计、部分操作不可回滚"**。桌面端无服务端审计通道，但本地已有 SQLite，
应把关键操作写本地审计表（与 Web `audit_log` 同结构可复用），至少记录：时间/操作者(OS 用户)/操作/对象/结果。

## 四、密钥与敏感信息

1. `secrets.py` 声明主密钥 `{DATA_DIR}/.fernet_key` 权限 0600——**Windows 无 POSIX 权限语义**，
   `0600` 对 NTFS ACL 基本无效；同机其它用户是否可读取决于父目录 ACL（Program Files 安装尤其风险）。
   建议：Windows 优先 DPAPI（`win32crypt.CryptProtectData` 绑定当前用户）或对 `%APPDATA%/PilotStd`
   目录显式收紧 ACL（仅当前用户）；
2. 日志脱敏：0.242 的 `redact_secrets` 已在通知链路生效；Win 端"导出诊断/日志"路径需确认是否调用
   （`_export_ops.py` 未见统一脱敏调用 → 导出前应过 `redact_secrets`/`redact_message`，PERM-3 P1）；
3. 设置页凭据输入框显示掩码（已有），但**导出 config.json** 场景需确认加密态（需加检查）。

## 五、多用户/共享/并发

| 场景 | 现状 | 风险 | 建议 |
|---|---|---|---|
| 同一 Windows 账户双开 | 无单实例锁 | 同 DB 双写（SQLite 锁/PermissionError）、日志交错、备份并发 | 启动加 `QLockFile`（数据目录）或命名 mutex，第二次启动激活已有窗口 |
| 多 Windows 用户共用一台机 | 各自 APPDATA 独立 | Program Files 配置目录共享 → 跨用户可读凭据 | 密钥/配置固定到用户目录 + ACL/DPAPI |
| 网络共享库根（`storage.root_dir` 指向 NAS） | 仅 `os.access` 检查 | ACL/只读/断连时移动失败信息不清晰 | 写前预检 + 明确错误映射（`ui/errors.format_ui_error` 已有，需覆盖路径） |
| 库根指向 OneDrive 同步目录 | 无检测 | 受控文件夹访问/同步锁导致随机 PermissionError | 启动自检 + 提示"同步目录不建议作为库根" |

## 六、真实缺陷清单（供 B0 直接修）

| ID | 优先级 | 缺陷 | 证据 |
|---|---|---|---|
| PATHS-1 | P0 | 冻结目录回退分支自身无兜底（APPDATA makedirs 可能再抛） | `config/paths.py` `_get_config_dir/get_data_dir` except 块 |
| PATHS-2 | P0 | DB/配置目录不可写时启动无用户可读结论 | 同上 + `logger.py:68-82` |
| PATHS-4 | P0 | 库根不可写**仅日志**，不阻断/不提示 | `config/paths.py:81-82` |
| PERM-1 | P1 | 退出自动备份失败静默（仅 debug） | `ui/main_window/_window_lifecycle.py:62` |
| PERM-2 | P1 | 设置页无"配置只读/无法保存"状态 | `ui/core/handlers/_settings_io.py:32-38` `save_all_configs` 无权限预检 |
| PERM-3 | P1 | Win 端无本地操作审计（归档/清理/更新/备份） | `pilotstd/ui` 全仓无 `write_audit` 调用 |
| PERM-4 | P1 | 无单实例锁，双开同库并发 | 未发现 mutex/QLockFile |
| PERM-5 | P2 | 密钥 `0600` 在 Windows 语义弱、配置/密钥同目录 | `config/secrets.py:7` |
| PERM-6 | P2 | 诊断导出未统一脱敏 | `ui/main_window/parts/_export_ops.py` |
| PERM-7 | P2 | UAC 被拒后的更新失败仅状态栏提示 | `ui/workers/update_download.py:47-59`、`updater.py:174-200` |

## 七、B0/B1 增补（与 Win 现代化批次合并执行）

**B0 权限热修（与对齐报告 B0 同批）**
1. 统一 `_safe_dir()`：配置/数据/日志三处冻结回退链收敛为一个可测试函数，任何 OSError → 明确用户提示（而不是启动半死）；
2. 库根写预检：打开/切换库根时 `os.access` + 实际写测试；不可写 → 只读横幅 + 禁用写入类按钮；危险操作前再检一次；
3. 设置页只读态：`config.json` 不可写时禁用「保存」并提示"配置只读（无权限）"（用户 bug 的兜底）；
4. 退出备份失败改为 warning 通知 + 任务中心记录；
5. 单实例锁（数据目录 `QLockFile`），第二次启动激活已有窗口；
6. 危险操作本地审计：归档/清理/更新/备份成功后写 `audit_log`（OS 用户名 + 操作 + 对象 + 结果）。

**B1 权限体验**
7. 更新失败（UAC 拒绝/无权限）给出明确"未更新，请以管理员权限运行或手动下载"指引；
8. 导出诊断前统一走 `redact_secrets`；密钥迁 DPAPI 或收紧目录 ACL；
9. 共享/同步目录检测（库根位于 OneDrive/网络盘时提示）。

## 八、验收方式（必须可量化）

- **非管理员账户**运行 exe：安装到 `C:\Program Files\PilotStd`，验证启动 → 设置 → 归档 → 退出备份全链路不崩，且权限失败有可读提示；
- **只读目录**：把 `storage.root_dir` 指向只读 ACL 目录：应显示只读横幅，写入类操作被禁用/明确报错；
- **无 AppData 权限**：模拟（ACL 拒绝）APPDATA 写：启动应提示可读原因而非栈溢出；
- **UAC 拒绝**：更新时拒绝提权：状态栏/弹窗明确"更新未完成"；
- **双开**：同用户启动第二个实例：激活第一实例并退出第二实例，无 DB 权限错误；
- **审计**：归档/清理后 `audit_log` 有对应行（OS 用户名、动作、对象、结果）；
- 以上 6 条进 `tests/gui` 或独立 `tests/test_win_permissions.py`（可 mock `os.access`/`makedirs` 异常路径）。

## 九、结论

- 原对齐评估漏掉了"权限/审计"这一轴，**现在补上**：Win 端当前是"本地全权 + 无审计 + 目录回退链有二次失败风险"；
- 权限不是 B0 之外的可选项：**PATHS-1/2/4 + PERM-1/2 直接决定"打不开/存不了/备份没有"这类用户可感故障**，应并入 B0 先修；
- 与用户反馈的「偏好设置打不开」联动：0.248.1 的错误弹窗/traceback 可判定是否权限类根因；若是，本报告 §六 前三项即为根治项。


## 九、B0.5 回写（2026-12-02，v0.251.0）

本批按 §六/§七 落地后，缺陷清单状态（代码证据见 `docs/onboarding/08-known-boundaries.md`
「Win 便携版路径/审计/凭据底座边界」）：

| ID | 状态 | 落地方式/证据 |
|---|---|---|
| PATHS-1 | 已修 | 三级探测收敛为 `platform/portable_paths.py`，每级独立 try；全失败 `NoWritableDataDir` → 入口弹窗 + 退出 1 |
| PATHS-2 | 已修 | 同上；`main.py` 先解析路径再初始化日志，启动不再半死 |
| PATHS-4 | 部分修 | 设置页新增只读「数据目录诊断」（可写性/磁盘/来源/迁移）；库根不可写的只读横幅与写操作禁用仍属 B1/B4 范围 |
| PERM-1 | 已修 | 退出备份成功/失败写 `BACKUP_CREATE(_FAILED)` 本地审计；失败仍不阻断退出 |
| PERM-2 | 未做 | 设置页"配置只读"态属 B1 权限体验范围（本批只做诊断显示） |
| PERM-3 | 已修 | `platform/desktop_audit.py` 接线归档/清理/退出备份/更新替换四类；detail 带 Windows actor |
| PERM-4 | 已修 | `platform/single_instance.py`（data 目录 QLockFile + 第二实例激活首实例） |
| PERM-5 | 已修 | `.fernet_key` Windows 分支 DPAPI 保护（`core/config/dpapi.py`），旧明文自动升级留 `.bak`；Linux 0600 不变 |
| PERM-6 | 未做 | 诊断导出统一脱敏属 B4 支持包范围 |
| PERM-7 | 部分修 | 自更新去掉固定 `runas` 提权；更新失败提示改为"换可写目录"（UAC 可选路径未实现，exe 目录不可写时不提权） |

**仍未做（归属后续批次）**：§八 验收 6 条中的"非管理员安装到 Program Files"场景不再适用
（便携版无安装）；只读库根横幅/写操作禁用（B1）、诊断导出脱敏（B4）、UAC 可选提权路径。
