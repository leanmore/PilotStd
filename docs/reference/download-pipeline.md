# 下载流程（openstd GB 全文 + cqis 重庆 DB50 全文）

> 本文是 `pilotstd/download/adapters/openstd_download.py` 的"文字映射"：描述**当前代码实际执行的下载链路**、两个历史事故点、以及守护这条链路的防回归测试。
> **2026-10-05（通知聚合 B1 · E1/E2）批次键**：**一次批量下载 = 一个批次**。`batch_download()` 现在通过
> `pilotstd/core/notification/batch.py::ensure_batch_key("dl")` 取键——**若外层有导入作用域**
> （导入入口 `with batch_scope("imp")`），则与查询/规范化/存档**共用同一个键**，整次导入收敛成一条；
> 没有作用域时按前缀生成（`dl-<uuid8>`，一次操作一个批次）。键经 `_notify_download_complete(..., correlation_id=...)`
> 进 `batch_download_complete` payload，再由 `notification._dispatcher.send_event` 搬到消息字段。
> 契约不变量由 `tests/test_notification_failed_items.py` 断言锁定（取用／透传／搬运／作用域共用四处缺一即红）。
> **旧描述（保留为沿革）**：`dl-<uuid8>` 形式的批次键并透传给 `_notify_download_complete(..., correlation_id=...)`，进入
> `batch_download_complete` 的 payload；`pilotstd/core/notification/_dispatcher.py::send_event` 把 payload 的
> `correlation_id` 搬到 `NotificationMessage`（空值＝非批次路径）。该键驱动聚合器的**①批次键**
> （`correlation_id × notify_event`），使整批通知收敛为**同一条**；无键时走 **②日常键**（`notify_event × target_id`）。
> 契约不变量由 `tests/test_notification_failed_items.py` 源码级断言锁定（生成／透传／搬运三处缺一即红）。
> **2026-10-05（通知聚合 B1-1/B1-3）补充**：批量下载的**失败明细采集**落在 `pilotstd/download/engine.py`
> （`_collect_batch_stats` 的 `DownloadStatus.FAILED` 分支）——4 列口径 `standard_number`（`models.py:24`）/
> `standard_name`（取自 `task.query_result`，取不到填 `-`）/ `error_type`（由 `task.error_message` 关键词映射到
> `timeout`/`network`/`parse`/`not_found`/`unknown`）/ `error_message`（≤120 字符）；载体为
> `BatchDownloadStats.failed_items`（`models.py`，默认空列表 ⇒ 零行为变更），经 `_notify_download_complete` 的
> `batch_download_complete` payload 传出，最终落库 `notification_log.failed_items`（迁移 **v67**，TEXT 存 JSON）。
> G-031 映射：`pilotstd/download/` → 本文（改该目录下任何文件都必须同批同步本文，见 `docs/governance/gates.md` G-031）。
>
> **2026-10-16（下载适配器可达性缺陷）**：`engine.py` 的 `_find_adapter` 增加**按标准性质**路由，
> 并新增 `_no_adapter_message` 区分错误原因 —— 详见**第七节**。此前国标只有在 `source_site == "std_gov"`
> 时才可达唯一适配器，其余 20 个查询站点答出的国标一律报"没有匹配的下载适配器"。
>
> **2026-10-16（版权闸下沉到下载侧）**：`openstd_download.py` 新增 `parse_search_row()`
> 与 `_resolve_target()`，认 openstd 搜索页行内的「采」标记，命中即以 `ADOPTED_SKIP_MESSAGE`
> 收口、不进入验证码阶段；`engine.py` 把"适配器在下载阶段判定的采标"记为 `SKIPPED`
> （计 `skipped_adopted`）——详见**第 2.3 节**。起因：实测 4 个在案采标标准因由 `cssn` 作答
> 而 `is_adopted=False`，版权闸形同虚设。
>
> 代码基准：`pilotstd/download/adapters/openstd_download.py`（**486 行 @ 2026-11-07**；上一版 395 行 @ `ba9af616`）。<br>
> **行号会随代码漂移**：本文行号已按 2026-11-07 版本校准；定位时优先看函数名，不把行号当契约。

---

## 一、总览

下载一条标准的完整链路（代码位置见下文逐条）。下标的"步骤"编号沿用模块 docstring 的说法（那里把 [2]~[4] 拆成"取验证码图 / ddddocr 识别 / 提交 verifyCode"三步，故称 **6 步**）；按函数划分则是 5 步（`_visit_detail` / `_open_download_page` / `_handle_captcha` / `_fetch_view` + hcno 解析），`_do_download` 的 docstring 称"5 步链路"（`:226`）。两种说法指的是同一条链。

```
task ──► [0] 标识解析 + 版权闸（openstd 搜索页）  _resolve_target / _lookup_hcno / parse_search_row
     ──► [0'] 详情页预访问 newGbInfo?hcno=      _visit_detail
     ──►  ┌─ 每轮（_VIEW_ROUNDS = 2 轮）─────────────────────────────┐
          │ [1] 全文下载页 showGb?type=download   _open_download_page │
          │ [2] 验证码图 gc?_<ts>                 _handle_captcha     │
          │ [3] OCR 识别 4 位      ┐                                  │
          │ [4] 提交 verifyCode    ┘（每轮 2 次尝试）                 │
          │ [5] 取文件 viewGb?hcno=               _fetch_view         │
          └──────────────────────────────────────────────────────────┘
```

`hcno` 解析成功之前**不进入**验证码阶段；解析不到直接失败（`download()` 的 `if not hcno` 分支）。
**采标标准在第 [0] 步就收口**（见 2.3），同样不进入验证码阶段。

---

## 二、hcno：唯一的权威来源是 openstd 搜索页

### 2.1 来源与解析

| 环节 | 代码位置 | 说明 |
|------|---------|------|
| 搜索页 URL | `openstd_download.py:138-144`（`search_url`） | 由 `BASE_URL` 派生 → `{BASE_URL}/std_list_type`，即 `https://openstd.samr.gov.cn/bzgk/std/std_list_type` |
| 查询参数 | `openstd_download.py:179-190` | `p.p1=0&p.p2=<标准号>&p.p90=circulation_date&p.p91=desc` |
| 逐行解析 | `openstd_download.py:54-62`（`_HCNO_ROW_RE` / `_ROW_RE` / `_ADOPTED_RE`）、`88-124`（`parse_search_row` / `parse_hcno_from_search_page` / `_iter_search_rows`） | 匹配 `onclick="showInfo('<hcno>')"` 并**同时取出该行显示的标准号**；有 `<tr>` 时按行切分以取"采"标记，无 `<tr>` 的片段退化为逐锚点扫描 |
| 标准号归一 | `openstd_download.py:68-75`（`_norm_std_no`） | 去空白（含全角空格）、`—`/`－`→`-`、`／`→`/`、大写 |
| 解析入口 | `openstd_download.py:179-219`（`_lookup_hcno` / `_resolve_target`） | 顺序：`task.extra["hcno"]`（显式传入，供手工/GUI）→ openstd 搜索页；返回 `(hcno, is_adopted)` |

**必须逐行按标准号匹配，不能取页面第一个 `showInfo(...)`**（`:68-71` 的注释与 `parse_hcno_from_search_page` 的比较逻辑）：搜索页会同时返回多条结果，2026-09-26 实测搜 `GB/T 5310-2008` 时首条是 `GB 2024-2016`——取首条会把**别的标准**的全文当成该收藏的下载内容。

### 2.3 版权闸：采标标准在**下载侧**判定（2026-10-16 新增）

**为什么要下沉到下载侧**：采标判定是**逐查询站点各写一套**，权威判据只在 `std_gov`
（读官方表格的"采"字段，`std_gov.py:163-177`）；`csres`/`hbba`/`dbba` 只按**名称关键词**启发式
（`search_strategy.py:240` 的 `ISO/IEC/IDT/MOD/EQV/采标/采用`）；`njbz365` 读 `cybz` 字段；
**`cssn` 完全不判采标**。而 `/api/query` 走动态路由，实测作答的正是 `cssn`。

**实测（部署实例 v0.138.3，2026-10-16T22:07+08:00）** —— 项目台账在案的采标标准全部漏判：

| 标准号 | 线上 `source_site` | `is_adopted` | `is_downloadable` |
|---|---|---|---|
| `GB/T 7584.1-2026`、`GB/T 8335-2026`、`GB 20097-2025`、`GB/T 18663.6-2026` | `cssn` | **`False`** | `True` |

**openstd 自己的权威信号**（同一次请求即可拿到，不增加请求数）：

```
搜索页结果行： … showInfo('<hcno>');">GB/T 7584.1-2026</a></td>
                <td><span class="label label-warning" title="该标准采用国际标准">采</span></td> …
详情页：        该标准采用了ISO、IEC等国际国外组织的标准，由于涉及版权保护问题，本系统暂不提供在线阅读服务。
```

因此 `parse_search_row()` 返回 `(hcno, is_adopted)`：按标准号命中该行后，**在同一行内**匹配
`label-warning` + `采`（或 `该标准采用国际标准`）。`download()` 拿到 `adopted=True` 即
`task.error_message = ADOPTED_SKIP_MESSAGE` 并返回 `None`，**不进入验证码阶段**。

**引擎侧配套**（`engine.py` 的 `download_single`）：适配器返回空内容且错误文案为
`ADOPTED_SKIP_MESSAGE` 时记为 `DownloadStatus.SKIPPED`（而非 FAILED），
使批量统计走 `skipped_adopted`、收藏链按"业务终态"处理——与查询阶段就判定采标的路径同口径。

**实测（真实站点，2026-10-16）**：`parse_search_row` 对上述 4 个标准均返回 `adopted=True`，
对照组 `GB 2894-2025` 返回 `False`；`download()` 对采标标准返回 `None`、错误文案为
`采标标准，版权受限，自动跳过`、**验证码未被调用**。

> ⚠️ 与 2.2 的分工：2.2 说"不信任查询结果的 pid"；本节说"不单独信任查询结果的 `is_adopted`"。
> 两者同源——**查询流程与下载流程的判据不共享**，下载侧的判定必须在下载侧自证。

### 2.2 ⛔ 禁用 `std_gov` 查询结果的 `pid` 当 hcno

`pilotstd/query/adapters/std_gov.py`（查询流程）产出的 `pid` 与下载流程需要的 `hcno` 是**两个不同的标识**，openstd 下载侧**不识别 pid**。

实测事实（`openstd_download.py:27-33` 记录，2026-09 现场）：请求 `newGbInfo?hcno=<pid>` 的响应，与"空 hcno"和"损坏 hcno"的响应**逐字节相同** ——

```
sha1 = b93e289a82d884a4    响应长度 = 18610 字节（三者一致）
```

因此代码**刻意不回退** `task.query_result.hcno`：回退只会让失败推迟到验证码之后，并**伪装成"验证码问题"**（`_resolve_target` 的 docstring 明写这一点，`_lookup_hcno` 的告警文案也点名"std_gov 的 pid 不是 hcno，禁止回退使用"）。

同理，`download()` 在解析不到 hcno 时给出显式错误文案（`if not hcno:` 分支）：

```
无法获取下载标识(hcno): <标准号>（openstd 搜索页未匹配到该标准号；std_gov 的 pid 不能当 hcno 用）
```

### 2.2.1 字段陷阱：`QueryResult.hcno` 不是“openstd hcno”的同义词

- `pilotstd/query/models.py:25-26` 的历史注释仍写“新平台 hcno = std_gov 查询结果的 pid，直接用于下载”——**这是历史错误假设**，与当前下载实现和测试相反。
- `QueryResult.hcno` 在 `hbba` / `njbz365` 中另有用途（站点详情 ID），是**按站点解释的通用字段**，不是 openstd 下载标识。
- 下载侧**禁止**读取 `task.query_result.hcno`；唯一合法来源是 `task.extra["hcno"]`（手工/GUI 显式传入）或 openstd 搜索页按行匹配。
- 行为契约由 `tests/download/adapters/test_openstd_download.py::TestHcnoResolution::test_query_result_pid_is_not_used_as_hcno` 锁定（49 passed 中包含）。
- 该历史注释本身仍需清理；在未批准代码变更前，先以本文为准。

---

## 三、端点族：`/bzgk/std/*`，不是 `/bzgk/gb/*`

`BASE_URL = "https://openstd.samr.gov.cn/bzgk/std"`（`openstd_download.py:135`），全流程 6 个请求全部落在该命名空间：

| 请求 | 路径 | 代码位置 |
|------|------|---------|
| 搜索页 | `/bzgk/std/std_list_type` | `:144` |
| 详情页 | `/bzgk/std/newGbInfo?hcno=<H>` | `:250` |
| 全文下载页 | `/bzgk/std/showGb?type=download&hcno=<H>&request_locale=zh` | `:272` |
| 验证码图 | `/bzgk/std/gc?_<毫秒>` | `:413` |
| 提交验证码 | `POST /bzgk/std/verifyCode` | `:462` |
| 取文件 | `/bzgk/std/viewGb?hcno=<H>` | `:318` |

**为什么不能退回 `/bzgk/gb/*`**（`openstd_download.py:21-25`，2026-09 起站点迁移）：

- 旧路径对 **GET** 是 301，`requests` 自动跟随 → 表面上"还能用"；
- 旧路径对 **POST** 是 301 → `requests` 会把请求**降级为 GET**，**表单体被丢弃** → `verifyCode` 恒返回 `error`。
- 被丢弃的正是验证码文本，**与 OCR 准确率无关**。生产日志 2026-09-24~26 连续 **15 次** `verifyCode 结果: error`、**0 次** `success`，即此因。

代码里两处把这条钉死：`BASE_URL` 上方的注释（`:88`）与 `TestEndpointPathGuard`（见第六节）。

---

## 四、完整步骤链（按代码实际顺序）

### [0] hcno 解析 —— `_resolve_target` / `_lookup_hcno`（`:209-219` / `:179-207`）

见第二节。`_resolve_target` 先取 `task.extra["hcno"]`，否则 `_lookup_hcno` 查 openstd 搜索页。失败即返回 `None`，不进入验证码阶段。

### [0′] 详情页预访问 —— `_visit_detail`（`:245-263`）

`GET {BASE}/newGbInfo?hcno=<H>`，作用有二：

1. **建立会话**（后续请求沿用同一 `requests.Session` 的 cookie）；
2. **提前暴露失效 hcno**：若响应 200 但页面里查不到该标准号，打 warning（`:200-206`）——`pid`/空/篡改 hcno 都会命中这条（服务端返回同一张"标准不存在"的壳页面）。

返回详情页 URL，供后续请求当 `Referer`（浏览器点击链路同款）。该步失败**不致命**（`:251-255` 捕获异常后继续）。

### [1] 全文下载页 —— `_open_download_page`（`:265-279`）

```
GET {BASE}/showGb?type=download&hcno=<H>&request_locale=zh     Referer: 详情页
```

**这一步不可跳过。** 站点自身 JS 里写着后续动作 `window.location.href = "viewGb?hcno=" + hcno`，适配器按站点自身顺序执行。

对照实验（2026-09-26 实测，GB/T 5613-2026）：

| 序列 | 结果 |
|------|------|
| 跳过全文下载页（直接 gc → verifyCode → viewGb） | 200 + **0 字节** |
| 走完整序列（下载页 → gc → verifyCode → viewGb） | **251074 字节** PDF |

不打开该页偶尔也能成功，但**新会话首下必空**（`:268-270` 的注释）。

### [2] 验证码图片 —— `_handle_captcha`（`:399-486`）

```
GET {BASE}/gc?_<毫秒>     Referer: 全文下载页
```

期望 `Content-Type` 含 `image`；否则打 **error** 级日志"端点是否已迁移？"（`:421-429`）——端点迁移会在这一步第一时间暴露，而不是等到 `verifyCode` 报 error。

### [3] OCR 识别 —— `_handle_captcha`（`:399-486` 内）

`ddddocr.DdddOcr().classification(img_resp.content)`；`ImportError` 或任何异常都降级（`:433-442` 只打 warning，不抛）。
识别结果长度 ≠ 4 时走 `captcha_callback` 手工兜底（`:444-446`）。

### [4] 提交验证码 —— `_handle_captcha`（`:399-486` 内）

```
POST {BASE}/verifyCode     body: verifyCode=<4位>     Referer: 全文下载页
```

期望响应体恰为 `success`（`:379-380`）；返回非 `success` 且响应体像 HTML 或超长时打 error"端点可能已迁移"（`:381-387`）。

**每轮最多 2 次尝试**（`:411` 的 `for attempt in range(2)`）：第 1 次识别失败或提交失败时**换一张新图**重试，第 2 次仍失败才置 `验证码提交失败（已重试）`（`:483`）。

### [5] 取文件 —— `_fetch_view`（`:316-361`）

```
GET {BASE}/viewGb?hcno=<H>     Referer: 全文下载页     timeout=120s, stream=True
```

校验三件事：

| 校验 | 代码位置 | 失败文案 |
|------|---------|---------|
| HTTP 200 | `:326-333` | `viewGb HTTP <code>` |
| 非空（200 + 0 字节 = 会话未通过验证码，或该标准暂无全文） | `:337-341` | `viewGb 返回空内容（会话未通过验证码，或该标准暂无全文）` |
| `%PDF` 文件头 | `:354` | 兜底：`>1000` 字节且前 50 字节不含 `html` 也接受（`:356`）；否则 `viewGb 返回非 PDF 内容`（`:359`） |

并从 `Content-Disposition` 提取文件名写入 `task.extra["filename_from_header"]`（`:345-351`）。

### 任务持久化与启动重试（2026-11-07）

- `DownloadEngine.download_batch` 把每个任务写入 `task_queue`（`task_type=download`）；
- 启动时 `_retry_download_tasks` 调 `retry_pending()`，重试未完成且 `retry_count < max_retries` 的任务；
- 超过上限保持 `failed`，不会无限重试；
- 这是“任务不丢 + 自动重试”，不是 HTTP 断点续传。

### 尝试台账与清理语义（B5，2026-12-09，schema 89）

- `download_attempts`：`DownloadTaskStore.persist()` 在 failed/retrying/success/skipped
  时追加一行（task_id/standard/reason_code/error/attempted_at）；`task_queue` 仍是当前状态权威，
  尝试历史不被 upsert 覆盖；`load_attempts(task_id)` 是读侧。
- 任务中心“清除已完成”删除 completed/failed/cancelled，但**保留
  `task_type=download AND status=failed`**——下载失败列表与手动重试读同一张 `task_queue`，
  清掉会让失败记录消失；审计 `TASK_QUEUE_CLEAR` 带 `preserved_download_failures`。
- 边界：**不保留**已完成/已取消行；旧尝试历史不回填（升级前已丢失，不伪造）。

### 轮次与重试语义（务必区分）

`_VIEW_ROUNDS = 2`（`:65`），整轮循环在 `_do_download`（`:281-314`）：

- **整轮重试只在"验证码通过、但 `viewGb` 取到 0 字节/无效内容"时发生**（`:296-314`），第二轮 = `_open_download_page` → `_handle_captcha` → `_fetch_view` **全部重做**（重开下载页 → 重新要验证码）。第 2 轮多为"会话授权未落地"。
- **OCR 识别失败不消耗轮次**：`_handle_captcha` 内识别失败会 `continue` 换图重试（`:399-486` 内），两次都失败才置 `error_message`，`_do_download` 随即 `return None`（`:291-293`）——**不会**进入第二轮。
- 因此单条标准最多 **2 轮 × 2 次验证码尝试 = 4 次** `gc` + `verifyCode`。
- 每轮取到文件会打 info `viewGb 第N轮取到全文`（`:299-305`），用于现场统计"两轮是否够用"。
- 进入下一轮前会清空 `task.error_message`（`:311`），避免上一轮的失败文案假冒本轮结果。
- 验证码连续失败会走 `_register_captcha_failure()`（`:372-397`）：按 30s→60s→…→600s 指数退避，并发送 `captcha_backoff` 系统通知；退避期内 `_handle_captcha` 直接返回错误，不再请求源站。

---

## 五、历史事故（三次回归的完整链条）

### 5.1 相关提交（均已在仓内核实）

| commit | 日期 | 结论 |
|--------|------|------|
| `c574ccda` | 2026-05-26 | `fix: 恢复gb688下载流程—先showGb建立会话再viewGb下载+openstd搜索hcno`。**只改 `pilotstd/download/adapters/gb688.py`**（当时文件名，+216/-48）。新增 `OPENSTD_SEARCH = "https://openstd.samr.gov.cn/bzgk/gb/std_list"` 与 `_search_hcno()`；hcno 从 `showInfo('...')` 提取，正则 `showInfo\('([A-F0-9]+)'\)`。 |
| `70b631b4` | 2026-06-02 | gb688.py（+5/-4）：把 `_search_hcno()` 提到 `query_result.hcno` **之前**；新增注释"std_gov 的 pid 是新版格式，不可用于 gb688.cn 的 viewGb 直链"。 |
| `d6a56b11` | 2026-06-02 | gb688.py（+33/-15）：补"⚠️ 架构前提（已反复验证，禁止修改）"与"⚠️ 顺序不可改"。**但实测该提交的代码与本意相反**：注释写"顺序不可改"，diff 却把 `query_result.hcno` 兜底**挪到 `_search_hcno()` 之下成为无条件兜底**（旧写法 `if not hcno:` 缩进层级更深）——即"注释说要防的东西"正是这次改出来的。 |
| `f04f1b92` | 2026-06-03 | 文件已于 `f247cf2e`（2026-06-02 14:19）改名为 `openstd_download.py`。本提交（+?/-?，openstd_download.py 记 122 行变更）**保留** `_search_hcno()`，改用 `_try_extract_hcno(standard_number)` 按标准号搜索（含前缀变体回退），并把 pid 兜底换成 `resolve_hcno_from_pid(...)` 惰性获取。 |
| `f4f812e7` | 2026-06-04 | 见 5.2。 |

> 提示词里的 `c574ccda` 被描述为"可用的 `_search_hcno` 用 `/bzgk/gb/std_list`"——**实测：该提交确实用了这个 URL，但改的是 `pilotstd/download/adapters/gb688.py`（不是 `openstd_download.py`；后者改名发生在 `f247cf2e`）**。

> **历史 hash 说明（2026-10-28）**：本节及 5.2 引用的 2026-05~06 提交 hash 属旧仓库历史，在当前仓库不可达（`git cat-file` 可查到对象但不在 main 历史）；不逐处改写叙述，统一见 `docs/debt/03-open.md` A-18。

### 5.2 `f4f812e7`（新平台重写）：三处改动同时埋下隐患

`f4f812e7af887112f15bcf077bae57856a661321`（2026-06-04 13:42:20，`fix: 下载适配器重写 + pipeline入队去重——openstd新平台适配`），共 11 文件 +267/-271，其中 `pilotstd/download/adapters/openstd_download.py` 记 `358 ++++----`。

该提交的 message 自述"删除 `_search_hcno` 等死代码（301→167 行）"，实测 diff 三处关键改动：

| # | 改动 | 实测 diff | 后果 |
|---|------|----------|------|
| A | 删掉 `_search_hcno()` / `_try_extract_hcno()`（当时**可用**的 hcno 搜索：openstd 搜索页 `showInfo()` 逐行提取） | `-    def _search_hcno(...)`、`-    def _try_extract_hcno(...)`、`-    OPENSTD_SEARCH = ...`、`-    OPENSTD_DETAIL = ...` | hcno 失去权威来源 |
| B | hcno 来源换成 `query_result.hcno`（即 `std_gov` 的 **pid**） | `+    ⚠️ hcno 来源：std_gov 适配器查询结果的 pid 即新平台 hcno，无需额外搜索步骤。query_result.hcno 直接使用。`；`-            from pilotstd.query.search_strategy import resolve_hcno_from_pid` / `+            hcno = getattr(task.query_result, "hcno", "")`；`search_strategy.py` 里的 `resolve_hcno_from_pid` + `GB_DETAILED_URL` 同批删除（-33 行） | pid 不是 hcno（第二节实测）；失败被推迟到验证码之后并伪装成"验证码问题" |
| C | `BASE_URL` 写死成 `/bzgk/gb` | `-    BASE_URL = "http://c.gb688.cn/bzgk/gb"` → `+    BASE_URL = "https://openstd.samr.gov.cn/bzgk/gb"` | 端点迁移后 POST 遇 301 降级为 GET、body 丢失 → `verifyCode` 恒 error |

A + B + C 叠加 = **下载链长时间全量失败**：现场 2026-09-24~26 连续 **15 次** `verifyCode` 提交、**0 次** `success`（见台账 #21）。

### 5.3 修复

`532d994f`（2026-09-26，`fix(download): openstd 下载链路修复——新路径 /bzgk/std + hcno 权威来源（搜索页）`，3 文件 +390/-109）与 `62fba6ef`（同日，`hcno 解析器边界用例 + viewGb 轮次可观测`，2 文件 +84/-1）落地三项修复：hcno 回到 openstd 搜索页、端点族迁 `/bzgk/std/*`、新增「全文下载页」步骤。现场真实站点实测 9/9 下载成功。

> 这也是本文存在的原因：这三个事实此前**只存在于代码 docstring 与台账行里**——下一位维护者看不到全貌就会再改一次。

---

## 六、防回归测试（`tests/download/adapters/test_openstd_download.py`，49 个用例）

> 实测（2026-11-07）：`python -m pytest tests/download/adapters/test_openstd_download.py -q --no-header` → **49 passed**（49 tests collected）。<br>
> 下表保留 43 例基线；新增 6 例为采标标记/下载跳过，见 6.3。

> 下表测试行号为 2026-10 基线，新增/重排后可能漂移；**以测试类/方法名为准**。

### 6.1 三个契约测试（本节重点）

| 测试 | 位置 | 测什么 |
|------|------|--------|
| `TestHcnoResolution::test_query_result_pid_is_not_used_as_hcno` | `tests/download/adapters/test_openstd_download.py:129-144` | **pid ≠ hcno 契约**。构造"搜索页只返回别的标准号 + `task` 里带 `query_result.hcno="PID_FROM_STD_GOV"`"，断言：① `download()` 返回 `None` 且 `error_message` 含"无法获取下载标识(hcno)"；② `_handle_captcha` **一次都没被调用**（解析不到 hcno 不得进入验证码阶段）；③ mock server 日志里**没有 `/viewGb` 请求**（不得拿 pid 去下载）。—— 这条就是把 2026-09 事故（5.2 B）钉死。 |
| `TestHcnoResolution::test_search_row_number_must_match` | `tests/download/adapters/test_openstd_download.py:146-153` | **按行匹配契约**。搜索页只返回 `GB 2024-2016`（目标标准号是 `GB/T 1234-2020`），断言返回 `None` 且 `_handle_captcha` 未被调用 —— 防止"取首条"把**别的标准**全文当成本条下载。 |
| `TestEndpointPathGuard` | `tests/download/adapters/test_openstd_download.py:619-649` | **端点族契约**（类 docstring 写明 301 降级机理）。三个断言：① `test_base_url_is_std_namespace`（`:627-630`）直接断言 `OpenstdDownloadAdapter.BASE_URL.endswith("/bzgk/std")`，失败信息即"旧 /bzgk/gb 会 301，POST 体丢失导致 verifyCode 恒 error"；② `test_search_url_shares_base_namespace`（`:632-635`）断言 `search_url == f"{BASE_URL}/std_list_type"`（防止"端点改了、搜索页还指旧路径"的漂移）；③ `test_all_requests_use_std_paths`（`:637-649`）跑完整下载流程后断言 mock server 日志里**没有任何以 `/bzgk` 开头的硬编码路径**。 |

### 6.2 其余防回归/边界测试（逐个说明）

| 测试 | 位置 | 测什么 |
|------|------|--------|
| `TestHcnoResolution::test_missing_hcno_returns_none` | `:91-100` | `extra={}` 且无 `query_result` → `None` + "无法获取下载标识(hcno)" |
| `TestHcnoResolution::test_extra_none_returns_none` | `:102-111` | `extra=None` 时同样安全失败（不抛 `AttributeError`） |
| `TestHcnoResolution::test_hcno_resolved_from_openstd_search_page` | `:113-127` | 无显式 hcno 时确实去搜索页解析，并断言**最后一次 `/viewGb` 请求带的是搜索页解析出的那个 hcno** |
| `TestHcnoParser::test_picks_matching_row_not_first` | `:664-677` | 目标在第 2 行时必须返回第 2 行的 hcno（真实事故：搜 `GB/T 5310-2008` 首条是 `GB 2024-2016`），反向也成立 |
| `TestHcnoParser::test_no_match_returns_empty_not_first` | `:679-682` | 无匹配必须返回空串，不得退化为取首条 |
| `TestHcnoParser::test_empty_target_returns_empty` | `:684-687` | 空/全空白的目标标准号 → 空串 |
| `TestHcnoParser::test_normalization_case_and_spacing` | `:689-700` | 归一化：大小写、普通空格、全角空格、`—` 破折号、全角斜杠 `／` 都要能对上 |
| `TestHcnoParser::test_ignores_rows_without_matchable_number` | `:702-711` | 页面夹杂"查看详细"等非标准号锚点时不误伤 |
| `TestHcnoParser::test_short_or_non_hex_ids_ignored` | `:713-721` | hcno 必须是 16–40 位十六进制；`NOT_A_HCNO` 这类占位/脏数据不得被当成 hcno |
| `TestShowGbError::test_detail_page_connection_error_is_not_fatal` | `:162-178` | 详情页预访问网络异常**不致命**：仍走验证码 + viewGb 并成功 |
| `TestCaptchaFailure::test_ocr_fails_without_callback` | `:187-202` | ddddocr 返回空串且无 callback → 两次重试后置"验证码识别失败" |
| `TestCaptchaFailure::test_callback_returns_invalid_then_fail` | `:204-220` | callback 返回长度 ≠ 4 → 重试后仍失败 |
| `TestCaptchaFailure::test_verify_code_non_success_twice` | `:222-239` | `verifyCode` 两次非 `success` → "验证码提交失败" |
| `TestCaptchaFailure::test_ddddocr_import_error_falls_back_to_callback` | `:241-260` | `ddddocr` 未安装 → callback 兜底成功（`error_message` 保持空） |
| `TestCaptchaFailure::test_ddddocr_exception_falls_back_to_callback` | `:262-281` | `ddddocr` 抛非 `ImportError` 异常 → 同样降级到 callback |
| `TestCaptchaFailure::test_captcha_image_fetch_error` | `:283-291` | 验证码图片 GET 失败 → 立即"验证码图片获取失败" |
| `TestCaptchaFailure::test_verify_code_request_exception_then_retry` | `:293-312` | `verifyCode` POST 两次网络异常 → 失败 |
| `TestCaptchaFailure::test_verify_code_first_exception_second_success` | `:314-341` | `verifyCode` 第 1 次异常、第 2 次成功 → 通过 |
| `TestViewGbErrors::test_view_gb_network_error` | `:350-366` | `viewGb` 两轮都网络异常 → "PDF 下载请求失败" |
| `TestViewGbErrors::test_view_gb_empty_first_round_then_pdf` | `:368-395` | **轮次语义**：首轮空内容 → 自动重开下载页重试并成功；断言 `viewGb` 恰好被请求 2 次、`filename_from_header` 来自第 2 轮 |
| `TestViewGbErrors::test_view_gb_non_200` | `:397-406` | HTTP 500 → `viewGb HTTP 500` |
| `TestViewGbErrors::test_view_gb_empty_content` | `:408-417` | 200 + 0 字节 → "空内容" |
| `TestViewGbErrors::test_view_gb_non_pdf_small_html` | `:419-430` | 小体积（<1000B）HTML → "非 PDF" |
| `TestViewGbErrors::test_view_gb_large_content_with_html` | `:432-444` | >1000B 但前缀含 html → "非 PDF" |
| `TestViewGbErrors::test_view_gb_large_binary_no_html_returns_content` | `:446-458` | >1000B 且不含 html → 按有效内容接受 |
| `TestViewGbErrors::test_view_gb_content_disposition_filename` | `:460-476` | `Content-Disposition` 文件名写入 `task.extra` |
| `TestViewGbErrors::test_extra_none_gets_initialized_for_filename` | `:478-496` | `task.extra=None` 时先初始化再写文件名 |
| `TestDoDownloadCaptchaFail::test_captcha_fails_returns_none_from_do_download` | `:505-521` | `_do_download` 在验证码失败时**提前返回**（不继续 viewGb） |
| `TestContentDispositionVariants`（5 例） | `:529-564` | 文件名变体：单引号、无引号、带额外参数（`; size=456`）、有 `attachment` 无 `filename=`、无该响应头 |
| `TestFullDownload::test_full_download_happy_path` | `:573-586` | 完整 5 步链路正常通过，`error_message` 为空 |
| `TestCanHandle`（4 例） | `:594-612` | 路由判断：`source_site == "openstd_download"` 才接管；`std_gov`/空串不接管；`site_name` 契约 |
| `TestEndpointPathGuard`（3 例，已列于 6.1） | `:619-649` | 见 6.1 |
| `TestHcnoParser`（6 例，已列于上） | `:661-721` | 见上 |

> 计数口径：6.1 的 3 个契约测试 + 上表 33 行 = 去重后 **43** 个测试（上表中"（5 例）""（4 例）"各占一行但含多个用例；`TestEndpointPathGuard` 的 3 例与 6.1 重复列示）。

### 6.3 新增采标用例（2026-11-07 实测 49 例）

| 测试类 | 用例数 | 测什么 |
|---|---:|---|
| `TestAdoptedMarker` | 4 | `parse_search_row()` 能识别行内「采」标记；无标记不误判；多行中命中正确行；无 `<tr>` 的旧夹具也能解析 |
| `TestAdoptedSkipInDownload` | 2 | 采标标准在 `download()` 第 [0] 步直接跳过，**不进入验证码**；显式 `extra["hcno"]` 时不再查搜索页 |

> 合计：43 基线 + 4 + 2 = **49**，与 2026-11-07 实测 **49 passed** 一致。

---

## 七、适配器路由：按标准性质，不按 `source_site`

> 本节承载 2026-10-16 的下载可达性缺陷（外部使用方通过 `POST /api/download/import` 报入）。

### 7.1 `_find_adapter` 的三步顺序（`engine.py`，v0.227.0 起走能力服务）

| 顺序 | 判据 | 命中结果 |
|---|---|---|
| 1 | `task.source_site` **精确等于**某适配器 `site_name` | 该适配器（供手工/GUI 显式指定） |
| 2 | `capability_service.resolve(number, source_site)`：能力表（v77）优先，未命中回退代码规则；GB 家族按**标准性质**判定 | 能力里的适配器名（未注册则继续下一步） |
| 3 | `adapter.can_handle(task)` 兜底 | 实现为 `source_site == "openstd_download"` |
| — | 三步全落空 | `None` + `_no_adapter_message(task)` |

第 2 步的详细矩阵见**第九节**（能力表）；无 DB（如单测直接构造引擎）或表缺失时，
`capability_service` 内部的代码兜底与旧行为等价：GB/GB/T/GB/Z → `openstd_download`，其余无适配器。

**为什么必须有第 3 步**：`source_site` 是**查询路由的产物**（哪个查询站点先答出来），
而查询侧共有 24 个适配器（`pilotstd/query/adapters/`，`pilotstd/query/` 全目录不存在
`openstd_download` 这个值）。把"能否下载"绑在 `source_site` 上 ⇒ **同一部国标因路由落点
不同而时能下、时不能下**，而 `is_downloadable`（按 `not is_adopted` 算）却始终是 `True`，
两处判据自相矛盾。

**⛔ 不要退回"把映射表补全成 21 条"的写法**：那样会把 `njbz365`/`iso_gov` 等站点答出的
**国外标准**也路由到 openstd，使其从"没有匹配的下载适配器"变成"无法获取下载标识(hcno)"，
破坏 `tests/test_regressions.py::TestDownloadSourceSitePropagation::test_find_adapter_returns_none_for_foreign_standard`
钉住的"国外标准应返回清晰错误而非缺 hcno"契约。

**⚠️ 代号必须取 `raw_code`**：`_parse_result_number` 的 `code` 字段已去斜杠（`GB/T` → `GBT`），
而 `GB_CODES`（`pilotstd/core/std_utils.py`）存的是带斜杠的 `GB/T`；用 `code` 会让全部
GB/T 标准被误判成非国标（已由 `test_slash_codes_are_routable` 钉住）。

### 7.2 无适配器时的错误文案（`_no_adapter_message`）

| 情形 | 文案 |
|---|---|
| `task.query_result.is_adopted` | `采标标准版权受限（<标准号>, source_site=<站点>），无下载适配器` |
| GB 类但适配器未注册 | `国标 <代号> 未匹配到下载适配器（source_site=<站点>）：openstd 下载适配器未注册` |
| 其余（非国标） | `非国标标准（代号=<代号>, source_site=<站点>），无下载适配器` |

原实现两处（`fetch_bytes` 与 `download_single`）都硬编码"没有匹配的下载适配器"，
把"路由落在未接下载的站点"与"标准类型本就不支持"混成一句，**掩盖真实原因** —— 这是本次
缺陷排查耗时的直接原因，故改为可诊断文案。

### 7.3 现场实测与回归测试

- 现场（部署实例 `7c521a7b`，2026-10-16）：`POST /api/query` 对 `GB 2894-2025` 与
  `GB 2894-2008` **都**返回 `source_site=cssn`、`is_downloadable=True`、`is_adopted=False`；
  修复前 `_find_adapter(cssn)` → `None`（本地复现：`cssn` → `None`，`std_gov` → `openstd_download`）。
- **修复后端到端现网实测**（本地新代码 + openstd 真实站点，2026-10-16；部署实例仍是修复前代码，
  故此项只能在本地跑）：修复前会停在路由闸、永远到不了适配器，修复后
  ① `GB 2894-2025`（`source_site=cssn`）→ `success`，落盘 `GB 2894-2025 安全色和安全标志.pdf`
  **48,295,473 字节**（magic `%PDF-1.6`，走完 hcno 解析 → 下载页 → 验证码 OCR → `verifyCode` → `viewGb` 全链）；
  ② `AQ/T 9007-2019`（`hbba`）→ `非国标标准（代号=AQ/T, source_site=hbba），无下载适配器`（不发起下载）；
  ③ 采标 `GB/T 7584.1-2026`（`cssn`）→ `采标标准，版权受限，自动跳过`（**版权闸未被本次修复放开**）。
- 回归测试：`tests/test_regressions.py` 的 `TestDownloadAdapterRoutingByStandardNature`（6 例）
  与 `TestNoAdapterErrorMessage`（3 例）。

> 实测：`python -m pytest tests/test_regressions.py -q --no-header` → **35 passed**。

---

## 八、维护须知

> **2026-11-08（U2）**：`task_store` 的 `task_id` 是“站点 + 标准号”的去重指纹，非安全用途；
> `hashlib.sha1(..., usedforsecurity=False)` 仅消除 bandit B324 告警，行为不变。

1. **改 `pilotstd/download/` 必须同批改本文**——G-031 已挂映射（`docs/governance/gates.md` G-031），否则 pre-commit 直接 FAIL。
2. **不要"清理死代码"式删 `_lookup_hcno` / `parse_hcno_from_search_page`**——它们是 `f4f812e7` 删过一次的可用实现（5.2 A）。
3. **不要把 `BASE_URL` 改回 `/bzgk/gb`**（3 与 5.2 C）。
4. **不要给 hcno 加 `query_result.hcno` 兜底**（2.2 与 5.2 B）；`TestHcnoResolution::test_query_result_pid_is_not_used_as_hcno` 会拦住。
5. **不要把版权闸退回"只信 `query_result.is_adopted`"**（2.3）：采标判定逐查询站点各写一套，
   权威判据只在 `std_gov`，而动态路由常落到 `cssn`（实测 4/4 漏判）⇒ 下载侧必须自己认
   openstd 搜索页的「采」标记。回归测试：`TestAdoptedMarker` 与 `TestAdoptedSkipInDownload`。
6. **`ADOPTED_SKIP_MESSAGE` 的定义在 `pilotstd/download/models.py`**（叶子模块）：适配器要用它，
   从 `engine` 导入会成环。`engine.ADOPTED_SKIP_MESSAGE` 仍可导入（再导出，向后兼容），
   既有调用方（`tasks/favorite_download.py` 等）无需改动。
7. 修改后至少跑：
   ```bash
   python -m pytest tests/download/adapters/test_openstd_download.py tests/test_download.py -q
   python scripts/check_g_031_docs_sync.py
   ```

- **2026-10-18（D-17）**：`download/session.py` 的 `request` 覆写与 `requests.Session.request` 签名不完全一致（仅注入默认 timeout），以 `# type: ignore[override]` 标注；运行行为不变。

> **A-21 3b-2（2026-11-01）**：下载完成通知接收 NotificationContext；engine/facade 透传，桌面 worker 固定 user=1。


> **2026-11-04 落盘防线（D2-1/D2-2）**：`DownloadEngine._save_file` 增加**内容二次校验**
> （`.pdf` 必须 `%PDF-` 开头，`.doc/.docx` 不小于 512 字节），不合格直接 `FAILED` 并保留具体
> 错误文案（不再被“文件保存失败”覆盖）；落盘改为 `.part` + `flush/fsync` + `os.replace`
> 原子替换，写一半失败会清理临时文件，不再留下残文件。采标判定（`query/search_strategy`）
> 由裸子串改为**词边界正则**，`MODBUS`/“采用…方法”不再被误判为采标而永久跳过下载。
> 契约：`tests/test_download_integrity.py`、`tests/test_adoption_regex.py`。

> **2026-11-05 启动清理 .part**：`DownloadEngine.__init__` 调用 `cleanup_stale_parts()`，删除下载目录中
> mtime 超过 1 小时的 `*.part`（1 小时内可能仍在下载，保留），避免中断残留在重启后长期堆积（C-3）。

> **2026-11-06 验证码退避（阶段 6）**：openstd 下载验证码连续失败按 30s→600s 指数退避，
> 并发送 `captcha_backoff` 系统通知，防止被源站按 IP 风控。

> **2026-11-19 注释语言规范化（G-012 [LANG] 收口）**：本目录注释里的英文普通词改为中文、
> 裸小写标识符加反引号；仅注释与 docstring 变更，AST 归一化比对无代码变化（全仓 504 行，见 27 #81）。

## 适配器错误必须可区分（2026-11-23，NEW-12 / NEW-13）

**NEW-12（energy fallback）**：`energy.py` 在首页用主链接 + `FALLBACK_URLS` 轮询，
原 `except Exception: continue` 吞掉所有异常（含 DNS/TLS/编码）。最终只报
「第 1 页请求失败（含 fallback，status=None）」，**站点不可达与代码 bug 无法区分**。
修法：记录最后一次异常，warning 里带上 `type(e).__name__: e`。

**NEW-13（jjg / energy 的 JSON 解析）**：`resp.json()` 失败时直接 `break` 且无日志。
站点返回 HTML 错误页时会**静默返回 0 结果**，看起来像「没查到」。
修法：补 `warning`，明确区分「无结果」与「解析失败」。

**守护**：G-050 的 continue/break 档已覆盖这两类（2026-11-23 补）。

## 下载结果携带后端解析字段（2026-11-24，P1-C1）

**背景**：Web 五段式的「归档」一步由前端 `buildArchiveItems` 组装归档项，
此前它用**前端自己的正则** `standardParser.parseStandardNumber` 解析下载件的标准号。
该正则只认「字母代号 + 数字 + 分隔符 + 四位年份」，对 API（`API STD 610`）、
ASME（`ASME B16.5-2020`）、BPVC 等编号 **38/40 解析不出** → 解析失败即 `continue` **静默跳过归档**，
下载件滞留在 `/standards` 根目录（数据丢失，只在浏览器 console 留一条 warn）。

**修法（避免前端成为第二套口径）**：`/api/download/import` 与 `/api/download` 的
`results[]` 新增四个**后端解析字段**（由唯一口径 `parse_std_number` 生成）：

| 字段 | 含义 | 解析不出时 |
|---|---|---|
| `logical_code` | 原始代号（如 `GB/T` / `ASME` / `API`，取 `raw_code` 保留格式） | `""` |
| `number` | 主编号 | `0` |
| `year` | 年份 | `0` |
| `num_prefix` | 编号前缀（ASME `B` / API 类型词 `STD`） | `""` |

前端 `buildArchiveItems` 改为**优先消费**这四个字段，仅在其缺失（旧接口/解析失败）时
回落前端正则。回归：`tests/test_api_download_import_quality.py`（3 例）、
`web/src/utils/taskPipeline.test.ts`（3 例，含「回退实现即红」对照）。

**注意**：BPVC 的册/篇字母写在 `num_suffix`（前端归档项暂不消费该字段），
`get_full_number()` 的罗马分支不补点号，属已知边界（见 core 模块文档）。

## 下载文件名保留类型词/卷册/后缀（2026-11-25，批次10 / P1-7.1 B-11）

**背景**：`DownloadEngine._resolve_target_path` 构造目标文件名时只把 `logical_code/number/year/part`
传给 `make_standard_filename`，**没传 `num_prefix`/`num_suffix`** → BPVC 下载件名变成
`ASME 8.1-2025.pdf`（卷/册丢失，`II.D` 与 `II.D.M` 有撞名风险），`API 6D-2021` 变成 `API 6-2021.pdf`。

**修法**：

- `make_standard_filename` 的编号段改为委托 `pilotstd/core/std_number_format.format_standard_number`
  （与归档键/`get_full_number` 同一实现）：BPVC → `ASME BPVC.VIII.1-2025.pdf`、`API 6D-2021.pdf`；
  无年份（`year=0`）不再拼 `-0`。
- 新增 `pilotstd/download/filename_parts.py`（`build_filename_fields`）集中从
  `task.standard_number` 提取字段（含 `num_prefix`/`num_suffix`），`engine._resolve_target_path`
  只做组装（避免 G-010 警告档文件继续增长）。

**回归**：`tests/unit/core/test_std_number_format.py::TestMakeStandardFilename`、
`tests/test_download.py`（目标路径计算复算 `_resolve_target_path`）。

## 编号表示边界（2026-11-25，批次 10 合并注记）

- 表示层唯一实现：`build_standard_number` / `get_full_number` 均委托 `core/std_number_format.format_standard_number`；
  新增编号拼接必须复用，禁止另手拼（否则会回归双前缀/双后缀/BPVC 丢卷册）。
- 联合标准 `API 579-1/ASME FFS-1`、`ASME A112.18.1/CSA B125.1`：解析两侧可正确识别，但查询 target
  字段模型不承载联合段（`/CSA B125.1`），当前 15/16；若需 16/16 要新增联合标准字段（schema 评估，另批）。

---

## 九、下载能力表：可下载性数据化（v0.227.0，迁移 v77）

> 设计依据：`docs/plans/2026-11-29-download-capability-table-design.md`（DB 表 vs 配置文件的结论）。
> 目的：聚合搜索结果行直接回答「能不能下载 / 用什么适配器 / 下载类型」，把原先散落在
> `engine.py` 的 `_QUERY_TO_DOWNLOAD_SITE` 与「GB→openstd」分支变成可运营的数据。

### 9.1 三表（迁移 `_migrate_v77_download_capability.py`）

| 表 | 关键列 | 说明 |
|---|---|---|
| `download_site` | `site_key` UNIQUE / `adapter_module` / `enabled` / `base_url` / `rate_limit_per_min` | 一个下载出口一行；当前 seed 仅 `openstd_download` |
| `download_type` | `type_key` UNIQUE（`full_text` / `metadata_only` / `requires_login` / `unsupported`） | 下载类型字典 |
| `site_download_capability` | `(site_id, std_type)` UNIQUE / `download_type_id` / `requires_hcno` / `enabled` / `failure_count` | 站点 × 标准类型能力矩阵 |

`schema_version` 76 → **77**（`pilotstd/core/db/_constants.py`）。迁移**幂等且可安全重入**：
建表全部 `CREATE TABLE/INDEX IF NOT EXISTS`、seed 全部 `INSERT OR IGNORE`——表已存在则跳过，
重复执行不重复插行；不 DROP/不 ALTER 既有表，回滚风险为零（最坏情况是保留未被读取的三表）。

### 9.2 seed 规则（能力矩阵）

| 标准类型（`std_type`） | 判定 | 下载类型 | requires_hcno | 适配器 |
|---|---|---|---|---|
| `GB`（GB / GB/T / GB/Z） | 可下载 | `full_text` | 1 | `openstd_download` |
| `industry`（HJ/SH/NB/JJG/AQ…）、`db`、`group`、`iso_iec`、`foreign`（ASME/API/ISO…）、`sample`（GSB）、`enterprise`、`unknown` | 不可下载 | `unsupported` | 0 | — |

> **2026-12-07 #11 增补（代码兜底，未改 seed/未升级 schema）**：`DB50`/`DB50/T`
> （重庆地方标准）由 `capability_service.CODE_TO_DOWNLOAD_SITE` 映射到第 2 下载出口
> `cqis_download`（`full_text`，`requires_hcno=0`）。迁移 v77 的 seed 仍是本表（openstd/GB），
> 表命中优先于代码映射；后续能力表维护批次补齐 `download_site`/`site_download_capability`
> 行后，本节映射只作表缺失/未命中时的安全网（详见第十二节）。

查询站→下载站映射仍只有一条 `std_gov → openstd_download`（唯一真相源
`capability_service.QUERY_TO_DOWNLOAD_SITE`）；迁移文件保存该映射的**快照**，由
`tests/test_download_capability_migration.py` 断言与 engine 现值一致（防 seed 与代码漂移）。

### 9.3 `capability_service.resolve(number, source_site, db)` 行为矩阵

| 输入 | 表命中 | 结果 |
|---|---|---|
| GB 家族（任意 `source_site`） | `(openstd_download, GB)` | `downloadable=True, type=full_text, adapter=openstd_download, requires_hcno=True` |
| `DB50` / `DB50/T`（任意 `source_site`，含空） | 表未命中 → `CODE_TO_DOWNLOAD_SITE` 代码兜底 | `downloadable=True, type=full_text, adapter=cqis_download, requires_hcno=False`（#11） |
| 非国标 | `(openstd_download, <分类>)`，或站点未映射 | `downloadable=False, type=unsupported, adapter=""` |
| 解析不出的标准号 | — | `unsupported`（不猜、不路由） |
| 表缺失 / 查询异常 / 未命中 | — | **代码兜底**：GB→openstd 全文；DB50→cqis 全文；其余无适配器（与旧 `engine` 分支等价） |

- 进程内缓存整张矩阵（TTL 60s、按 DB 路径分键、加锁）；未来 admin 写能力后调用
  `invalidate_cache()` 立即失效（本批无写端点）。
- `batch_resolve(numbers, source_sites, db)` 返回「标准号 → Capability」；空号/重复号只保留首次。

### 9.4 只读端点

`GET /api/download/capabilities?numbers=<逗号分隔>&source_sites=<逗号分隔，可选>`

- 鉴权：沿用全局 `AuthMiddleware`（登录即可；**只注册 GET，无写方法、不需要 admin**）；
- `numbers` 必填、最多 200 个（超过 400；空串 422）；`source_sites` 按下标对齐；
- 响应：`{"capabilities": {"<标准号>": {"downloadable": bool, "type": "...", "adapter": "...", "reason": "...", "requires_hcno": bool}}}`；
- 纯读：不写库、不下载、零外部网络请求。

### 9.5 engine 接入与「行为不变」

`_find_adapter` 改为：显式 `source_site` 精确匹配 → `capability_service.resolve(...)`（决定适配器名）→
`can_handle` 兜底。GB 与非国标的路由结果与旧代码分支一致（回归：`tests/test_download_engine_capability.py`，
含「有 DB（表命中）」与「无 DB（代码兜底）」的逐例等价断言）。**一处有意的边界收口**：
`std_gov` + 非国标在旧实现里会先命中映射返回 openstd（随后以缺 hcno 失败），现按 `unsupported`
返回无适配器，与 §7.1「不要把国外标准路由到 openstd」的既定意图一致。

### 9.6 前端徽标

聚合页结果行（合并视图与按站点分组视图）展示「可下载 / 仅元数据 / 需登录 / 无适配器」徽标
（组件 `web/src/components/DownloadCapabilityTag.vue`，三语键 `aggregate_search.capability.*`）。

- **数据来源（C-03，v0.245.0 起）**：优先用 `GET /api/query/aggregate` 的 items 内联字段
  `downloadable/download_type/requires_hcno`（后端 `_attach_capabilities` 批量解析，与本节
  能力服务同源）；**只有缺失项**（旧后端 / 能力服务降级为 null）才回退调用本节的批量端点。
- 标注请求失败**静默降级为不显示徽标**，不打断搜索/收藏/下载动作链。
- 回归：`web/src/components/DownloadCapabilityTag.test.ts`、`web/src/views/AggregateSearchView.test.ts`、
  `web/src/api/downloadCapabilities.test.ts`、`tests/test_query_aggregate_api.py::TestAggregateItemCapability`。

---

## 十、失败分类 + 重试队列（v0.229.0，推荐#6）

> 起因：下载失败原先只有一句自然语言 `error_message`，链路/前端/统计各自按关键词猜原因
> （`_collect_batch_stats` 的 `error_type` 映射是一套口径，收藏链又一套），无法回答
> 「这条失败该不该重试」「最近失败主要卡在哪个原因」。本节把失败原因归一为**稳定机器键**，
> 并把可重试项放进带指数退避的队列。

### 10.1 失败分类枚举与可重试判定（`pilotstd/download/failures.py`）

| `reason_code` | 含义 | 可重试 | 典型来源 |
|---|---|---:|---|
| `no_adapter` | 该标准类型没有下载适配器（能力边界） | ❌ | `engine._no_adapter_message`：非国标 / openstd 适配器未注册 |
| `requires_hcno` | openstd 搜索页取不到 hcno | ❌ | 适配器「无法获取下载标识(hcno)」；std_gov 的 pid 不能当 hcno |
| `adopted` | 采标标准，版权受限自动跳过 | ❌ | `ADOPTED_SKIP_MESSAGE`（查询阶段或下载阶段判定） |
| `network` | 连接/超时/DNS/TLS/代理等瞬时故障 | ✅ | `requests.Timeout` / `ConnectionError` / `Max retries exceeded` |
| `auth` | 鉴权/登录/验证码/会话授权失败 | ✅ | verifyCode 失败、`viewGb` 空内容（会话未通过验证码） |
| `not_found` | 标准或全文不存在 | ❌ | HTTP 404、「未收录」「未匹配」 |
| `other` | 其余未知失败（含落盘校验失败） | ✅ | 未知异常（引擎用 `logger.exception` 保留堆栈，不吞栈） |

- **判定口径只有一个**：`classify_task(task)` 优先用已打标的 `reason_code`；未打标时按
  `error_message` 关键词归一（表见 `failures._MESSAGE_RULES`），未知文案一律 `other`。
- **可重试是白名单**：`RETRYABLE_REASONS = {network, auth, other}`；
  `no_adapter` / `requires_hcno` / `adopted` / `not_found` **不占重试预算**。
- **引擎出口统一打标**：`download_single` 的所有返回点都经 `finalize_task(task)` 写
  `reason_code` + `retryable`（成功/普通跳过得到空串/False；采标跳过记 `adopted`）。
- **可读文案**：`failure_reason_text(reason)` 走 i18n 键
  `notification.failure_reason.<reason>`（三语齐备）；API 同时返回机器键与当前语言文案。
- **向后兼容**：`DownloadTask.reason_code` / `retryable` / `next_retry_at` / `queue_attempts`
  均有默认值；旧 `task_queue` 行无 `reason_code` 时，读取方按 `error_message` 兜底分类。

### 10.2 重试队列（`pilotstd/download/failure_queue.py`）

**两层重试口径不同，不要混用**：

| 层 | 触发 | 退避 | 预算 | 存活范围 |
|---|---|---|---|---|
| 引擎内 | `_execute_retry_batch` 同一次调用内 | 2s/4s（`2**n`） | `download.max_retries`（默认 2） | 单次请求 |
| **队列级（本节）** | 每次批量结束落库后 | **30s → 2min → 10min** | **3 次**（`MAX_QUEUE_ATTEMPTS`） | 跨请求/重启 |

- **不新增表/依赖**：队列状态写在既有 `task_queue`（`task_type='download'`）的 `result_json`：
  `reason_code` / `retryable` / `next_retry_at`（带时区 ISO）/ `queue_attempts`。
- **入队规则**（`prepare_task_for_persist`，由 `engine._persist_task` 在落库前调用）：
  仅 `FAILED` 且 `reason` 可重试、`queue_attempts < 3` 时写 `next_retry_at = now + 退避`；
  终态 / 不可重试原因写空串（不排队）。
- **消费规则**（`drain_due_retries`）：调度器每分钟跑一次 interval job
  `download_retry_drain`（`docker/scheduler.py`）；只消费 `next_retry_at <= now`、
  `queue_attempts < 3`、reason 可重试的行，重建任务后 `engine.download_batch` 执行；
  消费时 `queue_attempts += 1`，再次失败按下一档退避续排，预算用尽保持终态。
  drain 进程内加非阻塞锁，抢不到直接跳过（调度器与手动重试并发安全）。
- **启动补跑**：`DownloadEngine.retry_pending()`（既有）仍会重建未完成任务；
  `load_retryable` 同时恢复 `reason_code` / `queue_attempts`，不会重置历史预算。
- 调度粒度与退避值以 `failures.RETRY_BACKOFF_SECONDS` / `RETRY_QUEUE_INTERVAL_SECONDS` 为准；
  **不引入新依赖**（仅用既有 APScheduler interval job + SQLite task_queue）。

### 10.3 API 契约

**`GET /api/download/failures?limit=&reason=`（只读，admin）**

- 鉴权：`@require_role("admin")`（纯读：不写库、不重试、零网络请求）；
- `limit`：1~200（默认 20）；`reason`：可选，必须是 10.1 的枚举键之一（否则 422）；
- 响应：

```json
{
  "total": 7,
  "counts": {"no_adapter": 0, "requires_hcno": 1, "adopted": 1, "network": 3,
             "auth": 1, "not_found": 1, "other": 0},
  "recent": [{
    "task_id": "download:<sha1-16>", "standard_number": "GB/T 1-2020",
    "standard_name": "…", "reason": "network", "reason_text": "网络异常（连接/超时）",
    "retryable": true, "attempts": 1,
    "next_retry_at": "2026-11-29T20:31:00+08:00",
    "error": "connection reset by peer", "updated_at": "2026-11-29T20:30:00+08:00"
  }]
}
```

- `counts` **固定含全部 7 个枚举键**（无失败为 0，便于面板稳定取字段）；
  `reason` 只过滤 `recent`，`counts` 始终是全局口径。
- 数据源：`task_queue` 中 `status='failed'` 的最近 200 行；旧行无 `reason_code` 时按
  `error_message` 兜底分类。**不新增失败表**。

**`POST /api/download/failures/retry`（写端点，admin + 审计）**

- 请求：`{"task_ids": ["download:…"]}`（1~50 条；空 422、超量 400）；
- 语义：按 `task_id` 读取 failed 行 → 重置 `retry_count`/`queue_attempts`/`reason_code` →
  同步 `engine.download_batch` 执行 → 返回逐条结果（字段同 `/api/download` 的 `results`）；
- 审计：成功路径写 `write_audit(action="DOWNLOAD_RETRY_FAILURES",
  resource="/api/download/failures/retry", detail={requested,retried,task_ids[:20]})`；
  拒绝路径由 `require_role` 写 `ACCESS_DENIED`（既有机制）。
- 未知/非 failed 的 `task_id` 静默跳过（`retried` 只计实际执行数）。

**下载端点结果字段扩展**：`POST /api/download` 与 `POST /api/download/import` 的
`results[]` 新增 `reason_code`（默认 `""`）与 `retryable`（默认 `false`）——旧客户端忽略即可，
非失败任务保持默认值。

### 10.4 通知/日报：失败分组汇总（不逐条刷屏）

`BatchDownloadStats.failure_groups`（默认空列表）由
`failures.build_failure_groups(completed)` 生成：按 reason 计数 + 每类最多 3 个**样本标准号**，
按 count 降序。`batch_download_complete` payload 新增 `failure_groups` 键（事件规格
`payload_keys` 同批登记；e2e 的 `TRIGGER_KEYS` 同批更新）：

- 构建器（`_builders_batch_download`）有 `failure_groups` 时渲染**一行分类计数**
  （如「失败分类：网络异常×2；无下载适配器×1」）+ **一行样本**，并**不再**逐条渲染
  `details`（同一失败不重复刷屏；正文仍 ≤6 行）；
- 无 `failure_groups` 的旧载荷（收藏链等）保持原 `details` 渲染（零行为变化）；
- 日报聚合只是承载该消息正文，因此失败分组自动进入现有通知/日报，不需要第二套 builder。

### 10.5 回归与边界

- 测试：`tests/test_download_failure_classification.py`（分类矩阵 / 可重试 / 退避参数 /
  引擎出口打标 / 未知异常不吞栈 / 分组汇总 / 三语文案 / builder 渲染）、
  `tests/test_download_retry_queue.py`（mock 时间退避 / 到期 drain / 持久化 / 手动重试重置 /
  统计口径）、`tests/test_download_failures_api.py`（API 契约 / 参数边界 / admin 鉴权 / 写端点审计）；
  现有 `tests/test_download*.py`（172 例）零回归。
- **边界**：`auth` 与 `not_found` 在「`viewGb` 空内容（会话未通过验证码，或暂无全文）」这类
  歧义文案上归 `auth`（可重试）——宁可多试一次，也不因误判 `not_found` 提前放弃；
  该文案的最终真因仍以现场 `viewGb` 请求记录为准。
- 队列只消费**带 `next_retry_at`** 的行；历史 failed 行（本功能上线前写入）不会被自动重试，
  需人工点击手动重试入口（或等下次同标准下载时覆盖）。
## 十一、逐条状态模型：`pipeline_items`（v0.243.0，颗粒度审计批次3）

审计缺陷 D-01/D-04/D-05/D-06 的共同根因：下载/归档链路只有**批次计数**，页面上看不到
"哪条标准卡在哪一步、为什么失败、耗时多久"。本版不新建第二套运行体系，而是在
`pipeline_runs`（v26）下加**逐条子表**，四个业务阶段统一写入。

### 11.1 表结构（迁移 v80）

```sql
CREATE TABLE pipeline_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_id TEXT NOT NULL,                 -- 逻辑外键 → pipeline_runs.run_id
  standard_number TEXT NOT NULL,        -- 与扫描/查询阶段同一口径
  standard_name TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  stage TEXT NOT NULL DEFAULT '',       -- 最近阶段（query/download/normalize/archive/other）
  reason_code TEXT NOT NULL DEFAULT '', -- 稳定机器键（见 11.3）
  reason TEXT NOT NULL DEFAULT '',      -- 可读原因原文（失败时）
  duration_ms INTEGER NOT NULL DEFAULT 0,
  stage_history TEXT NOT NULL DEFAULT '[]', -- [{stage,status,at,duration_ms}]，最多 24 条
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE (run_id, standard_number)
);
```

索引：`(run_id, status)`、`(run_id, updated_at)`。**一标准一行**，状态推进用 UPSERT 覆盖；
阶段历史另存 JSON，避免为了"每阶段时间"把行数乘阶段数。

### 11.2 状态机（`pilotstd/task/item_status.py`）

| 状态 | 含义 | 所属阶段 |
|---|---|---|
| `pending` | 扫描入列，尚未查询 | query |
| `querying` | 查询中（长任务可见） | query |
| `found` | 查询命中 | query |
| `not_found` | 未命中/不可下载（业务终态，**不是失败**） | query |
| `downloading` / `downloaded` | 下载中 / 已下载 | download |
| `normalizing` / `normalized` | 规范化中 / 已规范化 | normalize |
| `archiving` / `archived` | 归档中 / 已归档 | archive |
| `failed` | 失败（`reason_code` 说明原因） | other（按上一阶段） |
| `skipped` | 业务终态跳过（采标受限/已存在/冲突等） | other |

成功侧终态 = `{archived, normalized, downloaded}`；失败侧 = `{failed}`；
`not_found`/`skipped` 是业务结论，不计入成功也不计入失败（批级判定见 11.6）。

### 11.3 失败分类 reason_code（D-01）

- **下载 7 类**（复用 0.229 `pilotstd/download/failures.py`）：
  `no_adapter / requires_hcno / adopted / network / auth / not_found / other`；
- **归档/规范化 7 类**（`pilotstd/task/item_status.py`）：
  `file_missing / permission / parse_error / move_error / timeout / conflict / other`。

分类顺序有意义（先"可操作原因"后"泛化原因"）：permission → file_missing → timeout →
network → parse_error → move_error → conflict → adopted → other；异常类型优先
（`PermissionError`/`FileNotFoundError`/`TimeoutError` 比文案更可靠）。生产样本
「归档超时：…（标准号无法解析: …）」按**超时**归类（用户处置 = 重试），不按解析失败。

**通知 4 列 `error_type` 兼容**：通知构建器当前只认
`{not_found, parse, network, timeout, unknown}`（闭合集由
`tests/test_notification_failed_items.py` 锁定，本 lane 不改 `pilotstd/core/notification/`），
故生产者侧映射到已登记取值，细分类写扩展键 `reason_code`。接线点见 §11.9。

### 11.4 写入点（四个业务端点）

| 阶段 | 端点 | 写入 |
|---|---|---|
| 扫描 | `POST /api/scan` | 每条文件 `pending`（无法解析标准号时用文件名占位，避免从明细消失） |
| 查询 | `POST /api/query` | 整批 `querying` → 逐条 `found` / `not_found` / `skipped`(adopted) |
| 下载 | `POST /api/download` | 整批 `downloading` → 逐条 `downloaded` / `failed(+reason_code)` / `skipped` |
| 规范化 | `POST /api/normalize` | 整批 `normalizing` → `normalized`；单条校验失败 `failed + parse_error` |
| 归档 | `POST /api/archive` | 整批 `archiving` → 按 organizer 结构化结果 `archived` / `failed` / `skipped` |

写入全部经 `docker/api/_pipeline.py` 的 `safe_mark_items()`：状态写入失败只记日志，
**绝不影响下载/归档主流程**（可观测性缺陷不能反过来搞挂业务）。

### 11.5 API 契约（只读，admin；G-051）

`GET /api/pipeline/{run_id}/items?status=&limit=&offset=`

```json
{
  "run_id": "…",
  "total": 12,          // 过滤后条数（分页用）
  "run_total": 40,      // 整次运行条数（= 各状态之和）
  "limit": 50, "offset": 0,
  "by_status": {"pending":0,"querying":0,"found":0,"not_found":2,"downloading":0,
                "downloaded":0,"normalizing":0,"normalized":0,"archiving":0,
                "archived":37,"failed":1,"skipped":0},
  "items": [{
    "standard_number": "GB/T 1-2020", "standard_name": "…",
    "status": "failed", "stage": "archive",
    "reason_code": "permission", "reason": "权限不足：文件被占用",
    "duration_ms": 12,
    "stage_history": [{"stage":"download","status":"downloaded","at":"…","duration_ms":0}],
    "created_at": "…", "updated_at": "…"
  }]
}
```

- `by_status`/`run_total` **始终是整次运行口径**，不受 `status` 过滤影响；
- `status` 非法 → 422；run 不存在 → 404；`limit` 上限 500（超出截断）；
- 端点只读：不写库、不触发下载/归档/通知，无审计写（G-051）。

**D-04 后端部分**：`GET /api/tasks` 的 `TaskItem` 新增 `result`（`result_json` 解析后的对象，
含 `standard_number/standard_name/reason_code/error_message/retry_count/next_retry_at/saved_path`），
空/损坏/非对象一律 `null`；旧客户端忽略即可。

### 11.6 批级 `partial`（D-05）

`batch_status` 由逐条汇总派生（`pilotstd/task/item_status.batch_status()`）：

- `failed == 0` ⇒ **completed**；
- `succeeded == 0`（且 failed>0）⇒ **failed**；
- 有成功且有失败 ⇒ **partial**。

归档是管道最后一个阶段，`POST /api/archive` 收尾时按逐条汇总把 `pipeline_runs.status`
写为 `completed/partial/failed`，并把 `item_summary`（total/succeeded/failed/skipped/
not_found/by_status/batch_status）写进 `step_results.archive`。**不改单条状态语义**，
`partial` 只存在于批级。

### 11.7 归档结构化逐条结果（D-06）

`OrganizerCore.organize()` 返回值新增 `result["items"]`：

```json
{"number":"GB/T 1-2020","name":"…","from":"/inbox/a.pdf","to":"/lib/GB/…pdf",
 "outcome":"moved","status":"archived","reason_code":"","reason":"",
 "duration_ms":12,"at":"2026-11-30T…"}
```

`outcome`：`moved / word_mirrored / failed / skipped_exists / dedup_skipped /
conflict_pending / skipped_no_source / skipped_pending`；`status` 是前端徽标分组
（archived/failed/skipped）。`details`（"a -> b" 字符串）**保留**，向后兼容既有消费方；
`POST /api/archive` 响应新增 `items` 字段。归档通知载荷同时带 `items` / `failed_items` /
`partial`（见 §11.9）。

### 11.8 前端（三语，D-04/D-05/D-06）

- `DownloadQueue.vue`（D-04）：行可展开 → 逐条明细（标准号/名称/状态徽标/失败分类/
  原始原因/重试次数/下次重试）；状态与原因一律 i18n，不显示机器键；
  原因映射唯一出处 `web/src/utils/failureReason.ts`（下载队列与管道明细共用）。
- `TaskView/PipelineBatchSummary.vue`（D-05/D-06）：终态时读 items 端点，
  有失败才显示「N 成功 / M 失败」（全失败 = danger「本批全部失败」）；点击打开弹窗 +
  状态筛选 + 逐条表。TaskView 只加一行标签（行数守 G-010）。
- `TaskView/PipelineItemsTable.vue`：状态徽标/失败原因/耗时列。
- i18n 新键：`download.queue.status.*`、`download.queue.expand.*`、
  `download.failure_reason.*`（14 类）、`task.items.*`（zh-CN / zh-TW / en 三语齐备）。

### 11.9 与通知的接线点（notif-hardening 合并后，主线完成）

本 lane **不修改** `pilotstd/core/notification/`（与 notif-hardening 同文件），已把结构化数据
准备好，待合并后由主线接线：

1. `archive_complete` 载荷已含 `failed_items`（每条扩展 `number` / `reason_code` / `reason`）、
   `items`（结构化逐条）、`partial`（bool）；
2. `_builders_archive._ERROR_TYPE_KEYS` 仍是 5 值闭合集：接 `permission/move_error/
   file_missing/conflict` 四个展示文案键（对应 i18n 已有
   `notification.archive_failure_reason.*`）后，失败明细"错误类型"列即可显示真实分类；
3. N-02 级别语义：`failed>0` 或 `partial` ⇒ warning，全部失败 ⇒ error（`event_spec_data`
   的 `levels` 同步声明）；本 lane 只保证载荷字段齐备，不改级别。

### 11.10 回归与边界

- 新增测试：`tests/test_pipeline_item_status.py`（状态/分类/partial/三语）、
  `tests/test_pipeline_items_store.py`（存储/迁移/分页/错误降级）、
  `tests/test_pipeline_items_api.py`（API 契约 + 四阶段写入 + partial）、
  `tests/test_archive_failure_types.py`（8 类归档错误映射 + 结构化逐条结果 + 通知载荷）、
  `tests/test_favorite_stage_machine.py`（D-02 阶段机）、
  `tests/test_download_failure_persist.py`（D-03 代码侧落库保证）；
  前端 `DownloadQueue.test.ts` / `TaskView/PipelineItemsTable.test.ts` /
  `TaskView/PipelineBatchSummary.test.ts` / `utils/pipelineRunView.test.ts`。
- **边界**：逐条下载 `duration_ms` 恒 0 —— 引擎未产出逐条耗时（改 engine 会撞 G-010 行数档），
  阶段时间以 `stage_history[].at` 为准；查询/规范化同理只有批次耗时（`step_results.*.elapsed_ms`）。
- `pipeline_items` **无自动清理**：历史 run 的逐条行会累积，后续按 run 保留窗口清理
  （删除接口已备 `delete_run_items`，本版未接定时任务）。
- 迁移号 **v80**（本 lane 原编 v79；整合到 0.242.0 主线时 N-01 通知级别落库已占 v79，故顺延）：
  `CURRENT_SCHEMA_VERSION` 79→80，文件名/函数名/注册键同步。

---

## 十二、第 2 下载出口：重庆 DB50（`cqis_download`，2026-12-07 #11）

> 背景：`docs/plans/2026-12-07-open-items-ledger.md` #11「非 GB 标准无下载适配器」。
> 本批落地**首个非 GB 下载出口**：重庆标准信息平台（`db.cqis.cn`）的 DB50 / DB50/T
> 地方标准全文 PDF（官方免费、无需登录/验证码/付费）。其余非 GB（AQ/HG/SH/ASME…）
> 仍无适配器——**不要**把本节当成"非 GB 全能下"。

### 12.1 代码与注册点

| 项 | 位置 |
|---|---|
| 适配器 | `pilotstd/download/adapters/cqis_download.py::CqisDownloadAdapter`（`site_name="cqis_download"`） |
| 导出/装配 | `pilotstd/download/adapters/__init__.py`、`pilotstd/download/__init__.py`、`pilotstd/manager/facade/_base.py::_init_download`（默认两适配器，各自独立 session） |
| 能力路由 | `pilotstd/download/capability_service.py`：`CQIS_DOWNLOAD_SITE` + `CODE_TO_DOWNLOAD_SITE`（`DB50`/`DB50/T` → `cqis_download`） |
| 查询侧联动 | `pilotstd/query/adapters/cqis.py`：`is_downloadable=not adopted`（此前恒 False） |
| 能力书 | `config/site_capabilities.yaml` cqis `supports_download: true`；`docs/reference/adapter-capabilities.md` 由 G-060 生成 |

### 12.2 下载链路（2026-12-07 真实联网逐跳确认）

```
task ──► [1] POST {BASE}/LocalStandard/GetDB50ShareList
              form: queryJson={"FinishCode": <标准号>, ...} + page=1 + rows=20
      ──► [2] rows[] 按 Project_FinishCODE 归一化精确匹配（不能取首行/别的版本）
      ──► [3] GET {BASE}{AttachmentUrl}（站内相对路径，含中文/空格）
      ──► [4] 校验 %PDF 文件头（或 >1000B 且非 html）→ 返回 bytes
```

- `BASE_URL = "http://db.cqis.cn"`（站点仅 HTTP）；
- 实测：`DB50/T 950-2026` → **218,475 B、`%PDF-1.7`**；`DB50/T 950-2019` → 703,796 B；
- **下载侧自证**：标识/附件地址由适配器自己重查列表接口获得，不依赖 `QueryResult` 字段
  （与 openstd 的 hcno 自解析同款思路，避免上游字段漂移导致下错文件）。

### 12.3 路由与能力判定（不改 schema）

- `engine._find_adapter` 第 2 步 `capability_service.resolve(number, source_site, db)`：
  - GB → openstd（表命中）；
  - `DB50`/`DB50/T` → `cqis_download`（**按标准代号，与来源站无关**：cqis/dbba/std_gov
    甚至手工无 `source_site` 都能路由）；
  - 其余非国标 → `unsupported`（`no_adapter`，与既有边界一致）。
- **迁移 v77 不可改**（P-106 校验和）+ 本批不改 schema ⇒ 能力表 seed 仍只有
  `openstd_download`；新出口走 `_fallback` 的代码映射，表命中优先（未来补表行后自动让位）。
- `_no_adapter_message` 对其它非国标仍是「非国标标准（代号=…），无下载适配器」，未改文案。

### 12.4 失败分类（复用 §十）

| 现场 | `task.error_message` 关键词 | reason_code | 可重试 |
|---|---|---|---|
| 检索/附件网络异常 | 请求失败/超时 | `network` | ✅ |
| 检索 HTTP 非 200 / JSON 损坏 | HTTP xxx / 解析失败 | `other` | ✅ |
| 未收录/未匹配 | 未匹配 | `not_found` | ❌ |
| 行存在但无附件 / 空内容 | 暂无全文 | `not_found` | ❌ |
| 非 PDF 内容 | 非 PDF | `other` | ✅ |

重试队列、`/api/download/failures`、审计、`pipeline_items` 逐条状态全部复用既有实现，
本批**未新增**任何 API/表/队列。

### 12.5 回归与边界

- 离线：`tests/download/adapters/test_cqis_download.py`（24 例：路由/行匹配/失败分类/
  内容校验/文件名头）、`tests/test_download_engine_capability.py`（DB50 路由 + 能力判定 +
  能力边界）、`tests/test_cqis.py`（`is_downloadable` 同步）。
- **不破 GB 链**：`tests/download/adapters/test_openstd_download.py` 全绿；`std_gov`+非国标
  仍 `unsupported`（`test_mapped_query_site_no_longer_misroutes_non_gb`）。
- **能力书/文档门禁**：G-059/G-060 同批；`gen_adapter_capability_doc.py` 的
  `DOWNLOAD_OUTLET` 文案同步两出口（`docs/governance/gates.md` v2.79）。
- **站点风险**：纯 HTTP（无 TLS，与查询适配器同源结论）；平台接口字段/路径改版会让本适配器
  以 `other` 失败（日志含"站点可能改版"），届时按 §十二 链路重新侦察，禁止凭记忆改端点。

## 2026-12-19 WR-01-I1 失败分类补充

- `download.failures` 新增 `REASON_OUTBOUND_BLOCKED="outbound_blocked"`，位于 `_MESSAGE_RULES` 最前，
  匹配 `[winerror 10013]`/`winerror 10013`/`wsaeacces`，不再落入旧 `auth` 的“权限”关键词；
  不加入 `RETRYABLE_REASONS`，不消耗重试预算。`notification.failure_reason.outbound_blocked`
  三语文案为“出站被拦截，检查防火墙”。
- 回归：`tests/test_stageb_pr3_regressions.py`（同码/不可重试/提示）与既有
  `tests/test_download_failure_classification.py`（其他原因分类与白名单不变）。

## 2026-12-19 注释治理阶段 B B3 注释同步

- 公告/下载链路的96条A注释批次（仅补why注释，无行为变更）。仅补分支意图 why 注释（说明触发/正常不进入/代价）；未改逻辑、格式化或重排。

## Win 收尾同步（2026-12-19）

- `download/engine.retry_pending` 新增可选 `on_start/on_finish` 生命周期回调，逻辑抽到 `download/retry_lifecycle.py`：仅当确有可重试任务才通知开始，结束把原 `BatchDownloadStats` 或失败 `None` 交回调；重试策略/顺序/每轮结果不变。`ui/runtime/retry_drain` 只有 online 才消费并接线回调，状态栏终态统一由 `download_terminal_status` 决定。

## WG-10 本地下载队列只读视图（v0.280.0）

- `pilotstd/download/local_queue_view.py`仅读`task_queue WHERE task_type='download'`；列字段+`result_json`负载投影。坏/非字典JSON不丢弃，payload_valid=False并计bad_payload；success与skipped分开；可重试失败只调用既有failure_queue.classify_message/is_retryable不重算预算。
- `download_queue_summary`始终统计全量，`list_download_queue`状态/关键词筛选只影响子集；纯读不取消/重试/删除/改预算。UI工具菜单独立只读Dialog。
