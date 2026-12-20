# 模块文档：查询适配器（Query Adapters）

| 属性 | 值 |
|------|-----|
| 模块路径 | `pilotstd/query/adapters/` |
| G-031 映射 | `pilotstd/query/adapters/` |
| 核心类 | `BaseAdapter` (ABC) |
| 适配器数 | 25（24 生产 + 1 Mock），非空行合计 **3,990** |
| 文件数 | 30 个 `.py`（25 个适配器 + 5 个基础设施文件，后者非空行 648） |
| 总行数 | **4,638** 非空行（= 3,990 + 648；2026-12-04 实测） |
| 状态 | 活跃 |

> **2026-11-14（A-33）**：`pilotstd/query/__init__.py` 删除 20 个 `_get_*_adapter` 懒加载函数——生产 0 调用、唯一消费者是测试自锁，且会绕过 `adapters/registry.py` 单一真相源。**适配器类统一从 `pilotstd/query/adapters/registry.py` 的 `ALL_ADAPTERS` 获取**，不要在本包再加同类 getter（`tests/test_query_init.py` 只保留顶层导出契约）。

## 模块职责

封装各标准查询网站的 API 调用，统一为 `QueryResult` 输出。每个适配器负责一个站点的搜索请求构造、响应解析、结果标准化。基类提供渐进式搜索策略和评分机制，子类只需实现站点特定的 `_search` 或 `_search_candidates`。

基类模块另有 `pick_best_result(candidates, search_term)`（2026-10-25 从 6 个适配器抽取）：精确匹配优先（按输入顺序取首个命中），否则取 `publish_date` 最新；6 个适配器的 `_search` 改为委托它，行为与原实现逐行等价。

## 适配器清单

> **站点列口径**：`get_search_url()` 运行时取值（代码**实际发出搜索请求**的地址），**不是标准来源域名**；`Mock` 无站点。
> 少数站点为 IP/非标准端口（`energy`、`ncha`），另有适配器的 URL 来自 registry/site_config 而非文件内字面量（如 `ahbz`）。

| 适配器 | 类名 | 站点 | 非空行 |
|--------|------|------|--------|
| 安徽标准 | `AhbzAdapter` | bzxx.ahbz.org.cn | 160 |
| API Webstore | `ApiWebstoreAdapter` | apiwebstore.org（Coveo POST） | 253 |
| ASME 商品目录 | `AsmeAdapter` | www.asme.org/api/products | 173 |
| 工程建设 | `CCSNAdapter` | www.ccsn.org.cn | 194 |
| 重庆标准 | `CqisAdapter` | db.cqis.cn（仅 HTTP） | 142 |
| 标准资源网 | `CsresAdapter` | www.csres.com | 262 |
| 中国标准服务网 | `CSSNAdapter` | www.cssn.net.cn | 116 |
| 电标备案 | `DbbaAdapter` | dbba.sacinfo.org.cn | 100 |
| 能源 | `EnergyAdapter` | 114.251.111.103:18080 | 171 |
| 工标库 | `GongBiaoKuAdapter` | www.gongbiaoku.com | 137 |
| 河北标准 | `HbbaAdapter` | hbba.sacinfo.org.cn | 172 |
| 国际标准（经 SAMR） | `IsoGovAdapter` | std.samr.gov.cn | 116 |
| 计量 | `JJGAdapter` | jjg.spc.org.cn | 136 |
| 交通 | `JTSTAdapter` | jtst.mot.gov.cn | 154 |
| 生态环境 | `MEEAdapter` | www.mee.gov.cn | 157 |
| 工信 | `MIITAdapter` | std.miit.gov.cn | 126 |
| Mock | `MockQueryAdapter` | —（mock/测试专用） | 96 |
| 文物 | `NCHAAdapter` | bz.ncha.gov.cn:9005 | 155 |
| 南京标准 | `Njbz365Adapter` | www.njbz365.cn | 156 |
| 自然资源 | `NRSISAdapter` | www.nrsis.org.cn | 197 |
| 食品安全国标 | `SPPTAdapter` | sppt.cfsa.net.cn:8086 | 121 |
| 食品安全地标 | `SPPTLocalAdapter` | sppt.cfsa.net.cn:8087 | 152 |
| 国家标准 | `StdGovAdapter` | std.samr.gov.cn | 204 |
| 铁路 | `TDPressAdapter` | biaozhun.tdpress.com | 121 |
| 团体标准 | `TTBZAdapter` | www.ttbz.org.cn | 219 |

> **行数口径**：非空行（`sum(1 for l in text.splitlines() if l.strip())`）。24 个生产适配器合计 **3,894**
> （另 Mock 96，适配器合计 3,990）；5 个基础设施文件（`base` 247、`registry` 74、
> `_njbz365_session_manager` 245、`_shared_ssl` 31、`__init__` 51）合计 **648**；
> 目录总计 **4,638** 非空行 / 30 个 `.py`。**2026-12-04（能力书 v3 lane）重算**，同批修正
> 「21 站/22 适配器」的旧计数并补 `api_webstore`/`asme`/`cqis` 三行。

> **重算命令**（复算请用同一口径；Git Bash 或 WSL）：

```bash
python - <<'PY'
import ast, importlib, pathlib
d = pathlib.Path("pilotstd/query/adapters")
for p in sorted(d.glob("*.py")):
    src = p.read_text(encoding="utf-8")
    nb = sum(1 for l in src.splitlines() if l.strip())
    classes = [n.name for n in ast.parse(src).body
               if isinstance(n, ast.ClassDef) and n.name.endswith("Adapter")
               and n.name != "BaseAdapter"]
    if not classes:
        print(f"{p.name}\tINFRA\t{nb}")
        continue
    if len(classes) > 1:
        print(f"!! {p.name} multiple: {classes}")
    mod = importlib.import_module("pilotstd.query.adapters." + p.stem)
    for c in classes:
        url = getattr(mod, c)().get_search_url() if c != "MockQueryAdapter" else ""
        print(f"{c}\t{nb}\t{url}")
PY
```

> **2026-10-05 类型标注级修正（G-031 联动，P2 步 B B1 收口）**：pilotstd/query/adapters/_njbz365_session_manager.py 的两处 params 由 dict[str, str] 标注为 **dict[str, Any]**（含 from typing import Any），以消除 mypy 因**跟随 import 链**对 Session.post(json=...) 值类型协变不兼容的判定；**运行期行为零变化**（纯标注）。该传递性扫描口径问题已登记 docs/technical-debt.md:419。

> **状态值字典（R14-4b / #32-B，2026-10-01）**：各适配器的状态字面量（`现行` / `即将实施` / `废止` / `已废止` / `作废` / `被代替` / `未知`）与各 `status_map` 归一化表已统一引用权威字典 `pilotstd/core/status.py` 的 `Status.*.value`（取代原中文字面量）。**归一化结果与取值集合不变**，仅消除散落的硬编码字符串。

> **编码回退的预期失败（2026-10-17，体检 D-8 第 5 批）**：`nrsis._decode_content` 的两次 `UnicodeDecodeError` 分支属**预期回退链**（UTF-8 → GBK → `errors="replace"`），不是吞错——已加注释明确，不纳入静默吞错治理。
> **第 11 批（同日）**：`dbba`/`hbba` 的 `act_date` 解析失败、`_batch_dispatcher` 的 `bucket_crash` 指标递增失败、`rotator.reset_all_cooldowns` 的 `adapter_state` 清理失败，均由 `pass` 改 debug；契约见 `tests/test_silent_error_observability_batch11.py`。

> **2026-11-08 替代标准字段日志（U34-B）**：`csres` / `hbba` / `njbz365` 的 `replaces` 解析保持 `debug`（字段缺失不阻断主查询，只影响路由判断），但按异常类型区分「网络请求失败 / 解析失败」并统一 `%s` 占位；`ttbz` 的 `safe_post` 已在重试耗尽/HTTP>=400 时 `warning`、`energy` 翻页且已有数据时上层已 `warning`，这两处保持 `debug` 并加注释，避免同一失败两条告警。契约见 `tests/query/adapters/test_adapter_log_levels.py` 的组 3/4 用例。

> **2026-11-08 适配器失败日志升 warning（U34-B）**：**24 处**「请求失败 / 非 200 / 业务码异常 / JSON 解析失败 / `dataList` 提取失败」由 `debug` 或**完全无日志**升为 `warning`（口径：站点 + 阶段 + 异常/状态码；查询词一律 `%r` 且截断 50 字符，URL 可直出）。涉及 `ccsn`（GET + 分页 POST + 2 处非 200）、`gongbiaoku`、`jjg`、`jtst`、`mee`、`nrsis`（重试耗尽 + 非 200）、`sppt`（请求 + 非 200 + JSON）、`sppt_local`（请求 + 非 200 + `dataList`）、`ttbz`（JSON）、`miit`/`ncha`（业务码，与同文件 HTTP/JSON 的 `error` 对齐）、`iso_gov`（JSON，原为静默）、`energy`（第 1 页全 fallback 失败）。契约见同一测试文件的组 1/2 用例。

> **2026-11-08 死分支清理与级别统一（U34-C2）**：① `energy._fetch_candidates` **删除**不可达的 `debug` 分支——第 0 页无数据时下方 `if not rows: break` 已退出，能进到 page≥1 必然 `all_rows` 非空 ⇒ 「翻页失败且一条都没拿到」永远不会发生；原位置改为注释说明，不再留"看起来有日志、实际跑不到"的代码。② `_njbz365_session_manager._do_request` 的三个 `except` **统一为 `error`**（原先「超时最终失败 error / 其他请求异常 error / JSON 解析失败**无日志**」三档不一致；按「请求最终失败仍是 error」的语义并轨，不再降级）；文案统一为「njbz365 会话 …失败: %s」。契约见 `tests/test_c2_log_levels.py` 与 `tests/query/adapters/test_adapter_log_levels.py`。

## 架构

```
BaseAdapter (ABC)
├── query_with_strategy()  — 5 步渐进搜索（完整号→空格回退→去前缀→去年份→代号变体）
├── _search_candidates()   — 子类重写以返回多结果
├── _post_process_result() — 结果后处理钩子
└── 抽象属性
    ├── site_name: str
    └── site_label: str

每个 Adapter 子类
├── _search() / _search_candidates()  — 站点特定搜索逻辑
├── _do_request()                     — HTTP 请求（可选）
└── 可选钩子
    ├── supports_replaces_detail: bool
    └── fetch_replaces_detail()
```

## HTTP 客户端与 SSL 复用（技术债 #22，2026-09-26）

12 个适配器各自在 `__init__` 构造 `httpx.Client`（签名统一为 `client: httpx.Client | None = None`，便于测试注入）。httpx 在 `verify=True`（默认）时会**为每个 Client** 调 `ssl.create_default_context()` → `load_verify_locations()` 重新加载整份证书包，本机实测单次 ≈1.3s；9 个默认校验的适配器各付一次 → `StandardManager()` 构造中位 **6.74s**，而生产侧有 12 处构造点，交互型操作会直接卡住界面。

修法：新增 `pilotstd/query/adapters/_shared_ssl.py`，暴露进程级单例 `default_ssl_context()`（`ssl.SSLContext`，加锁保证首次只加载一次）；9 个默认校验的适配器改为 `httpx.Client(verify=default_ssl_context(), ...)`。httpx 的 `_config.create_ssl_context()` 对 `isinstance(verify, ssl.SSLContext)` 直接 return，故传 context 后既不新建 context 也不加载证书包。**构造中位 6.74s → 0.036s**（min 0.035s；首次含一次 0.23s 的证书包加载）。

| 分档 | 适配器 | 处置 |
|------|--------|------|
| 默认校验（9） | `ccsn` / `cssn` / `gongbiaoku` / `jjg` / `jtst` / `miit` / `ncha` / `nrsis` / `tdpress` | 传共享 context |
| 自签名站点（3） | `energy` / `sppt` / `sppt_local` | **保持 `verify=False`**（刻意豁免；httpx 该分支本就不加载证书包） |

**不要**改成共享 `httpx.Client` 实例：Client 带会话状态（cookie、连接池、代理），多适配器共用会串会话；也**不要**给 `verify=False` 的三处传共享 context（会把自签名豁免变成强制校验，直接连不上）。

## 路由机制

搜索策略位于 `pilotstd/query/search_strategy.py`：

| 函数 | 作用 |
|------|------|
| `match_result()` | 将 API 返回结果与本地解析信息比对，返回 exact/newer/older/code_only/mismatch |
| `build_code_variants()` | 生成代号变体（如 GB→GB/T、DIN→DIN EN）用于渐进搜索 |
| `_exact_parse_match()` | 解析标准编号后逐字段比对 |
| `_fuzzy_text_match()` | 文本中模糊匹配代号+顺序号+年份 |

评分矩阵：`exact=100, newer=80, older=50, code_only=20, mismatch=0`

## 依赖关系

- `pilotstd.query.models.QueryResult` — 输出数据模型
- `pilotstd.query.search_strategy` — 匹配评分引擎
- `pilotstd.query.network` — HTTP 请求层（`safe_get`、`safe_post`）
- `pilotstd.core.std_utils.parse_std_number` — 标准号解析

## 查询引擎请求节流与测试模式

`pilotstd/query/engine/` 下的执行器（`_single.py`、`_mini_bucket.py`、`_csres.py`）在真实查询时按站点 `request_interval` 与桶间错峰间隔执行 `time.sleep`，避免对目标站点产生高频请求。

测试模式下（`PYTEST_RUNNING=1`，由 `tests/conftest.py` 的 `pytest_configure` 注入）跳过所有节流 sleep，保证测试不因等待而超时；CI 同时通过 iptables 硬阻断 + conftest socket guard 保证测试绝不真实出网（见 `docs/ci-lessons.md` §六）。

## 安全扫描备注（2026-11-08）

`_njbz365_session_manager` 的请求签名按站点协议要求使用 MD5；`energy` / `sppt` / `sppt_local`
对政府自签名站点保留 `verify=False`。三处均加 `# nosec` 并注明“协议要求 / 已评估”，
**无行为变更**，仅让 bandit HIGH 清零（U2）。

## 静默吞错收口（2026-11-09，U-3/U-4 批 3）

`pilotstd/query/adapters/base.py::_post_search_candidates` 的「搜索响应 JSON 解析失败」由
**无日志直接 `return []`** 改为 `warning`（文案带适配器名）——解析失败与「站点确实没有结果」
不再同形；返回值契约不变。

同批（不在本目录映射内）：`pilotstd/query/rotator.reset_all_cooldowns` 的
「清空 `adapter_state` 冷却记录失败」由 `debug` 升 `warning`——原实现失败后仍打印
「所有站点冷却已重置」，日志与实际状态相反。

## 查询缓存新鲜度（2026-11-09，P0-02）

`CacheRepository.get()` 的主表 `standard_info_cache` 仍按 `data_state='stale'` 拒绝命中；公告回退 `announcement_match` 补 TTL 守卫：

- `data_state='stale'` → 不命中；
- `expires_at` 可解析时优先；
- 缺失时按 `cached_at + active_ttl`（默认 30 天；`active_ttl<=0` 不按时间过期）兜底；
- 两个时间都缺失时保守命中（无法判断，不因脏行一刀切）。

`announcement/matcher.py` 写入的 `expires_at` 当前为 `NULL`，所以 TTL 实际靠 `cached_at`。回退过期后查询会回源；网络压力需在验证环境观察。回归：`tests/test_query.py`（5 条缓存三态 + 1 条 QueryEngine 全链）。

## 批次状态审计与读侧（P1-04 / B1，2026-12-09）

`pilotstd/query/engine/_batch_state.py`（B1 从 `_batch_dispatcher` 拆出，守 G-010）负责：

- `persist_batch_state(state, n, completed, status=..., reason_code=...)`：批次开始写
  `running`，成功写 `completed`，异常写 `failed + reason_code`；`batch_id` 主键覆盖，
  不膨胀。该表**仍不是断点续跑**，服务重启由 `docker/app.py` 收敛为
  `failed + reason_code=interrupted`，不恢复任何查询。
- `get_batch_state(batch_id, db=None)`：按 `batch_id` 读回终态行；`GET /api/query/batches/{batch_id}`
  是唯一 API 出口（只读诊断）。
- 历史口径（P1-04）保留：`batch_state` 早期只在完成时写 `completed`、无 SELECT；
  B1 起补 `running/failed/interrupted` 与读侧，但**不承诺**阶段重入或按批次恢复。

## 相关文档

- [管理模块](manager.md) — 适配器调用方（`StandardManager` 门面）
- [查询引擎](../../query/README.md) — 批量查询、路由、配额管理

- **零调用清理（2026-11-13，P2-03 批 1）**：删除 _constants.get_fallback_chain；_DEFAULT_FALLBACK_CHAIN 仍被 _routing 与测试使用。

## 溢出/配额语义修正（2026-11-15，P3-16）

- `QuotaManager.all_exhausted()`：判断全部站点批次配额是否耗尽，用于区分"空链"是配额问题还是无路由。
- `_overflow._process_overflow_item`：
  - `start` 只在主站**确实尝试过**（`item_chains` 记录）时跳过它；原判定 `_bucket_key` 恒等于 `chain[0]`，导致空链/未尝试也被跳过；
  - **单站链允许同站重试一次**（每条目上限一次，`_retried` 记录），失败后不再重试；
  - 空链且 v2 配额全耗尽 → `match_status="quota_exhausted"` + 指标 `quota_exhausted`；否则 `chain_exhausted`；
  - 适配器"未找到"哨兵（`error_message` 已设、`match_status` 空）按 NG 处理，不再记 `[LO]` 0 分。
- `_mini_bucket._process_single_query`：同样的哨兵判定，`[LO]` 只用于真实低分结果。
- 回归：`tests/test_p316_overflow_semantics.py`（4 例：哨兵=NG、真实低分仍 LO、单站重试一次、空链配额原因）。

## 引擎指标补充（2026-11-15，M1）

- `_mini_bucket._record_no_result` 与 `_overflow._try_overflow_site`：查询未找到（None/哨兵）
  计 `no_result`，与 `quota_exhausted`/`chain_exhausted` 并列；`build_standard_number`
  增加 `num_prefix` 供归档登记/核销（TSG Z8002-2022）。

## 适配器健康检查（2026-11-17）

- pilotstd/query/health_probe.py：21/24 站固定探针（`cqis`/`api_webstore`/`asme` 三个新站未纳入
  固定探针，见 `PROBES`/`PROBE_PENDING`），站点级适配器走 query_standards，
  搜索引擎型走 query_with_strategy（与主链同入口）；三态 found/no_result/error + 耗时，
  写结构化日志与 /app/data/health_probe.json。
- POST /api/adapters/health/run（admin）手动触发；dapter_health 每小时调度。
- 2026-11-17：探针按 standard_info_cache 的 exact 记录校准（10 站）；无 exact 缓存的 11 站标
  probe_pending，不计入 found/no_result，避免误报。
- 2026-12-16：`get_last_result` 只接受 JSON 对象作为缓存结果；文件内容为列表等非对象时返回 `None`，
  避免把非法结构当健康结果返回（mypy 2.5 类型检查补齐）。

- 2026-11-17：_collect_csres_results 对“csres 后台结果晚到、idx 已有 NG 结果”改为 found 覆盖，并补 _prog_ok；修复 API stats.found 与日志评分不一致。

- 2026-11-18：query_batch_parsed 在 _handle_overflow 之后**再次** _collect_csres_results；overflow 会把未命中项写 pending，晚到的 csres found 必须二次合并才能进入 stats.found。

- 2026-11-18：csres 日志改用 csres_state_text(result)，仅 is_found() 打“找到”；修复“not-found 被日志标成找到 评分=100”的误导。

## 注释语言规范化（2026-11-19）

- G-012 [LANG] 改为按词判定后，本模块注释里的英文普通词改为中文、裸标识符加反引号；
  仅注释与 docstring 变更，AST 比对无代码变化（全仓 504 行，见 27 日志 #81）。

## 适配器错误必须可区分（2026-11-23，NEW-12 / NEW-13）

**NEW-12（energy fallback）**：`energy.py` 在首页用主链接 + `FALLBACK_URLS` 轮询，
原 `except Exception: continue` 吞掉所有异常（含 DNS/TLS/编码）。最终只报
「第 1 页请求失败（含 fallback，status=None）」，**站点不可达与代码 bug 无法区分**。
修法：记录最后一次异常，warning 里带上 `type(e).__name__: e`。

**NEW-13（jjg / energy 的 JSON 解析）**：`resp.json()` 失败时直接 `break` 且无日志。
站点返回 HTML 错误页时会**静默返回 0 结果**，看起来像「没查到」。
修法：补 `warning`，明确区分「无结果」与「解析失败」。

**守护**：G-050 的 continue/break 档已覆盖这两类（2026-11-23 补）。

## 网络层 Session 生命周期（2026-11-23，NEW-38）

`safe_raw_get` / `safe_raw_post` 原实现每次 `requests.Session()` 后**直接 return，不关闭**，
公告附件下载 / OCR 路径高频调用会持续泄漏连接池。

修法：`with requests.Session() as session:`，但**必须先读 `resp.content` 再让 with 退出** ——
`requests` 的 `Response.content` 是惰性读取的，Session 关闭后未读取的响应体
无法再流式读取。先读一次会缓存到内存，之后调用方读 `resp.content` 命中缓存，
行为与原实现完全一致。

**守护**：`tests/test_resource_leaks.py`（验证 `__exit__` 被调用 + 响应体已读）。

## 代号噪音表扩展：API 类型词（2026-11-24，P1-7.1 B-6）

`search_strategy._strip_code_noise` 噪音表补 `SPEC/BULL/MPMS/TDB/PUBL/RP/TR`（`API STD 610` 等
此前被拼成 `APISTD`，搜索命中不到），并加 `len(code)-len(suffix) >= 2` 守卫，
避免 `ARP`/`TR` 这类真短代号被剥空。`Q` 不进噪音表——已在解析源头拆分，避免误剥以 Q 结尾的代号。
回归：`tests/test_std_utils_asme.py`（含 `_strip_code_noise` 用例）。

## v2 路由：团体标准与斜杠变体不可达修复（2026-11-24，P2 侦查发现）

**现象（实测 `get_route_chain`）**：

| 输入 | 修复前 | 修复后 |
|---|---|---|
| `T/CIESC 001-2019` | `['njbz365']`（**ttbz 永远选不中**，直落 L3 兜底） | `['ttbz']` |
| `T/CECS`（批量纯代号） | `['njbz365']` | `['ttbz']` |
| `NB/T 47016-2023` | `['gongbiaoku','hbba','ahbz','njbz365']`（energy 不可达） | `['energy']` |
| `HJ/T` / `TB/T` / `YD/T` / `DZ/T` / `JT/T` | 全部落 L2 通用兜底 | 分别命中 `mee` / `tdpress` / `miit` / `nrsis` / `jtst` |

**三处根因与修法**：

1. **`T/<组织>` 被当成纯关键词**：`_STD_PREFIX_RE` 要求 2~6 个字母，`T/CECS` 只有 1 个字母+斜杠
   → `std_type=None` → `is_keyword_query=True` → 跳过 L1/L2 直落 L3。
   修法：新增 `_T_GROUP_RE`（`^T/`）在通用正则前识别为 `"T/"`（与 `ttbz` 的
   `supported_types: ["T/"]` 对齐；`TB/T` 以 `TB/` 开头不受影响）。
2. **`NB/T` 推不出「能源」领域**：`energy` 声明 `industries: ["能源"]`，但
   `_STD_TYPE_TO_INDUSTRY` 只有 `NB`/`DL` → 单条查询 `std_type=NB/T` 推不出领域被过滤。
   修法：`_extract_industry` 增加**基码回退**（`NB/T` → `NB`）；
   `site_capabilities.yaml` 的 `energy` 补 `NB/T`/`DL/T` 声明（精确命中优先于基码）。
3. **斜杠变体系统性漏配**：真实标准号中 14+ 个族是 `<基码>/T`（HJ/T、TB/T、YD/T、DZ/T、JT/T…），
   而站点只声明基码。修法：`_route_l1` 改走 `_type_matches()`——**声明优先、未声明才按基码回退**。
   「已被任何站点声明的类型不做基码回退」这条守卫很关键：否则 `GB/T` 会落到只声明 `GB`
   的站点（过匹配，实测会破坏国标 L1 链 `std_gov→csres→cssn`）。

**回归锚点**：`tests/test_router_v2.py::TestGroupStdAndEnergyRouting`、
`::test_slash_variant_base_code_routing`、`::test_declared_types_do_not_fall_back`。
查询域广域回归 673 passed。

**未变**：`SH/T`/`JB/T`/`HG/T` 等**无特色站**的族仍落 L2 通用链（`hbba` 本身是 L2 综合站），
属正确行为；国标/行标/地标既有链不变。

## 新增重庆标准信息平台适配器 `cqis`（2026-11-24，P2 批次 A1）

**站点**：`http://db.cqis.cn/`（重庆市智慧市场监管一体化平台 — 地方标准信息公开）。
**为何值得接**：重庆 DB50 的**权威源**，且提供**全文 PDF 附件**（`AttachmentUrl`）；
现有 `dbba`（全国地标平台）只有题录、无全文。

**接口形态（实测）**：

| 用途 | 请求 | 说明 |
|---|---|---|
| 检索 | `POST /LocalStandard/GetDB50ShareList`（form-urlencoded） | `queryJson={"FinishCode": <标准号>, ...}` + `page` + `rows` |
| 详情 | `POST /LocalStandard/GetPublicInfo`（JSON body `{"keyValue": <id>}`） | **本适配器未调用**：列表已含所需全部字段 |

**关键坑（已落进适配器注释与测试）**：
1. **按编号检索要用 `queryJson.FinishCode`**，`BZName` 匹配的是**标准名称**（用编号搜 BZName 会 0 条）；
2. 响应 **`total` 字段不可靠**（实测恒为 1/2），以 `rows` 实际内容为准；
3. 站点**仅 HTTP**（HTTPS 握手失败），故 `base_url` 用 http；
4. 状态修正：`ReleaseStatus=现行` 但 `ActiveTime` 在未来 → 「即将实施」（与 `dbba` 同口径）。

**注册点（6 处，缺一即不可达）**：`adapters/cqis.py` / `adapters/__init__.py` / `adapters/registry.py` /
`site_config/_sites.py` / `site_config/_profiles.py` / `config/site_capabilities.yaml`；
另 v1 硬路由 `engine/_constants.py`（`DB50` → `cqis` 优先）与 `search_strategy.ADAPTER_TYPE_MAP`
（`db50` → `cqis`）。

**v2 路由现状（按「零路由改动」方案）**：`cqis` 在 `site_capabilities.yaml` 声明 `supported_types: [DB]`
（`_extract_std_type` 对 `DB50/T` 统一产出 `DB`），与 `dbba` 同属 L1，`dbba` 在前、`cqis` 紧随：
`DB50/T 950-2026 → ['dbba', 'cqis']`。**省份精准粒度**（让 `cqis` 在 DB50 查询中排首位）是待决项，
需 v2 支持省份粒度（约 0.25–0.5 人日），见 `docs/plans/2026-11-24-p2-adapter-recon-summary.md` §4。

**回归锚点**：`tests/test_cqis.py`（12 例，全部基于 `tests/fixtures/cqis_sample.json` 的真实响应）；
真实冒烟 `scripts/smoke_test_cqis.py`（本地可跑，CI 不跑）。

**2026-12-07 #11 变更（下载侧联动）**：`_parse_result` 的 `is_downloadable` 由恒 `False`
改为 `not is_adopted`（同时补 `is_adopted=is_adopted(BZName)`）——重庆平台确有全文 PDF，
下载侧新增 `pilotstd/download/adapters/cqis_download.py`（DB50/DB50/T 出口），
能力书 `supports_download` 同步 `true`（G-059/G-060 同批）。查询行为（检索/字段/路由）未变，
只有结果行的"可下载"声明与真实能力对齐；`tests/test_cqis.py` 断言同批更新。

## 新增 API Webstore 适配器 `api_webstore`（2026-11-24，P2 批次 A2）

**站点**：`https://www.apiwebstore.org/`（美国石油学会标准在线商店）。
**为何值得接**：API 标准（`API STD/SPEC/RP/TR`）此前只能落到 `iso_gov` 兜底，
而官方商店是**权威源**且元数据完整（状态/版次/发布日期/归口委员会）。

**接口形态（实测，非推断）**：真实搜索接口是 **Coveo Search**：
`POST https://platform.cloud.coveo.com/rest/search/v2?organizationId=<orgId>`，JSON body。

| 用途 | 查询式 | 实测 |
|---|---|---|
| 精确检索 | `aq='@productcode=="<code>" @producttype=="Standard"'` | `610/6D/5CT/579-1/2A-WSD/938-C/Q1` 各 1 条 |
| 兜底检索 | `q=<原查询>` + `aq='@producttype=="Standard"'` | `q="API 610"` 1110 条 → 过滤后 897 |
| 分页 | `firstResult` + `numberOfResults` | offset 型，无重叠 |

**关键坑（已落进适配器与测试）**：
1. **`token` 是唯一门槛**：无 token/假 token 均 401。token（`xx…`，公开 search token，非用户凭据）
   藏在公开前端 `bundle` 里；适配器在 401 时**自动从 `bundle` 重新解析并重试一次**（`_refresh_token`），
   自愈失败才返回空并打 `warning`；
2. `publisheddate` 是 `MM/DD/YYYY`，需转 ISO；无实施/废止日期、无代替关系；
3. 索引**只保留每个 `productcode` 的最新版**（历史版查询会回落为 newer、判 `newer`）；
4. `type` 取值 `STD/SPEC/RP/TR`，`standard_number` 重建为 `API <type> <code>-<year>`。

**路由**：`_extract_std_type("API STD 610-2026")` → `API`；
`site_capabilities.yaml` 声明 `supported_types: [API]`（L1）→
`API STD 610-2026 → ['api_webstore']`；v1 硬路由 `CODE_ROUTES["API"] = [api_webstore, iso_gov, csres]`，
`ADAPTER_TYPE_MAP["api"]` 的 primary 由 `iso_gov` 改为 `api_webstore`。

**回归锚点**：`tests/test_api_webstore.py`（23 例，基于真实响应 fixture，含 token 自愈、401 重试、
自由文本回退全文检索）；真实冒烟 `scripts/smoke_test_api_webstore.py`（CI 不跑）。

**未做**：ASME（同为 P2 批次 B，需先做 designator 归一化；其依赖的 P1 拆号修复已合入）。

## 新增 ASME 适配器 `asme`（2026-11-24，P2 批次 B1）

**站点**：`https://www.asme.org/`（ASME 官方商品目录，标准元数据权威源）。
**为何值得接**：ASME 标准此前只能落 `iso_gov` 兜底；且 P1-7.1 报告指出
`ASME B16.5` 在旧解析器下被拆成 `ASMEB1/6/5`（自 mismatch）——**P1 拆号修复已合入 `9e884765`**，
本适配器是它的下游消费方。

**接口形态（实测）**：`GET https://www.asme.org/api/products?type=Codes-Standards&fullDesignator=<designator>`
→ `total/results[]`。实测命中：`B16.5` / `B31.3` / `BPVC.VIII.1` / `PTC 4` / `CSD-1` / `Y14.5` /
`A112.18.1/CSA B125.1`；`ZZZ99.9` → `total=0`（空结果行为正常）。无需登录/cookie/验证码。

**designator 归一化（本适配器核心逻辑）**：商品目录要求**精确** designator：

| 输入 | 归一化 |
|---|---|
| `ASME B16.5-2025` | `B16.5` |
| `ASME BPVC.VIII.1-2025` | `BPVC.VIII.1` |
| `ASME BPVC Section VIII Div.1-2021` | `BPVC.VIII.1` |
| `ASME BPVC Section II Part D` | `BPVC.II.D`（目录中细分为 `.C`/`.M`，精确查空时自动补查） |
| `ASME PTC 4-2013` / `ASME Y14.5-2018` | `PTC 4` / `Y14.5` |

归一化正则**必须整串锚定**：早期版本用 `search` 把 `BPVC.IX` 里的 `V` 误当罗马数字 → `BPVC.V`（已修，测试锁定）。

**字段缺口与推断口径**：
- **无 `status` 字段** → 按「请求年份 vs `DesignatorYear`」推断：同版/无年份→现行；
  请求更旧年份（目录只索引最新版）→ 被代替（`Status.SUPERSEDED`）；
- `PublishDate` 恒为 `0001-01-01`（不可用）→ `publish_date` 只用 `DesignatorYear`；
- 无实施/废止日期、无代替关系、无归口单位。

**路由**：`_extract_std_type("ASME B16.5-2025")` → `ASME`；
`site_capabilities.yaml` 声明 `supported_types: [ASME]`（L1）→
`ASME B16.5-2025 → ['asme']`；v1 `CODE_ROUTES["ASME"]`、`ADAPTER_TYPE_MAP["asme"]`
的 primary 由 `iso_gov` 改为 `asme`。

**回归锚点**：`tests/test_asme.py`（20 例：归一化 8 形态、真实 fixture 字段映射、
旧年份→被代替、`BPVC.II.D`→`.C`/`.M` 补查、5 个网络异常分支）；
真实冒烟 `scripts/smoke_test_asme.py`（4 个真实 designator，CI 不跑）。

## P2 批次 B2：团体标准与能源标准适配器补齐（2026-11-24）

依据 `docs/plans/2026-11-24-p2-recon-existing.md` 对 `ttbz`/`energy` 的评估结论。

### ttbz（全国团体标准信息平台）—— 原实现按标准号查询**恒为 0 条**

真实接口与站点前端（`standard.html` 的 `params` 构造）实测：

| 问题 | 实证 | 修法 |
|---|---|---|
| **参数用错**（不可用级） | `standardName` 是**名称**过滤；传标准号（如 `T/BSCA 0006—2026`）→ `total=0` | 改用 **`standardNo`**（站点前端 `params.standardNo`，前缀/模糊匹配），再用 `match_result` 选精确项 |
| **缺会话引导** | 直接 `POST` 接口 → **403「访问受限」** | 首次请求前 `GET standard.html` 取 `JSESSIONID`（`_ensure_session`，失败不阻断） |
| **只取首页** | 原实现 `pageSize=20` 单页 | 最多 `MAX_PAGES=3` 页；**命中 exact 或到达 total 即停** |
| **字段缺映射** | 真实响应含 `abolishDate` | 映射到 `abolition_date`；`replaces` 接口不返回 → **留空不臆造**（文档已注明） |

**实测效果**：`T/BSCA 0006—2026` 从 **0 条 → 20 条候选且首条为 exact**；`T/CECS → 60 条`（3 页上限）。
**真实响应 fixture**：`tests/fixtures/ttbz_sample.json`（2026-11-24 实测冻结，未人工构造）。
**冒烟**：`scripts/smoke_test_ttbz.py`（真实网络，`T/BSCA`/`T/CECS 2355—2026` 两组）。

### energy（能源标准平台）—— 三处结构性缺陷

| 问题 | 实证 | 修法 |
|---|---|---|
| **冒烟脚本必崩** | `smoke_test_energy.py:33` 引用不存在的 `adapter.API_URL` → `AttributeError` | 改 `adapter.get_search_url()` |
| **未验证域名 fallback** | `https://energy.nbse.org.cn:18080` 从未实测可达，且与固定 `Host` 头矛盾（会拿到错误主机响应），站点故障时白等 15 秒 | **删除**该 fallback，只保留同主机 `HTTP` 降级 |
| **多页/解析失败/fallback 无用例** | 旧 fixture `total=3` 从不进第 2 页 | 新增 `tests/test_energy_pagination.py`（翻页 3 例 + fallback 3 例 + 解析失败/年份回退 3 例） |

**真实响应 fixture**：`tests/fixtures/energy_sample.json` 已替换为 **2026-11-24 实测**数据
（现行/废止/即将实施 三种状态各 1 条，原文件为手工构造 `stdId=10001~10003`）。
**冒烟**：`scripts/smoke_test_energy.py` **真实网络通过**（19 项检查）。

### 回归锚点
`tests/test_ttbz.py`（19 例：参数/会话引导/分页/字段/异常）、
`tests/test_energy_pagination.py`（9 例）、`tests/test_energy.py`（14 例，真实 fixture）、
`tests/test_adapters.py` 的 TTBZ 段（14 例，保持绿）。

## 适配器 HTTP 纪律与默认参数修正（2026-11-25，第三轮深扫）

方向 C 第三轮深扫（口径：HTTP 超时 / 资源泄漏 / 可变默认参数 / 裸 except / 锁纪律）发现并修 3 处：

| 位置 | 问题 | 影响 | 修法 |
|---|---|---|---|
| `adapters/nrsis.py` 查询调用 | **缺 `timeout`** | 站点不响应时请求**无限挂起**，外层的指数退避重试也会一起挂 | 补 `timeout=15` |
| `adapters/ahbz.py::_search` | 每次查询 `requests.Session()` 且**从不关闭** | 每次查询泄漏一个连接池 | 改 `with requests.Session()`（响应体已在 `_search_single` 内读完） |
| `adapters/base.py::_try_exact_search` | `accepted_statuses: set = {"exact"}` **可变默认参数** | 潜在跨调用共享可变对象（当前只读，未触发） | 默认改 `None` + 函数内构造 |

**回归**：`tests/unit/query/test_adapter_http_discipline.py`（5 例：timeout 必填、
Session 必须 `with` 关闭、默认参数为 `None`、默认口径仍只接受 exact）。

**同轮复核后判定不改**（详见 `docs/plans/2026-11-25-deep-scan3.md`）：
`network.py` 的 `safe_raw_*` 用 `with Session`（已关闭）；`announcement/base.py` 有
`owns_session` + finally 关闭；各适配器 `__init__` 内建的 Session/Client 是长生命周期实例，正常。

## 查询 target 构造统一 + BPVC 变体修复（2026-11-25，批次10 / P1-7.1 B-12）

已查阅：`docs/plans/2026-11-25-p1-api-refresh.md` §3.2 R1（16 条样本仅 4/16 生成期望
designator/productcode、BPVC 全 miss）；`docs/plans/2026-11-24-p1-api-asme-gap.md` §4 G8。

- **唯一 target 构造**：`search_strategy.build_query_target` 委托编号表示层
  （`core.std_number_format.format_standard_number`），`BaseAdapter.query_with_strategy`、
  `BaseAdapter._search_progressive`、`SingleQueryHandler._query_one` 三处共用；
  修复 `code prefix+number+suffix+part-year` 直接粘连、`year=0` 追加 `-0`、忽略 `num_suffix`。
- **`num_suffix` 透传**：`query_with_strategy(..., num_suffix=...)` 已在生产链路接通
  （`_query_subsystem` 七元组 → `_batch` → `_single._query_one` / `_query_one_v2` →
  `_step_query_adapters` → 适配器），`API 6D` 这类后缀不再在查询时丢失。
- **BPVC 代号变体**：`build_code_variants` 增加 `part` 参数，ASME 罗马卷号变体改为点号写法
  `ASME BPVC.VIII.1-2025`（修复前把卷号当分册号生成 `BPVC VIII.8`）。
- **路由代号归一化**：`engine/_constants.normalize_route_code` 把历史脏代号
  `ASMEPTC`/`ASMECSD`/`ASME PTC` 归一为 `ASME`，`_resolve_base_route` 先归一化再查
  `CODE_ROUTES`，避免落通用国外兜底链 `_FOREIGN_FALLBACK`（应走 `asme` 站点）。

**回归锚点**：`tests/unit/query/test_query_target_construction.py`、
`tests/query/engine/test_single_v2_route.py`（`num_suffix` 透传 2 例）、`tests/test_query.py`。

## 省份粒度路由（D-2，2026-11-26）

**背景**：DB50/T（重庆地方标准）此前路由链是 dbba → cqis——通用地方库在前、权威省站在后。
用户批准方案 b 后，L1 精准层引入**省份维度**：

| 机制 | 实现 |
|---|---|
| 省代码 → 省名 | 
outer_v2.PROVINCE_BY_CODE（GB 2260 前两位：50 重庆 / 11 北京 / 35 福建 …共 34 项） |
| 查询识别 | province_of_query(raw_query)：^DB\s*(\d{2})，大小写不敏感，支持 DB50/T、DB50T 写法 |
| 站点声明 | site_capabilities.yaml 的 capabilities.province（当前 cqis: 重庆；未声明=通用库） |
| L1 排序 | 省份匹配站点**排最前**；声明了**其它省份**的站点**排除**；通用库保留兜底 |
| 可观测性 | RouteChain.decisions 带 province=<省名> 与 province_hit 标记 |

**实测**：DB50/T 1234-2021 → cqis, dbba（此前 dbba, cqis）；
DB11/T 1000-2020（北京）→ dbba（cqis 被排除）；GB/T 1.1-2020 与关键词查询行为不变。

**回归**：	ests/test_router_province.py（16 例）。

## 全局聚合搜索（P0，2026-11-27）

`pilotstd/query/aggregation.py` 新增 `AggregationService`：一次查询跨站并行检索 → 合并去重 → 按置信度排序。

| 项 | 实现 |
|---|---|
| 开关 | `query.aggregate.enabled`（**默认 true**；显式关闭时零网络请求 + 409） |
| 并发闸门 | 线程池 `max_concurrency`（默认 4）+ 单站超时 `per_site_timeout`（8s）+ `total_budget`（12s） |
| 本地源 | FTS5 公告索引 + 独立 `local_timeout`（默认 2s），与外部站点并行；超时降级只标记本地源 |
| 按站限速 | `per_site_min_interval`（默认 0.5s，进程内） |
| 站点选择 | 复用 `RoutingService.get_route_chain()`；路由不可用时退回注册顺序；`max_sites` 截断（默认 6） |
| 合并去重 | `parse_std_number` 归一后同号合并，`sources[]` 记录来源站；置信度 `exact` / `keyword` |
| 失败隔离 | 单站异常/超时不影响整体；`sites[]` 逐站给出 `ok/elapsed_ms/count/error` |
| API | `GET /api/query/aggregate?query=…`（纯读、不落库；关闭时 409） |
| 验证 | `tests/test_query_aggregation.py`（13 例，含 P1 关键词选站/每站上限/指标）+ `scripts/query_aggregate_matrix.py --live`（3 站矩阵 9/9，见 `docs/plans/2026-11-27-aggregate-matrix-3sites.md`） |


### P1 加固（2026-11-29）

| 项 | 实现 |
|---|---|
| 关键词选站 | **标准号查询走路由链；关键词查询走 `query.aggregate.keyword_sites`**（默认 std_gov/csres/cssn/dbba/gongbiaoku/ahbz）；修复线上冒烟「关键词只路由到单站且 0 条」 |
| 每站上限 | `query.aggregate.per_site_limit`（默认 10）在合并前截断，避免关键词结果爆炸 |
| 聚合指标 | 响应新增 `stats`（sites_total / sites_ok / sites_failed / items），供 UI 与观测使用 |
| 24 站矩阵 | `scripts/query_aggregate_matrix.py --sites all --live`：72 次探测 0 异常，p50 453ms / p90 1942ms，见矩阵报告 §7 |

### PF-01 本地公告搜索与超时（2026-12-16）

- 本地公告源通过 v92 `announcement_search_fts`（FTS5 trigram）检索标准号/名称/公告号/标题，
  不再对 4 列执行前导 `LIKE '%q%'` 与相关子查询；标题为空时使用 `announcements.title` 回退。
- 本地源从查询开始即与外部站点并行；`query.aggregate.local_timeout`（默认 2.0s）独立于
  `per_site_timeout`（8s）/ `total_budget`（12s）。本地超时只产生 `公告缓存` 的
  `error_kind=timeout` 站点摘要，不丢弃外部结果。
- 验收（236,199 行副本）：`/api/query/aggregate` p95 0.35s（`max_sites=1`）/
  0.47s（`max_sites=6`）；本地命中查询 p95 0.24s；本地源人工延迟时仍返回外部结果并标记 timeout。


### 排序模型与可解释性（R7，2026-11-29）

`pilotstd/query/aggregation_ranking.py`（纯函数，可单测；`AggregationService._rank()` 调用）实现
「先给能直接用的」排序。合并后的条目按加权总分降序排列，同分按标准号升序：

| 因子 | 规则 | 分值 |
|---|---|---|
| 置信度（既有契约） | `exact` 恒在 `keyword` 前，保证「查具体标准号时精确命中排第一」不回退 | exact +2.0 |
| 状态优先 | 现行 > 即将实施 > 未知（中性）> 废止/作废 | active +0.4 / upcoming +0.2 / pending +0.1 / unknown 0 / withdrawn·superseded·voided·expired -0.2 |
| 多站交叉验证 | 同一标准号多站命中说明可信度更高；3 站及以上封顶 | 2 站 +0.1 / ≥3 站 +0.2 |
| 可下载性 | 能力表 `downloadable=true`；不可下载**不加负分**，能力服务异常降级为不加分 | +0.15 |
| 站点权重 | `sources` 中最高权重 × 0.2 | max(weight) × 0.2 |

- **站点权重配置**：`query.aggregate.site_weights`（字典）可覆盖内置默认——gov/官方权威源 1.1~1.3、
  样例/商业聚合源 0.7~0.9、未登记站点回退 1.0；配置项在内置默认上逐键覆盖，非法值忽略。
  默认值与 `pilotstd/query/aggregation_ranking.DEFAULT_SITE_WEIGHTS`、
  `pilotstd/core/config/defaults.FACTORY_DEFAULTS` 一致（测试锁定两处相等）。
- **可下载性来源**：API 层注入带 DB 的 `pilotstd/download/capability_service.resolve(...)`；
  未注入时服务内懒加载同一服务（避免 `pilotstd.query` 在模块级反向依赖下载层）。
- **稳定排序**：`(-rank_score, standard_number)`，同一查询多次调用结果确定。
- **可解释字段**：`items[]` 新增 `rank_score`（float，保留 4 位小数，向后兼容）与
  `rank_reason`（字符串机器键，如 `active/3sites/downloadable`）；`status`/`confidence`/`sources`
  等既有字段不变。
- **`rank_reason` 语法**：`<status_key>[/<N>sites][/downloadable]`。**Python 侧不写死中文**（G-047），
  前端 `AggregateRankReason.vue` 按 `/` 分段本地化：zh-CN「现行 / 3 站 / 可下载」、
  zh-TW「現行 / 3 站 / 可下載」、en「Active / 3 sites / Downloadable」；未知因子原样回显。
- **排序前后对比**：`stats` 新增（新增键，向后兼容）`rank_moved`（位置变化条目数）与
  `rank_top_changed`（头部是否易主，0/1）。
- **不得回退的契约**：聚合默认开启、硬总预算（`total_budget`）、`sites[]` 失败隔离、合并去重与
  `sources[]` 顺序不变；排序是合并后的纯后处理，不丢结果（默认配置 20 条结果的用例锁定）。
- **回归锚点**：`tests/test_query_aggregation_ranking.py`（状态/权重/封顶/稳定排序/可下载加成/
  未知站点/默认配置 20 条）、`tests/test_query_aggregate_api.py`（R7 字段契约）、
  `web/src/components/AggregateRankReason.test.ts`、`web/src/views/AggregateSearchView.test.ts`。


## 聚合搜索输入形态与站点级明细（2026-11-30，v0.239.0）

颗粒度补强（用户核心判断：功能都有但颗粒度不够）：能区分「标准号精确查询」与「名称/关键词搜索」，
能逐站看到失败/耗时/命中数，空结果能区分「站点都没收录」与「站点失败导致没搜到」。
编排器拆分：数据类 → `pilotstd/query/aggregation_models.py`，纯函数规则 → `pilotstd/query/aggregation_input.py`
（`aggregation.py` 控制在 G-010 警告档 400 有效行以内）。

### 输入形态矩阵（`GET /api/query/aggregate`）

| 输入示例 | `query_kind` | `normalized_query` | 候选站点 |
|---|---|---|---|
| `GB/T 1.1-2020`、`gb/t1.1-2020`、`gb/t 1.1 - 2020` | `number` | `GB/T 1.1-2020`（代码大写、空白/分隔符归一） | 路由链 |
| `DB50/T 950-2026`、`ISO 9001:2015`、`MSS SP 55-2006` | `number` | 归一后编号（保留编号本体写法） | 路由链 |
| `压力容器`、`Pressure vessel`、`1.1`、`GB` | `keyword` | 原文（去首尾空白） | `query.aggregate.keyword_sites` |
| `压力容器 GB/T 48564-2026`、`GB/T 1.1-2020 压力容器`、`GB 50011 建筑抗震设计规范` | `mixed` | 原文（编号部分仍由 `parse_std_number` 做精确匹配） | 路由链（编号可解析） |

- **规范化用于精确匹配**：`number` 形态的 `normalized_query` 作为精确匹配键参与 `confidence=exact`
  判定（大小写/空白/紧凑写法不会再漏判 exact）；`keyword`/`mixed` 保留原文，避免改写用户的名称检索词。
- **兼容**：`query` 字段仍回传原始输入；新增字段纯增量。

### 站点级明细（`stats.sites_detail[]`）

每站一条，旧 `sites[]`（`site/ok/elapsed_ms/count/error`）**契约不变**；明细额外提供失败分类与脱敏摘要：

| 字段 | 说明 |
|---|---|
| `site` | 站点 id |
| `ok` | 是否成功 |
| `count` | 该站命中数（已按 `query.aggregate.per_site_limit` 截断，默认 10） |
| `elapsed_ms` | 该站耗时（超时为单站超时预算） |
| `error_kind` | 失败分类机器键：`timeout` / `adapter_unavailable` / `exception` / `unknown`；成功为空串 |
| `error` | 错误摘要：空白压缩、URL 用户信息与常见 `token/key/secret/password` 参数打码、截断到 160 字符内 |

`stats` 旧键（`sites_total` / `sites_ok` / `sites_failed` / `items` / `rank_moved` / `rank_top_changed`）
全部保留；`sites_detail` 为新增键。

### 空结果/部分失败归因矩阵（响应 `reason`）

| 命中数 | 失败站点 | `reason` | 前端表现 |
|---|---|---|---|
| 有 | 有 | `partial_sites_failed` | 结果照常展示 + 「部分站点失败，结果可能不完整」提示 |
| 有 | 无 | `""` | 正常结果 |
| 0 | 全部站点失败 | `all_sites_failed` | 「站点异常，本次没有拿到结果」+ 建议 + 各站失败原因 |
| 0 | 至少一个站点正常（或无失败站点） | `not_found_any` | 「未找到匹配的标准」+ 换词建议（不误报为站点失败） |

### item 级下载能力内联（C-03，2026-12-01，v0.245.0）

颗粒度审计 C-03：聚合结果条目原先只有 `standard_number/status/confidence/sources/rank_*`，
前端要再发一次 `GET /api/download/capabilities` 批量请求才能渲染「可下载 / 仅元数据 /
无适配器」徽标。现在**每条结果一次给全**：

| 字段 | 类型 | 说明 |
|---|---|---|
| `downloadable` | `bool \| null` | 是否可下载；`null` = 能力服务不可用/解析异常（安全降级） |
| `download_type` | `str \| null` | `full_text` / `metadata_only` / `requires_login` / `unsupported` |
| `requires_hcno` | `bool \| null` | GB 全文下载需要 hcno 标识（已知边界，前端提示用） |

- **数据来源唯一**：`docker/api/query_aggregate.py::_attach_capabilities()` 在 API 层懒导入
  `pilotstd/download/capability_service.batch_resolve()`（与 `/api/download/capabilities`、
  `engine` 同一服务，一致率 100%）；**查询模块不反向依赖下载层**（依赖方向仍是
  `docker/api → pilotstd/download`）。
- **性能**：批量解析（一次 `batch_resolve`），能力矩阵本身有进程内 TTL 60s 缓存；不进
  `AggregationService` 的 12s 硬预算路径（检索结束后一次性补齐），聚合硬预算不回归。
- **安全降级**：能力服务导入失败/批量解析抛异常 ⇒ 三字段 `null`，聚合结果与排序照常返回；
  前端对缺失项回退既有批量能力接口（旧后端/降级场景行为不变）。
- **前端**：`AggregateSearchView.vue` 优先用 items 内联字段渲染徽标；只有缺失项才调
  `GET /api/download/capabilities`（通常零额外请求）。
- **验证锚点**：`tests/test_query_aggregate_api.py::TestAggregateItemCapability`（GB→true/full_text、
  非国标→false/unsupported、服务异常→null、批量一次、旧字段兼容）、
  `web/src/views/AggregateSearchView.test.ts`（内联优先/仅缺失项回退/旧响应兼容）。

### 不得回退的契约

- 硬预算：总预算 `total_budget`（12s）、单站 `per_site_timeout`（8s）、每站上限 `per_site_limit`（10）
  与「不 join 慢线程」行为不变（既有硬预算用例继续锁定）。
- 失败隔离：单站失败/超时不影响其它站点结果；`sites[]` 与 `sources[]` 顺序稳定。
- 关闭开关（`query.aggregate.enabled=false`）仍返回 409 且零网络请求。
- 前端：每条结果新增「N 站命中」，既有 `rank_reason` / 可下载徽标不破坏。

### 验证锚点

`tests/test_query_aggregation.py`（形态矩阵 / `sites_detail` 契约 / 四种归因 / 错误脱敏 / 硬预算）、
`tests/test_query_aggregate_api.py`（新字段 + 旧字段兼容 + 409）、
`web/src/utils/queryKind.test.ts`、`web/src/components/AggregateSitesStatus.test.ts`、
`web/src/components/AggregateEmptyState.test.ts`、`web/src/views/AggregateSearchView.granularity.test.ts`。


## 抗造防线：站点巡检与告警（2026-11-29）

pilotstd/query/defense_probe.py（巡检）+ defense_probe_classify.py（内容分类）+ defense_probe_report.py（基线/报告/通知载荷）：

| 项 | 实现 |
|---|---|
| 调度 | docker/scheduler.py 注册 defense_probe 每日 cron（默认 08:00；配置可关/可改），执行函数惰性导入 |
| 探测 | 抽样站点（默认 std_gov/cssn/csres/hbba/jjg/ttbz）做「可达性 + 标准号查询」双段探测；单站超时 15s |
| 异常分类 | locked_403 / locked_429 / captcha / 	imeout / count_drop（较基线骤降）/ parse_error / unreachable |
| 告警 | 事件 defense_probe_alert（ggregation=bypass 立即发，默认订阅企微）；正常静默（
otify_on_ok 可开） |
| 报告 | 基线/报告写 data/（JSON），含逐站耗时/分类/告警；离线脚本 scripts/ops/defense_probe.py --dry-run |
| 测试 | 	ests/test_defense_probe.py（分类/告警规则/传输错误/巡检/cron/消息构造） |

## 解析契约快照（2026-11-29）

为 6 个代表站点建立**离线可回放**的解析契约快照，作为站点改版的**第二道防线**
（第一道是上一节 `defense_probe` 的在线 `schema_drop`：条数骤降；本快照守「条数不变但结构/字段变了」）：

| 站点 | fixture（`tests/fixtures/adapters/`） | 契约测试 | 输入形态 |
|------|------|------|------|
| std_gov | `std_gov/search_gbt_35081.html` | `test_adapter_contract_std_gov.py` | HTML 搜索页（`div.panel.post` / `span.en-code` / `a[tid]` / `time.post-date`） |
| csres | `csres/search_gbt_35081.html` | `test_adapter_contract_csres.py` | HTML/GBK 表格（「标准编号」表头 / `/detail/` 链接 / `共找到N条`） |
| cssn | `cssn/search_gbt_35081.json` | `test_adapter_contract_cssn.py` | JSON API（`results[]` / `count` / `next`） |
| dbba | `dbba/search_db11_1000.json` | `test_adapter_contract_dbba.py` | JSON API（`records[]` / `total`） |
| ttbz | `ttbz/search_tbsca.json` | `test_adapter_contract_ttbz.py` | JSON API（`data.rows[]` / `data.total`） |
| api_webstore | `api_webstore/search_api_610.json` | `test_adapter_contract_api_webstore.py` | Coveo JSON（`results[].raw`） |

- **最小解耦**（生产行为不变）：`std_gov._parse_search_html` / `ttbz._parse_page_payload` /
  `api_webstore._parse_candidates_payload` 由网络函数拆成纯函数；`cssn`/`dbba`/`csres` 的解析函数
  本就是纯函数，用替身 client 或 patch `pilotstd.query.network.safe_post` 回放，未改代码。
- **失败信号**：统一 `[契约漂移] <站点>: 选择器 '<sel>' 未命中 / 缺少字段 [...] / 字段「X」期望…实际…`，
  直接指出改版位置；不做 fixture 全文 diff（避免噪声假红）。
- **fixture 生成**：`python scripts/ops/capture_adapter_fixtures.py --live`（默认离线 dry-run；
  1 QPS、UA 轮换、单文件 <300KB 护栏、逐站 `capture_meta.json` 记录 URL/时间/sha256）。
- **同批修复**：`std_gov` 新布局下名称按 `len(std_number)` 切片导致年份被截（`"018 …"`），
  改为按 `span.en-code` 文本前缀剥离，契约测试锁定回归。
- **已知缺口**：详情页解析（`std_gov._parse_meta` / `csres._fetch_detail_replaces`）与 2026-11 现网
  不符、本次未改；其余 18 个适配器未建契约。详见
  `docs/plans/2026-11-29-adapter-contract-snapshots.md` §7。

回归：`python -m pytest tests/test_adapter_contract_*.py -q`（71 例，含框架自测；全离线）。

## 查询输入形态与容错解析（0.240.0，fix/query-input-classification）

生产真机：输入 `TSG 气瓶安全技术规程 23-2021` 时 `parse_std_number` 返回 None（解析链要求
「代号紧邻编号」）⇒ 查询被静默丢弃、最终通知「标准查询失败：未找到匹配结果」。

**唯一入口**：`pilotstd/core/query_input.py::parse_query_input(text) -> QueryInput`
（`parsed` 结构化编号 / `normalized` 规范文本 / `kind` 四形态 / `original` 原文 / `reason` 可读原因）。
多行粘贴用 `split_query_inputs()` 逐行解析。`std_utils.parse_std_number` 增加**同一套**容错兜底：
严格解析失败后，按「NFKC 归一 → 去中文/中文标点 → `STD_CODE_TOKEN_PATTERN` 内嵌搜索」三级降级
产出候选文本，再走原严格解析链（语法定义只有一份，不另造语法）。

| 输入形态 | 示例 | `kind` | 行为 |
|---|---|---|---|
| 纯编号 | `GB/T 1234-2020`、`TSG 23-2021` | `number` | 结构化查询 |
| 编号后置名称（旧已支持，保持） | `TSG 23-2021 气瓶安全技术规程` | `mixed_with_name` | 结构化查询 |
| 名称+编号混输（生产用例） | `TSG 气瓶安全技术规程 23-2021`、`气瓶安全技术规程 TSG 23-2021` | `mixed_with_name` | 提取编号后查询 |
| 全角破折号/全角空格/NFKC 全角数字 | `TSG 23—2021`、`TSG　23-2021`、`TSG ２３－２０２１` | `number` | 归一化为 `TSG 23-2021` |
| 子类型前缀（代号的一部分） | `TSG Z 8001-2021`、`TSG Q 7015-2018` | `number` | 规范化为 `TSG Z8001-2021`（`num_prefix=Z`） |
| 噪声前缀 | `【公告】GB/T 1234-2020`、`Standard GB/T 1234-2020 issued` | `mixed_with_name` | 提取编号后查询 |
| 纯名称 | `气瓶安全技术规程`、`steel pipe specification` | `name_only` | **不报失败**；引导「检查格式或使用名称搜索」 |
| 空/纯数字/残缺 | `""`、`12345`、`@@@###` | `unrecognized` | 引导型通知（附原输入前 5 条） |
| 多行粘贴 | 每行一个条目 | 逐行 | 分别解析、保持顺序 |

`QueryInput.reason` 的文案键：`query.input.reason.{empty,name_only,incomplete_number,digits_only,no_std_number}`（三语齐备）。

## 查询结果四分类（0.240.0）

`QueryResult.result_kind` ∈ `matched / not_found / unrecognized / site_failed`，由
`QueryResult.resolved_kind()` 解析：**显式标注优先**，旧构造点按 `error_message` 关键字推断
（含「未找到/无结果/未完成/不存在」→ `not_found`，其余错误 → `site_failed`）。
`QueryResult` 另带 `input_kind`（输入形态）与 `raw_input`（用户原文，回显/通知用）。

**0.246.0 起 `input_kind`/`raw_input` 对四类结果行全部有值**（生产 v0.245 实测：输入
`TSG 气瓶安全技术规程 23-2021` → 命中行 `standard_number=TSG 23-2021`、`result_kind=matched`，
但 `input_kind=""`、`raw_input=""`；只有 unrecognized 行有值）。回填规则唯一实现在
`pilotstd/query/result_meta.py`：

- `ScheduledService.query_by_numbers`：按**原输入下标**回填（与 Q-02 下载目标错位修复同一
  索引对齐思路；引擎返回对象的同一性不变）；
- `QuerySubsystem._finalize_query`：管道查询按**条目下标**回填（长度不等时跳过，宁可缺字段也不串号；
  管道输入来自扫描文件名，`raw_input` 回显规范编号）；
- 未识别行（`result_kind=unrecognized`）另补 `guidance`（可读引导，i18n 键
  `query.result.guidance.name_search`）与 `guidance_url`（聚合页深链 `/aggregate?q=<原文 URL 编码>`，
  Q-07 名称搜索引导；命中/未收录/站点失败行这两个字段为空串）。

| 类别 | 语义 | 通知动作 |
|---|---|---|
| `matched` | 命中 | 计入「成功」 |
| `not_found` | 站点查询成功但未收录 | 计入「未收录」+ 批量汇总明细；**不发** `query_failed` |
| `unrecognized` | 输入无法识别（格式/名称问题） | 汇总为一条**引导**；**不发** `query_failed` |
| `site_failed` | 站点/网络/鉴权/配额/响应异常 | **唯一**逐条发 `query_failed`(error)，≤5 条 |

统计口径单一来源 `BatchQueryStats.from_results`：`total = found + not_found + unrecognized + failed`
（保留旧字段 `errors`，与 `failed` 同口径；`downloadable/exact/pending` 口径不变）。

`POST /api/query` 契约（向后兼容）：
- `stats` 新增 `unrecognized`、`failed`（原 `total/found/downloadable/not_found` 不变）；
- `results[]` 新增 `result_kind`、`input_kind`、`raw_input`（缺省空串；`result_kind` 在 API 边界按
  `resolved_kind()` 回填，保证不出现空串）；
- **0.246.0**：`input_kind`/`raw_input` 对 `matched`/`not_found`/`site_failed`/`unrecognized`
  **全部结果行**有值（按原输入下标回填）；`unrecognized` 行另带 `guidance` + `guidance_url`
  （API 边界兜底填充，保证服务层替身也满足契约）。字段样例：

  ```json
  {"standard_number": "TSG 23-2021", "result_kind": "matched",
   "input_kind": "mixed_with_name", "raw_input": "TSG 气瓶安全技术规程 23-2021",
   "guidance": "", "guidance_url": ""}
  {"standard_number": "气瓶安全技术规程", "result_kind": "unrecognized",
   "input_kind": "name_only", "raw_input": "气瓶安全技术规程",
   "guidance": "未识别为有效标准号：请前往聚合页按名称搜索",
   "guidance_url": "/aggregate?q=%E6%B0%94%E7%93%B6%E5%AE%89%E5%85%A8%E6%8A%80%E6%9C%AF%E8%A7%84%E7%A8%8B"}
  ```

- `name_only` 输入不再静默失败：返回 `result_kind=unrecognized` + `input_kind=name_only`，
  前端据此提示「检查格式或使用名称搜索」并给出名称搜索深链。

## 查询通知矩阵（0.240.0）

| 事件 | 触发 | 级别 | 正文（blocks 自动收敛 ≤6 行；明细全量保留） |
|---|---|---|---|
| `query_failed` | 仅 `site_failed` | error | `{标准号} 查询失败：{原因}` + 建议（重试/检查站点/网络） |
| `batch_query_summary` | 存在可解析结果且非"全未命中/全未识别" | 有站点失败→error；有未收录/未识别→warning（说明性缺口）；`pending` 只进明细不升级（0.237 口径）；全成功→info | 总数行 + `成功 M · 未收录 U · 未识别 K · 站点失败 F` +（pending>0）「其中 N 条需人工确认」+ `• 未收录：X` + `• 未识别：Y（建议检查格式或使用名称搜索）` + 站点失败明细 |
| `query_empty` | 全部可解析输入均未命中 | warning | `共 N 条标准，均未查询到结果` + 标准号清单（前 10 条） |
| `query_empty`（引导形态） | 全部输入均未识别 | warning | 标题「标准号未识别」+「未识别标准号 N 条，未执行查询」+ 检查格式/名称搜索建议 + 原输入前 5 条 |

互斥口径：全部未识别 ⇒ 只发一条 `query_empty`（引导形态）；全部未命中 ⇒ `query_empty`；
其余（含混合未收录/未识别/站点失败）⇒ `batch_query_summary`。说明性缺口用 warning（不惊扰），
站点故障才用 error。回归：`tests/unit/core/notification/test_query_notification_classification.py`、
`tests/unit/manager/facade/test_query_finalize_notifications.py`、
`tests/integration/test_query_input_e2e.py`、`tests/unit/core/test_query_input_parse.py`。

## 名称查询入口矩阵（Q-07/W-01，2026-12-01，v0.245.0；0.246.0 补查询页内联深链）

"名称"原先分散在三处、口径互不一致（查询页只认标准号、待确认页只做逐行重查、标准状态页只有
`name` 过滤）。现明确**信息架构**（不是新增一套名称查询实现）：

| 输入 | 入口 | 行为 | 说明 |
|---|---|---|---|
| 标准号（含名称+编号混输） | 查询页 `/task` 批处理、`POST /api/query` | 结构化查询 + 四分类 | 主入口；`mixed_with_name` 自动提取编号 |
| 名称/关键词（纯名称） | **聚合搜索页 `/aggregate`**（`GET /api/query/aggregate`） | `query_kind=keyword` 跨站检索 | 名称查询唯一入口；`input_kind=name_only` 时引导用户到此 |
| 名称深链 | `/aggregate?q=<名称或关键词>` | 带入输入并自动检索 | Q-07 深链：其它页面/通知/书签用该 URL 跳入，不复制实现 |
| 标准号列表过滤 | 标准状态页 `/standards`（`name` 参数） | 列表过滤（非查询链路） | 仅筛已入库标准，不发起跨站查询 |
| 多行标准号 | 待确认页 `/pending`（`POST /api/pending/requery`） | 逐行重查 + 逐行状态 | 见 Q-08 契约 |
| 直接下载/归档 | 标准号 → 下载 | 能力表判定 | 名称不参与下载（GB 全文按标准号） |

- **0.246.0 已补内联入口**：查询页（`web/src/views/TaskView.vue`）接入 `NameSearchGuidance.vue`——
  查询结果里出现 `input_kind=name_only/unrecognized` 行时，渲染「前往聚合搜索按名称查找」的
  可点击深链 `/aggregate?q=<原始输入>`（最多 3 条、同原文去重；文案三语来自 `task.name_search.*`）。
  为守 G-010（`TaskView.vue` 有效行 463，警告档基线 472），引导体量全部落在子组件内，TaskView 只
  增加 2 行 import/template。
- 前端回归：`web/src/views/AggregateSearchView.test.ts`（`?q=` 深链带入并自动检索、中文名称编码
  解码、无参数不检索）；`web/src/components/NameSearchGuidance.test.ts`（只对未识别行、文案三语、
  深链 URL 编码、去重上限）。

## 三入口结果判定映射（Q-10，2026-12-01，v0.245.0）

"什么算查到"只有一个事实源：`QueryResult.result_kind`（四分类，见上）。三入口只是**消费**它，
映射固定如下（不要各自再写判定规则）：

| `result_kind` | 查询页（`POST /api/query`） | 待确认页（`POST /api/pending/requery`） | 聚合页（`GET /api/query/aggregate`） |
|---|---|---|---|
| `matched` | `results[].result_kind=matched`；可进入下载（下载选择仍要求 `match_status=exact`） | 逐行 `result_kind=matched`，从 pending 移除 | `confidence=exact`（编号精确）/`keyword`（模糊命中） |
| `not_found` | `stats.not_found`，进批量汇总明细 | 逐行 `result_kind=not_found`，**不**确认 | 空结果归因 `not_found_any` |
| `unrecognized` | `stats.unrecognized`，汇总为引导（不发失败通知） | 逐行 `result_kind=unrecognized` + `input_kind`，标"无法识别" | `query_kind` + 空态引导 |
| `site_failed` | `stats.failed`，唯一发 `query_failed` | 逐行 `result_kind=site_failed`，不清 pending | 站点级 `sites[].ok=false` + `reason=all_sites_failed/partial_sites_failed` |

- 聚合页没有 `result_kind`（它是合并去重后的跨站条目），其"命中强度"由 `confidence` 表达；
  与四分类的映射固定为 `exact/keyword → matched`，其余（空结果）由 `reason` 归因。
- 回归：`tests/unit/manager/test_query_result_classification.py`、`tests/test_pending_requery_lines.py`、
  `tests/test_query_aggregation.py`、`tests/test_granularity_batch5_closure.py`（跨入口映射断言）。




## Win B0.6 stale 缓存回退（2026-12-02，v0.252.0）

`QueryResult` 新增 `cache_state`（`""` 实时 / `"hit"` 请求前命中 / `"stale"` 网络失败回退）与
`cached_at`（缓存写入 ISO 时间）；`BatchQueryStats` 新增 `cache_hit` / `cache_stale` 计数
（`from_results` 为唯一统计口径）。**不改变既有 `use_cache` / `force_refresh` 语义**。

- **请求前命中**：`_single._step_cache_lookup` 命中新鲜缓存后标 `cache_state="hit"`；
- **失败回退**：`_single._step_stale_fallback` 在 v1 网络错误增量 / 适配器异常 / v2 全链失败时，
  经 `_stale_cache.fetch_stale_result` 直读 `standard_info_cache`（其次公告缓存）旧值，标
  `cache_state="stale"` + `cached_at`；只读、绕过 TTL/`data_state`，**不修改** `cache.py` 命中语义
  （正常查询链路 `data_state='stale'` 仍不命中）；
- **`force_refresh`**：仍跳过请求前命中，但网络失败后允许回退旧值（新增行为，避免强制刷新遇断网直接报错）；
- **无兜底**：无旧值或 `use_cache=False` 时不伪造缓存结果，保持原 not_found/site_failed；
- **汇总**：`_report._log_cache_state` 输出 `[CACHE_STATE] 请求前命中=N 网络失败回退=M`。

> 守护：`tests/unit/query/test_stale_cache_engine.py`（在线命中/失败回退/过期标注/force_refresh/
> 无缓存保持/统计透出）。

## 标准代号归一 + 有界重试 + 分部回退（2026-12-04，v0.265.0）

背景：v0.262.0 名称回填 found=0 修复后生产剩余 75 条空名，其中部分是**标准体系别名**
（`ANSI/API` = `API`、`NBSHT`↔`NB/SH/T`、`JBZQ`↔`JB/ZQ`）与**分部系列**（`GB/T 150-2024`
可命中 `GB/T 150.1-2024`），不是「真没名称」。Web（服务端查询/聚合/待确认/通知名称）与
Win（同一 `QueryEngine` + 本地回填/扫描）共享本层，改动只在 Core/Query，各端不必各写一份。

**唯一归一层**：`pilotstd/core/std_code_alias.py`（纯数据+纯函数，零 Qt/docker/FastAPI）

| 入口 | 变化 |
|------|------|
| `core.std_utils.parse_std_number` | 返回值**新增** `canonical_code`/`code_variants`/`alias_issue`；旧键与排序不变 |
| `search_strategy.build_code_variants()`（`pilotstd/query/search_strategy.py`） | 在既有 ASME/API/DIN 变体后追加**别名变体**（原始→canonical→家族，去重保序） |
| `search_strategy._code_match()` | 剥噪音后不等时再比 canonical 等价（`ANSI/API 610` 不再 mismatch，P-04 同类） |
| `normalize_route_code()`（`engine/_constants.py`） | 路由前先归一代号（`ANSI/API 610` 走 `CODE_ROUTES["API"]` → api_webstore，不再落通用兜底） |
| `_single._query_one()` | 首次 not_found（含 v2 全链无结果）后**有界重试**：别名代号 ≤2 + DB 已知分部 ≤2；网络故障不重试 |
| `engine/_single_retry.py` | 重试实现：`[ALIAS_RETRY]`/`[PART_FALLBACK]` 日志留痕；`part_lookup` 由 manager facade 注入 |
| `core.validity_checker_support` | `build_l2_query_item` 输出 canonical；新增 `build_l2_query_candidates`（原始优先→canonical→家族）、`query_l2_candidates`（查到即止）、`make_part_lookup` |
| `core.validity_name_backfill` / `ValidityChecker._check_l2` | 名称回填/L2 校验走候选序列；**原始 `standard_number` 仍是 DB 键** |
| `manager.scheduled_service.query_by_numbers` / `download_by_numbers` | 条目统一由 `build_l2_query_item` 构造 |
| `scan/parser._post_process` | 双体系/缩写代号归一到 canonical（`ANSI API`→`API`、`NBSHT`→`NB/SH/T`），`raw_logical_code` 保留原写法；EN 采纳族保留原前缀 |

**分部回退边界（受限）**：仅当「基号无 part 且首次 not_found」时，从 DB 已知分部
（`file_index.part` / `standard_validity.standard_number` 的 `.N`）取候选，优先 `.1`、最多 2 个；
**不得对任意基号盲拼 `.1`**。`part_lookup=None`（测试/未接线）时整段不启用。

> 守护：`tests/unit/query/test_engine_alias_retry.py`、`tests/unit/query/test_search_strategy_alias_variants.py`、
> `tests/unit/core/test_std_code_alias.py`、`tests/unit/core/test_l2_query_candidates.py`、
> `tests/unit/scan/parser/test_alias_canonical.py`。

## 站点能力书 v3 与能力矩阵（2026-12-04，v0.266.0）

`config/site_capabilities.yaml` 是 v2 路由与聚合搜索的能力事实源，2026-12-04 升 **schema 3.0**：

- **新增字段**（v3 必填，值可 `unknown` 但不许缺省）：`capabilities.query_modes`（number/name/aggregate）、
  `supports_replaces_detail`、`supports_download`、`supported_code_systems`、`auth`、`name_search`；
  `constraints.rate_limit`/`concurrency`/`timeout_seconds`/`anti_crawl`；
  `status.measurement_status`/`measured_at`/`sample_size`。字段逐项语义见 YAML 顶部注释。
- **向后兼容**：`load_capabilities()` 只读 v2 旧字段（`.get` 容错），路由/配额/聚合行为不变；
  回归见 `tests/test_adapter_capabilities_v3_compat.py`（17 例，含 Win `aggregate_factory`、
  `docker/api/query_aggregate` 两个读取方）。
- **生成矩阵**：24 行能力矩阵由 YAML 生成 → `docs/reference/adapter-capabilities.md`
  （`scripts/gen_adapter_capability_doc.py`；禁止手改，`--check` 逐字节校验）。
- **门禁**：G-059 `scripts/check_site_capabilities.py`（站集 24/24 == `ALL_ADAPTERS`、
  v3 必填字段、`supports_replaces_detail` 逐站等于 `BaseAdapter` 类属性）+
  G-060 文档同步（均在 `check_all.sh --fast` 与 CI `repo-compliance`）。
- **v3 暴露的路由缺口**：18 个适配器接受名称/关键词输入（`name_search=true`），但 v2 路由
  `query_modes.name` 只对「全综合」站（`njbz365`）可达；聚合关键词查询另受
  `query.aggregate.keyword_sites` 白名单（6 站）约束。该缺口是后续路由改进的输入，
  当前**不改变** v2 路由行为。
- **实测计划**：`unknown` 项的测量口径/样本/回填流程见
  `docs/plans/2026-12-04-adapter-capability-measurement.md`（非门禁工具
  `scripts/ops/measure_adapter_capabilities.py` 默认零网络）。

## 能力书热加载与配额对齐（2026-12-06，v0.271.0 能力书回写 P0）

能力书从「手写 SSOT + 重启生效」升级为「维护 op 受控写回 + **免重启生效**」：

- **实现拆到 `pilotstd/query/routing/service_cache.py`**（守 G-010：`router_v2.py` 有效代码行
  ≤400，只再导出 `get_routing_service`/`reload_*`/`reset_routing_service` 保持既有导入路径）；
- **单例缓存键** `(realpath, st_mtime_ns, st_size)`：`get_routing_service()` 每次 stat 一次
  （µs 级），键变即锁内重建；键不变返回同一实例（配额计数连续）；
- **重建失败保留旧对象** + `logger.error`（能力书临时写坏时查询不中断；同一失败键只重试一次，
  避免每查询刷日志）；**首次构建失败**仍抛异常（与改造前一致）；
- **QuotaManager 状态按站点集对齐**：重建时复用旧实例 `_used` —— 仍存在站点保留已用计数、
  YAML 新增站点初始 0、删除站点清理；显式切换能力书路径时不继承旧配额；
- **强制重建入口** `reload_routing_service(path, force=True)` 供维护 op apply 后调用
  （失败必须抛出，op 据此回滚文件；`reload_if_changed()` 返回是否重建）；
- **读取方分两类**：查询引擎 4 处 `get_routing_service()`（`_routing`/`_single`/
  `_mini_bucket`/`_overflow`）走单例热加载；服务端聚合 `docker/api/query_aggregate.py` 与
  Win `pilotstd/platform/aggregate_factory.py` **每次新建** `RoutingService`（天然看到最新文件，
  不做缓存）；
- **边界**：热加载是**进程内**行为——单容器部署即生效；多副本/多 worker 各进程各自缓存，
  写回只对执行 apply 的进程立即生效（其余进程下次 stat 时重建）；Win 端不跑维护 op，
  能力书随发版更新；
- **测试隔离**：`reset_routing_service()` 仅测试用（清进程级单例/缓存键/失败标记）。

回归：`tests/test_routing_service_cache.py`（mtime 重建/未变不重建、失败回退、配额对齐、
并发重建只构建一次、聚合读取方新鲜度、线程安全配额消费）。

## 路由决策日志路径与能力书读侧注入（2026-12-07，#6/#7）

**1) 路由决策 JSONL 落盘目录（#6）**

- 旧实现：`pilotstd/query/routing/router_v2_metrics.py` 的 `_LOG_PATH` 是模块级常量
  `Path(__file__).../logs/router_v2_decisions.jsonl` ⇒ 便携 exe 下写**程序目录**（只读 U 盘写失败）。
- 现实现：`log_path()` 每次写盘时从 `pilotstd.core.config.host_paths.current().log_dir` 派生
  `router_v2_decisions.jsonl`；桌面入口注入便携解析结果（exe 同级可写 → `%APPDATA%/PilotStd` →
  `%TEMP%/PilotStd`），开发/服务端未注入时仍是仓库根 `logs/`。异步 daemon 队列与
  “失败只 debug 不阻断查询”（D-8）语义不变；新增 `flush_pending()` 供退出/测试排空。
- 回归：`tests/test_router_v2_log_path.py`（开发态仓库 logs/、注入数据目录、冻结+只读 exe
  回退 `%APPDATA%` 真实落盘且程序目录零日志、入口注入晚于 import 仍生效）。

**2) 查询路由能力书读侧（#7）**

- `service_cache` 新增宿主注入：`set_capabilities_path_override(path)` /
  `capabilities_path_override()` / `reset_capabilities_path_override()`（仅测试）；`_resolve_path()`
  优先级 = **显式入参 > 宿主注入 > `router_v2.default_capabilities_path()`**。
- Win `main.py` 在能力书启动比对后（`pilotstd/platform/capability_book_bootstrap.py`）若用户书
  存在且 `book_version` 合法，则注入 exe 同级用户书路径（等价 Docker「卷优先」语义）；
  包内 `_MEIPASS`/源码树路径保持为回退。Core 只接收注入值，**不 import `pilotstd.platform`**
  （G-057 层边界）。
- 回归：`tests/test_win_capability_book_bootstrap.py::TestRoutingPathOverride` /
  `TestMainIntegration`。

## 聚合搜索本地公告源（2026-12-15）

- `AggregationService` 支持注入 `local_source`；本地命中以固定来源标签 `公告缓存` 并入合并/排序，
  与外部站点结果去重；本地源异常只 warning 降级，外部全失败仍保留本地结果。
- 聚合 item 输出公告字段 `announcement_no / publish_date / abolition_date / announcement_title /
  announcement_record_id / record_id`；这些字段只由本地公告缓存源贡献，外部站点 QueryResult 的
  同名字段（publish_date/abolition_date）不得覆盖它们；未改变既有字段集合与排序契约。
- 回归：`tests/test_announcement_local_aggregate_20261215.py`、`tests/test_query_aggregation.py`、
  `web/src/views/AggregateSearchView*.test.ts`。

## 2026-12-19 注释治理阶段 B B2：分支意图注释

- 范围：query/monitor/platform/wechat_ip/scan（query.md/scan.md同步本次touched映射），本轮给 **89 条 triage A** 补 why 注释（触发范围/正常路径为何不走/后果与代价）；不写 B/C，未改逻辑。
- 仅注释改动：逐文件 Python AST before==after；Web 仅新增/改 `//`；相关测试与独立抽检通过后合批。

## Win 收尾同步（2026-12-19）

- `query/cache_policy.py` 增加公告缓存禁用作用域；`CacheRepository.get` 与 `_stale_cache.fetch_stale_result` 在 Win 实时/本机 miss 降级时同时拒绝 `announcement_match` 与显式公告来源的 `standard_info_cache` 行。普通 network 缓存不受影响；旧行只按写入方 source/source_site 标记，不猜文本。

### WG-06 Win本机查询历史（v0.279.0，schema v94）

- `pilotstd/query/local_history.py`：`win_query_history`只存用户主动QueryWorker正常完成且有结果对象的批次（未收录/站点失败结果对象照记；异常/取消/空结果不记）；source固定manual、无user_id/不写Web。输入/逐条结果JSON快照，列表只读头、详情才解完整；应用层硬上限最近200批，超限只剪最旧。
- `facade.record_local_query_history/list_local_query_history/get_local_query_history`委托；`ui/pages/query_history_dialog.py`工具菜单三语只读列表+详情。迁移v94幂等建表/索引，`downgrade_v94`只删本表/索引，测试覆盖迁移回滚/上限200。
