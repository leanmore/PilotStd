# Win 端本地权限与 Web 端鉴权解耦方案（B0.5 设计，2026-12-01）


> **架构更正（2026-12-02，重要）**：Win 端是**单文件便携版（Portable Exe）**，没有安装目录、无需 UAC/管理员、
> 不写注册表/服务；用户可放在任意有读写权限的目录运行。路径解析必须为
> `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd` 逐级静默探测，全部失败才弹窗拦截并退出。
> 本文中任何"安装目录/Program Files/管理员提权"假设一律作废；三层边界以
> `docs/plans/2026-12-02-architecture-layer-matrix.md` 为准。

> 用户要求：B0.5 在写代码前先出方案确认——Win 端调用共享后端（维护框架/敏感配置/清理）
> 时如何"合法通关"、如何按 Windows 方式管理本地数据与凭据、如何留痕而不依赖 Web 的
> Cookie/CSRF/JWT。**核心结论：两端不是"同一套鉴权改一改"，而是两套权限范式在同一个
> 共享核心上的分层——Web 鉴权只存在于 FastAPI 层，Win 走本机进程内直接调用，不经过也不应
> 经过 Web 鉴权；Win 的边界是 Windows 账户 + UAC + NTFS ACL，审计在共享核心内完成。**
> 关联：`docs/plans/2026-12-01-win-permission-model-assessment.md`（范式差异与缺陷清单）、
> `docs/plans/2026-12-01-win-web-alignment-assessment.md`（战役拆分）。

## 一、已核验的代码事实（解耦的可行性基础）

| 事实 | 证据 |
|---|---|
| `require_role` / JWT / CSRF 仅存在于 `docker/api/**`（FastAPI 层） | 全仓 `require_role` 仅 `docker/api/maintenance.py` 等 API 模块使用；`pilotstd/` 无鉴权装饰器 |
| 共享维护框架**不依赖 Request/角色**：`maintenance_ops.dry_run/apply` 是纯函数式契约（plan_token/单飞锁/备份/审计） | `pilotstd/monitor/maintenance_ops.py:254/344` |
| `write_audit` 的 `user_id` 可为 None；ContextVar 未设置时为 NULL，**无 Cookie 不会报错** | `pilotstd/core/audit.py:26-52` |
| 维护 apply 的审计载荷支持 `audit_extra` 合并（可注入本地操作者身份） | `maintenance_ops.py:344`（`audit_extra` 参数）、`_record_audit` |
| Win 端当前直接调用 manager/facade（归档、清理、下载、备份），本就绕过 HTTP 层 | `pilotstd/ui/**` 调用 `self._mgr.*` |

⇒ **"跳过 Web 的 require_role"不需要改 Web 鉴权，也不需要给 Win 造 JWT**：Win 直接调用
共享核心即可；需要补的是**本地操作者身份、审计留痕、目录权限与凭据保护**。

## 二、方案总览（分层）

```
┌──────────────────────── Web（Docker） ────────────────────────┐
│ uvicorn/FastAPI：JWT + RBAC(require_role) + CSRF + 审计 user_id │
│        ↓ 进程内调用                                            │
├──────────────────── 共享核心（pilotstd/，无鉴权） ─────────────┤
│ manager/facade · maintenance_ops · config · audit · db          │
│        ↑ 进程内调用（不经过 HTTP）                              │
├──────────────────────── Win（PyQt6） ─────────────────────────┤
│ DesktopOperator（Windows 账户/UAC 状态）                       │
│ DesktopOps 薄封装：注入 backup_fn / audit_extra / resource      │
│ 本地确认弹窗 + 单实例锁 + 目录权限诊断                          │
└───────────────────────────────────────────────────────────────┘
```

**分层原则**：鉴权在入口层（Web=HTTP 中间件；Win=Windows 账户与 UAC），**共享核心保持无鉴权**；
审计在核心层统一落库，入口层只提供"操作者身份"。这样两端不会互相污染，也不会出现
"Win 调用时缺 Cookie 报错"。

## 三、Desktop Privilege（本地特权）设计

1. **身份对象**：新增 `pilotstd/platform/desktop_operator.py`
   ```python
   @dataclass(frozen=True)
   class DesktopOperator:
       actor: str            # Windows 用户名（getpass.getuser）
       domain: str           # 机器名/域（可选）
       source: str = "windows_account"
       privilege: str = "local_admin" | "standard_user"   # UAC/IsUserAnAdmin 探测
   ```
   - 不引入密码/令牌；身份即当前登录用户，符合桌面单机模型；
   - `privilege` 仅用于**提示与危险操作开关**（非管理员时禁用"数据修复/恢复备份/替换程序"等），
     不作为共享核心的硬拦截（共享核心不感知角色，避免与 Web RBAC 耦合）。
2. **DesktopOps 薄封装**（`pilotstd/monitor/desktop_ops.py`，Core 侧保持无鉴权）：
   - `dry_run(op_id, mgr)` → `maintenance_ops.dry_run(op_id, db_path)`；
   - `apply(op_id, plan_token, mgr, confirmed)` → 注入 `backup_fn=mgr.db.backup`、
     `audit_resource="desktop://maintenance/<op>"`、
     `audit_extra={"actor": op.actor, "actor_source": "windows_account", "actor_privilege": op.privilege}`；
   - 危险操作要求 UI 二次确认（`confirmed=True` 才调用）+ 自动备份 + 本地审计；便携版无 UAC 前置；失败错误码与 Web 一致；
   - **不新增 HTTP 端点**，不在 Win 内起本地服务。
3. **"合法通关"定义**：Win 调用共享核心 = 进程内合法（代码即权限）；Web 的 `require_role`
   只约束网络入口。若未来 Win 需要远程操作服务端，则 Win 作为普通客户端登录（JWT+CSRF），
   与本方案不混用。

## 四、数据与配置路径隔离（Windows 原生）

| 资源 | 规则 |
|---|---|
| config/data/logs | 冻结模式：先试 `exe_dir/{config,data,logs}` 写探测 → 不可写回退 `%APPDATA%/PilotStd/...` → 再失败回退 `%TEMP%/PilotStd`；**回退链自身必须每级 try**（现状 PATHS-1/2/3 缺口） |
| 库根（`storage.root_dir`） | 用户选择；切换/启动/危险操作前做"存在 + 可写"探测；不可写 → 只读横幅 + 禁用写入操作；网络盘/OneDrive 同步目录给提示 |
| 便携版（无安装目录） | exe 同级可写→便携模式（数据在 exe 同级）；不可写→静默回退 `%APPDATA%/PilotStd`；再不可写→`%TEMP%/PilotStd`；**全部失败弹窗拦截并优雅退出**；不写注册表/不装服务 |
| 备份目录 | `data/backups`（随 data 目录解析）；退出自动备份失败 → 告警 + 本地审计，不静默 |
| 单实例 | `QLockFile(<data_dir>/pilotstd.lock)`：第二个实例激活已有窗口后退出，避免同库并发 |

## 五、本地敏感凭据（Bot Token 等）

1. **不把 `chmod 0600` 当 Windows 安全边界**（Windows 上仅只读属性）。现状 `crypto.py:87`/
   `manager.py:108`/`migrate.py:25` 的 `0o600` 在 Win 端失效；
2. **Windows 原生保护**：用 DPAPI（`CryptProtectData`，绑定当前 Windows 用户）加密
   `{DATA_DIR}/.fernet_key`（或直接加密 token 字段）。实现优先级：
   - 首选 `win32crypt`（pywin32，桌面依赖已含？若无则 `ctypes` 直接调 `crypt32.dll`，避免新增重依赖）；
   - 读取顺序：DPAPI 包裹的 key → 旧明文 key（兼容一次，成功后升级写回 DPAPI 版本）；
   - 解密失败/用户不匹配 → 明确错误与"请重新输入凭据"引导，不静默清空；
3. Linux 侧保持现有 0600 / 环境变量行为不变（同一模块分支，不改 Web 语义）。

## 六、审计留痕（无 Cookie/CSRF 兼容）

- 统一写本地 SQLite `audit_logs`（共享表）：`action` 与 Web 同名（`MAINTENANCE_APPLY`/
  `MAINTENANCE_APPLY_FAILED`/`BACKUP_CREATE`/`ARCHIVE_MOVE`/`CLEANUP_DELETE`/`UPDATE_REPLACE`），
  `resource` 用 `desktop://...` 标识来源，`detail` 内加 `actor/actor_source/actor_privilege`；
- `user_id=NULL` 合法（无 FK）；Web 行仍带 user_id，两端可按 action 汇总；
- **无 CSRF/JWT 不报错**：审计不读取 Request；ContextVar 未设置时返回 None（已核验）；
- 审计写失败：与 Web 一致——警告 + 不阻断业务，但 UI 状态栏提示"审计写入失败"。

## 七、B0.5 实施清单（方案确认后与 B1 并行）

| # | 项 | 文件 | 验收 |
|---|---|---|---|
| 1 | `_safe_dir` 统一回退链（config/data/logs） | `core/config/paths.py`、`core/logger.py` | 只读/无权限模拟下不崩且提示 |
| 2 | DesktopOperator（用户名/UAC 探测） | `platform/desktop_operator.py`（新） | 单元测试（mock getpass/ctypes） |
| 3 | DesktopOps 薄封装（dry-run/apply + 备份注入 + 审计 extra） | `monitor/desktop_ops.py`（新） | 无 Request 环境调用通过 + 审计行 actor 正确 |
| 4 | DPAPI 保护 fernet key（Win 分支 + 旧明文升级） | `core/config/crypto.py`/`secrets.py` | Windows roundtrip；Linux 行为不变 |
| 5 | 危险操作本地审计接线（归档/清理/更新/退出备份） | UI handlers + `core/audit` 复用 | 每类操作产生 audit_logs 行 |
| 6 | 单实例锁 | `main.py`/`ui`（`QLockFile`） | 双开只保留一个窗口 |
| 7 | 设置页"数据目录权限诊断 + 只读状态"（**不是**用户/角色页） | `ui/pages/settings` | 只读目录下保存禁用并提示 |
| 8 | 库根写预检 + 只读横幅 | UI/manager | 不可写时危险操作被禁用 |
| 9 | 测试（8~12 例）+ 文档（08/27/权限评估回写） | tests/docs | 门禁绿 |

**明确不做**：不改 `docker/api` 鉴权；不在 Win 实现 Web 用户/角色/RBAC；不在 Win 内起 HTTP 服务；
不用 chmod 模拟 Linux 权限；不给普通文件操作加 UAC 强制提权。

## 八、风险与回滚

- DPAPI 依赖 Windows；Linux CI 必须走分支跳过（`sys.platform` 判定），不得让 Web 行为变化；
- 旧明文 key 升级失败时保留旧文件可回滚（备份 `.fernet_key.bak`）；
- 单实例锁误锁：进程崩溃残留 → `QLockFile` 超时/stale 处理 + 手动删除说明；
- 审计接线只加"写"，不改既有业务流程；失败不阻断（与 Web 同口径）。

## 九、待用户确认

1. 便携版为单用户模型：当前 Windows 用户即操作者，**不再做"仅管理员"限制**；危险操作统一"二次确认 +
   自动备份 + 本地审计"。是否认可？
2. DPAPI 实现允许 `ctypes` 直调 `crypt32.dll`（不新增 pywin32 依赖）吗？
3. 确认后 B0.5 与 B1 并行开工；B0（5 个功能热修）已按批准启动。
