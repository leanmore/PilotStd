# CI 修复经验总结

## 2027-01-02 CI 优化实测结果（P0/P1/P2，详见 audit evidence §6）

- **P0 文档-only 快速通道**：纯文档 PR #322 **4.22 分钟**（run `#2462`；`test-backend` fast 3.8m，7 个代码测试 job skipped，6 项必需检查通过；原 #319 为 13.4 分钟）；合并后纯文档 main push #2463 **4.58 分钟**（`test-backend` fast 3.9m，其余含 version/docker/exe 全部 skipped；原 #319 为 20.6 分钟）。
- **P1 覆盖率并行与分片**：`ci:full` 代码 PR #321 run `#2461` 14.33 分钟：`test-backend` full 13.2m 与 `test-gui-coverage` 7.5m 并行，`coverage-gate` 0.2m success（51/58/95/20 阈值全部保留）；GUI 三组实测 **9.2 / 6.6 / 8.6 分钟**（原 13.1 / 7.3 / 5.4；PR 关键路径 13.1→9.2）。P1 代码 main push #2464 **10.08 分钟**：`test-backend` full 9.0m、`test-gui-coverage` 5.7m 并行、`coverage-gate` 0.3m、`version` 0.1m success（bumped=false，docker/exe skipped）、`lint-fast` 0.4m；前端/GUI 单元/E2E/安全/合规在 push 全部 skipped。
- **P2 静态去重**：Deep Gate 从 1.0–1.3m 降到 **0.52 分钟**（run `#647`）；Ruff/Mypy/G-038/Vulture 只由 `lint-fast` 执行（G-038 + G-020 vulture）。
- **未验证**：常规（非 `ci:full`）代码 PR 的分片关键路径按 9.2m 推得，未单独实测；Release Record 下一次发布链路待验证（按 docs-only 路径预期约 9 分钟）；管理员绕过 PR 直推 main 不自动重查 fast 层（B1 已接受，仅 lint-fast + 次日 full 兜底）。

## 2027-01-02 CI 流水线审计与文档-only 快速通道（P0）

- **现象**：2027-01-02 12:28–16:20 的 60 次运行里，4 个纯文档 PR 的 PR CI + main push 合计约 131 分钟（#319 纯文档 13.4+20.6=34.0 分钟；代码 PR #314 为 31.1 分钟），文档改动与代码 PR 成本几乎一样；同一 PR 内 Ruff 全量被跑 5 次、Mypy 4 次、Vulture 2 次；Release Record 自动生成的文档 PR 也触发完整流水线（约 32 分钟）。
- **判定**：规则实际只强制 `test-frontend` + `deep-gate-check` 两项，其余 job 照跑但不拦合并；`test-backend` 在 main push 上跑 full（808 文件），文档合并也照跑；`test-gui-coverage` 在 PR fast 档没有后端覆盖率数据、51%/58% 合并阈值被跳过；GUI 三组按文件名字典序取模，shard 0 10.8–13.1 分钟 vs 另外两组 5.4–8.4 分钟。**结论：不是单条检查过严，而是触发过宽 + 重复执行 + 关键路径不均衡。**
- **P0 做法**：新增 `scripts/ci_change_scope.py`（只读 git；`docs/**` 或仓库根 `*.md` 才算纯文档；空/无法判定/`ci:full`/schedule/dispatch 回退全量）与 `scope` job；纯文档时 `test-frontend`/`test-gui-unit`×3/`test-gui-coverage`/`test-e2e`/`e2e-coverage`/`frontend-e2e`/`security-scan` 整 job 跳过（job 级 skipped=成功），`test-backend` 只跑 fast，`deep-gate-check`/`repo-compliance` 照常；`VERSION` 变更不属于纯文档。
- **必需检查口径**：明确为 6 项——`change-scope`、`lint-fast (G-038)`、`test-frontend`、`deep-gate-check`、`test-backend`、`repo-compliance`。其中 `change-scope`/`lint-fast (G-038)` 是前置项：若前置失败，下游 job 跳过会被 GitHub 当成成功；所以前置本身必须必需，否则门静默失效。v2.65 所写“必需 check 仍是 test-backend”与审计时实际 ruleset 不符，本批修正。
- **P1（同批实施，B1/C1）**：main push 只保留 lint-fast + 全量后端 + 覆盖率 + version/build；push 不再重跑 test-frontend/test-gui-unit×3/test-e2e/e2e-coverage/frontend-e2e/security-scan（repo-compliance 仅 docs-only push 运行）；`version` 的 needs 改为 `[scope, lint-fast, test-backend, test-gui-coverage, coverage-gate]`，避免依赖被跳过导致发版静默跳过；`test-gui-coverage` 只在 `full_tier` 且与后端并行，新增 `coverage-gate` 合并 `coverage-data` + `gui-coverage-data` 后保留 51/58/95/20 阈值；Windows GUI 三组改按 `scripts/ci_gui_shards.py` + `ci_gui_shard_weights.json`（历史耗时，113 个非 e2e 文件）LPT 均衡（实测权重每组约 7.0 分钟；原 shard 0 10.8–13.1 分钟）；`-m "not e2e"` 去重（原 `--ignore-glob` 对显式文件列表不生效，e2e 用例被重复执行），e2e 仍由 `test-e2e`（`-m e2e`）单独跑；shard 0 保留 `test_regression_architecture.py`。
- **P2（同批实施）**：`lint-fast` 成为 Ruff/Mypy/G-038 + G-020 Vulture 唯一权威执行点；`deep-gate.yml` 只跑 `--guards`（G-030/G-032/G-033/G-037/G-056/schema），不再跑 `--deep`；`repo-compliance` 移除重复 G-038（保留 G-030/G-032/G-033/G-037：docs-only push 不跑 deep-gate）；`test-backend` 移除 Ruff/Vulture 步骤；检查口径、job/check 名、覆盖率阈值均不变；`--deep` 仍可用于本地/手动全量静态检查。
- **教训（P1/P2）**：`needs` 里只要有一个 job 在 push 被跳过，依赖它的 `version` 会被 GitHub 静默跳过 → 发版必须只依赖 push 时真会运行的 job；覆盖率并行化必须把阈值断言单独放合并 job（`always()` + 两个 needs 显式 success），否则会被“跳过=成功”掩盖；分片按实测耗时而非文件名字典序；`--ignore-glob` 对显式文件列表不生效，排除 e2e 用 marker（`-m`）。
- **教训**：先看“实际强制了什么”，再看“跑得多不多”；跳过整个 workflow 会让必需 check 一直 pending，必须用 job 级条件（skipped=成功）；快速通道只能由保守分类器驱动，任何不确定都应回退全量。

## 2027-01-02 后端 CI 的 `STANDARD_ROOT` 与测试隔离（v0.285.0 发布前）

- **现象**：发布前 main full `test-backend` 连续失败，而 PR fast `test-backend` 为绿；失败均为 GOV-06 新增的 Web 回填测试（先 `tests/test_api_archive_pdf_backfill.py` 2 例，修后 `tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py` 5 例）。
- **根因**：后端 CI 全局设置 `STANDARD_ROOT=/tmp/standards`；Web 回填沿用 CLI 的 env 优先口径，测试未清除该变量，真实临时库用例选到 CI 库根（`library_root_missing` 或候选 0）。本地未设该 env 所以先通过。
- **修复**：两个测试模块增加 autouse `monkeypatch.delenv("STANDARD_ROOT", raising=False)`；本地设置该 env 模拟 CI 验证两个文件 **32 passed**；未改 CLI/Web 的 env 优先语义、未改生产代码。
- **教训**：新增测试若复用“env 优先”的配置解析，必须显式隔离 CI 全局 env；新测试默认进 full，PR fast 未覆盖时 main full 才暴露（见 GOV-14 的 fast/full 分层评估）。

## 2027-01-01 Release 自动记录：为什么监听 `workflow_run` 而不是 `release`

- **背景**：正式 Release 发布后要自动生成 `docs/audits/evidence/` 记录并开 docs-only PR。`ci.yml` 的 `version`/`exe` job 使用仓库 `GITHUB_TOKEN` 打 tag、由 `softprops/action-gh-release@v3` 发 Release；**GitHub 不会为 `GITHUB_TOKEN` 执行的动作再触发 `release` 事件**，直接监听会静默不运行。
- **做法**：`.github/workflows/release-record.yml` 监听 `CI/CD` 完成（`workflow_run`，main、成功、push），脚本再核对：tag 解引用后的 commit 等于本次 `workflow_run.head_sha`、Release 为正式版（`draft=false`、`prerelease=false`）、发布提交内 `VERSION` 与 tag 一致、存在成功的同提交 CI run；全部满足才生成记录。无 bump 的 main push 因 tag 指向旧提交而跳过。
- **身份与安全**：写分支、写记录、开 PR、启用 auto-merge 使用 GitHub App 短期 installation token（`actions/create-github-app-token@v3`），默认 `GITHUB_TOKEN` 只读（contents/actions/checks/pull-requests: read）；Secrets 为 `RELEASE_RECORD_APP_ID`、`RELEASE_RECORD_APP_PRIVATE_KEY`；不绕过必需检查与分支保护。手工 `workflow_dispatch` 默认 dry-run。
- **幂等/降级**：同一版本已有记录或历史 PR 跳过；Release 尚未可见时自动触发最多等待 120 秒；auto-merge 启用失败保留 PR 并警告；CI 非成功或 tag/提交不一致不生成记录。
- **验证边界**：单测 + 对 `v0.284.0` 的真实 GitHub API dry-run 已核对事实；自动 PR 与 auto-merge 的真实 Release 端到端待下一次正式发布（开放项 REL-01），不得把 dry-run 写成“自动 PR 已验证”。
- **关联**：`docs/reference/release-record-automation.md`、`docs/plans/2027-01-01-release-record-automation.md`、`docs/governance/gates.md` v2.86。

## 2026-11-29 文档计数自愈 --fix 曾把整篇文档再插一遍（已修）

- 现象：`check_docs_drift.py --fix` 后 `docs/onboarding/03-architecture.md` 380 行→6065 行，19/20 同步膨胀；根因是 `re.sub` 回调返回了「全文前缀+新值+全文后缀」而非匹配片段。
- 修复：回调只返回 `[m.start(), m.end())` 区间；新增单测锁「输出长度不变 + 幂等」，并加 `docs/` 首行重复 >2 次即失败的防膨胀守卫。
- 教训：替换类脚本必须断言「输出行数/长度不变」且要有幂等测试；--fix 类工具先在 tmp_path 文档验证再批量执行。


> 最后更新：2026-11-29
> 基于 2026-07-16 CI 综合修复（12 轮迭代）提炼；2026-09-21 追加第七节（mock 掩盖真实调用链）；2026-09-26 追加第八节（QThread 运行中被析构 → Qt qFatal）；2026-11-29 追加「版本号前跳」一节（version job 语义修复）；最终追加 2026-11-29「CI 提速：test-backend 分层（fast/full）+ 缓存 + 可观测性」一节

---

## 总览

| 问题类别 | 问题数 | 典型症状 | 核心教训 |
|----------|--------|---------|---------|
| 依赖管理 | 2 | `ModuleNotFoundError` | 测试依赖必须在 CI 使用的 requirements 文件中显式声明 |
| 跨平台测试 | 4 | Linux CI 运行 Windows 测试 / 外部站点超时 | CI 环境与本地环境差异必须通过 skip/xfail 明确处理 |
| 测试设计 | 3 | 断言字段名过时 / 代码重构后测试未同步 | 测试写源码字符串的断言极易腐烂 |
| 测试盲区 | 1 | mock 覆盖了出错层（`AttributeError` 存活 3 个月、业务 0 成功） | 只有真实执行到下一层的测试才算验证（见第七节） |
| 静态检查 | 3 | vulture/G-010/G-011 阻断 CI | 静态检查工具需持续维护白名单和规则 |
| 退出清理 | 1 | `RuntimeError: wrapped C/C++ object has been deleted` | Qt 对象生命周期 vs Python atexit 顺序需显式管理 |
| Qt 生命周期 | 1 | CI `exit code 134`(SIGABRT)、**无汇总**、崩点漂移 | QThread 运行中被 GC 析构即 qFatal；测试基建空转会掩盖崩溃（见第八节） |
| 文件管理 | 1 | `tests/fixtures/` 被 gitignore 忽略 | `.gitignore` 误伤需定期审计 |

---

## 一、依赖管理

### 1.1 `responses` 缺失导致 WechatIP 测试失败

- **现象**: `ModuleNotFoundError: No module named 'responses'`，`test-backend` job 失败
- **根因**: `responses` 库用于 mock HTTP 请求，仅在 `tests/test_final_complete.py` 的 `TestWechatIP` 中使用，但未在任何 `requirements*.txt` 中声明
- **修复**: 在 `docker/requirements-docker.txt` 和 `desktop/requirements-win.txt` 中分别添加 `responses>=0.25.0`
- **预防**:
  - 新增测试依赖时，必须同步更新 CI 使用的 `requirements*.txt`
  - CI 环境禁止依赖隐式可用的系统包

### 1.2 `tests/fixtures/` 被 `.gitignore` 忽略

- **现象**: `ImportError: No module named 'tests.fixtures'`，所有 CI job 失败
- **根因**: `.gitignore:34` 存在规则 `tests/fixtures/`，整个目录未纳入版本控制；CI 克隆后目录缺失
- **修复**: 从 `.gitignore` 删除该行，将 5 个 fixture 文件纳入 git 跟踪
- **预防**:
  - 周期性审计 `.gitignore` 规则是否误伤了需要跟踪的文件
  - `.gitignore` 规则应尽可能精确（`tests/fixtures/*.html` 优于 `tests/fixtures/`）

---

## 二、跨平台测试

### 2.1 外部站点测试在 CI 中超时

- **现象**: `test-backend` job 中 ahbz/std_gov/hbba/dbba/iso_gov/njbz365 测试超时
- **根因**: CI 环境（GitHub Actions ubuntu-latest）无法访问国内标准站点
- **修复**: 在 `tests/test_e2e_adapters.py` 中为 8 个测试类添加 `@unittest.skipIf(CI, ...)`，`CI` 由 `os.environ.get("CI")` 检测
- **预防**:
  - 所有涉及外部网络请求的测试必须包裹 `CI` 环境检测
  - E2E 适配器测试统一使用 `_CI = os.environ.get("CI", "").lower() in ("true", "1")` 模式

### 2.2 PyQt6 导入在 Linux CI 中失败

- **现象**: `test-backend` job（Linux）中 `ModuleNotFoundError: No module named 'PyQt6'`
- **根因**: `tests/test_scan_misc.py`、`tests/test_groups23_remaining.py`、`tests/test_last_push.py` 中导入了 `pilotstd.platform.notify.NotifyService`，其依赖链最终导入 `QSystemTrayIcon`
- **修复**:
  - 为 3 个 `test_notify_service` 方法添加 `@unittest.skipIf(CI, ...)`
  - `test-backend` CI 配置新增 `--ignore-glob="*test_ui*.py"` 排除所有 UI 测试
- **预防**:
  - Handler 层不应直接导入 `PyQt6` 模块，应通过依赖注入延迟导入
  - `test-backend` job 应仅运行非 GUI 测试
- **2026-11-10 复发（U37）**: `tests/test_remaining_batch3_logs.py` 在模块顶层 import `pilotstd.ui`（`DownloadFlowEngine` / `_export_ops`），`test-backend` 无 PyQt6 → collection error；同一文件又不在 G-029 认可的 `tests/gui/` 路径，含 UI 变更的旧 run 的 `repo-compliance` 也红。
  - **修复**: 纯逻辑 3 条留在 `tests/test_remaining_batch3_logs.py`；UI 2 条移到 `tests/gui/test_ui_logs.py`（顶部 `pytest.importorskip("PyQt6")`）。
  - **新守卫**: `scripts/check_backend_test_imports.py` 扫描 `tests/test_*.py` 的**模块级** import（排除 `tests/gui/` 与 `test-backend` 的 `--ignore` 集），发现 `pilotstd.ui`/`PyQt6` 直接 fail；CI 在 `Run backend tests` 前增加该守卫 + `pytest --collect-only`（同 `--ignore` 参数）。
  - **预防**: 新增 UI 测试必须放 `tests/gui/`；根目录测试只放纯逻辑，不得在模块级 import UI。

### 2.3 Windows 长路径测试在 Linux 中无效

- **现象**: `tests/test_file_utils.py` 的 `TestEnsureLongPath`、`TestStripLongPath` 使用 `\\?\` 前缀，Linux 无此概念
- **根因**: 这些测试是 Windows 平台特性，在 Linux 上无意义
- **修复**: 添加 `@pytest.mark.skipif(sys.platform != "win32", ...)`
- **预防**: 平台特定测试应显式声明 `sys.platform` 条件

### 2.4 文件权限测试在 Linux CI /tmp 中失败

- **现象**: `TestFileMover`、`TestFileMoverComplete`、`test_process_expired` 出现 `PermissionError`
- **根因**: CI 的 `/tmp` 目录权限行为与本地 `tempfile.mkdtemp()` 不同
- **修复**: 为文件移动测试添加 `@unittest.skipIf(CI, ...)` 或 `@pytest.mark.xfail`
- **预防**: 文件操作测试应使用项目工作目录而非依赖 `/tmp` 行为

---

## 三、测试设计

### 3.1 源码字符串断言因重构失效

- **现象**: `test_regression_architecture.py` 中 `assertIn("error.connect", source)` 失败
- **根因**: P9 事件总线重构后，Handler 不再直接 `.connect` 信号，而是通过 `ArchiveCallbacks`/`QueryCallbacks` 对象传递回调。测试扫描源码字符串检查旧 API
- **修复**: 更新断言匹配新的 `Callbacks` 模式
- **预防**:
  - 避免在测试中检查源码字符串（`inspect.getsource`），此类断言极易因重构腐烂
  - 优先测试行为（调用方法、检查结果），而非实现细节

### 3.2 报告字段名与实现不同步

- **现象**: `test_auto_pipeline.py` 断言 `"query" in report`、`"download" in report`、`"archive" in report` 失败
- **根因**: `_auto.py` 中实际字段名为 `query_found`、`download_success`、`organize_moved` 等
- **修复**: 对齐至实际字段名（6 个字段）
- **预防**: 测试中引用的 dict key 应与生产代码的字段名保持同步；考虑使用常量定义共享字段名

---

## 四、静态检查

### 4.1 Vulture 未使用变量/导入

- **现象**: `vulture` 退出码 3，阻断 `test-backend` job
- **根因**: 15 处未使用的 mock 参数（`mock_load`、`mock_init`）和未使用的导入（`ANY`、`FIELD_TIME`、`_EN_MARK`）
- **修复**: 未使用的 mock 参数改为 `_` 前缀（`_mock_load`）；删除未使用的导入
- **预防**:
  - 提交前运行 `vulture` 本地检查
  - 未使用的 `@patch` 参数统一加 `_` 前缀表示有意忽略

### 4.2 G-010 函数行数超限

- **现象**: `_init_query`(126行) 和 `_load_advanced`(85行) 超出门禁阈值
- **根因**: 函数随功能迭代逐渐膨胀，未及时拆分
- **修复**: `_init_query` 拆为 3 个函数（入口+UI+连接+状态）；`_load_advanced` 拆为 2 个（读取+应用）
- **预防**: 新增逻辑时评估是否应抽取为独立方法；G-010 门禁在 CI 中持续生效

### 4.3 G-011 动态属性完整性

- **现象**: `self.move_done` 和 `self.progress_msg` 被标记为未定义
- **根因**: G-011 的 `QT_SIGNAL_SUFFIXES` 列表中缺少 `_done` 和 `_msg` 后缀，`pyqtSignal` 定义的类级信号未被识别
- **修复**:
  - 在 `QT_SIGNAL_SUFFIXES` 中添加 `_done` 和 `_msg`
  - **反模式教训**: 切勿通过 `__init__` 中赋值字符串来"预声明"信号属性，这会覆盖 `pyqtSignal` 描述符导致运行时 `AttributeError`
- **预防**: 新增信号命名时检查后缀是否在 G-011 白名单中；信号始终定义为类属性

---

## 五、退出清理

### 5.1 LogHandler 在 atexit 阶段访问已析构 Qt 对象

- **现象**: `RuntimeError: wrapped C/C++ object of type QTextEdit has been deleted`
- **根因**: `logging.shutdown()` 在 Python atexit 时调用，此时 Qt C++ 对象已被销毁，`LogHandler.widget` 仍是悬空引用
- **修复**:
  - `LogHandler` 增加 `close()` 方法：置 `_closed=True`，`widget=None`，从 root logger 移除自己
  - `_run_main.py` 中 `app.aboutToQuit.connect(_close_log_handlers)` 在 Qt 销毁前主动清理
  - 所有 `emit`/`flush`/`_flush` 方法增加 `_closed` 守卫
- **预防**:
  - Qt + Python 混合应用中，所有持有 Qt 对象引用的 Python 对象必须在 `aboutToQuit` 时释放
  - 不依赖 `atexit` 清理 Qt 相关资源

---

## 六、CI 离线网络硬阻断（2026-08-20）

### 6.1 背景

- **现象**：测试可能真实访问外部标准站点（std.samr.gov.cn / www.csres.com / www.cssn.net.cn / openstd.samr.gov.cn / jjg.spc.org.cn），导致 CI 不稳定、测试不可复现，并对目标站点产生真实请求。
- **修复**：`ci.yml` test-backend job 中三层防护：
  1. **iptables 硬阻断（主防线）**：自定义链 `PILOTSTD_BLOCK`，放行回环 / ESTABLISHED,RELATED / DNS(udp:53)，其余 OUTPUT 一律 `-j REJECT`（默认 icmp-port-unreachable，nf_tables 兼容）
  2. **门禁脚本 fail-fast**：阻断后立即运行 `python scripts/check_ci_offline.py`，探测 5 个站点确认已不可连通，避免 3000+ 测试白跑
  3. **conftest socket guard（兜底）**：`tests/conftest.py` 的 `_ci_network_guard` fixture，CI 下 patch `socket.socket.connect`，非 localhost 连接直接抛 `ConnectionRefusedError`；即使 iptables 失效也绝不真实出网
- **预防**：
  - 阻断必须严格包住 pytest 一步，测试后立即恢复（`if: always()` 的 Restore step），否则后续 `pip install vulture` / artifact 上传等外网操作会被误伤
  - 阻断链最后一条规则必须是 `-j REJECT`/`-j DROP`；跳转到**空链**等于没阻断（空链 return 后继续走默认 ACCEPT）
  - **GitHub Actions 的 iptables 是 nf_tables 后端，REJECT target 不接受 `--reject-with tcp-reset`**（仅 legacy iptables 支持）：会报 `RULE_APPEND failed (Invalid argument)` 并以 exit 4 失败。必须使用不带参数的 `-j REJECT`（默认 icmp-port-unreachable）或 `-j DROP`（CI-FIX-20260820-001：run #733/#734 test-backend step 8，首次误判为 xtables 锁竞争，加 `-w` 后仍失败，最终经 stderr 定位为 tcp-reset 不兼容）
  - 本地验证注意：`CI=true` 下门禁脚本会真实探测站点，可连通时返回 1 属预期行为（说明阻断未生效），不是脚本 bug

---

## 七、测试盲区：mock 掩盖真实调用链（2026-09-21）

### 7.1 背景

- **现象**：收藏下载链连续 7 天 0 成功，62 条收藏各重试 7 次后 abandoned；容器日志 427 条
  `AttributeError: 'super' object has no attribute 'request'`。
- **根因**：`pilotstd/download/session.py` 用 `s.request = lambda ...: super(requests.Session, s).request(...)`
  注入默认超时。`super(requests.Session, s)` 是在 `type(s).__mro__` 中 `requests.Session` **之后**查找属性，
  而 `s` 就是 `requests.Session` 实例，其后只有 `object` → 任何请求都抛 `AttributeError`。
  该写法自 2026-06-18 起存在约 3 个月，所有下载（`manager/facade/_base.py` 唯一构造点）无一例外失败。
- **为什么 CI 全绿**：`tests/test_download.py` 覆盖了 `create_session()` 的 header/UA 断言，其余用例全部
  mock 掉适配器，**没有任何一条测试真实执行过 `session.get()`** —— 被 mock 替换掉的正是出错的那一层。

### 7.2 教训

- 断言 mock 的行为 ≠ 验证真实调用链；只要出错层被 mock 覆盖，测试永远是绿的。
- 委派（`super()` / 替换方法属性）必须至少有一条测试**真实执行到下一层**（例：mock 到
  `HTTPAdapter.send`，而不是把 adapter 整个替换掉）。
- 替换库对象的方法属性属于高危操作：优先用子类覆盖方法，让 `super()` 沿 MRO 正确定位。

### 7.3 预防

- 新增/修改网络会话、适配器、委派链 → 补一条"真实走到 transport 层"的测试。
- 发现"业务成功率恒为 0"时先看**真实运行日志**，不要用 mock 测试通过来推断生产可用。

---

## 八、QThread 运行中被析构 → Qt qFatal → 进程 abort（2026-09-26）

### 8.1 现象

- `test-gui-coverage` **连续三个 run** 报 `exit code 134`（Linux `SIGABRT`；Windows 同形态为
  `0xC0000409` fail-fast，WER 记录 faulting module = `Qt6Core.dll`）：
  `36248502182`（`5a78b193`）、`36250148643`（`59376e59`）、修复后 `36253266299`（`8cee0678`，已不再 abort）。
- **无 pytest 汇总**（进程在套件中途死亡），**崩前所有测试 PASSED**。
- **崩点漂移**：本地第 4 个（`test_cancel_button_enabled_during_query`）/ 第 15 个
  （`test_status_bar_shows_cancel_message`）测试；CI 固定在第 15 个 —— 典型"孤儿对象何时被 GC"决定崩点。
- CI 转储（`59376e59`）：12 个线程块，其中一个是**仍在跑的 QueryWorker**
  （`ui/workers/query.py:95 run → … → scorer.get_profile → core/config/manager.py:98 save`），
  `Current thread` = 主线程，栈为 `pytestqt qt_compat.exec → qtbot.wait → helpers/__init__.py:123 wait_for_worker_and_ui`。

### 8.2 根因

- **直接原因**：一个仍在运行的 `QThread` 丢掉了唯一 Python 引用后被 GC 析构 → Qt
  `qFatal("QThread: Destroyed while thread is still running")` → `abort()`。
- **两处缺陷叠加**：
  1. `pilotstd/ui/core/handlers/_query.py` 的 `on_query()` 直接覆盖 `self._query_worker`，
     **不停/不等旧线程**；而 `_archive.on_normalize()` 的补名分支会经 `_run_query_cb()` **再次发起查询**
     → 上一个 QueryWorker 失去引用且从未被 stop/wait。
  2. `pilotstd/ui/qt_lifecycle.py` 的判据用了 `isRunning()`：`QThread.start()` 之后存在
     "已启动但尚未进入 `run()`"的窗口（实测数十毫秒），此时 `isRunning()` 仍为 `False`
     → `stop_worker_gracefully()` 直接返回、`_keep_alive_until_finished()` 当场释放，等于**没保活**。
- **与 §8.8 同源**（`docs/technical-debt.md` 七、操作记录 7.8（2026-09-27 编号收敛前为「八、操作记录 8.8」）：`test-gui-unit` 因
  `QThread: Destroyed while thread is still running` 触发 qFatal 中止套件）——同一类问题第二次发生。

### 8.3 为什么长期逃过测试（教训链）

1. `tests/gui/helpers/__init__.py` 的 `wait_for_worker_and_ui(qtbot, window, "_scan_worker"|"_query_worker", …)`
   取的是**窗口属性**，而真实 MainWindow 上**没有**这些属性（worker 在各 UI handler 上：
   `window._core.scan._scan_worker` 等）→ `getattr` 恒取到 `None` → **静默跳过线程等待**（只记一条 debug）。
2. `tests/gui/helpers/predicates.py` 的 `worker_done()` **恒返回 True**（注释自称 "Universal fallback"）。
3. 结果：`test_manual_workflow.py` 的 15 处"等待"（全套件 53 处调用）**全部是空操作**——
   测试在 worker 还在跑的时候就往下走，孤儿线程从未被任何断言观察到。

### 8.4 后续发现（同主题的另一类假等待）

- 修好崩溃后 CI `36253266299` 跑完全部用例，**唯一失败**是
  `test_query.py::test_query_mock_changes_effect_status`：`assert has_status`（`test_query.py:64`）失败。
- 机制：该测试用 **固定 sleep** 等 worker（`qtbot.wait(300)` + `qtbot.wait(1000)`），而 QueryWorker
  实测耗时 **CI 1.0s / 本地 0.6–1.7s**（CI 日志 `[QueryWorker] elapsed=1.0s results=0`）→ **余量为负**。
- 同批扫描出 21 处"固定 sleep 等 worker"（HIGH 1 / MEDIUM 2 / LOW 18）；HIGH/MEDIUM 与 3 处前置
  扫描等待已改用 `wait_for_worker_and_ui` + 真实 predicate（如"第 4 列生效状态已有值"）。

### 8.5 教训

1. **Qt 对象生命周期必须显式管理**，不能靠 GC：停线程要"断信号 → 置停止标志 → `wait()` → 超时才保活"，
   且在**覆盖引用之前**先停旧对象。
2. **判据用 `isFinished()`，不用 `isRunning()`**——`QThread.start()` 后有"已启动未 run"窗口，
   用 `isRunning()` 会把仍在运行的线程判成已结束。
3. **测试基建空转会掩盖崩溃**：等待函数取错属性 + 恒真谓词 = 53 处等待形同虚设，
   让一个必然 abort 的缺陷长期"通过"。
4. **固定 sleep 等 worker 是另一类假等待**：余量为负时必然 flaky，且只在更慢的环境（CI）暴露。
5. **CI 环境（coverage 插桩 + 更慢机器）会放大竞态**：本地默认不跑 `tests/gui/`，
   同类问题只在 CI 复现；排查时应先在本地用 `--cov` 复刻 CI 的慢速环境。
6. **崩溃转储要读全**：`Fatal Python error: Aborted` 之后 faulthandler 会把**所有**线程打出来，
   "哪个线程是 Current、孤儿线程停在哪个调用栈"就是根因线索。

### 8.6 引用

- 修复提交：`a7225689`（`_query.py` 覆盖前先停旧线程 + `qt_lifecycle` 判据改 `isFinished()`）、
  `3e69b039`（测试基建：`wait_for_worker_and_ui` 真正解析并等待、`worker_done` 改哨兵）、
  `dcfe8f5c`（4 处固定 sleep 竞态改用真实等待）
- CI：abort 转储 run `59376e59`（job `108427000555`）、失败 traceback run `36253266299`（job `108435684660`）

---

## 防复发检查清单

- [ ] 新增测试依赖 → 检查 `docker/requirements-docker.txt` 和 `desktop/requirements-win.txt`
- [ ] 新增 `.gitignore` 规则 → 确认不会误伤需跟踪的目录
- [ ] 新增测试 → 检查是否需要 CI 跳过条件（网络/PyQt6/平台）
- [ ] 重构 Handler → 同步更新对应的回归测试和 E2E 测试
- [ ] 新增信号 → 检查 G-011 的 `QT_SIGNAL_SUFFIXES` 是否覆盖
- [ ] 新增函数 → 检查 G-010 行数限制
- [ ] 提交前 → 本地运行 `vulture` + `ruff` + `mypy`
- [ ] 新增会真实出网的测试 → 确认 CI 离线阻断覆盖（iptables + check_ci_offline.py + socket guard）
- [ ] 改网络会话/适配器/委派链 → 补一条不 mock 该层的测试（真实走到 `HTTPAdapter.send`）
- [ ] 新增/改动 QThread worker → 覆盖引用前先 `stop_worker_gracefully()`；判据用 `isFinished()` 不用 `isRunning()`
- [ ] 新增 GUI 等待 → 用 `wait_for_worker_and_ui` + 真实 predicate；**禁用固定 `qtbot.wait(N)` 等 worker**
- [ ] CI GUI 套件变红且**无汇总**（exit 134 / 0xC0000409）→ 先读 faulthandler 全线程转储，找"Current thread"与孤儿线程

## 2026-10-23 Node 安全基线

CI 的 NODE_VERSION 从浮动 22 固定到 22.23.4，修复 2026-10-21 Node.js 安全公告（Brotli RCE、DNS/TLS 等）；生产镜像无 Node 运行时。

## 门禁实际入口（2026-10-31）
- core.hooksPath = .husky；pre-commit hook 在 .husky/pre-commit，不是 .git/hooks。
- check_all.sh 是另一套入口（子集），与 husky 独立。
- 定位门禁失败：ash .husky/pre-commit > log 2>&1，不要用 git commit（包装层会截断）。
## 本地全量 ≠ CI 全量（2026-10-31）
- CI 用 `CI=true` 跳过国内站点 e2e（GitHub runner 访问国内站点被阻断）。
- 办公室做代码回归用 `CI=true pytest ...` 对齐 CI 集合；国内站点适配器验证单独跑 `test_e2e_adapters.py`。
- 不要把 CI 绿当作“国内站点已验”；也不要把本地站点 e2e 红当代码问题。
## 探测外部接口：必须用适配器真实请求方式（2026-10-31）
- 不要裸测 URL；先看适配器代码的 params/headers，再用同样方式请求。
- 裸测返回 1KB 空壳不代表接口坏了，可能只是缺参数（A-38 误报即此）。
- 空结果与解析失败要能区分，避免“查无此标准”掩盖结构变化。

> **2026-11-05 教训：CI 步骤插入误删相邻步骤的 `- name`**。给 `repo-compliance` 增 G-051 时，
> 用字符串替换插在 `- name: Upload coverage data` 之前，却把该行一起替换掉，留下孤立的 `uses:`，
> 工作流直接 0 job 失败（GitHub 只报 run failure，不展示 job）。
> 规则：改 workflow 必须本地 `yaml.safe_load` + 检查相邻 `- name` 完整；优先在目标步骤后插入并用
> `git diff` 复核上下文。

---

## 2026-11-11 模块文档映射门禁切阻断（P2-07）

- **变更**：`check_module_doc_mappings.py` 从 `--strict`（告警）切 `--strict-block`（阻断），与 `docs_sync_check.py` 同口径。
- **原因**：此前核心模块变更即使未同步架构文档也只告警，`docs-compliance` 可长期“PASS: 无变更文件”；P2-07 要求把“文档存在+映射齐全”变成真门禁。
- **验证**：`python scripts/check_module_doc_mappings.py --strict-block` PASS；`check_all --ci` 必须 0。
- **注意**：切阻断后，改 `pilotstd/core/`、`docker/api/`、`pilotstd/query/`、`pilotstd/ui/` 必须同批改对应文档，否则本地/CI 都会被拦。

## 2026-11-12 frontend-e2e 的 Playwright `--with-deps` 被 apt DNS 拖死

- **现象**：`frontend-e2e` 在 `pnpm exec playwright install --with-deps chromium` 失败；`Temporary failure resolving 'azure.archive.ubuntu.com'`，字体包下载失败，`Installation process exited with code: 100`。测试还没开始。
- **根因**：`--with-deps` 触发 apt 更新/安装字体；GitHub 托管 Runner 到 Ubuntu 镜像的 DNS 瞬时故障，apt 等待 3+ 分钟后失败。
- **修复**：`ubuntu-24.04` Runner 已带 Chromium 运行库，改为 `pnpm exec playwright install chromium`，跳过 apt；缺库问题会在浏览器 launch 时直接暴露，不再被 apt DNS 卡死。
- **注意**：若未来 Runner 基础镜像真的缺库，应显式安装固定包或使用 Playwright 官方镜像，不要恢复无重试的 `--with-deps`。

## Agent 工作教训（2026-11-07 从 AGENTS.md 迁入）

> 这些是“为什么会犯错”的案例，不放进自动加载的 AGENTS；需要时再查阅。

| # | 教训 |
|---|---|
| P-101 | 调查任务只读不改，`git status` 零差异 |
| P-102 | 每条结论附文件路径 + 行号 + 实测输出，不空泛 |
| P-103 | 用户列了“做/不做”清单时，严格跟，不越界 |
| P-104 | 门禁不绕过：`noqa` / `any` / `skipif` / `continue-on-error` 一律禁止 |
| P-105 | 提示词中的路径/行数/预期值都是假设，执行前先实测 |
| P-106 | 已执行迁移函数源码不可变（`inspect.getsource` 哈希）；只能移到新迁移文件 |
| P-107 | 预存问题告知但不越界修，单独排工单 |
| P-108 | 交付四要素：差异表 + 文件清单 + 验证结果 + 自审清单 |
| P-109 | 改全局状态前先 GET 快照，结束时恢复快照值（不是默认值） |

## 2026-11-14：前端覆盖率门禁 G-054 接入（三次踩坑）

- **`pnpm run <script> -- <args>` 的 `--` 会被原样传给 vitest**：CI 写成
  `pnpm run test -- --coverage` 时，实际执行的是 `npx vitest run "--" "--coverage"`，
  覆盖率根本没开 → `coverage-summary.json` 不存在 → G-054 以 exit 2 失败（表现为
  `test-frontend` 红）。正确写法是 **`pnpm run test --coverage`**（不带 `--`）。
  本地复刻 CI 命令时用 `pnpm.cmd run test --coverage` 验证过：生成 summary、366 passed。
- **改了 CI 工作流必须同批改 `docs/ci-lessons.md`**：`docs_sync_check.py --strict-block`
  的"CI/CD 工作流变更"规则会阻断；本地 `check_all --local` 不跑严格模式，所以
  "本地全绿、CI 红"。
- **改了 `pilotstd/ui/` 必须同批改 `docs/architecture/modules/ui.md`**：
  `check_module_doc_mappings.py --strict-block` 按模块映射阻断，同样不在本地 `--local` 口径里。
- **超时不要全局放宽**：v8 插桩会让个别 jsdom 用例变慢，正确做法是给**单个用例**
  标 `30_000`，其余保持默认 5s；否则所有卡住的测试都要等 60s 才失败，超时信号失效。
- **棘轮的"收紧"必须写进规则**：覆盖率上涨若没人同 PR 改基线，下一批删掉 fixture
  覆盖率掉回旧水位也不会触发——G-054 因此在"上涨"时直接打印建议基线值。
- **门禁的失败模式救了它自己**：`--` 坑让 `coverage-summary.json` 从未生成，G-054 的
  "报告缺失 exit 2" 当场把假绿变成红，而不是静默 PASS。**新增门禁时要先设计"产物缺失时
  怎么失败"**，别让缺输入等价于通过。
- **基线数字必须交代来源**：74.56 / 9.09 / 87.5 是本地 `npx vitest run --coverage` 生成的，
  CI 直到 `491b1175` 才按同口径校验过一次（run `43584408939`）。以后新增覆盖率类基线，
  在基线 `_meta` 里写 `generated_by` + `generated_at`，并在台账注明"CI 何时首次生效"。
- **同类传参风险已排查**：全仓 `.github/workflows/*.yml` 与 `scripts/*.sh` 中
  `pnpm run <script> -- <args>` 只剩注释一条（即本坑），无第二处；`web/package.json`
  的 scripts 也不含吞参数写法。**下次给 pnpm 传参一律不带 `--`**，并本地复刻验证。
- **G-052 第二阶段接入 CI 的代价（2026-11-14）**：`repo-compliance` 新增
  `audit_count_claims.py --strict`——**近 3 个月改动过的文档里，凡含"N 个 router 模块 /
  N 个唯一 API 路径 / N 张表 / N 个迁移模块"等计数声明，必须登记 `COUNT_CLAIMS`
  或在 `count_claims_exempt.json` 写明理由**，否则 CI 红。豁免过期（窗口内不再命中）
  会给 WARN 提示删除。教训：**给文档加"听起来像规模数字"的句子时，先想它会不会被这条
  审计扫到**；确实属于历史记录的，加豁免并写清"为什么这个数字不用跟代码变"。

- **验证命令**：`pnpm.cmd run test --coverage`；`python scripts/check_gui_coverage_ratchet.py`；
  `bash scripts/check_all.sh --fast --guards --local`。

## 2026-11-14：清理 `ci.yml` 的过期 grep 豁免（A-33）

- `Forbid production imports from test modules` 步骤里排除 `_get_mock_adapter` 的条件，是为
  已删除的懒加载 getter 设的；A-33 删掉 20 个 getter 后该豁免已无对象。
- **教训**：豁免条件要跟着被豁免对象一起走——对象删除后豁免仍在，会让规则"看起来更宽"，
  下一个读 CI 的人会误以为 grep 有额外合法用例。删代码时顺手 `git grep` 豁免里的符号。

---

## 九、统计/日志类修复必须用触发案例复跑（2026-11-18）

- **现象**：GB 50016-2014 日志显示 [CSRES] 找到 评分=100，API stats.found=0；据此误判为“csres 结果被丢弃”，改了合并逻辑仍未改变 stats。
- **根因**：csres 日志 if result: 即打印“找到”，把 error_message=未找到匹配结果 的 not-found 结果也标成找到；**stats 本身正确**。
- **教训**：
  - 统计/日志类问题不能只靠单测（单测验证的是代码分支，不验证“日志文案是否误导”）；
  - 修复后必须用**原始触发案例**复跑（同一标准号、同一入口），比对“日志三态 / API stats / 结果行”三者一致；
  - 先证伪“统计错”还是“日志错”，再改代码；两者修复方向相反。
- **落地**：csres_state_text() 按 is_found() 输出；	ests/test_csres_state.py 锁定；总表 G-01 记录“先前修复不是根因”。
- **PowerShell 写文件编码坑**：Windows PowerShell 的 Set-Content -Encoding utf8 会写 BOM，CI 解析器报 U+FEFF 并拒绝；请用 [System.IO.File]::WriteAllText() 或 PS7 的 -Encoding utf8NoBOM。此前 27 #56~59 的 UTF-8/GBK 乱码同源，均按编码问题处理。
- **PowerShell 5.1 编码是“按通道分别默认”的（2026-12-18）**：写文件默认带 BOM，HTTP/参数默认 ANSI；所以解决不是“记得用 UTF-8”，而是**把中文文本的通道移出 PowerShell**。约定：含中文的 PR 标题/正文一律用 `--body-file` 或 Python 先写 UTF-8 文件再发，不在 PowerShell 里直接拼字符串；commit message 用 `git commit -F <utf8-file>`。repo-compliance 已加入编码门禁：跟踪文件首 3 字节为 `EF BB BF`、PR 标题/正文或 commit message 含连续 3 个以上半角问号或 `U+FFFD` 均失败（反例测试：标题三连问号必须红，见 `tests/test_text_encoding_gate.py`）。
- **合并提交主题编码丢失的根因是 merge 调用的 `commit_title`，不是 PR 标题（2026-12-18）**：PR #233/#234/#236/#238 的 merge subject 中文丢失，来自合并时经 PowerShell 直接传入中文 `commit_title`；合并时**不传中文 `commit_title`**——要么不传（用 PR 标题），要么传 ASCII。PR 标题/正文与 commit message 仍按 UTF-8 文件通道（`--body-file` / Python / `git commit -F`）。

### 1.1 用户可感知问题的“闭合”判据（2026-11-18 加）

- UI 定位/渲染/通知内容/行为结果：闭合必须**真实操作复现验证通过**（浏览器/真机点验），不能只凭“测试断言 + CI 绿”。
- 仅有测试断言时，状态写“已修复（待真实验证）”，不算闭合。
- 反例：铃铛弹层偏左，单测只断言 `alignOverlay()` 被调用 → CI 绿但问题仍在；真实 Playwright 点验发现弹层仍从 x=623 跳到 x=11.5。

---

## 2026-11-21：G-055 设计令牌门禁接入 `test-frontend`

- **背景**：设计令牌全量替换（979 条 A 类 → 令牌）完成后，若无门禁，新代码会立刻把
  硬编码写回去。新增棘轮门禁 G-055：A 类必须为 0，B/C 类不得超出基线次数。
- **接线位置**：`ci.yml` 的 `test-frontend` 在 `Lint (eslint)` 之后、PrimeVue 图标检查之前；
  本地同一脚本挂在 `check_all.sh --fast`（G-047 之后）。零新依赖，纯 Python，单次 ~0.35s。
- **踩到的门禁**：只要改 `.github/workflows/ci.yml`，`docs_sync_check` 的
  "CI/CD 工作流变更" 规则就要求**同批**更新本文件——本次未更新导致
  `check_all.sh --ci` 严格模式 FAIL。教训：**接线 CI 步骤时，ci-lessons 是必须同批的
  文档**，不是可选记录。
- **基线设计取舍**：
  - 基线只由人工提交，脚本只提供 `--suggest-baseline` 打印候选（无写文件分支），
    避免"改完代码顺手刷新基线"把门禁变成橡皮章；
  - 匹配键用 `文件 + 属性 + 值` 而非行号/选择器：行号会被注释与空行整体顶偏，
    选择器会在类名重构时误报；
  - 数量减少只打 `[STALE]` 不阻断：清理是好事，卡住清理会逼人调大基线。
- **反证**：除 9 例受控测试外，在真实仓库临时注入 `#123456`、`font-size: 15px`、
  内联 `height: 21px` 均 exit 1，逐次还原后 exit 0。**只跑单测不做真实反证**，
  无法证明门禁真的接在这棵树上（同 2026-10-17 的"门禁脚本存在但无人调用"教训）。

---

## 2026-11-21：PR 路径暴露的两处既有 CI 配置缺陷（G-029 范围 / deep-gate 缺 pytest）

> 背景：本仓以直推 `main` 为主，PR 路径长期无人走。首个真实 PR（#9）把两处潜伏缺陷同时暴露。

### 缺陷 A：G-029 在 `pull_request` 事件下必然误报"0 变更文件"

- **现象**：PR run `44893174320` 的 `repo-compliance` 红在 `G-029`，日志
  `G029_RANGE: ..2ceeef1… → [G-029] FAIL: 显式范围内 0 个变更文件`。
- **根因**：`ci.yml` 的 `G029_RANGE` 用 `${{ github.event.before }}..${{ github.sha }}`。
  `before` **是 push 载荷字段**，PR 事件下展开为空串 → 范围变 `..<sha>` → 0 文件；
  而 G-029 自 v2.06 起对"显式范围 0 文件"**拒绝静默通过**（见 gates.md v2.06 D-7），于是必然 FAIL。
- **修复**：按事件回落 —— push 保持 `before..sha`；PR 取 `pull_request.base.sha..pull_request.head.sha`：
  `G029_RANGE: ${{ github.event.before || github.event.pull_request.base.sha }}..${{ github.event.pull_request.head.sha || github.sha }}`
- **影响面**：仅 G-029 一个步骤的范围取值；push 行为不变。
- **同类字段盘点（未改，均已各自容错）**：`COMPLIANCE_RANGE`（PR 下曾实测通过）、
  `DOCS_SYNC_RANGE`（非法范围会回退 `origin/<base>...HEAD`）、
  `GOVERNANCE_DOCS_RANGE`（已写 `pull_request.base.sha || event.before`）、
  `EVENT_BEFORE`（run 脚本内 `git rev-parse` 校验后回退）。

### 缺陷 B：deep-gate 未安装 pytest，`--deep` 的自测自查必然失败

- **现象**：PR 的 `Deep Gate` run `44893174379`（该 workflow **首次运行**）红在
  `Run Deep Gate Gate (--deep)`：`python: No module named pytest`。
- **根因**：`deep-gate.yml` 只装 `docker/requirements-docker.txt` + `ruff vulture mypy`；
  而 `check_all.sh --deep` 会无条件执行 `run_gate_selftests`，其中调用
  `python -m pytest tests/test_check_i18n_hardcoded*.py -q`。
- **修复**：安装行补 `pytest`（已核对调用参数：无 `-n`/`--timeout`，故不需要 xdist/timeout 插件）。
- **影响面**：仅 PR 的 deep-gate job；不改任何判定逻辑与自测内容。

### 教训

1. **"只在 pull_request 触发"的配置必须真跑一次**：本仓 G-029 表达式与 deep-gate 依赖都是
   写下来就没人走过，直到首个 PR 才同时爆雷。新增 workflow 或改触发条件时，应主动用一个
   draft PR 冒烟。
2. **事件上下文字段要按事件分开写**：`github.event.before`（push）、
   `github.event.pull_request.base.sha`（PR）互不存在；用 `||` 回落比写两个分支步骤更省事。
3. **门禁脚本的"拒绝静默通过"设计是对的**：正是它把空范围从"假绿"变成"显式红"，
   才让这次缺陷被看见，而不是被当作通过。

### 2026-11-21：G-013 规则 0 的“纯文档提交”误判

- **现象**：提交信息里出现 `fix` 字样、改动全是文档时，规则 0 仍要求“必须带 tests/ 变更”，
  迫使为纯文档提交补无意义测试（或改措辞绕过）。
- **根因**：规则 0 只匹配消息关键词，不看改动路径组成。
- **处置**：新增 `is_docs_only()` 豁免——**必须同时满足**“消息命中 fix/bug 词 + 改动非空 + 全部在 `docs/` 或 `*.md`”；
  含任一代码/脚本/配置路径仍阻断；空改动列表不豁免。
- **教训**：门禁的“豁免”要按**路径集合**判定，不能只按消息关键词；且必须显式排除空列表。

## 2026-11-23 方向 C 批次 3-8：CI 严格模式的两个真实拦截点

本轮改了 `.github/workflows/ci.yml`（3 个无主 TODO 认领）与 `scripts/`（G-050 补
continue/break 识别、新增 G-056 死链扫描），CI 严格模式拦了两次，都是**真问题**：

### 1. `docs_sync_check.py --strict-block` 要求「测试文件数大幅变化」同步 `testing-baseline.md`

- **现象**：新增 10 个 Python 测试文件后，`repo-compliance` job 的 Docs sync 步骤 exit 1，
  报 `docs/testing/testing-baseline.md` 未与本次变更同批更新。
- **教训**：**加测试文件不是"只加代码"** —— CI 严格模式把「测试基线文档」视为
  测试规模事实的承载体，新增测试必须同批登记，否则文档会静默过时。
- **处置**：在 `testing-baseline.md` 追加增量段，列出全部新增测试文件与用例数。

### 2. `docs_sync_check.py --strict-block` 要求「CI/CD 工作流变更」同步 `ci-lessons.md`

- **现象**：改 `.github/workflows/ci.yml` 后，同一 job 报 `docs/ci-lessons.md` 未同步。
- **教训**：工作流变更必须留下"为什么改"的经验记录，否则下次有人踩同样的坑。
- **处置**：本条即记录（见下）。

### 3. 本地 `--guards --local` 覆盖不到这两条

`bash scripts/check_all.sh --fast --guards --local` **exit 0**，但 CI 仍红 ——
因为 `--local` 下 `docs_sync_check.py` 走的是**告警期**（exit 0），
只有 CI 的 `--strict-block` 才阻断。

> **推论**：本地门禁绿 ≠ CI 绿。涉及 `scripts/`、`.github/`、`docs/`、测试文件数的改动，
> 提交前应手动跑一次严格模式：
> ```bash
> BASE_BRANCH=main DOCS_SYNC_RANGE=<before>..<sha> \
>   python scripts/docs_sync_check.py --strict-block
> python scripts/check_module_doc_mappings.py --strict-block
> ```

## 2026-11-25 受保护分支 + PR 事件范围：`github.event.before` 不是 base

**现象**：lane 分支 rebase/force-push 后 CI 的 `repo-compliance` 稳定红：
`显式范围 <旧head>..<新head> 内变更文件数为 0 —— 范围取值异常（假绿防护：拒绝 PASS）`。

**根因**：工作流把 `github.event.before` 当作范围左端。它在 **push 事件**里是「本次推送前」，
但在 **PR 事件**里是「该 PR 上一次的 head」。force-push/rebase 后新旧 head **内容相同** ⇒
`before..head` 的 diff 为 0 ⇒ 合规脚本的假绿防护把**正常 PR** 判成失败（假红）。

**修复（2026-11-25）**：所有比较范围统一按事件取值——
左端 `github.event.pull_request.base.sha || github.event.before`，
右端 `github.event.pull_request.head.sha || github.sha`
（`COMPLIANCE_RANGE` / `DOCS_SYNC_RANGE` / `G029_RANGE` / `GOVERNANCE_DOCS_RANGE` / G-013 的 `EVENT_BEFORE`+`EVENT_SHA`）。

**教训**：
1. 「同一个字段在不同事件里语义不同」是 CI 脚本的经典陷阱——范围表达式必须显式按事件分支，
   不能只测 push 路径；`G-029` 步骤早已按事件分支，但其它三处漏了，说明**同类修复要全量回扫**；
2. 假绿防护（拒绝 0 变更）本身正确，但它把「范围取错」暴露成了「PR 失败」——
   排查时应先看 `COMPLIANCE_RANGE` 的**实际取值**，而不是先怀疑 PR 内容。

## 2026-11-25 版本号不升级 + 孤儿 tag：CI 直推受保护分支被静默吞掉

**现象**：合并 46 提交并部署后，`/api/health 的 
ersion 字段` 是新 sha，但 `/api/system/version` 仍是
`0.206.0`；远端存在 `v0.206.1`/`v0.207.0` 两个 tag，指向**不在 main 上**的 bump 提交（孤儿 tag）。

**根因**：`main` 启用了 ruleset `main-protection`（`pull_request` 必填 + 必需状态检查 +
`non_fast_forward`）。`version` job 用 `GITHUB_TOKEN` 直接 `git push` bump 提交到 main → 被规则拒绝；
脚本的 3 次重试都失败后**没有退出**，继续执行「创建并推送 tag」→ tag 指向本地未推送提交。

**修复（2026-11-25）**：① bump 改为 **PR 内**由 `scripts/bump_version.py` 完成；
② 新增 `scripts/check_version_bump.py` 门禁（feat/fix/BREAKING 必须同批改 `VERSION`）；
③ `version` job 删除 push 段，tag 只打在**已在 `origin/main`** 的提交上，tag 已存在但指向不同 sha 时显式失败；
④ 清理孤儿 tag。

**教训**：
1. 「命令失败但脚本继续」是最危险的一类缺陷——凡 `git push`/网络写操作，失败必须 `set -e` 或显式 `exit 1`；
2. 受保护分支上任何「CI 自动提交」方案都要先验证 token 权限，否则会以**孤儿 tag / 静默旧版本**的形式长期潜伏；
3. 版本号必须与发版动作同批评审，不能依赖 CI 事后补写。

## 2026-11-25 发布 tag 步骤：浅克隆下 origin/main 远端引用可能不存在

**现象**：版本号流程修复后的首次发布（main c5867460，VERSION 0.207.0），

ersion job 的「Create and push tag」失败 → docker 被跳过（**没有产出镜像**）。

**根因**：ctions/checkout@v5 默认浅克隆，且**不保证创建 origin/main 远端引用**；
新加的防孤儿 tag 校验 git merge-base --is-ancestor " origin/main 因此拿到
unknown revision，把**正常发布**误判成「HEAD 不在 main 上」。

**修复**：判祖先前先 git fetch --no-tags origin main:refs/remotes/origin/main --depth=1，
再对 
efs/remotes/origin/main 判 merge-base --is-ancestor。

**教训**：CI 步骤里凡是引用 origin/<branch> 的地方，都要先确认「这个远端引用在这个 checkout 形态下存在」；
本地能过 ≠ runner 能过（本地工作区有完整 remote refs，浅克隆没有）。

## 2026-11-26 版本门禁误挂 push 事件：每次正常 merge 都把 repo-compliance 判红

**现象**：main `ea7b4db6`（合并 PR #40）的 CI `repo-compliance` 红在「版本号 bump 校验」→
`version`/`docker`/`exe` 全部 skipped，**发布流水线停摆**。

**根因**：该步骤用 `github.event.before..github.sha` 作为范围。**push 到 main 时**，这个范围
包含刚合并 PR 的全部 feat/fix 提交；步骤语义却是「本范围必须修改 VERSION」——
而 PR 的 VERSION bump 在**另一个** PR（#35）里、并且合并后 `before..sha` 已看不到它，
于是每次正常 merge 都被判「feat/fix 未 bump」。

**修复（2026-11-26）**：该步骤 `if: github.event_name == 'pull_request'`；
push 路径由 version job 的 `bump_version.py --check` 校验「VERSION == 按提交计算值」。

**教训**：「同一条校验」在 PR 与 push 两种事件下语义不同——凡是「本次改动是否满足纪律」的步骤，
都应显式限定事件类型；把 PR 纪律检查挂到 push 上，会把**已完成的合规工作**当成违规重复检查。

## 2026-11-26 tag 步骤：annotated tag 需要 committer 身份

**现象**：main 79f10ed1 的 
ersion job 仍在「Create and push tag」失败 → docker 依旧 skipped。

**根因**：git tag -a（annotated tag）需要 tagger 身份；原先 git config user.name/email 写在
**已删除**的「Commit version bump」步骤里，tag 步骤因此没有身份 → CI 上报

atal: unable to auto-detect email address。浅克隆 fetch 是前一个坑，身份丢失是这一个。

**修复**：tag 步骤开头显式 git config user.name/email（bot 身份）。

**教训**：删除一个 CI 步骤时，要检查它**顺带设置的环境状态**（git 身份、工作目录、环境变量）是否被其它步骤依赖。

## 2026-11-26 	est-backend 间歇性假红（PR 分支，无法从日志定位）

**现象**：多个 **纯文档/脚本 PR**（#44 #45 #46 #48）的 	est-backend 间歇性失败；同一 commit
**rerun 一次即绿**。本地对同一分支跑**全量并行**（pytest tests -q -n auto）均 **7300+ passed**。

**排查结论（已做的取证）**：
- 全量串行（17 分钟）与并行（9 分钟）本地都绿；失败 run 的 **job 日志 API 返回 404**
  （Actions 日志下载端点需要额外权限，仓库 token 只能读 check-run 注解）；
- 已有 Backend failures summary 步骤会把失败用例转 check-run 注解，但只对 
ailure() 生效且
  注解数量为 0 的 run 占多数（步骤可能未跑到/注解被丢弃）。

**处置（本条落地）**：
1. 失败判定以「**同一 commit rerun 一次**」为准：rerun 绿则继续合并，不阻断交付；
2. 若同一 commit **连续 2 次** rerun 仍红 → 视为真实失败，必须本地复现定位；
3. 已登记技术债：见 docs/debt/06-full-inventory.md（CI 假红诊断能力项）。

**教训**：CI 日志不可读时，最有效的取证是「本地全量 + rerun 对照」；不要在没有本地证据时猜。

## 2026-11-26（同日落地）后端假红处置：**已从「人工 rerun」升级为 CI 自动重试一次**

上文登记了「test-backend 间歇性假红、日志不可读」的现象与人工处置口径；同日已落地自动化缓解：

| 改动 | 作用 |
|---|---|
| `Run backend tests` → `continue-on-error: true` | 首跑失败不再直接判 job 红 |
| 新增 `Retry failed backend tests once (flake guard)` | 从 junit 解析**失败 nodeid**，只重跑这些用例（不是全量重跑） |
| `Backend failures summary` → `if: always()` + 写 `$GITHUB_STEP_SUMMARY` | 失败用例在 **check-run 页面**直接可见，不再依赖 actions:read 日志权限 |
| 解析不到失败用例（collection/覆盖率阈值等） | 重试步骤**显式退出 1**，真失败不会被掩盖 |

**判定口径不变**：重试只给间歇性 flake 一次机会；**真失败第二次仍红**。
回归：`tests/test_ci_backend_flake_guard.py`（3 例，锁 continue-on-error / 只跑失败用例 / summary always + step summary）。

## 2026-11-29 NEW-47 加固：nodeid 含空格时「只重跑失败用例」会失效

**现象**：自动重试上线后逻辑看似闭环，但重跑命令 `python -m pytest $(cat /tmp/failed_nodes.txt)`
把 nodeid 文件当参数展开。本仓参数化用例 id 形如 `test_x[API 610-2004]`（实测 **250 个**含空格），
shell 词分割后 pytest 收到多个不完整参数 → 重跑步骤报错/退出非 0 → **真 flake 仍被判红**；
另外 summary 只列首跑失败，无法区分「重试已消化」与「真失败」。

**修复**：

| 改动 | 作用 |
|---|---|
| 解析抽到 `scripts/ci_failed_nodes.py` | junit→nodeid 可单测（`tests/test_ci_failed_nodes.py` 12 例：模块级/测试类/参数化/含空格/退出码） |
| `mapfile -t FAILED_NODES < /tmp/failed_nodes.txt` + `"${FAILED_NODES[@]}"` | 按行传递，空格原样保留 |
| summary 增加 `RETRY_OUTCOME`（`steps.backend-retry.outcome`） | 区分「flake 已消化（job 绿）」与「真失败（job 红）」 |
| `tests/test_ci_backend_flake_guard.py` 增 3 例 | 锁「走可测解析器 / 空格安全 / 重试结果口径」 |

**教训**：
1. 把「文件名列表」通过命令替换传给 pytest 一律不可靠——参数化 id 可能含空格、方括号与特殊字符，
   必须用 bash 数组或 NUL 分隔；本问题是「重试兜底本身失效」，比原始假红更隐蔽。
2. 重试类缓解必须同时输出**重试结论**；否则「首跑失败但重试通过」的 run 在 summary 上仍像失败。
3. golden 类跨平台断言同理：比较前先归一（日期/破折号/空白/标准号空格），
   本轮由 `tests/golden/test_golden.py::TestGoldenNormalization` 锁定。

## 2026-11-29 版本号前跳导致 main 无法发版（`version` job 语义修复）

**现象**：main push 的 CI/CD `version` job 在步骤「Verify VERSION bumped in PR」失败：

    [FAIL] VERSION=0.224.0，但自 v0.215.0 起的提交应 bump 到 0.216.0

`version` 失败 ⇒ `docker`/`exe` 被跳过 ⇒ main 无法打 tag、不发镜像、不出 Release。

**根因**：并行车道集成时版本号出现**前跳**——最后 tag 是 `v0.215.0`，而 main 的 `VERSION`
已被多个并行 lane 推到 `0.221.0/0.222.0/0.224.0`；`scripts/bump_version.py --check` 的旧口径
只接受「按提交类型逐级 +1 计算出的期望值」（`0.216.0`），把**合法的前跳**判成失败。
本质是把「仓库 VERSION」当成「按提交计算值的函数」，忽略了并行集成会让版本号跨级前进。

**修复**（语义：**前跳合法、回退非法、同版本无变更不算 bump**）：

| 位置 | 改动 |
|---|---|
| `.github/workflows/ci.yml` Bump 步骤 | 调 `python scripts/version.py --release --base <tag>`：仓库 VERSION 语义化**大于** tag 时以仓库值为权威（前跳合法），否则沿用按提交计算结果；`workflow_dispatch` 的人工指定版本仍最高优先 |
| `.github/workflows/ci.yml` Verify 步骤 | 改为**发布三要素**校验（不再要求与按提交计算值严格相等）：① VERSION 语义化 > 最后 tag；② `CHANGELOG.md` 顶部有 `## v<VERSION>`；③ `pilotstd/__init__.py` 的 `__version__` 与 VERSION 一致。任一不满足才失败，并逐条打印原因 |
| `scripts/version.py` | 新增纯函数 `parse_version` / `is_version_greater` / `resolve_release_version` 与 `--release` 模式，判定可单测 |
| `scripts/bump_version.py` | `--check` 改为三要素校验（`verify_release` / `verify_release_files`）+ `--base` 参数；预览/`--apply` 在 VERSION 已前跳时只提示、不再按基线逐级 +1 写回（否则会把 0.224.0 回退成 0.216.0） |
| tag 步骤 | 仍用 `steps.bump.outputs.version`，现在该值即仓库权威 VERSION（`v0.224.0`） |

**受控验证**：真实仓库 `VERSION=0.224.0`、最后 tag `v0.215.0` 下，
`python scripts/bump_version.py --check --base 0.215.0` 由「报 0.216.0 不一致」变为通过；
回退（`0.214.0 < v0.215.0`）、同版本、CHANGELOG 顶部不一致、`__init__.__version__` 不一致
四类反例均判失败。回归：`tests/test_version_forward_jump.py`（纯函数 + 文件系统层 + `--release`
CLI + workflow 静态契约），`tests/test_ci_version_tag_step.py` 同步改口径。

**教训**：
1. 「期望值」类门禁要区分**权威来源**：版本号的权威是仓库 `VERSION`（release 的事实），
   按提交计算只是**无 PR bump 时的兜底建议**，不能反客为主。
2. 并行集成本身合法——车道各自 bump 会造成前跳，门禁必须用**单调性**（大于基线）判定，
   而不是用**等值**判定；等值判定会把正常协作判成违规。
3. 前跳合法 ≠ 任意值合法：**回退**必须拦（版本号反向会让已发布镜像/Release 与 main 不一致），
   所以「大于基线」是单调、可验证、无歧义的判据。
4. 修此类流程缺陷时要同时堵住「修复本身造成回退」：`--apply` 若按基线 +1 计算，会把手动前跳的
   版本号写回旧值——门禁语义改了，写入路径必须同批对齐。

## 2026-11-29 CI 提速：test-backend 分层（fast/full）+ 缓存 + 可观测性

**目标**：不降低门禁强度，把 PR 反馈从「每次全量 ~18min」压到 fast 层目标 ≤6min；全量回归
改由「合并后 main push + 每日定时 + 合并前 `ci:full` 标签」承接。**必需 check 名不变**
（`test-backend` 等 job id/名称一个没改，分支保护依赖它）。

### 一、分层清单与依据（唯一事实来源：`scripts/ci_test_tiers.py`）

判据两条：**风险**决定「必须进 fast」，**实测耗时**决定「哪些昂贵套件留在 full」。

| 组 | 文件 | 用例 | 全量 junit 累计秒 | 入选依据 |
|---|---:|---:|---:|---|
| gate-selftest | 47 | 381 | 117 | 门禁脚本自身回归；门禁判错=全仓假绿（G-013/G-029 范围事故、G-055 基线、docs_sync 空转） |
| core-infra | 87 | 1082 | 393 | `pilotstd/core/` 底座（配置/DB/迁移/鉴权/i18n/状态机）承载全部数据写入与权限判定 |
| download-chain | 17 | 217 | 232 | 2026-09-21「session 委派写错→全量下载 3 个月 0 成功」而 CI 全绿（本文件 §7） |
| announcement-pipeline | 34 | 303 | 44 | 公告解析/入库状态机；字段/去重错污染主数据，golden 归一化是既有教训 |
| query-router | 29 | 349 | 41 | 回退链/评分决定「查不到」是否被误报为「无此标准」 |
| scan-parser-stdnum | 24 | 391 | 48 | 标准号判错直接写错文件名与索引 |
| manager-facade | 21 | 242 | 52 | 任务编排与归档组织写入路径（G-049 防膨胀），facade 边界最易漏回归 |
| api-contract | 8 | 30 | 5 | G-051 权限矩阵 / response_model 覆盖门禁唯一的行为侧证据 |
| **fast 合计** | **253** | **3053** | **663**（占全量 23.4%） | 22 个锚点（`REQUIRED_FAST_FILES`）由 `--check` 强制不得移出 |

留在 full 层的昂贵套件（`FAST_EXCLUDED`，38 个文件 / 574s）：`test_core.py`(86s 历史大文件)、
`test_docker_auth.py`(55s 慢哈希)、能力表 API/状态(39+32s)、任务历史(60s)、迁移历史变体(20s 级)、
快照/性能型用例 —— 全量层仍逐个执行，**覆盖没有消失**，只是不占 PR 关键路径。

### 二、实测数据（本地 8 核 Windows 复刻；`CI=true`、`-n auto`、不含覆盖率）

| 层 | verdict | 墙钟 | junit 累计（worker 时间之和） |
|---|---|---|---|
| full（改造前口径） | 7439 passed / 29 skipped / 1 failed* | **12:56**（776.65s） | 2836s |
| fast（新 PR 层） | 3072 passed / 6 skipped | **4:46**（286.43s） | 479s |

\* 该失败是 `tests/test_ci_failed_nodes.py::test_end_to_end_with_real_pytest_junit` 在
**本地 xdist 并发**下的既有环境 flake（单独跑通过；Linux CI 历史全绿；本 lane 未改该测试与
被测脚本），非本次改动引入。

**墙钟 −63%**（fast/full = 36.9%）；junit 累计占比 16.9% —— 两者差值即**收集/导入的固定开销**
（fast 单独 collect 实测 51.7s），所以「用例数占比」不能直接当耗时占比用。
CI（ubuntu-latest 4 核，全量 job ~18min≈安装+静态门禁 ~3min + pytest ~15min）预期：
fast pytest ≈ 15min × (16.9%~36.9%) ≈ **2.5~5.5min**，job 合计 **≈5~8min**；
精确值由首次 PR 的 `test-backend` step summary（本次新增）实测后，
按 `FAST_EXCLUDED` 单文件级微调。**这是估算，不是实测 CI 值**（本 lane 未开 PR，不触发 CI）。

### 三、缓存（配置见 `ci.yml`）

- `setup-python@v6` 的 `cache: pip` 默认缓存键**只覆盖仓库根 `requirements.txt`/`pyproject.toml`**，
  而 test-backend 实际安装 `docker/requirements-docker.txt` + `requirements-dev.txt` →
  依赖变更时键不动（命中陈旧缓存）。全部 pip 作业改为显式
  `cache-dependency-path`（列出其真实安装入口；`-e .` 的构建依赖也吃 pip wheel 缓存）。
- 补 `test-gui-coverage` / `frontend-e2e` 的 pip 缓存（原先纯冷装）。
- `frontend-e2e` / `docker` 补 pnpm store 缓存，并把 `pnpm/action-setup` 前移到 `setup-node`
  之前 —— `setup-node` 的 `cache: pnpm` 需要先能执行 `pnpm store path`，顺序反了会直接报错。
- 命中率口径：key = 所列文件内容哈希；同一依赖集内的连续 run 命中，改 requirements 即自动换 key。
  GitHub 侧命中率无法本地实测（无 Actions 日志权限），本 PR 首次 run 后可在
  `Setup Python` 步骤日志确认 `Cache restored from key: ...`。`pytest` 缓存（`.pytest_cache`）
  **不接**：它只服务 `--lf/--ff`，本仓不用这两个开关，接了也不减耗时。

### 四、分片决策：保留 `-n auto`，**不引入 pytest-split**

- 单 runner 内 xdist 已经把 3053 个 fast 用例分摊到 4 核；跨 job 分片要付 **重复 pip 安装**
  （每片 +30~60s，正是本次要消掉的浪费）+ 覆盖率产物跨 job 合并（`coverage combine` 的
  `.coverage.*` 并行文件、G-034 需要合并后再断言），复杂度与失败面显著上升；
- 需要跨 job 并行的场景是 full 层（main push/定时），其时长不占 PR 反馈，先用「分层 + 缓存 +
  并行度」拿收益；如后续 full 层仍需压缩，再按此记录的三条前置条件（安装复用 / 覆盖率合并 /
  必需 check 聚合 job）单独立项。

### 五、并行度 / 并发组

- T-30 起并发组已按 `github.ref` 拆分 + `cancel-in-progress`，排队问题当时已归零（本文件上方记录）。
  本次新增 `schedule`（每日 02:00 Asia/Shanghai）后，schedule 与 main push **同 ref**
  （`refs/heads/main`），若共组会 cancel 正在跑的发布 run（version/docker 腰斩）→ group 并入
  `github.event_name`；`cancel-in-progress` 保持不变。
- `schedule` 下与 push/PR 事件范围绑定的作业（repo-compliance 的 `before..sha`、各 GUI/E2E 作业）
  显式 `if: github.event_name != 'schedule'` 跳过 —— 否则空范围会让 G-029 等按「范围取值异常」判红
  （假红，同 2026-11-21 记录）。

### 六、可观测性（`scripts/ci_timing_summary.py`）

- `test-backend` 各阶段打点（`mark`：job start / deps / guards / pytest / post-checks），
  pytest 加 `--durations=20`；step summary 输出「阶段耗时表 + 慢测试 top20 + 按目录归因 +
  fast 预算判定（360s）」。
- 报告解析失败只 `[obs] WARN`（exit 0）——可观测性不是门禁，不能把绿 run 判红；
  但 fast 超预算会显式标红在 summary 上，供下一次微调 `FAST_EXCLUDED`。

### 七、风险与回滚

| 风险 | 缓解 |
|---|---|
| PR 不再跑全量，可能合入只在 full 层暴露的回归 | full 在 main push **合并即跑** + 每日定时 + 合并前 `ci:full` 标签；回归最坏延迟到下一次 push 即暴露，且 tag/发版前必经 full |
| fast 层漏掉某高风险模块 | `--check` 强制 22 个锚点 + 分组依据；`tests/test_ci_workflow_contract.py` 锁 job 名/full 门禁参数/忽略集一致性 |
| fast 层变慢（文件悄悄增加） | `FAST_MAX_FILES` 护栏 + step summary 预算判定 + 本表实测基准 |
| 覆盖率门禁被误读为放宽 | 阈值口径未动：full 层 `--cov-fail-under=45` + G-034 仍在，只是 fast 子集不做全量阈值断言（否则结构性假红） |
| schedule 取消发布 run | 并发组并入 event_name（见上） |
| YAML 结构错（历史事故：误删相邻 `- name`） | `yaml.safe_load` 校验 + 契约测试解析 jobs/steps + 本地 `check_all --ci` |

**回滚**：`test-backend` 的 `Resolve test tier` 改为固定输出 `full`（或删步骤与 fast 分支）即回到
改造前行为；`scripts/ci_test_tiers.py`、`ci_timing_summary.py` 与对应契约测试可一并删除。

### 八、教训

1. **「提速」不能靠删门禁**：能砍的只有「重复的覆盖」与「不在关键路径的覆盖」，且必须有另一个
   触发点兜住；本次 fast 保留全部静态门禁（G-008~G-052、ruff、vulture）与覆盖率阈值口径。
2. **必需 check 名是分支保护的锚**：拆层只能改「跑什么」，不能改 job id/name；把这条写成契约测试。
3. **用例占比 ≠ 耗时占比**：fast 用例数占 40.9%，junit 累计只占 16.9%，但墙钟占 36.9%
   —— 少看数字、多测墙钟；收集/导入是固定开销，裁文件对「秒」不敏感对「文件数」敏感。
4. **缓存键要跟着真实安装入口走**：`cache-dependency-path` 缺省值不覆盖子目录 requirements，
   缓存「看着命中、实际陈旧」。
5. **新增定时触发要连带检查并发组与事件字段**：schedule 与 push 同 ref，共组会 cancel 发布；
   范围类门禁在 schedule 下取不到 before/base → 假红。

## 2026-12-01 `test-backend` 连续失败：注解只有测试名 + 两个测试真实出网（lane ci-failure-forensics）

**现象**：main push 的 `test-backend` 连续失败（run 46440842346 / 46444140818 / 46446438080 等），
check-run 注解只有 `::error title=Pytest failure::<nodeid>`（例如
`tests/test_adapters.py::TestBaseQueryWithStrategy::test_query_with_strategy_no_results`、
`tests/test_e2e_adapters.py::TestAllSitesCooled::test_all_sites_cooled_returns_graceful`），
**没有断言消息/行号**；重试步骤也失败 ⇒ job 红。Actions job 日志下载端点仍 404/BlobNotFound
（仓库 token 无 `actions:read`），注解是唯一可读信号。

**取证口径**：用 GitHub REST API 读 check-run annotations（`/check-runs/{id}/annotations`），
确认失败 run 的注解只到 nodeid；retry 步骤注解只有 `Process completed with exit code 1`，
**无法知道重跑里谁还红**。本地（Windows + `CI=true` + `-n auto`，单文件/双文件）两个用例均通过 ⇒
差异在 CI 环境/规模，而非断言逻辑。补强后（本 lane 第一个 commit）用 `workflow_dispatch` 在分支上
跑了一次 Linux full 层：**同一批用例通过**（`Run backend tests` step success、retry 未触发）——
说明它们不是 100% 确定性红，而是**环境相关的 flake**（真实出网 + CI DNS/延迟波动），
与「本地绿、CI 红」的取证结论一致。

**根因判断（两条独立缺陷叠加）**：

1. **可诊断性缺口（系统能力）**：失败摘要只写 nodeid、重跑不产 junit、junit 报告不上传，
   于是「失败原因」在 check-run 注解与 artifact 两处都不可得 —— 这是本次 main 无法发版时
   「定位不了」的直接原因，而不是测试本身。
2. **两个用例真实出网（测试缺陷）**：本地用「模拟 CI socket guard」的探针实测：
   - `test_query_with_strategy_no_results` 把 mock 打在 `HbbaAdapter._session.post` 上，而
     `pilotstd/query/network.py::safe_post` 走的是 `session.request("POST", ...)` ⇒ mock 失效，
     该用例实际发出 **4 次真实 POST**（hbba 站点）；
   - `TestAllSitesCooled` 用 `StandardManager()` 构造真实 `QueryEngine` + 真实适配器 + 空
     `SiteRotator`（`list_sites()==[]` ⇒ 循环没有冷却任何站点），断言「全部冷却」实际上是
     **什么都没冷却**、随后对真实站点发起批量查询（探针实测 **6 次真实 GET**）。
   离线 guard 只拦 `socket.connect`，**DNS 解析与 `safe_request` 的 1 次重试 `sleep(1)` 仍会发生**；
   CI 上这些真实尝试的耗时随 DNS/负载波动，会撞 60s 单测超时预算 → 首跑红、只重跑这两个用例
   仍红（与「进程级污染」无关，故重试兜不住）。

**修复**：

| 层 | 改动 |
|---|---|
| 失败取证 | junit 固定 `/tmp/junit-full.xml`（首跑）/`/tmp/junit-retry.xml`（重跑，此前没有）；新增 `if: always()` 的 `pytest-junit-failures` artifact（`if-no-files-found: ignore`，完整 traceback 可下载） |
| 注解 | `scripts/ci_failed_nodes.py` 新增 `failure_details()`/`format_annotation()`：`classname→nodeid`、`<failure message>` 首行、`file`/`line`（traceback 兜底）、GitHub command 转义；摘要输出 `::error file=...,line=...::<nodeid>: <消息>`，限 20 条 |
| 口径 | 重跑仍失败 → error（真失败）；重跑通过 → warning（flake 已消化，job 不判红）；重试未跑/无 junit → error，不再「静默当 flake」 |
| 测试去脆 | 两个用例改为 hermetic：mock 打在 `safe_post`/`_session.request` 的**真实调用缝**上，或注入临时 DB + 轻量替身，完全不发真实请求；冷却状态只由本测试设置并 `finally` 清理。回归见 `tests/test_ci_failed_nodes.py`（+8 例）、`tests/test_ci_workflow_contract.py`（+2 例）、`tests/test_ci_backend_flake_guard.py`（+1 例） |

**教训**：

1. **「注解只有测试名」不算可诊断**：失败摘要必须带 `file/line` + 断言首行，并把原始 junit 上传
   artifact；否则 token 无日志权限时等于零信息。
2. **重试兜底必须落重跑 junit**：没有重跑报告就无法区分「flake 已消化」与「真失败」，
   retry 步骤自己失败时更会丢掉全部信息。
3. **mock 打在错误的方法上 = 静默真实出网**：`Session.post` 与 `Session.request("POST", ...)`
   不是同一个调用缝；本仓 `safe_post` 走后者。离线 guard 只拦 connect，**DNS/重试 sleep 仍消耗
   时间** → 在 CI 放大成 60s 超时。改网络相关测试应 mock `pilotstd.query.network.safe_*`
   或在 adapter 层注入 fake，而不是依赖「offline guard 会让它很快失败」。
4. **「全部冷却」类测试必须先把冷却设到真实站点集合上**：空 `SiteRotator` 的
   `list_sites()==[]` 让循环空转，断言仍可能通过（假绿）或走到真实网络（假红）——两种都不可接受。
5. **artifact 上传必须排在 `Restore network` 之后**：本 lane 首次在 CI 验证时把
   `Upload pytest junit reports` 放在 G-034 之前（仍在 iptables 阻断窗口内），结果绿测试 run
   被上传步骤判红：`Failed to CreateArtifact: Unable to make request: ECONNREFUSED`（run 46462265574）。
   「离线阻断只包住 pytest」是既有口径，新增任何需要外网/artifact 服务的步骤都要检查自己在不在
   窗口内；`tests/test_ci_workflow_contract.py` 已把「上传步骤索引 > Restore network 索引」钉成契约。

## 2026-12-03 合并编排器「未绿先合」事故与严格化（Win 六分支合并链）

### 现象
Win 现代化 0.251~0.256 六分支合并期间，本地 `ds_merge_queue.py` 在 **check-runs 尚未创建**时
就把 `bad/pending/cancelled` 三个列表都判为空、随即 merge；同时 GitHub 侧 `pull_request`
事件 CI 一度未触发（PR #137/#138/#139 check-runs=0）。结果：六个合并实际**未经 main CI 绿**，
随后 main push 连续红（lint-fast → test-backend collection → cryptography 私有属性 → Bandit），
tag/镜像/exe 全部被跳过，直到逐个修复转绿才出 v0.256.0。

### 根因
合并脚本把「没有 check」当成「没有坏 check」；且 PR 事件 CI 缺失时没有显式告警。

### 严格化规则（`C:\Temp\ds_merge_queue.py` v2，2026-12-03）
1. **首轮延迟 90s**（`MERGE_INITIAL_DELAY`）给 check-runs 注册留时间；
2. **check-runs 必须非空**（`MERGE_MIN_CHECKS`，默认 1）；为 0 视为「CI 未注册」，**拒绝合并**；
3. 所有 check 必须 `status=completed`，且结论不属
   `failure/cancelled/timed_out/action_required/startup_failure/stale`；
4. PR `mergeable is True`；
5. 超时/未满足 → **非 0 退出并列出未合并 PR**，绝不静默视为成功。

### 流程教训
- 「本地门禁绿」≠「可合并」：本地 `check_all` 是前置条件，**main 分支保护依赖的是 push CI**；
- PR 事件 CI 缺失（0 check-runs）必须视为阻塞项，先查 Actions/工作流触发，而不是合并；
- 合并后必须核对 main push CI 的 `version`/`docker`/`exe` 作业结论，标签才是发布证据。

## 2026-12-03 Win 发布包 onefile→onedir+zip（v0.258.0，exe 作业）

### 背景与教训
v0.257.1 的 `exe` 作业用 PyInstaller `--onefile`：用户机冷启动慢（每次自解压 Qt/onnxruntime
到 `%TEMP%\_MEIxxxx`）、易被 AV 误拦，且日志显示运行时缺模块/数据文件（`_MEIPASS` 内数据难以
核对）。改为 **onedir + zip** 后，三个可复用教训：

1. **onefile/onedir 是 spec 结构差异，没有运行时测试能发现**：必须用静态契约锁住
   `EXE(exclude_binaries=True)` + `COLLECT(a.binaries, a.zipfiles, a.datas)`（本次新增
   `tests/test_desktop_packaging_contract.py`），否则一次"顺手改回"就让发布物形态静默变化。
2. **"能打包"≠"数据文件进包"**：`collect_submodules` 只收 Python 模块，`Path(__file__)` 读取的
   数据字典必须显式登记 `datas`；本次补了 `topic_index_data.json` 等 3 个运行时数据文件，并在
   CI 打包步骤里**校验文件确实落到 `_internal/`**（缺了 → 步骤直接抛错，不留到用户日志）。
3. **Release 上传路径必须与 spec 产物同批改**：`files:`/zip 文件名与 spec 输出目录名是同一份
   契约；只改 spec 不改 CI 会让 `softprops/action-gh-release` 找不到文件而发布红。本次 zip
   命名 `PilotStd-v<version>-win64.zip`，同 zip 另存 artifact 便于排障。
4. **本地 PowerShell 管道会误报 exit code 1**：PyInstaller 正常日志写 stderr，经
   `Tee-Object | Select-Object` 会被 PowerShell 当 `NativeCommandError`；构建成功的唯一判据是
   日志末尾 `INFO: Build complete!` + 产物存在，不要因退出码误判（本次实测踩过）。

### 落地
- spec：onedir + `datas`（3 个运行时数据文件）+ `hiddenimports`（`_builders_defense`、
  `ctypes.wintypes`）; UPX 关闭（AV 误报来源；zip 分发承担压缩）。
- CI：`exe` 作业新增 `Package onedir zip`（pwsh `Compress-Archive`，含关键文件存在性校验）、
  `Upload onedir zip artifact`（7 天）；Release 只传 zip，body 写明解压后运行
  `PilotStd/PilotStd.exe` 与"数据目录不在 zip 内"。
- 运行期兜底：`_topic_index` 数据不可用 → 空表 + WARNING（不再导入期抛异常带崩启动链）。
- 静态契约：`tests/test_ci_workflow_contract.py`（+3 例）、`tests/test_desktop_packaging_contract.py`
  （6 例）、`tests/unit/core/test_topic_index_fallback.py`（6 例）。
- 运维手册：`docs/ops/2026-12-03-win-onedir-packaging.md`（zip 结构/排障/回滚 onefile）。

> **v0.260.0 更新**：本节的"发布=onedir"已被用户新要求推翻——0.260.0 发布形态改回
> **onefile + zip（zip 根目录仅 `PilotStd.exe`）**，onedir 仅作 CI 调试 artifact；
> onefile/onedir 切换纪律与契约测试同步要求见下节「collect_submodules 不可靠」与
> `docs/ops/2026-12-03-win-onedir-packaging.md`。

## 2026-12-03 `collect_submodules` 不可靠：v0.259.0 Release 启动崩溃（v0.260.0 教训）

### 事故
v0.259.0 Release exe 用户双击即崩：`ModuleNotFoundError: pilotstd.core.notification.
_builders_monitor`，次生工具栏全失效。源码测试、CI 全绿——**坏的是产物**。

### 证据链（为什么 collect_submodules 没兜住）
1. CI `exe` 作业只 `pip install -r desktop/requirements-win.txt` + `pip install pyinstaller`，
   **没有 `pip install -e .`**（而 `test-backend` 等作业有）。
2. spec 路径注入在 CI 无效：PyInstaller 6.22 的 `spec_namespace` 不含 `__file__`，旧写法
   `except NameError: _spec_dir = os.getcwd()` 取到 repo 根，再 `join(..., "..")` → 插入
   **repo 父目录**；CI log「Module search paths」= `['D:\a\PilotStd', ...,
   'D:\a\PilotStd\PilotStd', 'D:\a\PilotStd']` 实证。
3. `collect_submodules()` 内部用 `isolated.Python()` **子进程**扫描（PyInstaller
   `utils/hooks` 源码），**不继承 spec 进程的 sys.path**；项目包未安装 → 子进程
   `import pilotstd` 失败，默认 `on_error="warn once"` 降级为警告并返回 **[]**。
   反证：dddocr 因 pip 安装过，collect 成功（CI log 有 ddddocr hidden import 分析）。
4. 影响面：v0.259 Release PYZ 只有 **468** 个 pilotstd 模块（本地正常 **512**），缺 **45 个
   纯动态导入模块**（不止 `_builders_monitor`）：`pilotstd.manager.settings_manager`（设置页）、
   `pilotstd.core.task*`/`task_history`/`task_status`/`task_reason`、`pilotstd.monitor.data_repair`/
   `data_reconcile`、`pilotstd.core.security`、`pilotstd.announcement.monitor`/`reconcile`、
   `pilotstd.core.notification.security_notifier`/`progress_reporter`/`user_moments`、
   `pilotstd.core.validity_name_backfill` 等。

### 教训（可复用）
1. **`collect_submodules` 不是契约**：它默认"警告并返回空表"，CI 里路径/安装一错就静默降级；
   关键动态模块必须**显式清单 + 构建期断言 + 产物级校验**三保险（本次：
   `pilotstd/platform/win_required_modules.py`、spec `SystemExit`、`scripts/verify_win_bundle.py` 解析
   产物内嵌 PYZ）。
2. **CI 构建环境要"与本地等价"**：隔离子进程会重新 import，项目未安装时 `sys.path` 注入
   无效；exe job 必须 `pip install -e .`，并**打印 collect 数量**（本次 spec 打印
   `[BUILD] collect_submodules(pilotstd)=N`，N<400 或 0 直接构建失败）。
3. **spec 不要猜路径**：PyInstaller 的 spec 命名空间没有 `__file__`；repo 根应取
   `os.path.dirname(SPECPATH)`（SPECPATH 指向 spec 所在目录）。
4. **"源码单元测试全绿"不等于"发布物可用"**：打包形态/动态导入/数据文件必须有
   **产物级冒烟**（本次 `PilotStd.exe --selfcheck --report dist/selfcheck.json`，CI 断言
   退出码 + JSON 报告）。
5. **静态 import 优于运行期 importlib 兜底**：`event_spec_data` 的 `builder_ref` 字符串目标
   被收集进 `_builders_registry.py` 静态 import 链后，PyInstaller 静态分析即可见——这是
   比"再补一条 hiddenimports"更根本的修复。

### 落地
- `desktop/PilotStd.spec`：SPECPATH + collect 数量硬门禁 + 14 构建器构建期断言 +
  `pilotstd/platform/win_required_modules.py` 并入 hiddenimports；默认 onefile、`PILOTSTD_ONEDIR=1` 调试。
- `.github/workflows/ci.yml`：exe job `pip install -e .`；onefile → PYZ 断言 → zip（根目录单 exe）
  → `--selfcheck` → artifact；onedir 仅调试 artifact。
- 源码：`notification/_builders_registry.py`、`event_spec.builder_callable()` 注册表优先、
  `manager` per-event 隔离、`_actions_ops._init_manager` 可见降级 + 诊断入口、
  `core/selfcheck.py`、`scripts/verify_win_bundle.py`。
- 契约测试：`tests/test_notification_builder_registry.py`、`tests/test_selfcheck.py`、
  `tests/test_verify_win_bundle.py`、`tests/test_desktop_packaging_contract.py`、
  `tests/test_ci_workflow_contract.py`（第 9 节）。

## 2026-12-03 Windows runner 控制台编码导致打包自证假红（v0.260.1）

- 现象：v0.260.0 的 exe job 在 python scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14
  步骤红（UnicodeEncodeError: 'charmap' codec can't encode ...）；日志同时显示 PYZ 校验已完成
  uilder modules (14/14)、PYZ modules=1705 —— **校验逻辑通过，仅中文 [VERIFY] 标签打印失败**。
- 根因：GitHub Windows runner 的 Python stdout 默认 cp1252；脚本内中文标签无法编码。
- 修复：
erify_win_bundle.py 启动 _force_utf8_stdio() 强制 stdout/stderr UTF-8（不可重配时 WARN）；
  CI exe job 增加 job 级 env: PYTHONIOENCODING: utf-8；补 cp1252 控制台回归测试。
- 教训：交付脚本里的中文诊断输出必须先固定 UTF-8，再谈断言；CI 红不等于产物坏，先看校验是否已完成。

## 2026-12-04 新增 CI 门禁步骤必须先过 docs_sync_check（G-058 接入教训）

- 现象：v0.263.0 视觉令牌收口把 G-058（scripts/check_win_visual_literals.py）接入
  .github/workflows/ci.yml 的 
epo-compliance 作业，本地 check_all.sh --fast --guards --local
  全绿，但 check_all.sh --ci 的 docs_sync_check --strict-block 判红：
  「CI/CD 工作流变更 ⇒ docs/ci-lessons.md 未同批更新」。
- 根因：docs_sync_check 有独立触发规则（.github/workflows/ 变更 → docs/ci-lessons.md），
  与 G-031 的「scripts/ → gates.md」是**两套映射**；只改 gates.md/README 不够。
- 做法：任何 CI workflow 变更都同批写 docs/ci-lessons.md（哪怕只是一行登记），
  并跑 ash scripts/check_all.sh --ci 复刻严格模式——--fast/--local 不覆盖该规则。
- 顺带：G-058 门禁的接入点选 
epo-compliance（纯静态 AST，无需前端/后端依赖），
  与 G-055/G-047 的分类口径一致——「扫哪端代码就挂哪端的作业」，避免跨作业重复安装。

## 2026-12-04 能力书 v3 门禁接入 repo-compliance（G-059/G-060，两套 docs 映射必须同时满足）

- 背景：v0.266.0 能力书 v3 新增两个**纯静态**门禁——G-059
  `scripts/check_site_capabilities.py`（YAML ↔ `ALL_ADAPTERS` ↔ `BaseAdapter` 类属性）、
  G-060 `scripts/gen_adapter_capability_doc.py --check`（生成文档逐字节一致）。两者不联网、
  不写生产数据，接入 `.github/workflows/ci.yml` 的 `repo-compliance`（与 G-058 同一作业）。
- 现象：本地 `bash scripts/check_all.sh --fast --guards --local` 全绿，但
  `bash scripts/check_all.sh --ci` 判红：workflow 变更要求 `docs/ci-lessons.md` 同批更新。
- 根因（与上一条同源）：`scripts/` 变更走 **G-031 映射**（→ `docs/governance/gates.md`），
  `.github/workflows/` 变更走 **docs_sync_check 规则**（→ `docs/ci-lessons.md`），
  两套规则独立；只更新 gates.md/README 不够。
- 做法：本次在提交阶段补本节并重跑
  `DOCS_SYNC_RANGE=origin/main..HEAD bash scripts/check_all.sh --ci` 复刻严格模式通过；
  以后「新增门禁 = 脚本 + gates.md + governance/README + 若动 CI 则 ci-lessons」四件套。
- 口径补充：G-059 允许 `unknown`（未确认）但**禁止字段缺省**；G-060 文档禁止手改——
  改 YAML 后必须重跑生成器，否则 CI 红。两条都写进
  `docs/reference/adapter-development.md` §5.1，避免下一个人手改生成文档。

## 2026-12-04 门禁脚本禁止 import 适配器/网络库（PR #155 repo-compliance 无 httpx 假红）

- 现象：PR #155 的 `repo-compliance` 红，G-059 步骤输出
  `[FAIL] 适配器注册表导入失败: No module named 'httpx'`（exit 2）。本地全绿，CI 必红。
- 根因：`scripts/check_site_capabilities.py` 初版用
  `from pilotstd.query.adapters.registry import ALL_ADAPTERS` 取站点集，而 `repo-compliance`
  作业**只装门禁所需的最小依赖**（无 httpx/requests）。导入失败被脚本当成「无法判定」exit 2，
  门禁把「环境缺依赖」误报成「能力书不一致」。
- 做法（门禁设计口径）：**静态门禁只读源码 AST，不 import 被测业务包**。
  G-059 改为解析 `registry.py` 的 `ALL_ADAPTERS` 字典字面量（site_id → 类名）+ 各 adapter
  模块类定义的 `supports_replaces_detail` + `base.py` 的 `BaseAdapter` 默认值；依赖仅标准库
  与 PyYAML。静态解析失败（文件缺失/非字面量/类找不到/键重复）仍 exit 2 且逐条打印，
  **不静默放行**。
- 回归（防止再犯）：`tests/test_check_site_capabilities.py` 新增
  ① 源码正则断言无 `import pilotstd/httpx/requests`；
  ② 子进程 `sys.modules['httpx']=None; sys.modules['requests']=None; sys.modules['pilotstd']=None`
  后 `runpy` 执行门禁仍 exit 0；③ 临时源码树 6 例（字典字面量/基类默认/类缺失/键重复/
  非字面量/文件缺失）。
- 手工复验命令（本地）：
  `python -c "import sys,runpy;sys.modules['httpx']=None;sys.modules['requests']=None;sys.modules['pilotstd']=None;runpy.run_path('scripts/check_site_capabilities.py',run_name='__main__')"`
  → `[PASS] ...（AST 静态读取）`；G-060 生成器本来就只依赖 `yaml`，同法复验通过。
- 通用判据：**门禁脚本运行环境 ≠ 应用运行环境**。凡挂 `repo-compliance` 的检查，只能依赖
  Python 标准库与 CI 该作业已装的最小依赖；需要业务事实时用 AST/文本快照，不用 import。

## 2026-12-05 G-061 接入 repo-compliance：UI i18n 门禁必须 AST + 豁免日志/docstring

- 现象（可预防）：G-061（`scripts/check_win_ui_i18n_literals.py`）首次接入 CI 时，若用
  行级正则扫 `pilotstd/ui/**` 的中文，会命中 **docstring/注释**（G-012 强制中文）与
  **logger 日志文案**（08 边界保留中文）→ 门禁把项目规范判成违规（自我否证），
  只能靠海量 `# i18n-allow` 淹没。
- 做法（门禁设计口径）：
  ① **AST 口径**：只看 `ast.Constant(str)` 含 CJK，且**未被 `_()/tr()/t()/gettext()` 包裹**；
  ② 排除 docstring 与属性 docstring（裸字符串表达式）；
  ③ 排除日志调用实参（`logger.*` / `log.*` / `logr.*` 等 logging 方法）；
  ④ 行内 `# i18n-allow: 理由`（本行/上一行）用于业务数据键、进度日志标签等逐行例外；
  ⑤ 整文件豁免仅 4 个**非 UI** 模块（`scripts/win_ui_i18n_baseline.json` 附理由），
     不设逐行基线——UI 层必须 0 违规，新增 UI 文案必须三语同步。
- 联动四件套（与 G-059/G-060 同批教训一致）：新增门禁 = 脚本 + `gates.md`（G-061 行 +
  版本历史 v2.76）+ `docs/governance/README.md` + **若动 `.github/workflows/` 则
  `docs/ci-lessons.md`**（本段）。只更新前两者时，`check_all.sh --ci` 的 docs_sync_check
  严格模式会红（触发规则：CI/CD 工作流变更）。
- 回归：`tests/test_check_win_ui_i18n_literals.py`（17 例）锁定「日志/docstring/`_()` 包裹不误报」
  与「真实仓库 0 违规」；三语键集一致性由 `tests/unit/test_i18n_completeness.py` 守护。

## 2026-12-05 G-062 接入 repo-compliance：门禁不得运行期 import 被测业务代码

- 现象（已发生两次，同病根）：① G-059 能力书门禁 `from pilotstd.query.adapters.registry import ALL_ADAPTERS`，
  而 `repo-compliance` 作业不装 httpx/requests → `No module named 'httpx'`（PR #155 假红）；
  ② i18n 完整性测试 import UI 常量 → 后端 `test-backend` 作业缺 PyQt6（PR #159 假红）。
  两次都是「环境缺依赖」被错误放大成「检查失败」，与门禁要检查的业务事实无关。
- 判据（门禁设计口径）：**门禁 = 源码静态检查器**，被测代码的依赖环境不是门禁的前置条件。
  需要业务事实时用 `ast.parse` 读源码（先例：G-059 registry/adapter、G-052 defaults/events、
  G-012 迁移 DDL、G-025 适配器 `DISPLAY_NAME`、渠道 spec 声明），需要 schema 时用
  `sqlite3` 内存库回放静态提取的 DDL，而不是 `import Database` 建临时库。
- 做法：新增 **G-062** `scripts/check_gate_ast_only.py` 把规则机械化（扫 `scripts/check_*.py`
  的 `import pilotstd/docker` 与 `importlib/__import__/runpy/exec/eval` 间接加载；违规 exit 1、
  无法解析 exit 2）；同批把 5 个历史违规门禁改为 AST/文本解析。**不装依赖、不加例外清单**：
  确需运行期 import 的检查器不是门禁，不得命名 `check_*.py`、不得接入门禁入口。
- 联动四件套：新增门禁 = 脚本 + `gates.md`（G-062 行 + 版本历史 v2.77 + 「门禁依赖边界」硬规则）
  + `docs/governance/README.md` + **`.github/workflows/ci.yml` 变更 ⇒ `docs/ci-lessons.md`（本段）**；
  漏掉后者时 `check_all.sh --ci` 的 docs_sync_check 严格模式会红。
- 验证（可重复）：`tests/test_gate_ast_refactors.py` 的「硬阻断 `pilotstd`/`docker` import 的子进程
  仍 exit 0」是这类假红的**反向回归测试**（G-059 首次采用，本批扩到 5 个门禁）；
  静态迁移链 schema 与真库 oracle 逐表逐列全等（45 表 / 451 列）。
- 教训：凡是门禁脚本出现 `from pilotstd...` / `importlib.import_module("pilotstd...")`，
  不是「加个依赖就好」，而是**门禁设计错了**——改静态读取，不改 CI 环境。

## 手工 tag 的 Windows 资产（2026-12-14，0.274.19）

- CI 只在 main push 触发；手工 `git tag` 不触发 `exe` job。
- 0.274.19 的 `PilotStd-v0.274.19-win64.zip` 由 Actions artifact 手工 `gh release upload` 补挂。
- 保持 main-only：手工 tag 的资产必须手工上传；不要让 `Upload zip to Release` 依赖 `bumped == true` 作为唯一条件。
- 若未来加 tag 触发，必须同时处理 concurrency 防双跑 + release 幂等（已有资产则跳过）。

## GUI 分片与 UTF-8（2026-12-14，0.274.20）

- `test-gui-unit` 按 `tests/gui/test_*.py` 排序取模拆 3 个 matrix job，单用例 120s、job 25min。
- `repo-compliance` job 固定 `LANG/LC_ALL=C.UTF-8` + `PYTHONIOENCODING=utf-8`，response gate 打印 `sys.stdout.encoding`。
- 修改 `.github/workflows/ci.yml` 必须同步本文件，否则 docs_sync_check strict 会红。

## 发版后 docs-only 合并不得重建镜像（2026-12-15，0.274.22）

- 0.274.21 发版后合并证据 PR #216 时，`version` job 判 `bumped=false` 但 `docker`/`exe`
  仍因 `needs.version.result == 'success'` 条件执行，导致同一 `v0.274.21` 镜像 tag 被
  从新的 docs commit 重新构建（digest 从 `1fb0760c…` 变为 `4cc037cb…`），tag 与镜像不再稳定对应。
- 修法：`docker`/`exe` 的 `if` 追加 `needs.version.outputs.bumped == 'true'`；
  文档/证据合并时 version job 成功但两构建 job skipped；版本 tag 创建步骤原本已带同一条件。
- 回归：`tests/test_ci_workflow_contract.py::test_release_build_jobs_only_run_on_version_bump`
  与 `test_version_job_exports_bumped_output`；以后修改该条件必须同批更新本段。

## G-064 全仓意图注释门禁接线（2026-12-19）

- `scripts/check_g_064_intent_comments.py` 用 Python AST + TypeScript Compiler AST（helper `_intent_comments_web.cjs`）全仓扫；Web AST 需要 `web/node_modules/typescript`。因此接在已有 setup-node + `pnpm install --frozen-lockfile` 的 `test-frontend` 作业（无额外安装），本仓库 `.husky/pre-commit` 也直接调用；失败即阻断。
- 缺 Node/TypeScript 时门禁按扫描器错误 exit2，**不得静默跳过 Web 或降级 warning**；仅基线 C/决定不写 B 可豁免，file+代码指纹不按行号，相对 `origin/main` 新增 key 默认 exit1，维护者 approved+新条目 review 才放行。
- 门禁脚本自身也受全仓扫描：新增的15个候选均补 why，最终 candidates4,288 / comment_why1,221 / baseline3,067 / violations0。修改 `ci.yml` 必须同步本文件（docs_sync strict）。

## G-065 full-tier 收集事故与 UI 导入守卫（2026-12-20）

- v0.276.0 的 PyQt6 新测试放在 `tests/unit/ui/` 却只在开发机/GUI 环境跑；PR `pull_request` 的 `test-backend` 走 fast 子集未收集它们而绿，合并后 main push/schedule 的 full `test-backend` collection 阶段 `ModuleNotFoundError: PyQt6`，后续 coverage/version/docker/exe 全部 skipped、Release 未生成。
- 纠正：PyQt6 用例折入既有 `tests/gui/test_main_window_core.py` / `test_worker_lifecycle.py` 由 `test-gui-unit` 真执行（不新增 gui 文件，避免排序取模分组变化扰动无关用例）。门禁 `scripts/check_g_065_ui_test_imports.py` 在 lint-fast（PR/push/schedule 全事件）与 `check_all.sh --fast` 扫描 tests/unit/ui，发现 PyQt6 import 前无 `pytest.importorskip("PyQt6", ...)` 即红；不要只凭 PR fast 子集绿就认为 full collection 绿。

## workflow_dispatch full 复验与 schedule 同口径（2026-12-20）

- 手动 dispatch main（run50609570129）复验 schedule 等价的full层时，repo-compliance 因 `github.event.before/base.sha` 在 workflow_dispatch 为空，G-029显式范围0文件失败；该作业本就标注 schedule 不跑（无范围事件），但漏排 workflow_dispatch。修复：`repo-compliance.if` 同时排除 schedule 与 workflow_dispatch；push/PR 合规范围覆盖不变。其他full测试作业按 dispatch 运行；release构建由 version job规则决定，不把dispatch当发布。

## 2026-12-23 · T1 Win OCR 修复 PR 的 CI 经验

- **Pillow 新 advisory**：T1 从 main 开分支，`security-scan` 的 pip-audit 同样命中 `CVE-2026-137940`（Pillow 13.0.0 无修复版本；仅 ImageMath INT32_MIN/-1 路径，项目未使用）。按既有 ignore 模式显式登记理由（与 P5 整合分支一致），待修复版发布后复查/pin；非代码绕过。
- **repo-compliance 过程文件**：证据目录的 `.txt`（树/日志摘要）命中 `*.txt` 过程文件模式，改名 `.md` 后通过；`.log`/`.png` 保留。以后证据树/日志摘要直接用 `.md`。
- **PR 基于 main 的独立 CI**：T1 分支必须自行带该 advisory 例外与文档（main 自身同样会命中）；`docs_sync_check --strict-block` 要求 `.github/workflows/ci.yml` 变更同步本文件。
## 2026-12-23 · P5 整合 PR CI（Pillow 新增 advisory 与 P3 缓存白名单）

- **现象**：叠放分支首次开 PR 后，`security-scan` 的 pip-audit 新披露 `CVE-2026-137940`（Pillow 13.0.0，当下无修复版本），Bandit 另报 P2-A `samr.py` 路径标识 SHA1 `B324`；`repo-compliance` G-063 报 P3 `llm/cache.py::evict_cache` 的缓存 `DELETE` 未登记。
- **处置**：Bandit 用 `usedforsecurity=False` 保留摘要值（路径稳定标识，非安全用途）；`evict_cache` 仅清损坏/非法本地 LLM 缓存（缓存命中必复验，非证据/retention），登记 `retire_ast_whitelist.json`；pip-audit 按既有 ignore 模式显式登记 `CVE-2026-137940` 理由（仅 ImageMath 路径、项目未用；无修复版），待修复版发布后复查/pin；证据 `.txt` 改 `.md`；文档同步 `gates.md`/README/本文件。
- **教训**：叠放分支不发 PR → 门禁不跑；首次开 PR 要把“外部新 advisory”与“P1–P4 既有门禁逃逸”同批清零，不能用 noqa/skip 掩盖。`docs_sync_check --strict-block` 要求 CI 工作流变更同步 `docs/ci-lessons.md`；repo-compliance 拦截 `*.txt` 过程文件。GUI `test-gui-unit (0)` 的 `QStandardItemModel deleted` 为既有 Qt 事件循环 flake（与 P5 文件无交集）；按失败重跑处理，若持续失败再查 Qt 生命周期。
- **教训**：叠放分支不发 PR → 门禁不跑；首次开 PR 要把“外部新 advisory”与“P1–P4 既有门禁逃逸”同批清零，不能用 noqa/skip 掩盖。`docs_sync_check --strict-block` 要求 CI 工作流变更同步 `docs/ci-lessons.md`；repo-compliance 拦截 `*.txt` 过程文件。GUI `test-gui-unit (0)` 的 `QStandardItemModel deleted` 为既有 Qt 事件循环 teardown 竞态（与 P5 文件无交集；连续两次失败后查实：`test_coverage_misc.py::TestPendingQueryGap::test_dialog_creates` 删除 model 后，`SmartDialogInterceptor.eventFilter` 仍收到事件并调 `super().eventFilter`）。最小加固：仅在 eventFilter 捕获包装对象已删除的 `RuntimeError` 返回 False（不隐藏业务异常），本地两用例通过，重跑 CI 验证；测试夹具改动非业务语义。


## 2026-12-30 合并后：发布门禁保持红、证据 .txt 定向例外与本地门禁对齐

- **现象**：`feat/archive-pdf-model` 合并进 main 后，CI 逐层暴露：`test-frontend` 的 G-064（111 个意图注释候选）、`repo-compliance` 的 165 个历史证据 `.txt`（文件名黑名单）、`test-backend` 的嵌套 GUI 测试收集失败与 vulture 未使用 fixture 形参；全部修复后，最新运行 12 项检查成功、`docker`/`exe` 跳过，仅 `version` 失败。
- **发布门禁**：`version` 失败不是功能测试失败——VERSION 0.283.0 仍等于最后 tag，合并提交含 feat 提交，CI 期望发布 bump 0.284.0，但 VERSION/CHANGELOG 未准备；校验失败使 tag/docker/exe/release 均未执行。**不要把“修绿 version”当作普通 CI 修复**：补版本号会打 tag 并触发自动发布。已在 `ci.yml` 将 job 显示名标为 `version (release gate)`；发布暂缓期间保持红，进入发布准备时与 exe 重建复验、指标路径、生产回填记录一起做。决策记录：用户 2026-12-30 复核明确“保持红，不修”。
- **证据 .txt 例外**：用户批准对**既有**证据目录历史 `.txt` 做定向例外，不批量改名；登记于 `.github/scripts/repo_compliance_exceptions.txt`（批准人/日期/范围/理由/165 精确路径）；脚本只认精确路径，新增 `.txt` 仍被拦截；约束：新增过程文件用 `.log` 等合规扩展名、范围不扩面、例外显式留痕；测试锁定 165 条边界。
- **本地门禁对齐**：根因是本地 `check_all.sh` 未调用 G-064 与合规脚本。本次在 `run_guards` 补入两者（同一脚本、同一例外清单），并保留 `--fast --guards --ci` 入口；今后合并前必须本地跑完整门禁。后续变更一律走 PR，不再直推 main。
- **验证口径**：增量（PR/push 实际范围）与全量（`7ed26b18..<treated-tip>`）均需给出结论；全量应显示 165 个历史 `.txt` 由定向例外放行、无未登记 `.txt` 被放行。


## 2026-12-31 阶段二文档入库：合并提交说明命中 G-013（纯文档豁免边界）

- **现象**：PR #275（文档入库 + `.gitignore` 增量）在 PR 阶段所有检查通过；合并进 main（`31172e0e`）后，main push 的 `repo-compliance` 在 G-013（测试联动）失败。日志：commit message 包含 `fix`/`bugfix`/`hotfix`，但未检测到 `tests/` 变更。
- **根因**：G-013 规则 0 扫描推送范围内的提交说明（含合并提交）。本次合并提交正文写有 `docs-drift fix` 一词，而该合并同时包含 `.gitignore`（不属于 `docs/` 或 `*.md` 纯文档豁免）与 `AGENTS.md`；因此不满足“全部改动位于 `docs/` 或 `*.md`”的纯文档豁免。
- **为何 PR 绿、main 红**：PR 检查范围不包含“合并提交”本身；main push 以 `before..sha` 计算范围，合并提交进入范围后才触发。
- **处置**：不改 G-013、不放宽豁免；另开纯 `docs/ci-lessons.md` 的 PR 记录本教训（本文件）。后续对非纯文档改动（含 `.gitignore`、配置、脚本等）的合并，合并提交说明避免使用 `fix`/`bugfix`/`hotfix`/`bug` 等词；纯文档 PR 保持全部改动位于 `docs/` 或 `*.md`。
- **附带校准**：本次入库的 p5 证据 `cli-transcript.md` 已在 main（PR #271 的 `9f54ce31`），本次不重复提交；p2a 的 12-21 草案未入库。


## 2026-12-31 构建链路：pnpm 11 的 esbuild 构建授权固化

- **现象**：阶段三在 `D:\PilotStd-main\web` 执行 `pnpm install --frozen-lockfile`，因 `ERR_PNPM_IGNORED_BUILDS: esbuild@0.28.1` 返回 exit 1；但 `node_modules`、TypeScript、`vue-tsc` 已就绪、本地完整门禁通过——是软失败。Vite 构建依赖 esbuild 的 postinstall，发布准备重建 exe 时会变成硬阻塞。
- **旧策略**：`web/package.json` 的 `pnpm.ignoredBuilds: ["esbuild"]` 来自 2026-06-29 提交 `3aab12a1`（当时为规避依赖构建脚本）。本轮按任务包要求改为显式授权 esbuild 构建，移除该旧键，并在 `web/pnpm-workspace.yaml` 留下仓库事实。
- **实测（pnpm 11.9.0）**：只写 `onlyBuiltDependencies: [esbuild]` **未生效**——pnpm 11.9.0 改写提示 `allowBuilds: esbuild: set this to true or false`，安装仍 exit 1；`package.json` 的 `pnpm` 段也被忽略。`allowBuilds: esbuild: true` 才能让干净重装 → **exit 0**，`pnpm run build`（`vue-tsc -b && vite build`）→ **exit 0**。
- **CI 兼容（pnpm 9）**：CI 使用 pnpm 9；它识别 `web/pnpm-workspace.yaml` 时要求 `packages` 字段，否则 `test-frontend` 的安装报 `ERROR packages field missing or empty`（PR #277 首次 CI 即此失败）。最终文件包含 `packages: ['.']`（pnpm 9 需要）+ `onlyBuiltDependencies: [esbuild]`（pnpm 10+ 声明）+ `allowBuilds: {esbuild: true}`（pnpm 11 实际读取）。实测 pnpm 9.15.9：`install --frozen-lockfile --ignore-scripts`、`install --frozen-lockfile`、`run build` 均 **exit 0**（安装 19.1s / 7.2s，构建 6.04s）；pnpm 11：安装 6.8s、构建 4.73s，均 exit 0。
- **连带 CI 调整**：`web` 成为 workspace 根后，`test-frontend` 的 `Check dead TypeScript exports` 里 `pnpm add -D ts-prune` 报 `ERR_PNPM_ADDING_TO_ROOT`（需 `-w`）；`ts-prune` 早已在 `web/package.json` 的 devDependencies 并由 lockfile 安装，故移除该冗余 `pnpm add`，保留 `pnpm ts-prune --error`。本地 pnpm 9/11 实测 `ts-prune --error` exit 0。
- **契约测试**：`tests/test_pnpm_build_authorization.py` 锁定 `allowBuilds.esbuild is true`、`onlyBuiltDependencies` 含 esbuild、`packages` 含 `.`、无交互占位值、build 脚本仍走 `vite build`、旧 `ignoredBuilds` 已移除。
- **门禁提醒**：这是配置变更（非纯 `docs/`/`*.md`）；本 PR 已配套测试变更满足 G-013；合并说明仍避开 `fix`/`bugfix`/`hotfix`/`bug` 词。


## 2026-12-31 test-backend full tier 挂起与观察阈值

- **现象**：main run `52868520498`（SHA `a0d4289d`，attempt 1，北京时间）中，`test-backend` full tier 从 08:14 起运行，步骤 18 自 08:15 起约 35 分钟无进展，于 08:54 被取消（job `timeout-minutes: 35`）；`test-gui-unit (0)` 08:14 起、30 分钟后（08:44）被取消。当时已跑的其它检查均成功。
- **重跑结果**：未改代码/门禁，用 `rerun-failed-jobs`（attempt 2）：`test-backend` 08:54:33–09:02:56 成功（约 8m23s）；`test-gui-unit (0)` 08:54:30–09:10:28 成功（约 16m）；`test-gui-coverage` 09:03:15–09:11:11 成功（约 8m）；`version (release gate)` 09:11 预期失败（发布暂缓，无 tag）。上一轮 main（`31172e0e`）同套 `test-backend` 14 分钟成功。
- **判定**：重跑即过、且本次改动仅为 `docs/ci-lessons.md` → 非代码问题；但“full tier 会周期性挂起”是 flake 信号，且位于 release gate 关键路径。
- **观察阈值**：同一 SHA 或最近 5 次 main run 内，`test-backend` / `test-gui-unit` 再现超时 **≥ 2 次**，单独立项排查（优先怀疑外部资源等待、网络请求、无超时的子进程）；本包不改超时配置、不放宽门禁、不给 flake 打补丁。
- **本 run 结论**：attempt 2 功能检查全绿，`version (release gate)` 预期红；无 tag、无发布。


## 2026-12-31 阶段四：D:\PilotStd-tmp 的回收责任与 10GB 告警线

- **背景**：阶段三把用户级 TEMP/TMP 从 `C:\Temp` 迁到 `D:\PilotStd-tmp`。`C:\Temp` 受 Storage Sense / 磁盘清理周期管辖（阶段三已见 `wt-b05-*` 备份被抹成空壳），`D:\PilotStd-tmp` **不受系统自动清理管辖**，因此必须有显式回收责任人，否则会长期无声膨胀。
- **范围**：`D:\PilotStd-tmp` 是**用户级 TEMP**，WinGet、其它应用与系统日志也会写入（2026-12-31 清点时已有 `WinGet/`、`cv_debug.log`、`DESKTOP-*.log`、`NotifyIconGeneratedAumid_*.png` 等非 PilotStd 条目）。本机制**只清 PilotStd 测试/构建产生的顶层临时目录**：名称匹配 `^(pilotstd[_-]|pytest-of-)` 且 `LastWriteTime` 早于 7 天。其它应用的临时文件不在本命令范围，不得整目录删除 `D:\PilotStd-tmp`。
- **回收命令（手动、可复现，先预览再执行）**：

```powershell
$root = 'D:\PilotStd-tmp'; $cutoff = (Get-Date).AddDays(-7)
Get-ChildItem -LiteralPath $root -Force |
  Where-Object { $_.Name -match '^(pilotstd[_-]|pytest-of-)' -and $_.LastWriteTime -lt $cutoff } |
  Remove-Item -Recurse -Force -WhatIf
```

  先带 `-WhatIf` 预览命中清单；确认后去掉 `-WhatIf` 执行（只会删除符合前缀与 7 天条件的顶层目录）。

- **体积告警线 10GB**：

```powershell
$root = 'D:\PilotStd-tmp'
$bytes = (Get-ChildItem -LiteralPath $root -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum
if (-not $bytes) { $bytes = 0 }
if ($bytes -ge 10GB) { Write-Warning ("PilotStd-tmp = {0:N2} GB (>= 10 GB): recycle now (older than 7 days), then re-check" -f ($bytes / 1GB)) } else { "PilotStd-tmp = {0:N2} GB (< 10 GB)" -f ($bytes / 1GB) }
```

  体积按整个 `D:\PilotStd-tmp` 递归统计（包含其它应用临时文件）。**≥10GB 先按上面的回收命令清理一次再继续**；回收后仍 ≥10GB，则检查是否有活跃运行占用或其它应用文件并记录，不要扩大删除范围。
- **触发与责任**：本机制由人工/每批任务收尾或每周执行一次回收命令（本 PR 不加计划任务、不改系统清理设置、不改测试/构建脚本，避免与并行任务争用）；10GB 告警线写入 `AGENTS.md`「临时目录」条，下次会话启动即加载。
- **现状（2026-12-31）**：`D:\PilotStd-tmp` 顶层 5 项、约 0.13MB，均为非 PilotStd 条目（WinGet/日志/PNG），属正常 TEMP 使用，不在本命令范围。


## 2026-12-31 阶段四补充 B：TEMP 清理前缀的已知边界与 pytest-of- 归属

- **命令回顾**：阶段四的回收命令只匹配 `D:\PilotStd-tmp` 顶层名称 `^(pilotstd[_-]|pytest-of-)` 且 `LastWriteTime` 早于 7 天的目录。
- **已知边界（宁可漏删、不可误删）**：
  - 不在匹配范围：`u`、`v` 等短名目录（阶段三清点中 pytest 系有 16 个 u/v 短名目录），以及以点号（如 `.xxx`）或其它短名开头的目录。
  - 这是**有意取舍**：`D:\PilotStd-tmp` 是用户级 TEMP，含其它应用文件，扩大通配有误删风险。若后续观察到体积持续增长，再按实际清单回补匹配规则（先登记、再执行）。
  - 若回收命令输出“没有命中”但 `D:\PilotStd-tmp` 体积仍增长，先检查是否上述未匹配目录或其它应用文件，不要误判为命令失效。
- **`pytest-of-` 前缀归属**：`pytest-of-<用户名>` 是 pytest 通用临时目录前缀，**不是 PilotStd 专属**，可能包含其它项目的测试临时文件。本轮不把命令限定为当前用户名（避免多用户名/跨环境时漏删）；该前缀的删除依赖 **7 天阈值 + `-WhatIf` 人工确认**，并非“只删 PilotStd 自身”。执行前必须看 `-WhatIf` 命中清单确认。
- **告警挂载（阶段四补充 C）**：`scripts/check_all.sh` 收尾会以只读方式递归统计 `D:\PilotStd-tmp` 并打印当前 GB 值；≥10GB 输出 `WARNING` 提示先按本文档阶段四回收命令人工回收。挂载段只统计/打印，不执行任何删除；回收动作仍由人工触发。


## 2026-12-31 阶段四补充 D：tag 锚点约定（自动删头分支之后）

- **背景**：阶段四已开启仓库级 `delete_branch_on_merge`（Automatically delete head branches）。今后任何 PR 合入 main 后，其源分支都会被自动删除；若把 `release/*`、`hotfix/*` 等版本分支经 PR 合回 main，源分支会随之消失，分支锚点不复存在。
- **约定（写死）**：**版本锚点一律以 tag 承载，不依赖分支存续**。需要长期追溯的版本点，**必须先打 tag**（按既有发布流程；发布暂缓期间不新打 tag）。
- **长期保留分支的正确收尾**：
  1. 确需长期保留的分支，**不要用 PR 合并方式收尾**（避免被自动删头分支删除）；或在合并前**先建 tag** 固定锚点。
  2. 已合并的 release/hotfix 锚点若仍需追溯，以既有 tag 与 Release 页为准；分支只是历史辅助，不应作为唯一锚点。
- **本轮保留的历史锚点**：阶段四保留的 `release/*` 6 条与 `hotfix/*` 2 条属历史锚点（当时未删除）；其追溯价值现由**既有 tag 与 Release（最新 v0.283.0）**兜底。本轮不改动这些分支、不新增 tag。
- **关联记录**：阶段四 `remote-cleanup-summary-20261231.md`、`remote-branch-keep-20261231.txt`；`delete_branch_on_merge=true` 已确认生效。


## 2027-01-02 GOV-14：fast/full 分层复核——把 GOV-06/REL-01 新测试前移到 PR fast

- **背景（真实失败）**：GOV-06 的两个测试文件（`tests/test_api_archive_pdf_backfill.py`、`tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py`）在 PR #299 的 fast 层为绿，合并后的 main full 才因 CI 全局 `STANDARD_ROOT` 暴露隔离缺口（见本文件 2027-01-01 条）；`tests/test_release_record.py` 同样只在 full 运行。GOV-14 登记为分层复核项。
- **测量（2027-01-02 本地，单文件串行，pytest 累计）**：API 回填 22.5s、控制单测 8.1s、CLI 回填 6.4s、发布记录 1.6s，合计 **38.6s**；`--check` 显示 fast 309→313 文件、锚点 22→26（仍在 `FAST_MAX_FILES=320` 内）。
- **决定**：新增 `release-archive-ops` 分组（4 个 exact 选择器），把 4 个文件纳入 PR fast 并写入 `REQUIRED_FAST_FILES`；不要求每个 PR 打 `ci:full` 标签。理由：GOV-06/REL-01 的运维面已在 main full 暴露过两次环境隔离缺口，38.6s 的累计增量相对预算口径最小；分层仍保留 full（main push / 每日定时 / `ci:full`）。
- **未调整**：`FAST_BUDGET_SECONDS=360` 与 `FAST_MAX_FILES=320` 不改；fast 全层实测仍以 CI step summary 为准。
- **本地 fast 全层复测（Windows、`-n 4`、313 文件）**：墙钟 491.1s，junit 累计 488.3s；**3954 passed / 4 failed / 6 skipped**。4 failed 为既有 fast 文件在本地 Windows 的 subprocess stdout 编码问题（`test_check_g_065_ui_test_imports.py` 3、`test_check_site_capabilities.py` 1），在干净 main `f0acd16e` 单独复跑同样 4 failed，与本次加入的 4 个文件无关（CI Linux 历次通过）。本地累计读数高于 360s 观测预算这一点在改动前已存在；是否超预算以 CI step summary 为准。
- **后续复核触发**：若 CI fast 预算连续超出、或 fast 再漏掉关键回归，按分组 `rationale` 重新测时，选择裁剪昂贵套件或要求改动面打 `ci:full`；锚点移除必须显式改清单。
