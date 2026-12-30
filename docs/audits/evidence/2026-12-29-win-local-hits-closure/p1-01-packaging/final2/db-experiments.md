# DB 迁移 checksum 修复复测（最终构建 `04308ba1`）

> 结论：**矩阵 (a)–(e) 全部 PASS**。`04308ba1` 的静态清单 `pilotstd/core/db/migration_checksums.json`（source/frozen 共用）+ 旧冻结 `co_code` 口径自愈修复已验证：
> - 新源码/新 exe 创建的 DB 都存 manifest 源码 norm（v2 `427910d1…`、v101 `c44e1f6b…`），source↔exe 双向可开；
> - 旧 M1（源码态）DB 被新 exe 直接接受；
> - 旧冻结 exe（`bc9d8a42` final1 run DB，v2 `57091127…`/v101 `c40260db…`）被新 exe 打开时自愈为 manifest norm（本轮 **100 条**迁移 WARNING，v2–v101），integrity ok、2 作业/11 行/3,911 字符/2 份索引均保留；
> - 新 exe 自建的最终 run DB 可被当前源码打开。
> 残余：旧冻结 DB 自愈依赖**同 Python 字节码**（旧 `co_code` 哈希）；本轮 (d) 为 `bc9d8a42` + 本地 Python 3.14.2 旧 DB；旧 CI（Python 3.12）发布 exe 创建的 DB 在本机 3.14.2 新 exe 上的自愈**未验证**（预计需 CI 3.12 新 exe），正式发布以 CI 同版本复验升级路径。

## 1. 方法

- **当前源码**：`04308ba1` 干净导出副本 `exp\source-work`，真实入口 `main.py --cli task --format json`（`SUPERUSER=superadmin`、`STANDARD_ROOT=exp\library`，数据目录在副本内）。
- **当前 exe**：本最终2构建 `PilotStd.exe`（SHA256 `92535992…`，Python 3.14.2 / PyInstaller 6.22.2），`PilotStd.exe --cli task --format json`（隔离 `exp\exe-work`）。
- **旧 M1 DB**：`C:\Temp\pilotstd-m1-win-20261228\data\pilotstd.db`（2026-12-28 源码态，v101；原始 SHA `76903f0d…`；backup 副本 `old-m1.db` SHA `ef9d9700…`）——source 口径 norm（v2 `427910d1…`）。
- **旧冻结 exe DB**：`C:\Temp\pilotstd-win-exe-final-20261229\run\data\pilotstd.db`（`bc9d8a42` final1 exe 自建 schema + 注入 M1 索引行；原始 SHA `7ebdfe8c…`，读取用 backup 副本 `old-frozen-exe-run.db` SHA `b11ffec2…`；**原文件保持未改动**）——旧冻结 co_code 口径（v2 `57091127…`、v101 `c40260db…`）。
- 所有运行在隔离/重置工作目录；`probe_run.py` 负责超时、崩溃日志探测与仅本目录进程清理；DB 复制用 SQLite backup API；旧 M1/旧冻结/旧 final1 run 原始文件不修改。全部临时目录，未写真实库/配置/生产。

## 2. 矩阵结果（全部 PASS）

| 组 | DB 创建者 | 打开者 | 运行标签 | 结果 | 耗时 | 证据 |
|---|---|---|---|---|---|---|
| 对照 | 源码 04308ba1 | 源码 04308ba1 | `src-create` | **PASS** exit 0 | 6.02s | `db-cases/src-create-*` |
| 对照 | 新 exe 04308ba1 | 新 exe 04308ba1 | `exe-create` | **PASS** exit 0 | 19.34s | `db-cases/exe-create-*` |
| 对照 | 新 exe 04308ba1 | 新 exe 04308ba1 | `exe-reopen` | **PASS** exit 0 | 14.34s | `db-cases/exe-reopen-*` |
| **(a)** | 源码 04308ba1 | **新 exe 04308ba1** | `exe-open-srccreated` | **PASS** exit 0 | 13.85s | `db-cases/exe-open-srccreated-*` |
| **(b)** | 新 exe 04308ba1 | **源码 04308ba1** | `src-open-execreated` | **PASS** exit 0 | 2.01s | `db-cases/src-open-execreated-*` |
| **(c)** | 旧 M1（源码态 2026-12-28） | **新 exe 04308ba1** | `exe-open-oldm1` | **PASS** exit 0；stdout 2 条任务 JSON（300 B） | 13.53s | `db-cases/exe-open-oldm1-*` |
| (c 参考) | 旧 M1 | 源码 04308ba1 | `src-open-oldm1` | **PASS** exit 0；2 条任务 | 2.41s | `db-cases/src-open-oldm1-*` |
| **(d)** | **旧冻结 exe `bc9d8a42`**（final1 run DB） | **新 exe 04308ba1** | `exe-open-oldfrozen` | **PASS** exit 0；**自愈 100 条**（v2–v101）；stdout 2 条任务（300 B） | 13.88s | `db-cases/exe-open-oldfrozen-*`、`selfheal-excerpt.txt` |
| (d 参考) | 旧冻结 exe `bc9d8a42` | 源码 04308ba1 | `src-open-oldfrozen` | **PASS** exit 0；自愈 100 条；2 条任务 | 2.41s | `db-cases/src-open-oldfrozen-*` |
| **(e)** | **新 exe 04308ba1 自建最终 run DB**（+注入 M1 行） | **源码 04308ba1** | `src-open-newrun` | **PASS** exit 0；2 条任务 JSON（300 B） | 2.02s | `db-cases/src-open-newrun-*` |
| 最终 run | 新 exe 04308ba1 自建最终 run DB | 新 exe 04308ba1 | `exe-final-cli` | **PASS** exit 0；2 条任务 JSON（300 B） | 13.38s | `final2/cli-final-*`、`db-cases/exe-final-cli-*` |

- 全部 case 无 crash_log、无超时；`db-cases/db-matrix.json` / `db-matrix-raw.json` 为机器可读矩阵；各 case meta/stdout/app 日志在 `db-cases/`。
- 非 JSON 空列表提示（`src-create`/`exe-create`/`exe-reopen`/`exe-open-srccreated`/`src-open-execreated`）在 windowed exe 重定向时为 GBK/cp936（`暂无任务记录。`），证据中转写为 UTF-8 `.txt`；JSON 结果为 300 B 原始 UTC-8/ASCII 文件。

## 3. DB checksum 事实（`db-cases/db-checksums.json`）

| DB | 大小 | v2 checksum | v101 checksum | 说明 |
|---|---|---|---|---|
| `source-created.db`（源码 04308ba1 建） | 1,126,400 | `427910d1…` | `c44e1f6b…` | manifest norm |
| `fresh-exe.db`（新 exe 04308ba1 建） | 1,126,400 | **`427910d1…`** | **`c44e1f6b…`** | **新 exe 也存 manifest norm**（修复生效；旧 bc9d8a42 exe 存 `57091127…`/`c40260db…`） |
| 旧 M1（副本 `old-m1.db`） | 1,138,688 | `427910d1…` | `c44e1f6b…` | 旧源码口径 norm；新 exe 直接接受 |
| 旧冻结 exe DB（**before**，final1 run 副本） | 1,134,592 | `57091127…` | `c40260db…` | 旧 co_code 口径；fi/lin/jobs=2/2/2；text 11/3,911 |
| 旧冻结 exe DB（**after 新 exe 自愈**） | 1,134,592 | **`427910d1…`** | **`c44e1f6b…`** | integrity ok；fi/lin/jobs=2/2/2；text 11/3,911；`user_credentials` 4（空渠道凭证从 config 迁入，非真实凭据）、audit 0 |
| 旧冻结 exe DB（after 源码自愈） | 1,134,592 | `427910d1…` | `c44e1f6b…` | 同上（参考） |
| 旧 M1 after 新 exe | 1,138,688 | `427910d1…` | `c44e1f6b…` | 行/索引不变；fi/lin=2/2；text 11/3,911；旧 audit 4 保留（隔离副本） |
| **最终2 run DB（交接时）** | 1,134,592 | `427910d1…` | `c44e1f6b…` | SHA `c8b5ef1d…`；fi/lin/jobs=2/2/2；text 11/3,911；creds/audit 0；无 sidecar |
| 旧 final1 run DB 原文件 | 1,134,592 | `57091127…` | `c40260db…` | SHA `7ebdfe8c…` **未改动**（保留作 (d) 输入与历史） |

- **自愈证据**：`exe-open-oldfrozen` 与 `src-open-oldfrozen` 的 app.log 各记录 **100 条** `迁移 vN 的 checksum 为历史冻结态口径，已自动修复为标准化值` WARNING（v2–v101）；`selfheal-excerpt.txt` 摘录 v2/v101；完整脱敏日志：`db-cases/exe-open-oldfrozen-app.log.txt`、`db-cases/src-open-oldfrozen-app.log.txt`。
  - v2：`57091127ca9385b3…` → `427910d14fe6e8cf…`
  - v101：`c40260db3a9b3a98…` → `c44e1f6b22b7abb2…`

## 4. 修复机理（`04308ba1`，未改本次任务生产代码）

- 新增静态清单 `pilotstd/core/db/migration_checksums.json`（`migrations.<v>.{raw,norm}`，源码口径；由 `MIGRATIONS + inspect.getsource + norm_source` 生成；进 spec datas）。
- `_migration_checksum.py`：`compute_checksum`/`norm_checksum` **优先取清单** `raw`/`norm`（source/frozen 一致）；清单缺失/损坏才降级旧 `inspect/co_code` 并 WARNING。
- `verify_migration_checksums` 四级：norm 匹配 → raw 自愈（旧逻辑）→ **旧冻结 `co_code` 口径自愈**（`hashlib.sha256(str(fn.__code__.co_code).encode())` == 存储值 → 写回 norm + WARNING）→ 其余仍 `DatabaseError`（P-106 保留）。
- spec datas 增 `pilotstd/core/db/migration_checksums.json`；`tests/test_migration_checksum_guard.py` 4 例 + `tests/test_desktop_packaging_contract.py` 要求 prompts+清单。
- 本轮实测 TOC：prompts 3 文件 + `pilotstd/core/db/migration_checksums.json` 均在包内（`final2/artifact-info.json`）。

## 5. 残余限制

1. **旧冻结 DB 自愈的字节码边界**：自愈用当前 Python 计算 `str(fn.__code__.co_code)` 的哈希与旧库存储值比对；只有旧库由**相同 Python 字节码**的旧 exe 创建时才能匹配。本轮 (d) 是 `bc9d8a42` + 本地 Python 3.14.2 旧 DB；旧 **CI（Python 3.12）** 发布 exe 创建的 DB 在本机 3.14.2 新 exe 上预计无法自愈（该旧库存储的是 3.12 `co_code` 哈希）；需 CI 3.12 新 exe 复验（预计可自愈）。本次**未验证** CI 3.12 构建/升级路径。
2. 新 DB 不再依赖 `co_code`（manifest norm 统一），因此新 source/exe 间互开与跨构建一致性已修复；后续若迁移源码改动，应同步更新清单（测试锁定清单一致）。
3. 本地产物 Python 3.14.2 ≠ CI 3.12；发布物以 CI 为准。
4. 最终2 run DB 由新 exe 自建；root CUA 仍待执行；不操作桌面。

## 6. 证据文件

- `db-cases/db-matrix.json`、`db-cases/db-matrix-raw.json`、`db-cases/db-checksums.json`
- `db-cases/selfheal-excerpt.txt`、`db-cases/exe-open-oldfrozen-app.log.txt`、`db-cases/src-open-oldfrozen-app.log.txt`
- `db-cases/<case>-meta.json`、`-stdout.{json,txt}`、`-app.log.txt`（相关 case）
- 复现脚本（`.py.txt`）：`scripts/run_matrix_final2.py.txt`、`probe_run.py.txt`、`copy_db.py.txt`、`setup_exp.py.txt` 等。
- 原始 DB 副本仅在临时目录 `C:\Temp\pilotstd-win-exe-final2-20261229\exp\db\`；未纳入仓库证据（旧 M1 副本含旧审计行；旧冻结副本为隔离样本）。
