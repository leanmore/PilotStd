# Win v0.275.13→v0.275.15 阶段 C 收口：B1d 最小修与真机复验

> 日期：2026-12-19
> **结论：B1d ✅，本批收口。** 原阶段 C 24/25 的 24 个通过项不重测；本次只复验 B1d、B1a/b/c
> 设置弹窗与启动冒烟，另登记 OBS-01/02/03（只登记，不修）。

## 1. 修复范围（只改 B1d + 测试）

- **PR #249（v0.275.14）**：`55ee8375` fix + `06c8e74f` tiny-screen test compatibility + `37592966` bump。
  - `PersistenceFlowEngine.clamp_window_geometry_to_frame(frame, geometry, available)`：保留外框相对
    client 的左/上/右/下边距，按外框尺寸/位置 clamp 到可用区，再换算回 `setGeometry` 的 client。
  - `PersistenceHandler.restore_window_geometry` 与 `_persistence_ops` fallback 在初设后用
    window-owned 0ms `QTimer` 在 show 后取真实 `frameGeometry()`，调 `clamp_window_to_available_frame`。
  - 可用区小于默认最小尺寸时先按目标 client 降低 `minimumSize`（CI 小屏同步修正
    `test_main_window_minimum_size`：大屏仍≥1000×550，小屏允许按 B1d 降 min 且 frame 不出屏）。
  - 单测全部改为断言 `frameGeometry()`；新增 `_core`/fallback/800×500 小屏/注入
    `{x:3000,y:-500,width:1300,height:900}` 新 MainWindow 重启。首轮先红 **4 failed** → 修后 **4 passed**；
    相关 persistence/settings/window/coverage 套件 **152 passed**。
- **v0.275.14 真机复验未关闭**：B1a/b/c 设置弹窗与启动冒烟通过；B1d 注入后 CUA 外框
  `x294,y0,width1627,height1022`：Qt `frameGeometry()` 已在 `availableGeometry()` 内，但 Win32/CUA
  可枚举外框包含 DWM 隐藏边，比 Qt frameGeometry 再外扩约 1–2 物理px → right=294+1627=1921>1920、
  bottom=1022>1020，仍差 1–2px。**v0.275.14 批次不关闭**，证据 `v027514-b1d-result-FAIL-residual.json`
  与 `v027514-B1d-restore-still-residual-1627x1022.png`。
- **PR #250（v0.275.15）**：`7aec049f` fix + `7a6d4603` bump。
  - `clamp_window_to_available_frame` 对 `availableGeometry` 先 `adjusted(2,2,-2,-2)`
    (`_FRAME_SAFETY_INSET=2` 逻辑px) 作为安全区，覆盖 DWM 隐藏边；余下算法不变。只改
    `_persistence.py` 一处实现 + `test_stageb_pr2_regressions.py` 断言收紧。
  - 测试先红：把 frame 断言收紧为 `avail.adjusted(1,1,-1,-1).contains(frame)`（4 条）→ 未加余量
    **4 failed**；加 2px 后 **4 passed**，连同 `test_main_window_minimum_size` 共 **10 passed**。
  - bump v0.275.14→v0.275.15（apply/check/docs drift PASS）；ui.md/CHANGELOG 已同步。

## 2. 发布

| 版本 | Release | 资产 | 大小 | digest | 结果 |
|---|---|---|---|---|---|
| v0.275.14 | id 488957114，公开可见非 draft | `PilotStd-v0.275.14-win64.zip` | 217,263,168 | `sha256:c0c82844ad13eb8fa798935c020ba46759afc93fd548ed1efbfa16aa2d965473` | 真机 B1d 仍残差 → 不关闭 |
| **v0.275.15** | **id 489008337，公开可见非 draft** | `PilotStd-v0.275.15-win64.zip` | 217,263,446 | `sha256:b4e69b6cb7c1bdc29f9a578135c737d33db7ccd405e5e4f021af958dd2a237b3` | **真机全 ✅ → 收口** |

v0.275.15 zip 解压 exe 218,040,922 字节，SHA-256
`b68f058469c8cda0a8e3bf722d682990adef57dfa31cff9762893b1a3b0d9aac`；`--selfcheck --report` exit 0、
version 0.275.15、`ok=true`、`frozen=true`、15/15、builder_modules=14。

## 3. 最终真机复验（v0.275.15，沿用 Stage C 隔离根/已批准 exe 路径原地替换）

隔离根继续 `C:\Temp\PilotStd-win-stageC-20261219`；旧 v0.275.13→v0.275.14→v0.275.15 原位替换同一个
已批准路径（备份旧 exe 在 `%TEMP%`），保留 `config/data/logs/标准库`。未动其他根/生产。

| 项 | 步骤 | 期望 | 实测 | 结论 | 证据 |
|---|---|---|---|---|---|
| 启动冒烟 | 换 v0.275.15 exe（保留 English 配置）启动；看首屏 | 能启动；标题/菜单/工具栏/状态保持已存 English；窗口在屏内 | 首屏标题 `PilotStd — Standards File Manager`，menus File/Tools/Settings/Help，工具栏 10 个（含 Aggregate Search/Pause/Cancel）均英文；status Ready、Online；CUA bounds `x292 y2 w1627 h1017`（right1919≤1920、bottom1019≤1020） | ✅ | `v027515-startup-smoke-bounds-fixed.png`、`00-preconditions-and-startup.json` |
| **B1d** | 关闭 app → 隔离根 `appearance` 段 `window_geometry` 注入 `{x:3000,y:-500,width:1300,height:900}` → 启动 v0.275.15 → CUA `getWindows()` 读实际外框 | frame 完全在 available：x≥0,y≥0,right≤1920,bottom≤1020 | 重启后 CUA 外框 `{x:292,y:2,width:1627,height:1017}`：x≥0、y≥0、right=292+1627=1919≤1920、bottom=2+1017=1019≤1020。顶部标题栏可见，无越界/裁切 | **✅ 关闭** | `v027515-b1d-final-verification.json`（`pass:true`）、`v027515-B1d-final-injected-bounds-pass.png` |
| B1a | v0.275.15 English → Preferences；8 页逐页点；看外框/OK/Cancel | 同为 752×564 外框在可用区；8 页可点；OK/Cancel 可见 | Settings 外框 `x717 y216 w752 h564`（right1468、bottom779 在1920×1020内；因父窗居中而位置不同）；8 页 selected=true；buttons OK/Cancel | ✅ | `v027515-B1a-en-settings-8pages.png`、`v027515-b1d-final-verification.json:settings_reverify` |
| B1b | v0.275.15 依次 en→zh_CN→zh_TW；每语打开设置 8 页逐页点，按钮；再回 English | 三语设置弹窗仍好，无回归 | zh_CN `设置 x717 y216 752×564` 8 页 selected true，确定/取消；zh_TW `設定` 同 bounds 8 页，確定/取消；回 English 后主窗标题/工具栏/Online 恢复英文 | ✅ | `v027515-B1b-zhCN-settings-8pages.png`、`v027515-B1b-zhTW-settings-8pages.png`、`v027515-after-settings-restored-English.png` |
| B1c | 沿用已通过的等价小可用区回归（800×500/1024×768 fake）与 v0.275.15 新收紧 frame 断言 | 小可用区仍不越界、min 可降 | v0.275.15 源码 4 条 frame 断言（含 tiny 800×500）passed；连同 `test_main_window_minimum_size` 共 10 passed | ✅*等效单测 | `v027515-regression-and-release.json` |

**本次未重测**：其余 24 项按用户授权不重跑；右键/托盘人工验证、托盘气泡未验证不重复；GUI-04 与公告关系
冻结不重开。**B1d 复验 ✅ → SET-01 关闭 → 阶段 C 本批收口（原 24 ✅ + B1d ✅）。**

## 4. OBS 登记（本批不修，待排/待定性）

| 编号 | 观察 | 证据/状态 |
|---|---|---|
| **OBS-01** | English 默认 1252 物理宽工具栏：`Check Announcements` 较长使 `Aggregate Search`/`Pause`/`Cancel` 进入 `>>` 溢出；最大化后均为英文可见；不是语言残留 | Stage C `B2-live-zhCN-to-en-main.png`/`B2-en-maximized-all-toolbar-labels-English.webp`；**仅登记，本批不修** |
| **OBS-02** | 导入下载/自动重试期间状态栏短暂或持续显示“下载中...” | Stage C `A3-after-import-only-GB2894-downloaded.png`、`A4-after-allfail...`；**仅登记，本批不改、待定性** |
| **OBS-03** | NORM-01 点“是”后 QueryWorker 与规范化预览并发完成；是否该等查询完成待定性 | Stage C `C2-after-yes-normalize-result.png`、`C2-after-yes-query-completion.png`、`C2-NORM-runtime-log-excerpt.out`；**仅登记，本批不改** |

## 5. 最终 D 收口

- **阶段 C（v0.275.13 清单，最终在 v0.275.15 完成 B1d 复验）**：25 叶子项 = **25 ✅**（其中 24 项继承
  v0.275.13 实测/允许等效，B1d 经 v0.275.14 失败→v0.275.15 真机通过）。**本批关闭。**
- 版本最终为 **v0.275.15**（v0.275.14 未收口）；两版 Release 均公开可见，最终收口依据 v0.275.15。
- 证据：[最终验证 JSON](evidence/2026-12-19-win-stagec-027515/v027515-b1d-final-verification.json)、
  [回归/发布汇总 JSON](evidence/2026-12-19-win-stagec-027515/v027515-regression-and-release.json)、
  `evidence/2026-12-19-win-stagec-027515/`（含 v0.275.14 残差失败证据）。
- 文档：本页 + 原 Stage C 审计页加收口提示 + 待处理汇总 §0 + `ISSUE_LEDGER.md` v0.275.15 与 OBS 行 +
  `docs/governance/README.md`。无新增产品行为变化超出 B1d。
