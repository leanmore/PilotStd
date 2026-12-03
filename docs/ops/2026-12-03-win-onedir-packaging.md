# Win 打包与 zip 分发（v0.260.0：发布 = onefile + zip，onedir 仅调试）

> 影响面：`desktop/PilotStd.spec`、`pilotstd/platform/win_required_modules.py`、`scripts/verify_win_bundle.py`、
> `main.py --selfcheck`、`.github/workflows/ci.yml` 的 `exe` 作业、Win 发布物形态。
> 关联：`docs/architecture/modules/ui.md`「桌面宿主底座」、`docs/onboarding/08-known-boundaries.md`
> 「Win 便携形态边界」、`docs/ci-lessons.md`「collect_submodules 不可靠」、`docs/governance/gates.md` v2.72。
>
> 历史沿革：v0.258.0 曾把发布物改成 onedir+zip；v0.259.0 该形态的 Release 产物启动即崩；
> **v0.260.0 用户明确要求发布形态改回单文件 exe + zip**（zip 根目录仅 `PilotStd.exe`），
> onedir 只保留为 CI 调试 artifact。

## 一、发布形态（v0.260.0 起）

Release 上传 `PilotStd-v<version>-win64.zip`，**zip 根目录只有一个文件**：

```
PilotStd-v0.260.0-win64.zip
└── PilotStd.exe          # PyInstaller onefile（windowed bootloader，启动解压到 %TEMP%\_MEIxxxx）
```

用户解压后双击 `PilotStd.exe` 即可；无需安装 Python。首次运行由
`platform/portable_paths.py` 解析数据目录（**exe 同级 → `%APPDATA%/PilotStd` →
`%TEMP%/PilotStd`**，来源标记 portable/appdata/temp），创建 `config/`、`data/`、`logs/`。

- **数据目录不在 zip 内**：升级 = 只替换 `PilotStd.exe`，保留 exe 同级数据目录；
  整目录删除重解压等于重置（会丢 DB/配置/日志）。
- **onefile 的已知代价**：每次冷启动把 Qt/onnxruntime 等二进制自解压到 `%TEMP%`，冷启动比
  onedir 慢；单文件自解压形态较易被 AV 启发式误拦。若用户环境出现启动慢/AV 拦截，
  可临时用 CI 的 onedir 调试 artifact（`PilotStd-onedir-debug-win64`）排障，但**不改变发布形态**。
- **onedir 仅调试**：`PILOTSTD_ONEDIR=1 pyinstaller desktop/PilotStd.spec` →
  `dist/PilotStd/PilotStd.exe + _internal/**`；spec 与 CI 均不把它放进 Release。

## 二、v0.259.0 启动崩溃根因（为什么这版要重建打包自证）

用户实测 v0.259.0（onedir 形态）启动即崩：

```
ModuleNotFoundError: No module named 'pilotstd.core.notification._builders_monitor'
栈：ui/.../_actions_ops.py:_init_manager → manager.py:__init__ → _init_event_builders
    → event_spec.py:builder_callable → importlib.import_module
```

次生现象：工具栏全失效、导入不自动扫描（`_init_manager` 抛异常冒泡到 Qt 槽，GUI 静默半死）。

根因链（**在打包环境/产物，不在源码**）：

1. `event_spec_data.py` 有 47 条 `builder_ref` 字符串、14 个 `_builders_*` 实现模块；按设计
   `event_spec` **不静态 import 构建器**（避免轻消费方被动加载渲染链路）→ PyInstaller 静态
   分析看不到这些模块，只能靠 `collect_submodules("pilotstd")` 兜底。
2. CI exe job **没有 `pip install -e .`**；`collect_submodules()` 内部用 `isolated.Python()`
   子进程扫描，**不继承 spec 进程 sys.path** → 子进程 import pilotstd 失败 → 默认
   `on_error="warn once"` 静默返回 **[]**（dddocr 因为 pip 安装过所以收集成功，反证成立）。
3. spec 的路径注入 `except NameError: _spec_dir = os.getcwd()` 在 CI 里取到 repo 根，再拼
   `..` → 插入 **repo 父目录**；CI log「Module search paths」= `['D:\a\PilotStd', ...,
   'D:\a\PilotStd\PilotStd', 'D:\a\PilotStd']` 实证。
4. 结果：v0.259 Release PYZ 只有 **468** 个 pilotstd 模块（本地正常构建 **512** 个），
   缺 **45 个纯动态导入模块**：`_builders_monitor`、`pilotstd.manager.settings_manager`
   （设置页）、`pilotstd.core.task*`/`task_history`/`task_status`/`task_reason`、
   `pilotstd.monitor.data_repair`/`data_reconcile`、`pilotstd.core.security`、
   `pilotstd.announcement.monitor`/`reconcile`、`pilotstd.core.notification.security_notifier`/
   `progress_reporter`/`user_moments`、`pilotstd.core.validity_name_backfill` 等。

结论：**`collect_submodules` 不是契约，显式清单 + 静态注册表 + 产物级校验才是**。

## 三、四道防线（缺一不可）

| # | 位置 | 做什么 | 失败表现 |
|---|---|---|---|
| 1 | `.github/workflows/ci.yml` | exe job 构建前 `pip install -e .`（修 collect 根因） | collect 数量可能为 0 → 防线 2 失败 |
| 2 | `desktop/PilotStd.spec` | 用 `SPECPATH` 定位 repo 根；打印 `sys.path[:3]`/collect 数量；从 `event_spec_data` 构建期解析 14 构建器并断言；`pilotstd/platform/win_required_modules.py` 并入 hiddenimports；collect 为 0 或 <400 → `SystemExit` | 构建直接失败，不产出缺模块包 |
| 3 | `scripts/verify_win_bundle.py` | 解析**产物 exe 内嵌 CArchive → PYZ → ZlibArchive**（onefile/onedir 同路径），断言 14/14 构建器 + 关键模块清单全部存在 | CI exit 1，Release 不发布 |
| 4 | `main.py --selfcheck --report dist/selfcheck.json` | 打包产物级冒烟（Qt 初始化前返回）：14 构建器可解析 / 4 个运行时数据文件 / `settings_manager`、`ctypes.wintypes` import；失败 exit 2 | CI 断言退出码 + 报告 `ok=false` 失败 |

### 3.1 构建器静态注册表（源码侧依赖固化）

`pilotstd/core/notification/_builders_registry.py` 静态 import 全部 14 个 `_builders_*` 模块，
构建 `builder_ref -> callable` 注册表：

- `resolve_builder(ref)`：注册表优先；未登记 ref 才走 importlib 兼容兜底；未知 ref 抛
  `BuilderResolutionError`（含 ref 原件）；
- `missing_builder_refs()` / `assert_all_builders_resolvable()`：自检与单测断言 47 ref 0 missing；
- `builder_module_names()`：14 模块稳定名单（磁盘/spec/产物三处同源）；
- `init_event_builders(specs)`：per-event 隔离初始化（坏 ref 只禁用该事件）。

`event_spec.builder_callable()` 改为走注册表（importlib 仅兜底），因此打包器**静态可见**全部
14 个构建器；`pilotstd/platform/win_required_modules.py` 再做显式清单双保险。

### 3.2 关键动态模块清单

`pilotstd/platform/win_required_modules.py`（`REQUIRED_MODULES` 元组，一行一个模块全名）至少覆盖：14 构建器、4 个通知渠道实现、
`settings_manager`、`core.task_*`、`core.security`、`core.validity_name_backfill`、
`monitor.data_reconcile|data_repair|data_repair_match`、`announcement.monitor|reconcile`、
`notification.security_notifier|progress_reporter|user_moments`。新增构建器/动态导入模块必须
在清单登记，否则构建期断言或 PYZ 校验会红。

### 3.3 启动侧兜底（即使产物再出问题也不静默）

- `manager._init_event_builders`：逐事件 try/except，坏 ref 记入 `_disabled_event_builders`
  并继续；通知模块部分不可用不拖死核心/工具栏/扫描；
- `_actions_ops._init_manager`：其余初始化异常 → `logger.error` + `QMessageBox.critical`
  （标题「核心未初始化」+ 原因 + 「监控未启动」）+ 状态栏常驻原因 + 工具栏置灰提示；
- 诊断入口：菜单「帮助 → 打开诊断信息」打开 logs 目录并显示 `crash_log.txt` 路径，
  **不依赖 manager/通知模块**（核心未初始化时仍可用）。

## 四、本地构建与验证（实测命令）

```powershell
# 发布形态（默认 onefile）
python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean
# 产物 PYZ 断言：14/14 构建器 + 关键动态模块清单（onefile exe 内嵌 PYZ）
python scripts\verify_win_bundle.py dist\PilotStd.exe --expect-builders 14
# 打包产物自检（不启动 GUI；退出码 + JSON 报告为判据）
dist\PilotStd.exe --selfcheck --report C:\Temp\selfcheck.json
# zip 根目录仅 exe
Compress-Archive -Path dist\PilotStd.exe -DestinationPath "dist\PilotStd-v0.260.0-win64.zip" -CompressionLevel Optimal
```

```powershell
# 调试形态（不进 Release）
$env:PILOTSTD_ONEDIR="1"
python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean
Remove-Item Env:PILOTSTD_ONEDIR
```

> PyInstaller 日志走 stderr：PowerShell 管道会把正常日志显示成 `NativeCommandError`
> （exit code 1 的假象）；以 `INFO: Build complete!` 与实际产物为准。

### 4.1 本地实测（Python 3.14.2 + PyInstaller 6.22.2，Windows 11）

| 指标 | 实测值 |
|---|---|
| 构建命令 | `python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean` |
| 构建耗时 | 约 **160 s**（`INFO: Build complete!`） |
| `[BUILD] collect_submodules(pilotstd)` | **513**（阈值 400；本地已 `pip install -e .` 等价环境） |
| `[BUILD] builder modules on disk` | **14/14**（构建期断言通过） |
| `dist/PilotStd.exe` | **240.0 MB**（251,669,091 bytes） |
| 产物 PYZ 模块总数 | **2308**，构建器 **14/14**、关键模块 **33/33** |
| `verify_win_bundle.py` | exit 0（`[VERIFY][PASS] 33/33 关键模块存在，构建器 14/14`） |
| `--selfcheck` | exit 0；报告 `ok=true, frozen=true, version=0.260.0, builders=14, missing=[], warnings=[]` |
| `PilotStd-v0.260.0-win64.zip` | **238.8 MB**（250,374,583 bytes），zip 条目 `['PilotStd.exe']`，CRC 全量校验通过 |
| zip SHA256 | `9d8ef647e8c1c8d600e49d0e5518781161145ed8a4ebcd931f4df877545aa6f1` |
| GUI 冒烟（fresh 数据目录） | 进程 30s 存活（onefile 父/子双进程正常）、`logs/app.log` 278 行：`PilotStd 启动完成` → DB 迁移 v80/v81/v82 → `file_index 启动校验完成（延迟 5.0s）` → `retry drain`；**无 `crash_log.txt`、无 `_builders_` ModuleNotFoundError、无「核心初始化失败」** |

失败可见性实测（同批验证第 3 节防线）：故意保留一个被强杀进程留下的坏 DB 再启动，日志出现
`核心初始化失败，界面功能不可用: OperationalError: disk I/O error` + traceback（**可见降级生效，
不再静默**），删除数据目录后 fresh 启动恢复正常。用户机上的数据目录损坏应按排障清单处理。

## 五、CI exe 作业（v0.260.0）

1. `pip install -r desktop/requirements-win.txt` + `pip install pyinstaller` + **`pip install -e .`**；
2. `pyinstaller desktop/PilotStd.spec --noconfirm --clean`（默认 onefile，构建日志打印
   collect 数量与构建器清单）；
3. `python scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14`；
4. `Compress-Archive` 打 `PilotStd-v<version>-win64.zip`（zip 根目录仅 `PilotStd.exe`）；
5. `dist/PilotStd.exe --selfcheck --report dist/selfcheck.json`，断言退出码 0 且报告 `ok=true`；
6. 上传 zip artifact（`PilotStd-onefile-win64`，排障用）；
7. onedir 调试：`PILOTSTD_ONEDIR=1` + `--distpath dist-onedir --workpath build-onedir` 构建 →
   PYZ 断言 → 上传 `PilotStd-onedir-debug-win64`（7 天，**绝不进 Release**）；
8. Release 仅在版本 bump 时上传 zip，body 按「解压后双击 `PilotStd.exe`」口径。

契约测试：`tests/test_ci_workflow_contract.py`（第 9 节：pip install -e . / onefile 构建 /
PYZ 断言 / selfcheck / zip 根目录单 exe / onedir 仅调试）与
`tests/test_desktop_packaging_contract.py`（SPECPATH、collect 自证、14 构建器构建期断言、
关键动态模块清单、onefile/onedir 分支结构、datas 登记）。

## 六、便携语义与升级

- 首次运行：exe 同级可写 → portable（`config/`、`data/`、`logs/` 与 exe 同级）；不可写则
  `%APPDATA%/PilotStd` → `%TEMP%/PilotStd`；全部不可写时弹窗并以退出码 1 退出。
- **升级 = 替换 `PilotStd.exe`**，数据目录保留；onefile 不需要处理 `_internal/`。
- 单实例/自更新语义不变：锁文件 `pilotstd.lock` 在解析后的 data 目录；更新替换脚本仍走
  exe 目录普通写（无提权）。
- 包内自带数据 ≠ 用户数据：包内只读资源在 onefile 的 `_MEIPASS`（运行时解压目录），
  用户数据永远在 exe 同级数据目录。

## 七、排障清单

| 现象 | 先查 | 说明 |
|---|---|---|
| 启动即退/无窗口 | `logs/crash_log.txt`、`logs/app.log` 末尾 | 崩溃由 `main.py` 全局 excepthook 写解析后的 logs 目录 |
| `ModuleNotFoundError: pilotstd...` | 先跑 `PilotStd.exe --selfcheck --report <path>`；本地跑 `scripts/verify_win_bundle.py` | v0.260.0 起 PYZ 已断言关键模块；若自检失败说明下载不完整/被 AV 替换，或 CI 构建自证失效 |
| 主题分组异常/「主题索引数据不可用」 | 包内 `topic_index_data.json`；`logs/app.log` | 缺失降级为空表 + WARNING，不崩启动 |
| 首次运行弹窗「无可写数据目录」 | exe 所在目录权限；`%APPDATA%`/`%TEMP%` 可用性 | 三级探测全失败才会弹；换可写目录运行 |
| 核心初始化失败弹窗 | 弹窗原因 + 菜单「帮助 → 打开诊断信息」 | 状态栏常驻原因；修复后重启 |
| 设置页打不开 | `--selfcheck` 的 `import:pilotstd.manager.settings_manager` 检查项 | v0.260.0 已把该模块列入关键清单 + PYZ 断言 |
| 单事件通知缺失 | `logs/app.log` 搜索「builder 初始化失败，已禁用事件」 | per-builder 隔离后的预期降级；按 ref 修复/重打包 |
| 聚合搜索路由失效 | exe 同级 `config/site_capabilities.yaml` 或包内 `config/` | 用户覆盖文件损坏时回退无路由（聚合仍可用） |

## 八、回滚与变更纪律

- **发布形态变更必须 spec + CI + 契约测试同批改**：2026-12-03 一天内 onefile→onedir→onefile
  两次切换，每次都要同步 `desktop/PilotStd.spec`、`.github/workflows/ci.yml`、
  `tests/test_desktop_packaging_contract.py`、`tests/test_ci_workflow_contract.py` 与本文件。
  只改一处会导致 Release 上传路径不存在/CI 直接红。
- **回滚到 onedir 发布（仅在 onefile 不可接受时，需用户拍板）**：spec 设 `PILOTSTD_ONEDIR=1`
  默认 onedir 分支、CI 改打包目录 zip、Release 上传目录 zip，并同步契约测试；onedir 下
  `_internal/` 明文可排查但体积更大（历史实测：目录 510.9 MB，zip 240.4 MB）。
- **禁止只补 `hiddenimports` 就当修复**：必须同时保留「静态注册表 + 显式清单 + 构建期断言 +
  产物 PYZ 校验 + `--selfcheck`」，否则同一类动态模块缺失会在下一个 builder/模块再现。

## 九、遗留风险

- **构建环境差异**：本地验证用 Python 3.14.2，CI 用 `PYTHON_VERSION`（当前 3.12）。最终发布物
  以 CI windows-latest 构建为准；本地实测通过说明 spec/脚本可用，但不替代 CI 实跑。
- **onefile 固有代价**：冷启动自解压（Qt/onnxruntime 大）、AV 误报面比 onedir 大；已在
  Release body/文档写明排障与回滚口径。
- **未签名**：exe 未做 Authenticode 签名；严格企业环境仍建议加签名并在 Release 附 SHA256。
- **PyInstaller 构建日志走 stderr**：本地 `Tee-Object` 管道会把正常日志当 `NativeCommandError`，
  以日志末尾 `INFO: Build complete!` 与实际产物为准，不是构建失败。
