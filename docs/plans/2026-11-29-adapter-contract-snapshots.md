# 适配器解析契约快照（2026-11-29）

> 分支：`feat/adapter-contract-snapshots`（基于 `origin/main` = `8f177e74`，VERSION 0.217.0 → 本 lane 0.223.0）。
> 执行范围：只改本 worktree `C:\Temp\wt-contract`；未触碰主工作区 `D:\PilotStd`。
> 已查阅：`AGENTS.md`（§0/§三/§四/§七）、`docs/architecture/modules/query.md`、
> `docs/reference/adapter-development.md`、`docs/reference/fixture-schema.md`、
> `docs/governance/gates.md`（G-010/G-012/G-031/G-047 段）、`pilotstd/query/defense_probe*.py`。
> 本 lane 不改 `defense_probe` 代码，只做「文档 + 离线测试」的联动。

## 1. 结论摘要

- **6 个代表站点**建立解析契约快照：`std_gov` / `csres` / `cssn` / `dbba` / `ttbz` / `api_webstore`，
  覆盖 3 类输入形态：**HTML 搜索页**（std_gov 新版 Bootstrap、csres GBK 表格）、
  **JSON API**（cssn GET、dbba POST form、ttbz POST form、api_webstore Coveo POST JSON）。
- **6 个真实响应 fixture**（合计 74KB，单文件最大 45KB，均 <300KB）+ 6 份 `capture_meta.json`
  （抓取时间/来源 URL/状态码/sha256），随测试一起提交；CI 全离线回放。
- **6 个契约测试文件 + 1 个框架自测文件**，共 **71 例**（站点 59 + 框架 12），全部离线。
- **最小解耦 3 处**（生产行为不变）：`std_gov._parse_search_html`、`ttbz._parse_page_payload`、
  `api_webstore._parse_candidates_payload` 从网络函数中拆为纯函数；`cssn`/`dbba`/`csres`
  现有解析函数已是纯函数，仅通过替身客户端/构造注入回放，未改代码。
- **顺带修复 1 个真实缺陷**：`std_gov` 新布局下标准名称把年份截成 `"018 …"`（契约建立时首次暴露）。
- **发现 2 个已存在的改版缺口**（未在本 lane 修，登记为遗留风险 §7）：`std_gov._parse_meta` 与
  `csres._fetch_detail_replaces` 对现网详情页 0 命中；`ccsn` 搜索页当前返回 0 条。

## 2. 为什么需要「契约快照」

`docs/architecture/modules/query.md` 记录了 24 个查询适配器各自逆向不同站点、零复用；
`pilotstd/query/defense_probe.py` 的 `schema_drop`（结果条数较基线骤降）能发现**线上信号**，
但它有两个盲区：

1. **条数不变、字段变了**：站点把 `a298` 改名或 DOM 里 `span.en-code` 去掉，
   条数仍可能正常，`schema_drop` 不响，但解析结果已经悄悄错误（如名称/状态/详情 ID 丢失）；
2. **探测是抽样且有配额**：`defense_probe` 只抽样站点、受每日 cron/配额约束，无法逐字段守。

因此本 lane 把「搜索页/详情页解析的输入」固化成**可离线回放的 fixture**，用**结构断言**
（CSS selector / JSON 字段名 / 解析出的关键字段）作为**改版信号第二道防线**：

| 防线 | 位置 | 信号 | 触发时机 |
|---|---|---|---|
| 第一道（在线） | `defense_probe.schema_drop` | 结果条数较基线骤降 / 403/429/验证码/超时 | 每日 cron + 手动巡检 |
| **第二道（离线，本 lane）** | `tests/test_adapter_contract_<site>.py` | **哪个 selector / 哪个字段**缺失或值变了 | 每次 CI / 提交前 |

## 3. 覆盖站点与 fixture 清单

| 站点 | 适配器 | fixture | 关键词 | 抓取时间（UTC） | 来源 URL | 主要结构断言 |
|---|---|---|---|---|---|---|
| std_gov | `StdGovAdapter` | `std_gov/search_gbt_35081.html`（9.2KB） | `GB/T 35081` | 2026-11-29T07:25:01 | `std.samr.gov.cn/search/stdPage?q=…` | `div.panel.post` / `span.en-code` / `a[tid]` 的 pid / `time.post-date`×2 / `span.s-status` / `div.nums span` |
| csres | `CsresAdapter` | `csres/search_gbt_35081.html`（9.6KB） | `GB/T 35081` | 2026-11-29T07:24:47 | `csres.com/s.jsp?keyword=…` | 含「标准编号」表头的结果表 / `共找到N条` 正则 / `/detail/<id>.html` 详情链接 |
| cssn | `CSSNAdapter` | `cssn/search_gbt_35081.json`（45.4KB） | `GB/T 35081` | 2026-11-29T07:24:49 | `cssn.net.cn/api/standards/?keyword=…` | `results[]` / `count` / `next`；记录 `a100,a298,a000,yf001,a101,a205,a104name,a825name,a826name` |
| dbba | `DbbaAdapter` | `dbba/search_db11_1000.json`（1.9KB） | `DB11/T 1000` | 2026-11-29T07:24:50 | `dbba.sacinfo.org.cn/stdQueryList`（POST） | `records[]` / `total`；记录 `code,chName,status,pk,issueDate,actDate,chargeDept,reviseStdCodes` |
| ttbz | `TTBZAdapter` | `ttbz/search_tbsca.json`（5.2KB） | `T/BSCA` | 2026-11-29T07:24:52 | `ttbz.org.cn/cms-proxy/.../getPortalStandardList`（POST） | `result/code/data` 壳 / `data.rows[]` / `data.total`；记录 8 个原始字段 |
| api_webstore | `ApiWebstoreAdapter` | `api_webstore/search_api_610.json`（2.9KB） | `API STD 610`（productcode=610） | 2026-11-29T07:24:54 | `platform.cloud.coveo.com/rest/search/v2`（POST） | `results[].raw`；raw 内 `productcode,type,status,publisheddate,title,permanentid,committee` |

抓取元数据（时间/URL/状态码/字节数/sha256）逐站写在各目录的 `capture_meta.json`，
供复核 fixture 与线上响应是否同一来源。

### 3.1 每个站点断言的解析字段

| 站点 | 标准号 | 名称 | 状态 | 发布日期 | 实施日期 | 详情 ID | 其他 |
|---|---|---|---|---|---|---|---|
| std_gov | `GB/T 35081-2018` | `机械安全 GB/T 16855.1与GB/T 15706的关系` | 现行 | 2018-05-14 | 2018-12-01 | `hcno`=pid | 采标 True / 可下载 False |
| csres | `GB/T 35081-2018` | 同 std_gov | 现行 | `网站无此分类` | 2018-12-01 | 详情链接 `/detail/313935.html` | 归口 `国家市场监督管理总局.` / 可下载 True |
| cssn | `GB/T 35081-2018` | 同 std_gov | 现行 | 2018-05-14 | 2018-12-01 | `hcno`=`yf001` | `standard_type`/`ccs`/`ics` 动态属性 / match_status=`newer` |
| dbba | `DB11/T 1000.2-2021` | `企业产品标准编写导则 第2部分:主要技术内容的编写` | 现行 | 2021-12-28 | 2022-04-01 | `hcno`=pk | 代替 `DB11/T 1000.2-2009` / 可下载 False / `status` 请求参数为空串 |
| ttbz | `T/BSCA 0006—2026` | `多元艺术疗愈师资综合素养培训与评价` | 现行 | 2026-11-12 | 2026-12-01 | `hcno`=standardUniqueId | 归口 `北京丝路文化发展协会` / 英文名动态属性 / replaces 恒空（不臆造） |
| api_webstore | `API STD 610-2026`（由 `API <type> <code>-<year>` 重建） | `Centrifugal Pumps for Petroleum, Petrochemical and Natural Gas Industries` | 现行 | 2026-06-29（MM/DD/YYYY→ISO） | 空 | `hcno`=permanentid | 归口委员会 / 可下载 False / `aq` 精确过滤契约 |

## 4. fixture 生成方式（真实抓取，一条命令）

```bash
# 1) 默认离线：只打印将要抓取的 URL / 关键词 / 落盘路径，不联网
python scripts/ops/capture_adapter_fixtures.py --dry-run

# 2) 真抓取（联网一次）；6 站合计 6 次主请求 + ttbz 1 次会话引导 = 约 7 次请求
python scripts/ops/capture_adapter_fixtures.py --live
# 单站：python scripts/ops/capture_adapter_fixtures.py --site std_gov --live
```

脚本安全约束（默认值即安全值）：

| 约束 | 实现 |
|---|---|
| 默认离线 | 不带 `--live` 只打印计划；`--dry-run` 为显式同义写法 |
| 限速 ≥1 QPS | 任意两次请求间隔 ≥`--min-interval`（默认 1.0s，**下限 1.0s**）；ttbz 两次请求之间显式补 1s |
| UA 轮换 | 4 个 UA 逐次轮换，避免单 UA 高频触发风控 |
| 失败可读 | 逐用例 `[FAIL] <site>/<case>: <类型>: <信息>`，失败不静默、不中断其它站点，退出码 1 |
| 体积护栏 | 单 fixture >300KB 直接判失败且不写盘 |
| 编码统一 | csres/ccsn 按站点声明 GBK 解码后存 UTF-8；JSON 以 `ensure_ascii=False` 保存原始字段名 |
| 来源可核 | 每次写 `capture_meta.json`（url/http_status/bytes/sha256/captured_at/keyword） |

**红线**：fixture 必须是真实抓取；**禁止手写/手改 fixture 来让测试变绿**——那等于把改版信号关掉。
若站点已改版、解析函数需要适配，先修解析函数再重抓；若确认是预期的字段变化，必须在 PR/提交说明中
写明「站点改了什么」，并同步更新 §3.1 的期望值。

## 5. 失败信号（站点改版当天会看到什么）

契约测试失败信息统一带 `[契约漂移]` 前缀并**指名**站点与 selector/字段，示例：

```text
[契约漂移] std_gov: 选择器 'span.en-code' 未命中，无法提取「标准号 span.en-code」（站点 DOM 结构可能改版）
[契约漂移] cssn: API 响应顶层 缺少字段 ['results']（站点可能改了字段名；如确认改版，请重抓后同步解析函数：…）
[契约漂移] ttbz: 字段「标准名称」期望 '多元艺术疗愈师资综合素养培训与评价'，实际 '…'（站点字段内容变了，或解析函数回归）
[契约漂移] csres: 选中结果行缺少 <a> 详情链接（详情替代关系解析会失效）
```

判定口径：

- **选择器/字段名缺失** → 高概率站点改版 → 先修解析函数，再重抓 fixture 更新快照；
- **只有字段值变化（如某标准被废止）** → 可能是数据自然变化 → 复核来源后更新期望值（不改解析函数）；
- 失败信息不会打印整页 diff（避免时间戳/二维码/统计脚本导致假红）。

## 6. 最小解耦改动（生产行为不变）

| 文件 | 改动 | 为什么 |
|---|---|---|
| `std_gov.py` | `_search_multi` 拆出纯函数 `_parse_search_html(search_term, html)`；`_search_multi` 仍默认走 `safe_get`，仅把已解码 HTML 传给纯函数 | 让契约测试可直接喂 fixture，不 patch 网络层 |
| `ttbz.py` | `_fetch_page` 拆出纯函数 `_parse_page_payload(payload)`（`data.rows`/`data.total` 壳） | 响应壳字段名是站点改版最敏感处，需独立可回放 |
| `api_webstore.py` | `_search_candidates` 拆出纯函数 `_parse_candidates_payload(payload, search_term)`（`results[].raw` 壳） | 同上（Coveo 顶层/raw 字段迁移） |
| `cssn.py` / `dbba.py` / `csres.py` | **未改代码**：`_parse_result` / `_find_all_matches_in_page` / `_parse_total_pages` 本就是纯函数；响应壳用「注入替身 client」或「patch `pilotstd.query.network.safe_post`」离线回放 | 最小 diff |

同批修复：`std_gov` 名称解析不再用 `len(std_number)` 切 `full_text`（新版页面 `get_text(" ")`
在标签边界插空，长度与 `std_number` 不等，会把年份截成 `"018 …"`）。回归由
`test_adapter_contract_std_gov.py::TestParsedFields::test_standard_name_regression` 锁定。

## 7. 维护流程（站点改版当天 / 日常）

1. **CI 或本地先红**：`python -m pytest tests/test_adapter_contract_*.py -q`，
   从 `[契约漂移]` 消息定位站点与 selector/字段；
2. **复抓前先判断**：是「结构改版」还是「数据自然变化」——结构改版修解析函数，
   数据变化只更新期望值（在提交说明里写明）；
3. **重抓**：`python scripts/ops/capture_adapter_fixtures.py --site <site> --live`，
   `git diff tests/fixtures/adapters/<site>/` 复核 URL/时间/sha256 与页面结构；
4. **补测试**：改解析函数时先在契约测试里加失败断言（测试先行），再修到绿；
5. **提交**：fixture 与解析函数、契约测试、本文件 §3.1 同批提交；
   涉及 `pilotstd/query/adapters/` 时按 G-031 同步 `docs/architecture/modules/query.md`。

新增受保护站点：在 `scripts/ops/capture_adapter_fixtures.py::build_cases()` 登记用例 →
`--site <new_site> --live` 生成 fixture → 新建 `tests/test_adapter_contract_<new_site>.py`
（复用 `tests/_adapter_contract.py` 的断言工具）→ 更新本文件与 `query.md`。

## 8. 遗留风险与未覆盖项（如实登记）

| # | 项 | 现状（2026-11-29 实测） | 影响 | 建议 |
|---|---|---|---|---|
| 1 | **18 个适配器未建契约**：ahbz/asme/ccsn/cqis/energy/gongbiaoku/hbba/iso_gov/jjg/jtst/mee/miit/ncha/njbz365/nrsis/sppt/sppt_local/tdpress | 本 lane 只覆盖 6 个代表站点；其余仍依赖 `defense_probe`（在线）与各自既有 fixture | 结构改版可能延迟发现 | 按站点风险分批扩容到全部 24 站（每站约 0.5 人日） |
| 2 | **详情页解析已与现网不符** | `std_gov._parse_meta` 对 2026-11 新详情页（`.basic-info`/`.catalog` 布局）0 命中，返回 None；`csres._fetch_detail_replaces` 的「被X代替」正则在详情页 0 命中（页面改为动态加载） | 详情页 `get_meta` 目前**无生产调用方**（grep 仅内部调用）；csres 替代关系只影响路由提示（debug 级） | 单独 lane 修详情页解析 + 补详情 fixture；本 lane 不纳入，避免大重构 |
| 3 | **ccsn 搜索页 0 条** | 实测 `GET /Zbbz/ZbbzList.aspx?KeyWord=…` 返回空表（`共 0 条`），疑似站点改为 AJAX 加载 | 该站查询实际不可用（非本 lane 引入） | 独立排查 ccsn 接口形态 |
| 4 | **api_webstore token 轮换** | 抓取脚本内置公开 search token；轮换后 `--live` 报 `HTTP 401` 可读错误 | 仅影响重抓，不影响 CI（离线） | 401 时从站点 bundle 取新 token 更新脚本（与适配器 `TOKEN` 同源） |
| 5 | **fixture 是时间点快照** | 只锁**结构**，不锁内容（如列表新增标准不会红） | 数据内容漂移不在契约范围 | 内容正确性由 `defense_probe` 与线上抽查承担 |
| 6 | **std_gov fixture 只有 1 条结果** | 未覆盖翻页 shell；cssn fixture 覆盖了 `next` 字段 | std_gov 翻页结构改动可能漏检 | 后续可加一个多结果关键词的 fixture |

## 9. 验证证据

```bash
python -m pytest tests/test_adapter_contract_*.py -q        # 71 passed（站点 59 + 框架 12）
python -m pytest tests/ops/test_capture_adapter_fixtures.py -q   # 抓取脚本离线逻辑
bash scripts/check_all.sh --fast --guards --local           # 门禁（见提交信息/CI）
```

抓取实测：6 站均 HTTP 200，单文件 1.9–45.4KB，限速 1 QPS、UA 轮换执行；
`capture_meta.json` 记录了每份 fixture 的 URL/时间/sha256。

## 10. 回滚

- 纯回滚：`git revert <本 lane commit>`；fixture 与测试同批，无运行时代码依赖；
- 若只想临时缓解（不建议）：不得删契约测试来「变绿」——按 §6/§7 修解析或更新期望值。
