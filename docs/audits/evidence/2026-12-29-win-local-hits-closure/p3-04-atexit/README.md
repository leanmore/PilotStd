# P3-04 · atexit `LogHandler` `RuntimeError` 修复报告

- 日期：2026-12-29；修复文件 `pilotstd/ui/main_window/parts/_run_main.py`；证据 `atexit-fix-result.json` / `log-excerpt.txt`
- 结论：**已修复并在真实退出路径验证**——修复前退出日志出现 `atexit` LogHandler `RuntimeError`；修复后同一关闭路径 0 条该错误，退出码 0。

## 1. 根因

- 原 `_run_main.py` 在 `aboutToQuit` 中关闭并移除 root logger 上的 `LogHandler`，但 `logging.Handler` 仍保留在 `logging._handlerList` 弱引用表中；Qt 析构后，进程退出时 `logging.shutdown()` 再次遍历该表，访问已析构的 QObject 触发 `RuntimeError: wrapped C/C++ object of type LogHandler has been deleted`。
- 直接执行 `logging.shutdown()` 于 aboutToQuit 仍不足，因为 `shutdown()` 不清空 `_handlerList`，atexit 会二次遍历。

## 2. 修复

- `_close_log_handlers` 在 aboutToQuit：先关闭 root 上的 LogHandler；执行 `logging.shutdown()`（Qt 仍存活时 flush/close 其余 handler）；随后从 `logging._handlerList` 移除已关闭的 LogHandler 弱引用，避免 atexit 二次访问。只影响退出清理顺序，不改业务日志内容。

## 3. 验证

| 项 | 修复前（`win-agg-run2.log`） | 修复后（`win-atexit-fix2.log`） |
|---|---:|---:|
| `LogHandler has been deleted` / atexit 异常 | 存在 | **0** |
| 应用退出码 | 0 | **0** |
| CUA UIA 触发的 0x8001010d | 1 | 1（另见 P1-04） |

- 辅助测试：`tests/gui/test_run_main.py` 在 Python 回归中通过（322 passed 集合内）。
- 限制：修复验证为源运行临时实例；打包 exe 退出将在 P1-01 重做中复测；CUA UIA 触发的 0x8001010d 仍存在，属 P1-04。
