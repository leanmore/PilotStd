# 模块：项目/核心//_管理器_运维接口脚本
"""NotificationManager 的日志与运维接口（组合式实现，由 NotificationManager 持有）。

拆出原因（G-010 文件规模治理）：manager.py 有效行已两次逼近硬线——第一次 487（警告区）
拆出「写发送日志 / 日志分页查询 / 已读标记 / 未读计数 / 过期清理」五方法；
第二次是阶段 2b-接入加入 `_apply_mapping` 后达到 **519（超过 500 阻断线）**，
再把「通知映射回填」一并拆到这里。两组方法都与「事件 → 渠道分发」主流程
不共享任何局部状态（只依赖宿主、DB 与纯函数投影）。

为什么是组合而不是继承：`tests/test_architecture_mixin_guard.py` 明令**除
_WindowLifecycleMixin（Qt 硬约束）外禁止新增 Mixin**，并指定用 Composition 替代（ADR-010）。
故这里是**不继承任何东西**的普通类，管理器在 __init__ 里建 `self.ops = NotificationOps(self)`。
第一版曾用 Mixin 换取“调用点零改动”，被上述守护测试拦下——**不要再改回继承**。

为什么持有宿主引用而不是拷贝 db：`_db` 经属性代理在**调用期**读取，才与拆分前
各方法体的语义一致（拆分要求函数体逐字节不变）。
（原此处举的例子是"可重绑的 `_ws_broadcast`"——该属性随 WebSocket 死代码清理
于阶段 0 删除，见 docs/plans/notification-redesign/06-阶段0-1实施方案.md §1.2。）
"""

import logging
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from ..db import Database
from . import _json_codec, _log_scope
from ._redact import redact_secrets
from .channel import NotificationMessage
from .mapping import EVENT_MAPPINGS, NOTIFY_EVENTS, project
from .renderer_base import ensure_body, text_body
from .specs import specs_to_jsonable
from .stage import is_config_layers_enabled, is_mapping_enabled

if TYPE_CHECKING:
    from .manager import NotificationManager

logger = logging.getLogger(__name__)


class NotificationOps:
    """通知日志与运维接口（组合进 NotificationManager，不做继承）。"""

    def __init__(self, manager: "NotificationManager"):
        self._mgr = manager

    @property
    def _db(self) -> Database:
        """宿主数据库连接（调用期读取，保持拆分前各方法体逐字节不变）。"""
        return self._mgr._db

    # 写发送日志：刻意静默失败——日志落库不该反向影响通知投递本身，故只记警告级日志；
    # `aggregated_count` / `link` / `icon` 三列用于还原“这条代表合并了多少条事件”。
    # 阶段 `1a` 追加的 4 列（message_id / correlation_id / delivery_status / ack_status）、
    # `1b` 的 4 列（task_id / notify_event / content_type / task_context）、
    # `1c` 的 4 列（`actions` / callback_data / `attachments` / channel_message_ids）
    # 取 NotificationMessage 对应字段——故旧 11 列的取值与语义完全不变。
    # **非标量字段一律经 _json_codec 转换（唯一转换点）**：task_context /
    # channel_message_ids 走 `dumps`（字典），`actions` / `attachments` 先经
    # `specs.specs_to_jsonable` 转字典列表再 `dumps`（**不能**直接 `dumps` 规格对象）。
    def log(
        self,
        event_type: str,
        channel: str,
        msg: NotificationMessage,
        status: str,
        error_msg: str,
        sent_at: str,
    ) -> int | None:
        """写入通知发送日志到 notification_log 表（静默失败）。

        **返回新行的 `id`**（失败返回 `None`）：阶段 3 · P5b 的按钮 token 需要"先落库拿到
        `log_id`、再铸 token、再发送"（用户裁定方案甲）⇒ 必须把 id 交回调用方。
        既有调用方忽略返回值，故本改动后向兼容。

        **正文兜底**（2026-11-29 通知颗粒度）：`msg.body` 为空时用渲染后的纯文本正文回退
        （`renderer_base.text_body`，≤6 行 / ≤2000 字符），保证通知日志 UI/导出永远有内容——
        生产实测构建器普遍把细节放 blocks，直接写空 body 会让日志列长期为空。

        **正文契约**（2026-11-30，v0.240.0）：本方法同时是**落库出口**，统一执行
        `renderer_base.ensure_body`——`notification_log.body` 不得以标题/级别前缀开头
        （生产历史 1238+253+39… 条重复标题即由此进入日志的「内容摘要」列）。
        """
        try:
            # 正文契约（v0.240.0）：落库出口统一执行 ensure_body——body 不得以标题/级别前缀开头。
            ensure_body(msg)
            # N-05（安全）：正文可能与 `error_msg` 同源地带上渠道凭据（构建器把异常文本写进
            # blocks/body 的路径），落库前统一脱敏——只掩凭据本体，正常文案/标准号原样保留。
            body = redact_secrets(msg.body or text_body(msg))
            cur = self._db.execute(
                "INSERT INTO notification_log (event_type, channel, title, body, "
                "standard_number, status, error_msg, sent_at, aggregated_count, link, icon, "
                "message_id, correlation_id, delivery_status, ack_status, "
                "task_id, notify_event, content_type, task_context, "
                "actions, callback_data, attachments, channel_message_ids, "
                "task_kind, failed_items, user_id, level) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_type,
                    channel,
                    msg.title,
                    body,
                    msg.standard_number,
                    status,
                    # N-05（安全）：`error_msg` 是渠道异常原文（requests 异常含完整请求 URL /
                    # bot token），落库前必须掩码凭据本体；主机名/状态码保留供排障。
                    redact_secrets(error_msg),
                    sent_at,
                    msg.aggregated_count,
                    msg.link,
                    msg.icon,
                    msg.message_id,
                    msg.correlation_id,
                    msg.delivery_status,
                    msg.ack_status,
                    msg.task_id,
                    msg.notify_event,
                    msg.content_type,
                    _json_codec.dumps(
                        self._with_stage_context(msg.task_id, msg.task_context)
                    ),
                    _json_codec.dumps(specs_to_jsonable(msg.actions)),
                    msg.callback_data,  # 纯字符串，无需编解码
                    _json_codec.dumps(specs_to_jsonable(msg.attachments)),
                    _json_codec.dumps(msg.channel_message_ids),
                    # 阶段 `2.5a`：task_kind 是标量字符串，直接落库（不经 _json_codec）
                    msg.task_kind,
                    # 通知聚合 B1-2：失败明细（list[dict[str,str]]）走 JSON 文本列（先例见 task_context 等）
                    _json_codec.dumps(msg.failed_items),
                    # A-21 第三步：归属来自消息上下文；0=系统任务
                    msg.user_id,
                    # N-01：**真实业务级别落库**（此前日志表无 level 列，API 只能按事件规格反推，
                    # 多级别事件恒 info）。空串按 info 兜底，保证列语义是闭集。
                    str(getattr(msg, "level", "") or "info"),
                ),
            )
            return int(getattr(cur, "lastrowid", 0) or 0) or None
        except Exception as e:
            logger.warning("通知日志写入失败: %s", e)
            return None

    def update_log_fields(
        self,
        log_id: int,
        status: str | None = None,
        error_msg: str | None = None,
        callback_data: str | None = None,
    ) -> bool:
        """按 `log_id` 更新日志行的**结果字段**（阶段 3 · P5b，用户裁定方案甲）。

        为什么需要它：按钮 token 形如 `<log_id>:<user_id>`，而 `log_id` 要等 INSERT 之后才有
        ⇒ 顺序必须是 **INSERT(占位) → 铸 token → 发送(最后一段) → UPDATE(落真)**。
        本方法承担其中的两次写入（token 回填、结果回填）。

        **失败口径（用户裁定）**：投递成功但 UPDATE 失败属小概率 ⇒ 只记 warning，
        **绝不回滚/重发消息**；未回填 token 的行其按钮仍可用（token 指向真实 log_id），
        仅审计上缺少"发过哪个 token"的记录。
        """
        sets: list[str] = []
        params: list[object] = []
        if status is not None:
            sets.append("status = ?")
            params.append(status)
        if error_msg is not None:
            sets.append("error_msg = ?")
            # N-05：同一出口统一脱敏（占位行回填与渠道异常两条路径都经这里）
            params.append(redact_secrets(error_msg))
        if callback_data is not None:
            sets.append("callback_data = ?")
            params.append(callback_data)
        if not sets:
            return False
        params.append(log_id)
        try:
            cur = self._db.execute(
                f"UPDATE notification_log SET {', '.join(sets)} WHERE id = ?", tuple(params)
            )
            # **校验命中行数**：`log_id` 为 None/不存在时 SQLite 不报错但 0 行受影响，
            # 若只看"没抛异常"就会把"没写进去"当成功（实测教训：`manager._log` 曾丢掉返回 `id`，
            # 本校验会把该缺陷当场暴露，而不是等到状态列读出来不对才发现）。
            affected = int(getattr(cur, "rowcount", 0) or 0)
            if affected <= 0:
                logger.warning("notification log update affected 0 rows (id=%s)", log_id)
                return False
            return True
        except Exception as e:
            # ASCII 开发者日志（G-047 只管用户可见文案走 i18n）
            logger.warning("notification log update failed (id=%s): %s", log_id, e)
            return False

    def _with_stage_context(self, task_id: str, context: object) -> dict:
        """把本阶段的**实测耗时**并入 task_context（裁决 D2/B3：落 JSON，不开新列）。

        耗时口径：同一 `task_id` 上一条日志与本次写入的时间差（阶段间隔代理量）。
        取不到上一条（首条）或无 `task_id` 时不写耗时键，只补档位，避免造出无意义的 0。
        """
        from . import tiered

        elapsed_ms: float | None = None
        if task_id:
            try:
                rows = self._db.fetchall(
                    "SELECT sent_at FROM notification_log WHERE task_id = ? "
                    "ORDER BY sent_at DESC, id DESC LIMIT 1",
                    (task_id,),
                )
            except Exception:  # noqa: BLE001 - 埋点失败不得影响通知主流程
                rows = []
            if rows:
                from datetime import datetime

                try:
                    prev = datetime.fromisoformat(str(rows[0].get("sent_at") or ""))
                    elapsed_ms = (datetime.now() - prev).total_seconds() * 1000.0
                except (TypeError, ValueError):
                    elapsed_ms = None
        return tiered.build_context(context, elapsed_ms)

    # 分页查询：筛选条件按需拼接（列名是固定字面量、值一律走参数占位符），
    # `total` 与 `items` 共用同一个 WHERE，避免“筛选后条数对不上”的经典分页缺陷。
    def get_logs(
        self,
        page: int = 1,
        size: int = 20,
        channel: str | None = None,
        status: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        is_read: bool | None = None,
        user_id: int | None = None,
        include_system: bool = False,
    ) -> dict[str, Any]:
        """获取通知日志列表（分页 + 筛选）。

        `include_system=True` 时，在 user_id 过滤中同时纳入系统通知（user_id=0/NULL）——
        管理员默认可见系统通知；普通用户不传该参数。
        """
        db = self._db
        conditions: list[str] = []
        params: list[Any] = []

        if channel:
            conditions.append("channel = ?")
            params.append(channel)
        if status:
            conditions.append("status = ?")
            params.append(status)
        # 日期过滤：允许调用方只传 YYYY-MM-DD（API 语义），补足时间边界；
        # 否则字符串比较 `sent_at <= "2026-10-28"` 会排除当天所有记录（A-26）。
        if start_date:
            conditions.append("sent_at >= ?")
            params.append(start_date if "T" in start_date else f"{start_date}T00:00:00")
        if end_date:
            conditions.append("sent_at <= ?")
            params.append(end_date if "T" in end_date else f"{end_date}T23:59:59")
        if user_id is not None:
            clause, scope_params = _log_scope.user_clause(user_id, include_system)
            conditions.append(clause)
            params.extend(scope_params)
        if is_read is not None:
            conditions.append("is_read = ?")
            params.append(1 if is_read else 0)

        where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        offset = (page - 1) * size

        total_row = db.fetchone(f"SELECT COUNT(*) AS cnt FROM notification_log {where_sql}", tuple(params))
        rows = db.fetchall(
            f"SELECT * FROM notification_log {where_sql} ORDER BY sent_at DESC LIMIT ? OFFSET ?",
            tuple(params + [size, offset]),
        )
        return {
            "items": rows,
            "total": total_row["cnt"] if total_row else 0,
            "page": page,
            "size": size,
        }

    def get_log_diagnostics(self, log_id: int) -> dict[str, Any] | None:
        """按 id 读取一条日志的完整行（仅诊断端点使用，含敏感字段）。"""
        row = self._db.fetchone("SELECT * FROM notification_log WHERE id = ?", (log_id,))
        return dict(row) if row else None

    def get_failed_items(
        self, log_id: int, page: int = 1, size: int = 20, user_id: int | None = None
    ) -> dict[str, Any]:
        """取某条通知日志的**失败明细**（服务端解析 + 脱敏 + 分页）。

        **为什么不把明细并进列表接口**（P3 风险 2）：一个批次的失败明细可能上千条，
        并进列表会让响应体爆炸；故明细**按需取**、服务端分页（`size` 由 API 层限幅 ≤100）。

        **脱敏**（P3 风险 1）：解析出的每条 `error_message` 一律过 `redact_message()`
        ——落库存真、展示脱敏；URL 查询串/绝对路径/长令牌/邮箱手机号都会被收敛。

        `user_id` 非空时按其归属过滤（列存在才加条件：老库/测试替身可能没有该列）。
        """
        from ._redact import redact_message

        db = self._db
        cols = {r["name"] for r in db.fetchall("PRAGMA table_info(notification_log)")}
        conditions = ["id = ?"]
        params: list[Any] = [log_id]
        if user_id is not None and "user_id" in cols:
            conditions.append("user_id = ?")
            params.append(user_id)
        row = db.fetchone(
            f"SELECT failed_items FROM notification_log WHERE {' AND '.join(conditions)}",
            tuple(params),
        )
        raw = row.get("failed_items") if row else None
        items = _json_codec.loads_list(raw) if raw else []

        # 逐条脱敏（保持 4 列口径：standard_number / standard_name / error_type / error_message）
        safe: list[dict[str, str]] = []
        for it in items:
            safe.append(
                {
                    "standard_number": str(it.get("standard_number") or "-"),
                    "standard_name": str(it.get("standard_name") or "-"),
                    "error_type": str(it.get("error_type") or "unknown"),
                    "error_message": redact_message(it.get("error_message")),
                }
            )

        total = len(safe)
        start = max(0, (max(1, page) - 1) * size)
        return {
            "total": total,
            "page": max(1, page),
            "size": size,
            "items": safe[start : start + size],
        }

    # `ids` 为空表示“全部标记已读”，此时返回 0——调用方据此区分“按条计数”与“全量操作”。
    def mark_logs_read(
        self, ids: list[int] | None = None, user_id: int | None = None, include_system: bool = False
    ) -> int:
        """标记通知日志为已读（单条或全部），供 API 层调用。

        `user_id` 非空时只更新该用户的日志：日志列表按用户过滤，未读数/全部已读
        也必须同口径，否则“全部已读”会清掉其他用户的未读（2026-11-07 审计）。
        """
        db = self._db
        if ids:
            # NEW-22：原实现逐条 `UPDATE ... WHERE id = ?`（N 条 = N 次往返）。
            # 改为一条 `WHERE id IN (...)` 批量更新，语义等价、往返从 N 降到 1。
            # 作用域过滤**复用** `_log_scope.user_clause`，与 `mark_one` 完全同口径
            # （admin + include_system 时纳入系统通知，否则只更新本人）。
            placeholders = ",".join("?" * len(ids))
            params: list[Any] = list(ids)
            sql = f"UPDATE notification_log SET is_read = 1 WHERE id IN ({placeholders})"
            if user_id is not None:
                clause, clause_params = _log_scope.user_clause(user_id, include_system)
                sql += f" AND {clause}"
                params.extend(clause_params)
            cursor = db.execute(sql, tuple(params))
            # 旧行为（无 user_id）返回“请求条数”，保持既有调用方/测试契约；
            # 有 user_id 时返回真实受影响行数，避免把别人的 `id` 也计入。
            if user_id is not None:
                raw = getattr(cursor, "rowcount", 0) if cursor is not None else 0
                # 测试替身的 `rowcount` 不是 int：退回请求条数（契约下限）
                return raw if isinstance(raw, int) and raw >= 0 else len(ids)
            return len(ids)
        _log_scope.mark_all(db, user_id, include_system)
        return 0

    def get_unread_count(self, user_id: int | None = None, include_system: bool = False) -> int:
        """获取未读通知数量；传 user_id 时只统计该用户，管理员可纳入系统通知。"""
        return _log_scope.unread(self._db, user_id, include_system)

    # 保留期清理：sent_at 存的是 ISO 字符串，字典序即时间序，故可直接用字符串比较做截止点；
    # 仅在实际删除时记 INFO，避免每天一条“清理了 0 条”的噪声。
    def cleanup_logs(self, days: int = 30) -> int:
        """删除 days 天前的通知日志，返回删除条数。"""
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        cur = self._db.execute("DELETE FROM notification_log WHERE sent_at < ?", (cutoff,))
        deleted = cur.rowcount
        if deleted > 0:
            logger.info("清理了 %d 条过期通知日志（保留 %d 天）", deleted, days)
        return deleted

    # ── 三层模型投影回填（阶段 2b-接入；默认不生效）────────────────────────────
    def apply_mapping(self, msg: NotificationMessage, event_type: str, event_data: dict[str, Any]) -> None:
        """回填三层模型的投影字段（`NotificationManager.send_event` 调用）。

        仅当 `stage.is_mapping_enabled()` 为真时执行（默认 stage=2 → 生效；
        设 `NOTIFY_REDESIGN_STAGE=1` 即回滚为不生效）。回填三个字段：
        `notify_event` / `content_type`（2b-接入起）、`task_kind`（**2.5a 起**）。

        仍未回填的两项及理由：
        - `correlation_id` / `task_context`：需 Task 实体投影（运行期上下文），归阶段 2.5b。

        **失败不得影响主流程**：投影是旁路增强，异常只记 warning 并按未映射处理
        （与 `log()` 的静默失败、`_validate_message` 的"校验失败不崩主流程"同口径）。
        """
        if not is_mapping_enabled():
            return
        try:
            projection = project(event_type, event_data)
        except Exception as e:  # noqa: BLE001 — 投影失败不得吃掉通知
            # i18n-allow: 开发者日志（与 log()/渠道层既有告警同口径，不进 i18n）
            logger.warning("通知映射失败，按未映射处理: event=%s error=%s", event_type, e)
            return
        msg.notify_event = projection.notify_event
        msg.content_type = projection.content_type
        msg.task_kind = projection.task_kind


def notify_event_of(event_type: str, data: dict[str, Any] | None = None) -> str:
    """取某业务事件所属的 `notify_event` 类别；auto_backup 按 success 分支。

    其余事件仍查静态 EventSpec 映射；本模块是 mapping 的唯一生产接入点。
    """
    if event_type == "auto_backup" and data is not None:
        return "task_result" if data.get("success") else "anomaly_alert"
    entry = EVENT_MAPPINGS.get(event_type)
    return str(getattr(entry, "notify_event", "") or "")


def notify_layers() -> tuple[list[str], dict[str, str]]:
    """返回**通知层级结构签名**：`(类别清单, 事件→类别映射)`。

    用途（阶段 4 · P6 · 4b）：渠道元数据负载（`channel_spec.spec_payload()`）需要把它放进
    **被 `spec_hash` 哈希的本体**里，使"层结构变化 ⇒ 前后端缓存必失效"。

    **为什么放在本模块**：与 `notify_event_of` 同因——mapping 只允许一个集成点
    （防腐测试 `TestWiringBoundaries::test_mapping_module_not_imported_elsewhere`）；
    其它模块要层级结构必须经本模块转一手，不得各自 `import mapping`。
    """
    classes = [str(name) for name in NOTIFY_EVENTS]
    mapping = {
        key: str(getattr(entry, "notify_event", "") or "")
        for key, entry in sorted(EVENT_MAPPINGS.items())
    }
    return classes, mapping


def config_layers_enabled() -> bool:
    """**配置粒度切换**（阶段 4）是否生效——策略层"类别层优先"的开关。

    **为什么放在本模块**：防腐测试禁止 `mapping`/`stage` 被其它生产模块直接 import
    （唯一集成点就是本模块）⇒ 策略层（`_policy.py`）判断"是否走类别层"必须经此转手。
    回滚：`NOTIFY_REDESIGN_STAGE=3` ⇒ 本函数为假 ⇒ 策略层对**所有行**按旧的 `events` 匹配
    （即完整复原阶段 3 行为）。
    """
    return is_config_layers_enabled()

