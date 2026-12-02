# Win 网络底座设计（B0.6，待拍板，2026-12-01）


> **架构更正（2026-12-02，重要）**：Win 端是**单文件便携版（Portable Exe）**，没有安装目录、无需 UAC/管理员、
> 不写注册表/服务；用户可放在任意有读写权限的目录运行。路径解析必须为
> `exe 同级 → %APPDATA%/PilotStd → %TEMP%/PilotStd` 逐级静默探测，全部失败才弹窗拦截并退出。
> 本文中任何"安装目录/Program Files/管理员提权"假设一律作废；三层边界以
> `docs/plans/2026-12-02-architecture-layer-matrix.md` 为准。

> **状态：已实现（v0.252.0，2026-12-02，分支 `feat/win-b06-network`）**；实现差异见文末「十、实施回写」。
>
> 定位：白皮书 §四 的落地设计（类/接口/状态机/测试）。B0.5=权限底座，B0.6=网络底座，
> 两者并行且都先评审再写代码。目标不是"给 Win 加个联网提示"，而是把
> **在线/降级/离线三态 + 重试消费 + 缓存兜底 + 错误分类**做成本地引擎的正式底座。

## 一、现状与根因（已核验）

| 事实 | 证据 | 影响 |
|---|---|---|
| 下载引擎有重试与指数退避（2s/4s） | `pilotstd/download/engine.py:163-167,205-224` | 仅"同一次调用内"短重试 |
| 失败队列记录 `reason_code/next_retry_at` | `pilotstd/download/failure_queue.py:5-71` | 可跨进程消费 |
| **Win 端无 retry drain 消费者**：只有 `docker/scheduler.py:399/447` 每分钟调 `retry_pending()` | `grep retry_pending` 仅 Docker | Win 失败下载写队列但永不重试（P0） |
| 查询缓存只"请求前命中"，失败不回落旧值 | `pilotstd/query/engine/_single.py:48-53` | 断网/站点全挂时本可离线看缓存却直接报错 |
| 站点冷却/轮转有，但 UI 无整体状态 | `pilotstd/query/rotator.py` | 用户只看到零散失败，无法判断"是我断网还是站点挂了" |
| `connection_refused` 等文案只在服务端通知工具 | `pilotstd/core/notification/_format_utils.py:49` | Win UI 无统一网络错误分类 |
| 无网络状态探测 | `pilotstd/ui` 无网络状态服务 | 无法驱动离线模式 |

## 二、架构

```
pilotstd/platform/network_state.py
  NetworkStateService（单例，事件广播）
      ├─ 探测源：QNetworkInformation/NetworkListManager(COM)（首选）→ socket 探测（降级）
      ├─ 站点反馈：QueryEngine/DownloadEngine 的失败分类 → notify_failure(site, reason)
      └─ 状态机 online / degraded / offline + 变更事件（供 UI/任务层订阅）

pilotstd/platform/offline_policy.py
  decide(action: QueryAction|DownloadAction) → Allow | Queue | ReadCacheOnly | RejectOffline

pilotstd/ui/runtime/retry_drain.py
  Win 进程内 QTimer(60s) → 在线时 download_engine.retry_pending()（与 Web 同源口径）

pilotstd/query/engine/_single.py（改造）
  网络失败 → 查 stale cache → 命中则返回 cache_result(stale=True, cached_at=...) + 标记后台刷新
```

### 状态机（转移条件）

| 当前 | 事件 | 目标 | 行为 |
|---|---|---|---|
| online | 连续 ≥N 站点连接失败/系统断网 | degraded → offline（阈值：系统层断网立即 offline；仅站点失败→degraded） | 新任务排队/降级提示 |
| online/degraded | 系统网络恢复 + 探测成功 | online | 5s 内消费积压 |
| offline | 探测成功 | degraded→online | 恢复排队任务（带 jitter 避免雪崩） |
| degraded | 连续成功 ≥M 次 | online | 撤销横幅 |

## 三、接口（Python 草案）

```python
# platform/network_state.py
class NetworkState(str, Enum):
    ONLINE = "online"; DEGRADED = "degraded"; OFFLINE = "offline"

@dataclass(frozen=True)
class NetworkSnapshot:
    state: NetworkState
    reason: str            # system_offline / all_sites_failed / partial / ok
    failed_sites: tuple[str, ...]
    since: float

class NetworkStateService:
    def snapshot(self) -> NetworkSnapshot: ...
    def subscribe(self, cb: Callable[[NetworkSnapshot], None]) -> Callable[[], None]: ...
    def notify_site_result(self, site: str, ok: bool, reason: str = "") -> None: ...
    def probe_now(self) -> NetworkSnapshot: ...   # 手动重试/测试用
```

```python
# platform/offline_policy.py
class Action(str, Enum): QUERY="query"; DOWNLOAD="download"; ANNOUNCE="announce"; OCR_DOWNLOAD="ocr_download"

class Decision(str, Enum): ALLOW="allow"; QUEUE="queue"; READ_CACHE_ONLY="read_cache_only"; REJECT="reject"

def decide(action: Action, snap: NetworkSnapshot, *, has_cache: bool = False) -> tuple[Decision, str]: ...
```

```python
# 查询结果附加字段（不破坏既有契约，只增字段）
QueryResult.cache_state: str = ""      # "" | "hit" | "stale"
QueryResult.cached_at: str = ""
```

## 四、行为矩阵（用户可感的定义）

| 场景 | 查询 | 下载 | 公告抓取 | UI |
|---|---|---|---|---|
| online | 正常 | 正常 | 正常 | 无横幅 |
| degraded（部分站点失败/冷却） | 继续可用站点，结果标注失败站点 | 正常（单站失败走失败队列） | 正常 | 黄色横幅："部分站点不可用：A/B（原因）" |
| offline（系统断网） | 只读：缓存 + 文件索引；新查询提示"离线模式" | 任务**排队不发起** | 跳过并延后 | 红色横幅 + "离线模式（只读）" |
| 恢复 | 自动恢复 | retry drain 5s 内消费积压（带 jitter） | 下个周期自动 | 横幅消失 + Toast"网络已恢复" |

## 五、文件清单（B0.6 实施）

| 文件 | 动作 | 说明 |
|---|---|---|
| `pilotstd/platform/network_state.py` | 新增 | 状态服务 + 探测 + 事件 |
| `pilotstd/platform/offline_policy.py` | 新增 | 行为决策（纯函数，易测） |
| `pilotstd/ui/runtime/retry_drain.py` | 新增 | Win 端 retry drain QTimer（在线才消费；数据目录用便携版解析后的实际 data 目录） |
| `pilotstd/query/engine/_single.py` / `_report.py` | 修改 | stale cache 回退 + `cache_state/cached_at` |
| `pilotstd/download/engine.py` | 小改 | 失败时 `network_state.notify_site_result()`；在线时才写可重试 |
| `pilotstd/ui/main_window`（状态栏/横幅） | 修改 | 三态横幅 + 手动重试入口 |
| `pilotstd/ui/core/handlers/_query.py`/`_download.py` | 修改 | 接入 offline_policy（离线排队/只读提示） |
| i18n 三语 | 修改 | 离线/降级/恢复/缓存过期/站点原因文案 |
| tests | 新增 | `test_network_state.py`、`test_offline_policy.py`、`test_retry_drain.py`、`test_query_stale_cache.py`、GUI 横幅测试 |

## 六、验收（必须可量化）

1. **断网模拟**（mock socket 失败/win 探测）：5s 内 UI 出现离线横幅；查询走只读缓存；下载任务进"排队中"而非失败；
2. **恢复**：网络恢复后 5s 内横幅消失，retry drain 消费积压（日志/任务中心可见），下载继续；
3. **降级**：单站点超时、其它站点正常 → 返回结果且横幅列出失败站点与原因，不判整批失败；
4. **stale 缓存**：先在线查一次 → 断网再查 → 返回 `cache_state=stale` + `cached_at`，UI 标注"缓存（可能过期）"；
5. **retry drain 与 Web 同源**：同一 `reason_code` 在 Win 与 Docker 的可重试判定一致（表驱动断言）；
6. **无回归**：`tests/gui` 全量、`tests/query`、`tests/download` 全绿；无阻塞 UI（事件循环探针）。

## 七、与 Web 的关系（对齐但不混用）

- **对齐**：失败原因码/可重试判定/积压窗口与 Docker 同源（共享 `failure_queue` 模块，不复制）；
- **不混用**：Win 无 HTTP 后端依赖（不调 Web API 做网络状态）；远端后端健康检查仅在"未来 Win 作为 Web 客户端"时启用，本批不做；
- **不做**：不实现 Web 的聚合投递/审计；不把服务端 retry drain 搬到 Win 之外再反向调用；
- **便携版**：不假设安装目录；retry 队列/状态持久化使用 `exe→APPDATA→TEMP` 解析后的 data 目录。

## 八、风险与回滚

- Windows 网络探测 API 兼容性：优先 `QNetworkInformation`（Qt6.4+），不可用降级 socket 探测；探测失败不阻断业务（默认 online）；
- 离线排队上限（如 500）与 TTL，防止无限堆积；用户可"取消排队"；
- 缓存回退可能给旧状态：强制刷新入口保留 + UI 明示 `cached_at`；
- 回滚：状态服务/策略均为新增模块，开关 `network.offline_mode_enabled=false` 可退化为现状行为。

## 九、拍板点

1. 三态定义（online/degraded/offline）与行为矩阵（§四）是否认可？
2. Win retry drain 用 QTimer 60s（与 Web 同频）可以吗？
3. 离线排队上限 500 + 24h TTL 是否可接受？
4. 便携版无后端概念：**不做 Web 后端健康检查**，网络状态只针对外网站点可达性/本地网络状态；确认？

确认后 B0.6 与 B0.5 并行编码，B1 查询语义随后/并行。


## 十、实施回写（2026-12-02，v0.252.0）

**与设计一致**：三态/阈值/行为矩阵/离线排队上限 500+24h/retry drain 60s/不引入 Web 后端健康检查；
stale 缓存回退返回旧值并标注 `cached_at`。

**实现差异（有意）**

| 设计 | 实现 | 原因 |
|---|---|---|
| `network_state.py` 首选 QNetworkInformation，不可用降级 socket | Qt 探测不可用/`PYTEST_RUNNING` 时使用注入的 socket 或恒在线探测源 | 便携版环境差异大；测试环境禁止真实网络，避免 GUI 用例变慢/受网络策略影响 |
| `decide(action, snapshot)` | `decide(action, snapshot, has_cache, use_cache)` | 离线查询需区分「有缓存只读」/「无缓存拒绝」，且不改变既有 `use_cache` 开关语义 |
| 下载排队「本地排队表可用 task_queue 或内存队列+JSON」 | 新增 `platform/offline_queue.py`（data 目录 JSON） | 不改 `task_queue` schema；便携版 data 目录可跟随 exe 移动 |
| `offline_policy.py` / `retry_drain.py` 位置（platform / ui/runtime） | 同设计 | 架构矩阵 §四：网络底座全部在 Desktop 层 |
| `defense_probe_report` 注入 `manager_provider` | 默认 None；Docker 调用方仍可直接传 `notification_mgr`（既有路径） | Core 不反向 import docker（V2） |
| UI 恢复「5s 内消费积压」 | 网络恢复立即补一次 drain（1s 后）+ 11s 周期 tick 兜底 | Timer 60s 周期本身不保证 5s；恢复事件补触发 |
| OCR 模型下载 | 仅策略层 `ocr_download → queue` + 单元测试 | UI 入口不在本批范围；避免扩大改动面 |

**验收证据**

- 三态/策略/排队：`tests/unit/platform/test_network_state.py`、`test_offline_policy.py`、`test_offline_queue.py`；
- retry drain：`tests/unit/ui/test_retry_drain.py`（fake timer，不依赖事件循环）；
- stale 缓存：`tests/unit/query/test_stale_cache_engine.py`；
- 错误分类：`tests/unit/core/test_network_errors.py`（与 `download/failures` 表驱动对齐）；
- V2：`tests/unit/query/test_defense_probe_no_docker.py`；
- 桌面接线：`tests/gui/test_network_banner.py`；`pytest tests/gui` 基线 1191 + 新增不回归。
