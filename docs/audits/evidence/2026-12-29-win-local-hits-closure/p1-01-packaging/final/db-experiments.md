# DB 迁移 checksum 对照实验（最终构建 bc9d8a42）

> 目的：区分「旧版本 DB 迁移 checksum 漂移」与「frozen/source 校验口径不兼容」。  
> 结论先行：**(c) 旧 M1 DB 可被当前源码正常打开 → 不是旧版本漂移；这是 frozen exe 与 source 的 checksum 口径双向不兼容；(a) source 创建的 DB 被 exe 拒绝 = 真实打包/部署阻塞（混合源码/打包工作流），需 root 决策是否修复后再验收。** 最终 run 环境（exe 自建 DB）本身可用，root CUA 可继续。

## 1. 方法

- **当前源码**：`bc9d8a42` 的干净导出副本 `exp\source-work`，以真实入口 `main.py --cli task --format json` 打开/创建 DB（`SUPERUSER=superadmin`、`STANDARD_ROOT=exp\library`；数据目录在副本内，不写真实库）。
- **当前 exe**：本最终构建 `PilotStd.exe`（SHA256 `071f435a…`，Python 3.14.2 / PyInstaller 6.22.2），以真实入口 `PilotStd.exe --cli task --format json` 打开/创建 DB（隔离目录 `exp\exe-work`）。
- **旧 M1 DB**：`C:\Temp\pilotstd-m1-win-20261228\data\pilotstd.db`（2026-12-28 由源码态创建，v101；原始 SHA256 `76903f0d…`）；经 SQLite backup API 复制为 `exp\db\old-m1.db`（copy SHA256 `ef9d9700…`）后使用，未修改原文件。
- 每次运行为独立/重置后的工作目录；`probe_run.py` 负责 90s 超时、崩溃日志探测与仅本次目录的进程清理；DB 复制用 SQLite backup API（避免 WAL 拷贝不完整）。全部在临时目录；未写真实库/配置/生产。

## 2. 对照矩阵（实测）

| 组 | DB 创建者 | 打开者 | 运行标签 | 结果 | 退出码/日志 |
|---|---|---|---|---|---|
| (a) | 源码 `bc9d8a42`（`src-create`） | **exe** `bc9d8a42` | `exe-open-srccreated` | **FAIL** | exit **1**；crash_log；`迁移 v2 的脚本逻辑已变更，checksum 不匹配。存储: 427910d1…, 标准化: 57091127…` |
| (a 对照) | 源码 `bc9d8a42` | 源码 `bc9d8a42` | `src-create` | PASS | exit 0，4.82s；创建并打开 DB，`暂无任务记录。` |
| (b) | **exe** `bc9d8a42`（`exe-create`） | exe `bc9d8a42` | `exe-reopen` | PASS | exit 0（14.48s 创建 / 13.28s 重开）；无 crash |
| (b) | exe `bc9d8a42` | **源码** `bc9d8a42` | `src-open-execreated` | **FAIL** | exit **1**；crash_log；`checksum 不匹配。存储: 57091127…, 标准化: 427910d1…` |
| (c) | 旧 M1（源码态，2026-12-28） | **源码** `bc9d8a42` | `src-open-oldm1` | **PASS** | exit 0，2.82s；stdout 正常输出 2 条 `completed` 任务（archive/scan） |
| (c) | 旧 M1（源码态，2026-12-28） | **exe** `bc9d8a42` | `exe-open-oldm1` | **FAIL** | exit **1**；crash_log；`checksum 不匹配。存储: 427910d1…, 标准化: 57091127…` |
| 最终 run DB | exe 自建 + 注入 M1 已索引行 | exe `bc9d8a42` | `exe-final-cli` | PASS | exit 0，12.25s；stdout 300 B 合法 JSON（2 条任务） |

- 机器可读矩阵：`db-cases/db-matrix.json`；各 case meta/stdout/app/crash 摘录：`db-cases/`；DB checksum 与哈希：`db-cases/db-checksums.json`。
- 运行笔记：
  - 三个 FAIL 都是 `pilotstd.core.db._migration_checksum.verify_migration_checksums` 抛 `DatabaseError: 迁移 v2 的脚本逻辑已变更，checksum 不匹配`（`app.log` 有「存储 vs 标准化」完整行；`crash_log.txt` 有栈）；exit 1，未产生业务写入。
  - 旧 M1 DB 被当前源码接受（exit 0、任务 JSON 正常）：**当前源码对旧 M1 DB 的 checksum 校验全部通过**；所以 (c) 的失败不是“旧库相对当前源码漂移”。

## 3. 根因（证据链）

`pilotstd/core/db/_migration_checksum.py`：

- `norm_checksum(fn)`：`inspect.getsource(fn)` → `norm_source()` 去注释/空行 → SHA256；**若取不到源码（冻结 `_MEIPASS` 内无 `.py` 源文件），回退 `str(fn.__code__.co_code)`**（`compute_checksum` 同样回退）。
- 实测（bc9d8a42，Python 3.14.2）：
  - 源码态 v2：norm = `427910d14fe6e8cf…`，raw = `457a497f603ac55a…`；v101：norm = `c44e1f6b22b7abb2…`，raw = `5ed6771f41288518…`。
  - 冻结 exe 创建 DB 时存入：v2 = `57091127ca9385b3…`，v101 = `c40260db3a9b3a98…`（均为 `co_code` 回退哈希）。
  - 旧 M1 DB 与 source 创建 DB 存入的是源码 norm（v2 `427910d1…`、v101 `c44e1f6b…`）。
- `verify_migration_checksums` 用**当前运行态**（source 或 frozen）计算的 norm/raw 去比对库内存储值：
  - exe 打开 source-created / 旧 M1 DB：存储 `427910d1…` vs 冻结 norm `57091127…`（raw 也不等）→ 报错；
  - source 打开 exe-created DB：存储 `57091127…` vs 源码 norm `427910d1…`（raw 也不等）→ 报错。
- **直接验证回退口径**：源码态对 v2/v101 计算 `hashlib.sha256(str(fn.__code__.co_code).encode()).hexdigest()` = `57091127ca9385b3…` / `c40260db3a9b3a98…`，与冻结 exe 存储值**逐位一致** → 冻结态确实走了 `inspect.getsource` 失败的 `co_code` 回退（`inspect.getsource` 在 `_MEIPASS` 无 `.py` 源文件时取不到源码）。
- 同一 Python 3.14.2 下 `bfc97e18` 与 `bc9d8a42` 两次冻结构建存出的 v2/v101 哈希一致（`57091127…`/`c40260db…`），说明冻结口径在**同 Python 字节码**下稳定；但 `.github/workflows/ci.yml` 的 `PYTHON_VERSION` 为 `3.12`，与本地构建 Python `3.14.2` 不同 → CI 构 exe 的 `co_code` 哈希预计与本地不同；**跨 Python/跨构建的既有 DB 兼容性未验证且很可能不兼容**。
- 注：`raw` 源码哈希（`457a497f…`）与 M1/源码存储的 norm（`427910d1…`）不同，所以 verify 的“历史 raw 自愈”分支也不会触发。

## 4. 结论（回答 lead 的判定要求）

1. **(c) 源码接受旧 M1 DB → 不是旧版本 DB 迁移 checksum 漂移**（至少相对当前源码）；M1 DB 存储口径与 bc9d8a42 源码一致。
2. **这是 frozen/source 双向不兼容**：(a) source→exe FAIL、(b) exe→source FAIL，两个方向都失败。
3. **(a) 失败 = 真实打包/部署阻塞**：
   - 源码态创建/迁移过的 DB（开发调试、迁移/回填脚本、源码 CLI、历史工作流）交给打包 exe 会直接拒绝启动（`核心初始化失败` / CLI exit 1）；
   - 现有用户 DB 若由**不同 Python/不同构建**的 exe 创建（例如 CI 3.12 发布包 vs 本机 3.14.2 构建，或未来 Python 升级），也会大概率被拒；本次未持有旧 Release exe 创建的 DB，跨版本这一支未实测，但机制上由 `co_code` 决定。
4. **最终 run 环境不受阻**：DB 由本 exe 自己迁移生成；`exe-create`/`exe-reopen`/`exe-final-cli` 均 PASS；GUI offscreen 启动 PASS（见 `headless-*`）。root 可在此环境做 CUA 真实入口验证；但 P1-01 若按“目标部署既有库/混合工作流”严格口径验收，建议先修复或明确记录边界，不应把本环境结果当作全部通过。

## 5. 建议修复（未实施；本次未改生产代码）

1. **（首选）环境无关的迁移 checksum manifest**：在构建期/CI 从迁移源码生成规范化 checksum 清单（例如 `pilotstd/core/db/migration_checksums.json`，或构建脚本生成并打包为资源），source 与 frozen 都用同一清单存储/校验；源码/迁移改动时清单校验失败 → 保留 P-106 保护。
2. （备选）把迁移 `.py` 源码作为 datas 打进包，使 `inspect.getsource` 在冻结态可用；需验证 `__file__`/linecache 路径；不如 manifest 稳健、且增大包体。
3. **既有 DB 兼容**：对历史发布 exe 已写入的 frozen-basis checksum 提供受控兼容（受支持构建的哈希清单/一次性自愈），避免升级后旧用户库被拒；同时保留真正源码变更的阻断。
4. **回归测试**：CI 增加冻结构建后的真实对照：source-created DB → exe 打开；exe-created DB → source 打开；旧版本 exe-created DB → 新 exe 打开；并覆盖 CI 同 Python 版本。修后重建、重跑本矩阵。
5. 在完成修复/决策前：**不要**把源码态或其它环境创建的 DB 放进最终 `run\data`；保持 exe 自建 DB。

## 6. 实验证据文件

- `db-cases/db-matrix.json`、`db-cases/db-checksums.json`
- `db-cases/exe-open-srccreated-{meta.json,app-excerpt.txt,crash-excerpt.txt}`
- `db-cases/src-open-execreated-{meta.json,app-excerpt.txt,crash-excerpt.txt}`
- `db-cases/exe-open-oldm1-{meta.json,app-excerpt.txt,crash-excerpt.txt}`
- `db-cases/src-open-oldm1-{meta.json,stdout.json}`、`db-cases/src-create-{meta.json,stdout.txt}`
- `db-cases/exe-create-meta.json`、`db-cases/exe-reopen-meta.json`、`db-cases/exe-final-cli-meta.json`、`db-cases/final-cli-stdout.json`
- 复现脚本（脱敏副本，Python 以 `.py.txt`）：`../scripts/probe_run.py.txt`、`copy_db.py.txt`、`setup_exp.py.txt` 等。
- 原始 DB 副本不纳入仓库证据（`exp\db\*` 仅在临时目录；其中 `old-m1.db` 含真实账号审计行，不复制）。
