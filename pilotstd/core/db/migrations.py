# 模块：项目/核心//迁移脚本
# 迁移注册中心：各版本迁移拆分至独立模块，此处统一导入触发注册


from ._constants import migration
from ._migrate_v2_v15 import (  # noqa: F401 — 触发装饰器
    _migrate_v2_add_file_index,
    _migrate_v3_queue_and_pending,
    _migrate_v4_add_fetch_checkpoint,
    _migrate_v5_announcement_match,
    _migrate_v6_add_rotator_state,
    _migrate_v7_add_last_checked,
    _migrate_v8_drop_expires_at,
    _migrate_v9_add_requery_count,
    _migrate_v10_add_source_and_status_history,
    _migrate_v11_add_daily_limits,
    _migrate_v12_adapter_stats,
    _migrate_v13_adapter_stats_extend,
    _migrate_v14_api_keys,
    _migrate_v15_announcement_record,
)
from ._migrate_v16_v49 import (  # noqa: F401 — 触发注册
    _migrate_v16_standard_validity,
    _migrate_v17_notification_log,
    _migrate_v18_notification_fetch_task,
    _migrate_v19_users,
    _migrate_v20_announce_since_date,
    _migrate_v21_user_layouts,
    _migrate_v22_user_preferences,
    _migrate_v23_cache_system,
    _migrate_v24_task_queue,
    _migrate_v25_announcement_match_cache,
    _migrate_v26_pipeline_runs,
    _migrate_v27_notification_aggregation,
    _migrate_v28_notification_queue,
    _migrate_v29_announce_title_and_count,
    _migrate_v30_failure_tables,
    _migrate_v38_user_settings,
    _migrate_v41_file_index_raw_number,
    _migrate_v42_create_standards_table,
    _migrate_v43_batch_state_and_metrics,
    _migrate_v45_audit_logs,
    _migrate_v46_default_user_preferences,
    _migrate_v47_task_execution_history,
    _migrate_v48_ensure_preference_tables,
    _migrate_v49_rebuild_user_preferences,
)
from ._migrate_v50 import _migrate_v50_ensure_user_preferences  # noqa: F401 — 触发注册
from ._migrate_v51 import _migrate_v51_adapter_health_check  # noqa: F401 — 触发注册
from ._migrate_v52 import _migrate_v52_ensure_user_favorites_publish_date  # noqa: F401 — 触发注册
from ._migrate_v53 import _migrate_v53_announce_record_pagination_index  # noqa: F401 — 触发注册
from ._migrate_v54 import _migrate_v54_favorite_downloads_columns  # noqa: F401 — 触发注册
from ._migrate_v55 import _migrate_v55_credential_fingerprint_ready  # noqa: F401 — 触发注册

# ──2-15装饰器注册──
migration(2)(_migrate_v2_add_file_index)
migration(3)(_migrate_v3_queue_and_pending)
migration(4)(_migrate_v4_add_fetch_checkpoint)
migration(5)(_migrate_v5_announcement_match)
migration(6)(_migrate_v6_add_rotator_state)
migration(7)(_migrate_v7_add_last_checked)
migration(8)(_migrate_v8_drop_expires_at)
migration(9)(_migrate_v9_add_requery_count)
migration(10)(_migrate_v10_add_source_and_status_history)
migration(11)(_migrate_v11_add_daily_limits)
migration(12)(_migrate_v12_adapter_stats)
migration(13)(_migrate_v13_adapter_stats_extend)
migration(14)(_migrate_v14_api_keys)
migration(15)(_migrate_v15_announcement_record)


from ._migrate_v31_plus import (  # noqa: E402
    _migrate_v31_monitor_stats,
    _migrate_v32_cleanup_dead_tables,
    _migrate_v33_adapter_state,
    _migrate_v34_drop_old_adapter_tables,
    _migrate_v35_notification_policy,
    _migrate_v36_announcement_structure,
)

# 37-40迁移实现（拆分到独立模块）
from ._migrate_v37_plus import (  # noqa: E402
    _migrate_v37_user_notification_config,
    _migrate_v39_announcement_source_type,
    _migrate_v40_ensure_columns,
)

# 44迁移实现（拆分到独立模块）
from ._migrate_v44 import _migrate_v44_favorite_downloads  # noqa: E402, F401

migration(31)(_migrate_v31_monitor_stats)
migration(32)(_migrate_v32_cleanup_dead_tables)
migration(33)(_migrate_v33_adapter_state)
migration(34)(_migrate_v34_drop_old_adapter_tables)
migration(35)(_migrate_v35_notification_policy)
migration(36)(_migrate_v36_announcement_structure)
migration(37)(_migrate_v37_user_notification_config)
migration(39)(_migrate_v39_announcement_source_type)
migration(40)(_migrate_v40_ensure_columns)


# 45:审计日志表（版本三0多用户基础架构）
migration(50)(_migrate_v50_ensure_user_preferences)
migration(51)(_migrate_v51_adapter_health_check)
# 第五十二版兜底迁移拆分至独立模块，避免单文件超限
migration(52)(_migrate_v52_ensure_user_favorites_publish_date)
# 第五十三版分页索引迁移拆分至独立模块，避免单文件超限
migration(53)(_migrate_v53_announce_record_pagination_index)
# 第五十六版：缓存/索引表版本化三列幂等补列（D-1 修复，函数自带注册装饰器）
# 第一百零一版：归档 PDF 双层化与检索数据模型骨架（archive_pdf_* 五表）
from ._migrate_archive_pdf import (  # noqa: E402, F401
    _migrate_archive_pdf,
)

# 法规域基础表（分支基线 04105a65 的下一个可用版本 95；合入前按最新 main 重新核对）
from ._migrate_compliance_p4 import (  # noqa: E402, F401
    _migrate_compliance_p4,
)
from ._migrate_legal_domain import (  # noqa: E402, F401
    _migrate_legal_domain,
)
from ._migrate_legal_freshness import (  # noqa: E402, F401
    _migrate_legal_freshness,
)
from ._migrate_legal_runtime import (  # noqa: E402, F401
    _migrate_legal_runtime,
)
from ._migrate_legal_sync import (  # noqa: E402, F401
    _migrate_legal_sync,
)
from ._migrate_llm import (  # noqa: E402, F401
    _migrate_llm,
)
from ._migrate_v56 import _migrate_v56_ensure_cache_version_columns  # noqa: E402, F401

# 第五十七版：收藏分类 standard_type 列 + 存量回填（批次7，函数自带注册装饰器）
from ._migrate_v57 import _migrate_v57_favorite_standard_type  # noqa: E402, F401

# 第五十八版：幂等补建 app_preferences 表（运行期表缺失的修复，函数自带注册装饰器）
from ._migrate_v58_ensure_app_preferences import _migrate_v58_ensure_app_preferences  # noqa: E402, F401

# 第五十九版：兜底补全 user_favorites 归档重试列（修复收藏状态接口 500，函数自带注册装饰器）
from ._migrate_v59_ensure_favorite_retry_columns import (  # noqa: E402, F401
    _migrate_v59_ensure_favorite_retry_columns,
)

# 第六十版：删除 user_favorites 归档重试死列（技术债 #16 残留清理，函数自带注册装饰器）
from ._migrate_v60_drop_favorite_retry_columns import (  # noqa: E402, F401
    _migrate_v60_drop_favorite_retry_columns,
)

# 第六十一版：状态列默认值收敛到权威字典（#32-C / R14-4c，函数自带注册装饰器）
from ._migrate_v61_enum_status_defaults import (  # noqa: E402, F401
    _migrate_v61_enum_status_defaults,
)

# 第六十二版：notification_log 追加通知身份 4 列（通知架构重设计阶段 `1a`，函数自带注册装饰器）
from ._migrate_v62_notification_log_identity import (  # noqa: E402, F401
    _migrate_v62_notification_log_identity,
)

# 第六十三版：notification_log 追加任务视角 4 列（通知架构重设计阶段 `1b`，函数自带注册装饰器）
from ._migrate_v63_notification_log_task_view import (  # noqa: E402, F401
    _migrate_v63_notification_log_task_view,
)

# 第六十四版：notification_log 追加交互能力 4 列（通知架构重设计阶段 `1c`，函数自带注册装饰器）
from ._migrate_v64_notification_log_interactive import (  # noqa: E402, F401
    _migrate_v64_notification_log_interactive,
)

# 第六十五版：notification_log 追加 task_kind 列（通知架构重设计阶段 `2.5a`，函数自带注册装饰器）
from ._migrate_v65_notification_log_task_kind import (  # noqa: E402, F401
    _migrate_v65_notification_log_task_kind,
)

# 第六十六版：announcement_record 追加 final_name 列（名称决策③结果落库）+ 从 pending_lookup 回填
# （名称解析统一批次二，函数自带注册装饰器）
from ._migrate_v66_announcement_record_final_name import (  # noqa: E402, F401
    _migrate_v66_announcement_record_final_name,
)

# 第六十七版：notification_log 追加 failed_items 列（批量导入/汇总的逐条失败明细落库，TEXT 存 JSON）
# （通知聚合 B1-2，函数自带注册装饰器；幂等：列已存在即跳过）
from ._migrate_v67_notification_log_failed_items import (  # noqa: E402, F401
    _migrate_v67_notification_log_failed_items,
)

# 第六十八版：notification_policy 追加 event_classes 列（阶段 4 · P6 · `4a`：订阅粒度升级为 10 类，
# 与既有 `events`（41 个原始事件）**双层并存**；读侧"新字段非空优先、否则回退旧字段"＝回滚前提）
from ._migrate_v68_notification_policy_event_classes import (  # noqa: E402, F401
    _migrate_v68_notification_policy_event_classes,
)

# 第六十九版：自愈「通知渠道凭据迁移失败却已被标记完成」的历史坏状态（体检 D-5，2026-10-17）。
# 不改 v37（P-106 锁迁移源码哈希），改为新增一版：标记为真 + config 仍有 `channels` +
# `user_credentials` 缺该渠道 ⇒ 重新加密写入一次；失败只记 `warning` 级日志，不抛（避免拖垮启动）。
from ._migrate_v69_reheal_notification_credentials import (  # noqa: E402, F401
    _migrate_v69_reheal_notification_credentials,
)

# 第七十版：公告记录增加 `language` / foreign_name，唯一键扩展为含语种
# （GB 2026 第29/39号同一标准号存在英文版、德文版多行，旧唯一键会合并）。
from ._migrate_v70_announcement_record_language import (  # noqa: E402, F401
    _migrate_v70_announcement_record_language,
)

# 第七十一版：通知日志/队列增加 user_id（A-21 数据模型层）
from ._migrate_v71_notification_user_id import (  # noqa: E402, F401
    _migrate_v71_notification_user_id,
)

# 第七十二版：公告记录按归一化标准号去重 + standard_count 重算
# （42→21 存量修复；函数自带注册装饰器，幂等）
from ._migrate_v72_announcement_dedupe import (  # noqa: E402, F401
    _migrate_v72_announcement_dedupe,
)

# 第七十三版：历史 `*_at` 列裸时间字符串规范为 ISO 8601 带时区偏移
from ._migrate_v73_normalize_timestamps import (  # noqa: E402, F401
    _migrate_v73_normalize_timestamps,
)

# 第七十四版：修复 standard_validity 的前导空格/缺代号畸形键
from ._migrate_v74_repair_validity_keys import (  # noqa: E402, F401
    _migrate_v74_repair_validity_keys,
)

# 第七十五版：补建 validity_check_queue（前端选中文件检查队列）
from ._migrate_v75_validity_queue import (  # noqa: E402, F401
    _migrate_v75_validity_queue,
)

# 第七十六版：时效性检查病历（查询结果/失败原因落盘）
from ._migrate_v76_validity_check_log import (  # noqa: E402, F401
    _migrate_v76_validity_check_log,
)

# 第七十七版：可下载站点 / 下载类型 / 站点能力矩阵三表 + seed（供聚合页标注可下载性；
# 设计见 docs/plans/2026-11-29-download-capability-table-design.md）
from ._migrate_v77_download_capability import (  # noqa: E402, F401
    _migrate_v77_download_capability,
)

# 第七十八版：任务执行历史补 started_at/trigger（后台任务可观测性）
from ._migrate_v78_task_run_observability import (  # noqa: E402, F401
    _migrate_v78_task_run_observability,
)

# 第七十九版：notification_log 增加 level 列 + 历史行保守回填（N-01 通知业务级别落库）
from ._migrate_v79_notification_log_level import (  # noqa: E402, F401
    _migrate_v79_notification_log_level,
)

# 第八十版：管道逐条状态子表 pipeline_items + 收藏下载链阶段列（颗粒度审计批次3
# D-01/D-02/D-04/D-05/D-06；v79 已被 N-01 通知级别落库占用，故本迁移顺延为 v80）
from ._migrate_v80_pipeline_items import (  # noqa: E402, F401
    _migrate_v80_pipeline_items,
)

# 第八十一版：任务链路指标（执行历史 partial/计数/原因码/摘要 + 管道阶段指标/outcome）
from ._migrate_v81_task_chain_metrics import (  # noqa: E402, F401
    _migrate_v81_task_chain_metrics,
)

# 第八十二版：standard_validity 增 std_name 列 + 四源保守回填（有效性通知名称缺口修复）
from ._migrate_v82_validity_std_name import (  # noqa: E402, F401
    _migrate_v82_validity_std_name,
)

# 第八十三版：standard_validity 增 name_backfill_attempted_at（名称回填轮转，修复队头饥饿）
from ._migrate_v83_name_backfill_rotation import (  # noqa: E402, F401
    _migrate_v83_name_backfill_rotation,
)

# 第八十四版：standard_validity 增 std_name_source（分部族名来源标记，可追溯/可回滚，0.267.0）
from ._migrate_v84_validity_std_name_source import (  # noqa: E402, F401
    _migrate_v84_validity_std_name_source,
)

# 第八十五版：归档管道 v2—doc_index 资料登记 + file_index 缺件软删字段
from ._migrate_v85_archive_pipeline_v2 import (  # noqa: E402, F401
    _migrate_v85_archive_pipeline_v2,
)

# 第八十六版：fetch_failures / fetch_task 增 reason_code（半套机制 B1）
from ._migrate_v86_announce_fetch_reason import (  # noqa: E402, F401
    _migrate_v86_announce_fetch_reason,
)

# 第八十七版：notification_log 增 reason_code（半套机制 B2：投递失败原因码）
from ._migrate_v87_notification_delivery_reason import (  # noqa: E402, F401
    _migrate_v87_notification_delivery_reason,
)

# 第八十八版：favorite_downloads / task_queue 增 reason_code（半套机制 B3）
from ._migrate_v88_chain_reason_codes import (  # noqa: E402, F401
    _migrate_v88_chain_reason_codes,
)

# 第八十九版：download_attempts 表（半套机制 B5：下载尝试台账）
from ._migrate_v89_download_attempts import (  # noqa: E402, F401
    _migrate_v89_download_attempts,
)

# 第九十版：root_relocation_intents 表（账本可信度 D：归位意图/回滚）
from ._migrate_v90_root_relocation import (  # noqa: E402, F401
    _migrate_v90_root_relocation_intents,
)

# 第九十一版：root_consistency_intents 表（P2-19 replace / P2-20 rename）
from ._migrate_v91_root_consistency import (  # noqa: E402, F401
    _migrate_v91_root_consistency_intents,
)

# 第九十二版：announcement_search_fts（公告本地搜索 FTS5，PF-01）
from ._migrate_v92_announcement_search import (  # noqa: E402, F401
    _migrate_v92_announcement_search,
)
from ._migrate_v93_win_favorites import (  # noqa: E402, F401
    _migrate_v93_win_favorites,
)
from ._migrate_v94_win_query_history import (  # noqa: E402, F401
    _migrate_v94_win_query_history,
)
