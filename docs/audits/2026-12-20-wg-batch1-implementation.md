# WG-01..04 批1实施记录（2026-12-20，v0.277.0）

基线 main `73057766`；用户四项决策批准后实施，未动 WG-05..11。本页记录实现与验证证据；最终真机/CI补齐后由发布记录引用。

## 变更
- WG-01：`pilotstd/announce/local_management.py` + facade 委托；头表分页/来源/有效状态/仅收藏，本机数据永不因Web开关变源；工具菜单三语管理面。
- WG-02：`pilotstd/announce/attachment_parse.py` 抽取共享附件解析内核；Docker `_announce_detail_parse.py` 薄包装保留旧签名/logger/导出回调；`local_tasks.py` Win解析/reparse任务体；`ui/runtime/announcement_management_worker.py` QThread+公告单飞租约；失败保留旧记录。
- WG-03：schema v93 `win_announcement_favorites` 标准号主键、last_record_id仅快照非外键、无user_id；`downgrade_v93`仅删新表；收藏/空号拒绝/幂等/重解析后仍保留。
- WG-04：失败表分页筛选、仅resolved=1人工标记不重试不删行；旧边界 `docs/onboarding/08-known-boundaries.md` 半套B1加改判；不加归因字段。
- 版本 v0.276.0→v0.277.0，CHANGELOG 新增；schema92→93。

## 测试证据
- 新增 `tests/test_local_announcement_management.py` 6 passed：本地列表有效状态/同号多来源详情/收藏重解析/失败resolved仅该列/迁移回滚重放/Win共享内核解析与reparse委托。
- `tests/gui/test_main_window_core.py::test_wg_announcement_center_local_list_favorite_failures_and_worker` passed：真实Qt Dialog列表、收藏、失败标记、worker成功与占锁busy、租约释放。
- Docker附件解析/审计旧回归 `tests/test_background_parse_p230_027417.py tests/test_announce_reparse_audit_027417.py tests/test_gap_modules_backend.py` 53 passed，日志名/回调注入兼容。
- G-064 全仓0违规；新增模块G-012 density/LANG通过；ruff changed files通过；i18n三语47key。

## 未决/待补
- PR CI与main发布、Windows新exe逐项真机截图/日志、OBS-08并行分支合并。未验前不写已发布。
