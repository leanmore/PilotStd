# WG 批3实施记录（WG-11→WG-10→WG-09，v0.280.0）

用户批准N0及三点取舍后同一lane顺序实施；一个PR/一版v0.280.0；schema保持v94无迁移。

- WG-11：`pilotstd/announce/local_stats.py` overview/reconcile；facade委托；`announcement_stats_panel.py`并入公告管理第三tab，四卡、来源/有效解析状态、checked/unchecked无声明覆盖与差异表，只读无缓存。后端3 passed + 真Dialog1 passed。
- WG-10：`pilotstd/download/local_queue_view.py` summary/list只读投影；坏负载保留计bad_payload、success/skipped分开、可重试用failure_queue口径、全量摘要独立于筛选；`download_queue_dialog.py`独立只读（无取消/重试/删除写按钮），opener `_local_pages_ops.py`。后端2+真Dialog1 passed。
- WG-09：四桶映射移到`manager/standard_stats.py`供WG-07 Dialog与仪表盘共用（旧回归1 passed）；`manager/dashboard_snapshot.py`聚合WG-11/10/07/06与收藏；`home_dashboard_dialog.py`五卡区/快捷入口/打开及手动刷新/读取异常显示—与错误不显示0；不替启动页/不拖拽。后端2+真Dialog1 passed。
- 组合后端7+GUI3+旧WG07映射1=11 passed；G-012密度/G-064意图注释0违规；ruff/mypy changed files；i18n新增三语；precommit通过；版本0.280.0。

**已收口**：PR #268 CI绿→合并main421e8187→main push CI run50625750651 completed/success（15/15）→Release v0.280.0公开→新exe隔离冒烟PASS（见 `2026-12-20-wg-batch3-exe-acceptance.md` 与证据目录），WG-09..11销项。
