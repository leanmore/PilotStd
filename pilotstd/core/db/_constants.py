# 模块：项目/核心//_常量脚本
# 常量+装饰器+异常类—从脚本拆分

from typing import Any, Callable

# 当前期望的表结构版本号（每次新增迁移+1）
# v79：notification_log 增加 level 列（N-01 业务级别落库；v78 为任务可观测性）
# v80：pipeline_items 逐条状态子表 + favorite_downloads 阶段列（颗粒度批次3）
# v81：任务链路指标（执行历史 partial/计数/原因码/摘要 + 管道 runs 阶段指标/outcome）
# v82：standard_validity 增 std_name + 四源保守回填（有效性通知名称缺口修复）
# v83：standard_validity 增 name_backfill_attempted_at（名称回填轮转，修复队头饥饿）
# v84：standard_validity 增 std_name_source（名称来源标记：分部族名可追溯/可回滚，0.267.0）
# v85：归档管道 v2 — doc_index 资料登记 + file_index 缺件软删字段（active/missing）
# v86：fetch_failures / fetch_task / batch_state 增 reason_code（半套机制 B1）
# v87：notification_log 增 reason_code（半套机制 B2：投递失败原因码）
# v88：favorite_downloads / task_queue 增 reason_code（半套机制 B3）
# v89：download_attempts 表（半套机制 B5：下载尝试台账）
# v90：root_relocation_intents 表（账本可信度 D：库根归位意图/回滚）
# v91：root_consistency_intents 表（P2-19 replace / P2-20 rename）
# v92：announcement_search_fts（公告本地搜索 FTS5，PF-01）
# v93：win_announcement_favorites（Win 单机公告收藏，主键标准号、无 user_id）
# v94：win_query_history（仅用户主动查询的本地历史，最多保留最近200批）
# v95：法规域基础表（legal_document / version / clause / validity / source_snapshot）
# v96：法规同步台账（legal_sync_run / legal_ingest_job）
# v97：法规 v6.4 P1 修正（双见证时间、来源态 state_generation、每见证结论）
# v98：法规 v6.4 P1 运行期（追平态、来源告警、日请求预算台账）
# v99：法规 P3 LLM 接口层（调用日志、双预算台账、校验后响应缓存）
# v100：法规 P4 合规审查 MVP（policy/compliance 九表；不改 llm_*/legal_*/标准表）
# v101：归档 PDF 双层化与检索数据模型骨架（archive_pdf_* 五表；不改旧表/旧迁移）
CURRENT_SCHEMA_VERSION = 101

# 迁移注册表：版本号→迁移函数（接收实例）
MIGRATIONS: dict[int, Callable[..., Any]] = {}


def migration(version: int) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """装饰器：注册迁移函数到指定版本号。"""

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        # 将迁移函数注册到全局输入输出字典，按版本号索引
        MIGRATIONS[version] = fn
        return fn

    return decorator


class DatabaseError(Exception):
    """数据库操作失败时抛出的通用异常，不暴露内部结构。"""

    pass
