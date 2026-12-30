# P1-04 · `Windows fatal exception: code 0x8001010d` 对照复现报告

- 日期：2026-12-29；工作树 `D:\PilotStd-wt\archive-pdf-model`（分支 `feat/archive-pdf-model`）；证据 `fatal-exception-evidence.json` / `log-excerpt.txt`
- 结论：**触发条件已隔离——仅在 CUA 读取 Qt 窗口的 UI Automation 可访问性树时出现；启动/空闲/仅窗口枚举不出现。** 应用继续运行、UIA 树成功返回、两轮退出码 0；未观察到业务/DB/打开 PDF 影响。归类为 CUA/UIA 与 Qt COM 交互的环境噪声，已完成复现、影响评估与处置；不修改产品功能代码。

## 1. 实验

| 轮次 | 启动后无 CUA 空闲 | 仅 getApp/getWindows | getAccessibilityTree 后 | 退出码 |
|---|---:|---:|---:|---:|
| 首轮（`win-fatal-no-cua.log`） | 18s，0 条 | 未单独测试 | 1 条 | 0 |
| 第二轮（`win-fatal-isolate.log`） | 16s，0 条 | 0 条 | 1 条 | 0 |

- 第二轮严格顺序：启动完成/worker 启动 → 16s 空闲（0）→ listApps+getApp+getWindows（0）→ getAccessibilityTree（1，20:22:54）→ 正常关闭（退出码 0）。
- 首轮 18s 空闲（0）→ CUA 取树后 1 条（20:21:42）；与两轮此前 CUA 操作日志出现时机一致。

## 2. 根因边界

- `0x8001010d` = `RPC_E_CANTCALLOUT_ININPUTSYNCCALL`（输入同步调用期间不允许出站 COM 调用）；公开资料指向 Qt 可访问性/UI Automation 与 COM 的交互（见证据 JSON references）。
- 触发点只在 UIA 树读取，不在应用启动、B worker、空闲、窗口枚举；与本地命中/打开 PDF 代码路径无直接关系；栈为 faulthandler 打印的全线程快照，应用未退出。
- 这是验证工具/环境与 Qt-UIA COM 交互的噪声，不是本次功能引入的缺陷；未对 Qt/PyQt/COM 层做源码级修改。

## 3. 影响与处置

- 影响：日志出现 faulthandler 栈；应用继续运行、功能/数据检查通过、退出码 0；UIA 树仍可读取。屏幕阅读器等 UIA 客户端可能触发同类输出，需在 P2-03 无障碍验证中关注。
- 处置：按环境/工具交互噪声接受并记录（非“既有噪声”带过）；若后续要求完全消除该栈，另立 PyQt6/COM warm-up 或升级专项评估；不在本轮修改 Qt/COM。
- 限制：未测试真实屏幕阅读器/其他 UIA 客户端；未做底层 COM 源码级定位。
