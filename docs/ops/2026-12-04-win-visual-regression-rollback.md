# Win 视觉回归验收与回滚（v0.263.0：主题/QSS 令牌收口 + A4 系统级显示）

> 影响面：`web/src/config/themes.ts`、`web/src/styles/design-tokens.css`、`web/src/style.css`（字体别名）、
> `scripts/gen_win_tokens.py`、`pilotstd/ui/tokens_generated.py`、`pilotstd/ui/themes.py`、
> `pilotstd/ui/theme_tokens.py`、约 20 处控件内联样式、`pilotstd/ui/__init__.py`（惰性导出）、
> `pilotstd/core/selfcheck.py`、`desktop/PilotStd.spec` + `desktop/PilotStd.manifest`、
> `scripts/check_win_visual_literals.py`（G-058）。
> 关联：`docs/architecture/modules/ui.md` §Win 视觉令牌收口、`docs/onboarding/08-known-boundaries.md`
> §Win 端系统级显示边界、`docs/governance/gates.md` G-058 / v2.73、`docs/onboarding/27-implementation-log.md`。
>
> 一句话：视觉配色从「Win 手写第二色源」改为「Web 单一真源 → 生成器 → Win 产物」。
> **有意接受的视觉变化**只在 5 处主题漂移项与 4 个内联语义色（见 §三），其余应逐像素一致。

## 一、自动化验证（提交前/发版前必跑）

```bash
# 1) 生成链一致（Web 改色后忘了重新生成 → 红）
python scripts/gen_win_tokens.py --check

# 2) G-058：pilotstd/ui + main.py 不允许 hex/rgba 字面量
python scripts/check_win_visual_literals.py

# 3) 主题/QSS/对比度/回滚/生成幂等
QT_QPA_PLATFORM=offscreen python -m pytest tests/gui/test_themes.py tests/gui/test_theme_follow.py \
  tests/gui/test_network_banner.py tests/gui/test_query_flow_engine.py \
  tests/test_win_tokens_sync.py tests/test_win_theme_contrast.py \
  tests/test_check_win_visual_literals.py tests/test_selfcheck.py -q

# 4) Web 侧四件套（Web 令牌有改动时）
cd web && pnpm run type-check && pnpm run lint && pnpm run test && pnpm run build

# 5) 全量门禁
bash scripts/check_all.sh --fast --guards --local
```

打包产物级（`exe` 作业会自动跑；本地复现）：

```powershell
python -m PyInstaller desktop/PilotStd.spec --noconfirm --clean
python scripts/verify_win_bundle.py dist/PilotStd.exe --expect-builders 14
Start-Process -FilePath "dist\PilotStd.exe" -ArgumentList "--selfcheck","--report","dist\selfcheck.json" -Wait
# 报告里应有 theme:qss-keys / theme:qss-render / theme:dark-names / manifest:dpi 四项且 ok=true
```

## 二、手工验收清单（每版发布前，逐项勾选）

> 截图出仓（放 `%TEMP%` 或本地，不进 git）；对照基线为 v0.262.0（可用 §四 回滚开关切换后同屏对比）。
> 三类"有意变化"先看 §三，其余任何差异都按回归处理。

| # | 场景 | 操作 | 期望 |
|---|---|---|---|
| 1 | 启动首屏（经典白） | 冷启动 exe | 无闪白/闪黑；主窗口、菜单栏、工具栏、状态栏底色一致；`logs/crash_log.txt` 不存在 |
| 2 | 四主题切换 | 设置 → 外观 → 依次切 经典白/暗夜黑/护眼绿/科技蓝 | 菜单/工具栏/原生控件（非 `Base*`）随全局 QSS 变；按钮/输入/表格/弹窗（`Base*`）同步变；标题栏在暗色主题下变深色 |
| 3 | 表格状态色（四主题） | 查询后看图 4 列「生效状态」 | 现行=绿、即将实施=蓝、废止族=红、待确认=暗橙；暗色主题下为浅色变体，**均清晰可读**（不出现红底红字/浅色刺眼） |
| 4 | 网络三态横幅 | 断网（offline）/ 单站点失败（degraded） | offline=红条、degraded=琥珀条；文字与底色对比清晰；「重试」按钮可见可点；切主题后重新触发一次确认颜色跟随 |
| 5 | 设置页提示与暂停徽标 | 打开偏好设置 → 存储/通知 Tab；点「暂停通知」 | 说明文字为次要灰；暂停徽标为琥珀底深橙字；切暗色主题后重开设置页确认跟随（不残留浅色） |
| 6 | 待确认对话框 | 查询后打开待确认二次查询 | 冷却时间文字为次要灰；「本地缓存」提示为成功绿；9pt 字号无截断 |
| 7 | 设置页导航边框 | 偏好设置左侧导航 | 分割线与当前主题边框色一致（暗色主题下不是浅灰白线） |
| 8 | 日志区等宽字体 | 主窗口右侧日志面板；输入任意中文/英文 | 等宽字体生效；中文不回退成方框/宋体；字号与旧版一致（9pt） |
| 9 | 进度条错误态 | 触发自动运行失败 | 进度条 chunk 变红（语义 danger），文字提示「自动运行失败」 |
| 10 | **DPI 125%** | 显示设置 → 缩放 125% → 重启 exe | 界面不模糊、控件不被裁切；表格行高/按钮高度随缩放正常；无重叠文字 |
| 11 | **DPI 150%** | 缩放 150% → 重启 exe | 同上；设置页/待确认对话框等最小尺寸窗口不出现横向滚动条破版 |
| 12 | **混合 DPI 多显示器** | 主屏 150% + 副屏 100%，把窗口拖到另一屏 | 拖动后重绘清晰（PerMonitorV2 生效，不再是位图拉伸糊）；Qt 日志无 `QWindowsWindow::setGeometry` 类告警 |
| 13 | **Windows 深色模式** | 系统设置 → 个性化 → 颜色 = 深色，应用主题=经典白 | 标题栏跟随应用主题（DWM 钩子）；非暗色主题不应被系统强制成深色标题栏 |
| 14 | **Windows 高对比度** | 系统设置 → 辅助功能 → 对比度主题（如「夜间」） | **已知边界**：应用 QSS 覆盖系统高对比度配色，界面仍按所选应用主题显示；只要求可读、不崩、不出现纯透明控件；验收结论记录为「边界确认」而非缺陷 |
| 15 | 最小化到托盘/恢复 | 最小化 → 托盘恢复；切换主题后再恢复 | 无黑边/白边残留；窗口图标正常 |

## 三、本批有意接受的视觉变化（不算回归）

| 项 | 旧值（v0.262.0） | 新值（v0.263.0，Web 令牌） | 原因 |
|---|---|---|---|
| 经典白 `primary` | `#6366f1` | `#5c5ef2` | 与 Web 漂移，收敛到 Web |
| 暗夜黑 `primary` | `#6366f1` | `#818cf8` | 同上 |
| 护眼绿 `text` / `primary` 系 | `#166534` 等 | `#14532d` / `#15803d` 系 | 同上 |
| 科技蓝 `border` | `#1e293b` | `#334155` | 同上 |
| 状态色（表格） | `#008000/#0000ff/#ff0000/#808000` | Web `successText/infoText/dangerText/warnText` | 语义色文字/填充分离，四主题自适应 |
| 网络横幅 | 写死琥珀/红（不随主题） | `warningBg/warning/warnText`、`dangerBg/danger/dangerText` | 随主题 + 与 Web 同源 |
| 字体族 | `'JetBrains Mono', Consolas, "Microsoft YaHei", monospace` | 同名生成令牌（并入 Cascadia Mono、ui-monospace 兜底） | 跨端单一来源（Web 首选项不变） |

> 其余（`bg/surface/text*/border*/gridline/hoverBg/logBg/disabled*/primary_text`）
> 在四主题下逐键与旧 QSS 一致 ⇒ 应视觉零变化；若发现差异先查 `QSS_COLOR_SCHEMES` 映射表。

## 四、回滚方式（按代价从低到高）

### A. 配色回滚（不改代码，保留一版）

```powershell
# 临时以 v0.262.0 手写配色运行（QSS 全局配色回到旧值；控件级 Base* 仍用新令牌）
$env:PILOTSTD_LEGACY_QSS = "1"
Start-Process "dist\PilotStd.exe"
# 验收/对比完关闭：Remove-Item Env:PILOTSTD_LEGACY_QSS
```

- 快照：`pilotstd/ui/legacy_qss_colors.json`（4 主题 × 20 键，打包进 `pilotstd/ui/`）；
- **受控校验（2026-12-07 起）**：`python scripts/gen_win_tokens.py --check` 会校验快照的
  主题/键空间/`_meta.version=0.262.0`/回滚开关名/色值形态，并比对 `schemes` 规范化 sha256 与
  脚本内固定指纹（`LEGACY_SNAPSHOT_SCHEMES_SHA256`）；快照若被改而指纹未同步、或快照等于生成配色，
  都会判红 ⇒ 回滚路径是**受控变更**，不是第二份色值真相。需要更新快照时必须显式改指纹并附原因。
- 限制：只回滚**全局 QSS** 配色；`Base*` 控件与内联语义色仍走新令牌（它们本就是与 Web 对齐的目标）；
  `QSS_DIMS`（布局尺寸）也走生成令牌，回滚开关不影响布局尺寸（2026-12-07 #8）。

### B. 代码回滚（整批撤销）

```bash
git revert <v0.263.0 合并提交>     # 或按文件 revert：themes.py / tokens_generated.py / 内联样式 / spec/manifest
python scripts/gen_win_tokens.py --check   # 撤销 Web 源改动后必须重新生成
```

注意：回滚 `themes.ts`/`design-tokens.css` 后要同步回滚 `pilotstd/ui/tokens_generated.py`
（否则 `--check` 红）；G-058 门禁若保留，需同时回滚对应脚本/check_all 接线，否则旧写死色值会让门禁红。

### C. 打包回滚（仅系统级显示异常时）

- 删 `EXE(manifest=...)` 会退回 PyInstaller 默认 manifest（per-system DPI 近似）；
  **不建议**作为常规回滚——PerMonitorV2 是本批 A4 的目标，回滚只在"manifest 导致无法启动"时应急，
  且必须同批回滚 `--selfcheck` 的 `manifest:dpi` 检查与 `tests/test_selfcheck.py` 断言。
- 单文件 exe 的发布形态（v0.260.0 起 onefile + zip）本批未改，回滚 `spec` 时不要碰发布形态段。

## 五、失败判定与升级

- 自动化红：先看 `gen_win_tokens.py --check` 输出（Web 源与产物不一致）与 G-058 命中行（谁又写了 hex）；
- 视觉回归：用 §四-A 同屏对比定位是「生成配色问题」还是「内联语义色问题」；
  前者改 Web `themes.ts` 后重生成，后者改映射表/令牌名（禁止在控件里补写死色值绕过）；
- 高对比度/混合 DPI 类问题按 §二 第 12~14 项记为边界确认或新开缺陷，不在本批扩围。
