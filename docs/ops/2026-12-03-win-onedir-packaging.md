# Win onedir 打包与 zip 分发（v0.258.0，2026-12-03）

> 影响面：`desktop/PilotStd.spec`、`.github/workflows/ci.yml` 的 `exe` 作业、Win 发布物形态。
> 关联：`docs/architecture/modules/ui.md`「桌面宿主底座」、`docs/onboarding/08-known-boundaries.md`
> 「Win 便携形态边界」、`docs/governance/gates.md` v2.71。

## 一、为什么从 onefile 改成 onedir + zip

v0.257.1 的发布包是 PyInstaller `--onefile` 单文件 exe，用户反馈与排查结论：

| 症状 | 根因 | onedir 后的表现 |
|---|---|---|
| 启动慢（每次冷启动先自解压） | onefile 启动时把 Qt/onnxruntime 等数百 MB 二进制解压到 `%TEMP%\_MEIxxxx` | 启动只加载 `PilotStd/_internal/` 明文文件，不再解压 |
| 易被 AV 拦截/隔离 | 单文件自解压 + 打包壳形态是常见误报来源；解压出的临时 exe/dll 也会被扫描 | 二进制明文落盘，杀软可逐文件按白名单排除；UPX 已关闭 |
| 运行时缺模块/数据文件 | `_MEIPASS` 临时目录被清/隔离，且 spec 未登记部分运行时数据（如 `topic_index_data.json`） | 数据文件随 `_internal/` 固定落盘，spec 已补登记 + CI 打包前校验 |
| 排障难 | 用户机上看不到包内文件清单 | 直接看 `PilotStd/_internal/` 文件树与 `PilotStd/logs/app.log` |

## 二、产物形态（实测）

Release 上传 `PilotStd-v<version>-win64.zip`（文件名由 CI 用 `needs.version.outputs.version`
拼装）。zip 内只有一个根目录 `PilotStd/`，解压后：

```
PilotStd/
├── PilotStd.exe                      # 启动入口（PyInstaller windowed bootloader）
├── _internal/                        # 程序自带只读资源与二进制（非用户数据）
│   ├── pilotstd/
│   │   ├── core/topic_index_data.json                  # 聚合主题索引（模块级 import 读取）
│   │   ├── core/notification/user_moments_data.json    # 用户时刻清单（模块级 import 读取）
│   │   ├── announcement/data/source_code_corrections.json
│   │   └── i18n/*.json                                 # 三语语言包
│   ├── config/site_capabilities.yaml                   # 聚合路由能力模型
│   ├── data/ assets/ qt_translations/
│   ├── PyQt6/ onnxruntime/ ddddocr/ ...                # 二进制与依赖
│   └── base_library.zip                                # 标准库
├── config/     # 首次运行由 portable_paths 在 exe 同级创建（用户数据，不在 zip 内）
├── data/       # 同上（DB、备份、OCR 模型等）
└── logs/       # 同上（app.log / crash_log.txt）
```

实测（Python 3.14.2 + PyInstaller 6.22.2 + PyInstaller contrib hooks 2026.6，
`Windows-11-10.0.26300-SP0`，本机 Windows）：

| 指标 | 数值 |
|---|---|
| 构建命令 | `python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean` |
| 构建耗时 | 约 **176 s**（Analysis+COLLECT，日志 `176108 INFO: Build complete!`） |
| `dist/PilotStd/` 文件数 | **1280** |
| `dist/PilotStd/` 体积 | **510.9 MB** |
| `PilotStd.exe` | **16.7 MB**（PYZ 归档内嵌在 exe 中） |
| `PilotStd-v0.258.0-win64.zip` | **240.4 MB** / 1309 个 zip 条目（1280 文件 + 目录项） |
| `Compress-Archive -CompressionLevel Optimal` 耗时 | 约 47.7 s |

zip 完整性：`zipfile.testzip()` 全量 CRC 校验通过；关键文件在 zip 内的固定位置：

- `PilotStd/_internal/pilotstd/core/topic_index_data.json`
- `PilotStd/_internal/pilotstd/core/notification/user_moments_data.json`
- `PilotStd/_internal/pilotstd/announcement/data/source_code_corrections.json`

`ctypes.wintypes` 与 `pilotstd.core.notification._builders_defense` 已进 PYZ 归档
（`build/PilotStd/PYZ-00.toc` 同时命中两项；PYZ 内嵌在 `PilotStd.exe`，二进制内可检索到
`_builders_defense` / `ctypes.wintypes` 字符串）。用户机若仍报缺模块，先核对 exe 是否被 AV
替换/隔离，其次对照本文「排障」。

## 三、构建与发布（本地 / CI）

本地（与 CI 同口径；本机 Python 3.14 已验证，CI 固定 Python 3.12）：

```powershell
python -m PyInstaller desktop\PilotStd.spec --noconfirm --clean
$version = (Get-Content VERSION)
Compress-Archive -Path dist\PilotStd -DestinationPath "dist\PilotStd-v$version-win64.zip" -CompressionLevel Optimal
```

CI（`.github/workflows/ci.yml` 的 `exe` 作业，main push 且 `version` 作业成功时运行）：

1. `pyinstaller desktop/PilotStd.spec --noconfirm --clean`（onedir）；
2. **Package onedir zip**（PowerShell）：校验 `dist/PilotStd/PilotStd.exe` 与 3 个关键运行时
   数据文件存在 → `Compress-Archive` 打 `PilotStd-v<version>-win64.zip`；
3. **Upload onedir zip artifact**：`PilotStd-onedir-win64`，留存 7 天（排障，不依赖 Release）；
4. **Upload zip to Release**：仅在版本 bump 时上传 zip（不再上传单 exe），Release body 写明
   「完整解压后运行 `PilotStd/PilotStd.exe`」与「数据目录不在 zip 内」。

契约测试：`tests/test_ci_workflow_contract.py`（onedir 构建/zip 打包/只传 zip/artifact 校验）
与 `tests/test_desktop_packaging_contract.py`（spec onedir 结构、hiddenimports、datas、
`builder_ref` 模块存在性）。

## 四、便携语义与升级（数据目录不在 zip 内）

- **首次运行**：`platform/portable_paths.py` 按 `exe 同级 → %APPDATA%/PilotStd →
  %TEMP%/PilotStd` 逐级做真实写探测，选定后创建 `config/`、`data/`、`logs/`（便携模式分
  config/data/logs 子目录；appdata/temp 回退沿用历史布局）。全部不可写时弹窗提示并以退出码 1
  退出（不静默半死）。
- **数据不在 zip 内**：zip 只含程序；用户 DB/配置/日志/备份/下载都写在 exe 同级数据目录。
  **升级 = 替换 `PilotStd.exe` 与 `_internal/`，保留 exe 同级 `config/`、`data/`、`logs/`**。
  整个目录删除重解压等于重置（会丢数据），仅建议用于排障。
- **单实例/自更新保持不变**：锁文件 `pilotstd.lock` 在解析后的 data 目录；更新替换脚本仍走
  exe 目录普通写（无提权）。onedir 不改变这些语义，只改变程序文件布局。
- **解压位置**：不要把 exe 单独拖出 `PilotStd/` 运行（会找不到 `_internal/`）；zip 内 exe
  直接双击依赖解压工具行为，请先完整解压。

## 五、防 AV 与校验建议

1. **onedir + 明文文件**：避免 onefile 自解压行为，杀软可对 `PilotStd/_internal/**` 做文件级
   扫描/白名单。
2. **UPX 关闭**（spec 中两处 `upx=False`）：UPX 压缩壳是 AV 启发式误报常见来源；zip 分发下
   压缩收益由 zip 承担，UPX 带来的启动/误报成本不值得。需要更小目录体积时可改回 `upx=True`，
   但应同步评估 AV 误报（见本文「回滚」）。
3. **签名/校验（未做，建议后续）**：当前 exe 未做代码签名；如用户环境策略严格，建议后续对
   `PilotStd.exe` 做 Authenticode 签名并在 Release 附 SHA256。临时核对可对 zip 计算 SHA256 后
   与 CI 日志比对。
4. **发布说明**：Release body 与 `docs/onboarding/08-known-boundaries.md` 均写明"解压后运行"，
   减少"只下载 exe"或"zip 内直接双击"导致的误报。

## 六、排障清单

| 现象 | 先查 | 说明 |
|---|---|---|
| 启动即退/无窗口 | `PilotStd/logs/crash_log.txt`、`PilotStd/logs/app.log` 末尾 | 崩溃日志由 `main.py` 全局 excepthook 写入解析后的 logs 目录 |
| 报缺模块（如 `_builders_defense` / `ctypes.wintypes`） | `PilotStd/_internal/` 是否被 AV 隔离/替换；`PilotStd.exe` 大小是否异常 | PYZ 已内嵌在 exe，缺模块通常是 exe 被隔离或下载不完整 |
| 主题分组异常/日志「主题索引数据不可用」 | `PilotStd/_internal/pilotstd/core/topic_index_data.json` | 缺失时 v0.258.0 起降级为空表 + WARNING，不崩启动；补齐文件或重装即可 |
| 首次运行弹窗「无可写数据目录」 | exe 所在目录权限；`%APPDATA%`/`%TEMP%` 可用性 | 三级探测全失败才会弹；换到可写目录运行 |
| 设置页"数据目录"来源显示 appdata/temp | exe 同级是否可写 | 便携优先；不可写时自动回退，属设计内行为 |
| 聚合搜索路由失效 | `PilotStd/config/site_capabilities.yaml`（exe 同级优先）或包内 `_internal/config/...` | 用户覆盖文件损坏时回退无路由（聚合仍可用） |

## 七、回滚到 onefile（应急）

> 仅在 onedir 引发不可接受问题时执行；**spec 与 CI 必须同批回滚**（上传文件名/路径必须一致），
> 并同步 `tests/test_desktop_packaging_contract.py` 与 `tests/test_ci_workflow_contract.py`
> 的 onedir 断言，否则 CI 直接红。

1. `desktop/PilotStd.spec`：把 onedir 结构改回 onefile——
   - `EXE(...)` 去掉 `exclude_binaries=True`，并把 `a.binaries, a.zipfiles, a.datas` 作为
     位置参数传回（`EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], ...)`）；
   - 删除 `COLLECT(...)`；
   - 如需要可恢复 `upx=True` + `upx_exclude`（AV 风险自负）。
2. `.github/workflows/ci.yml` 的 `exe` 作业：删除 onedir 打包/artifact 步骤，Release `files`
   改回 `dist/PilotStd.exe`，body 改回单文件说明。
3. 测试：删除/改写 `tests/test_desktop_packaging_contract.py` 与
   `tests/test_ci_workflow_contract.py` 第 9 节；保留 `_topic_index` 兜底（与打包形态无关，
   仍应保留）。
4. 回滚后跑 `python -m PyInstaller desktop/PilotStd.spec --noconfirm --clean` 确认产出
   `dist/PilotStd.exe`，再按原流程发布。

## 八、遗留风险

- **构建环境差异**：本地验证用 Python 3.14.2，CI 用 `.github/workflows/ci.yml` 的
  `PYTHON_VERSION`（当前 3.12）。PyInstaller hooks 对两版本行为可能不同，最终发布物以
  CI windows-latest 构建为准；本机实测通过说明 spec 结构可用，但不替代 CI 实跑。
- **UPX 关闭的代价**：`dist/PilotStd/` 体积约 511 MB（zip 240 MB）；若网络分发成本敏感，可
  重新开启 UPX，但需评估 AV 误报与首次加载耗时。
- **未签名**：见「防 AV」节，严格的企业环境仍需代码签名。
- **包内 `pilotstd/platform/portable_paths.py` docstring 仍写"单文件便携版"**：该文件属宿主
  路径语义（B0.5 已有实现，本次不改语义），历史措辞待后续文档批统一；行为以本文与
  `docs/onboarding/08-known-boundaries.md` 为准。
- **PyInstaller 构建日志走 stderr**：本地 `Tee-Object` 管道会把 PyInstaller 的正常日志当
  `NativeCommandError` 输出（PowerShell 显示 exit code 1），以日志末尾
  `INFO: Build complete!` 与实际产物为准，不是构建失败。
