# 24 个查询适配器能力实测计划（v3 能力书 unknown 项收口）

> **性质**：执行计划（本 lane **不联网执行**，不做外网批量、不写生产库）。
> **关联**：能力书 `config/site_capabilities.yaml`（schema 3.0）、生成矩阵
> `docs/reference/adapter-capabilities.md`、门禁 G-059/G-060。
> **唯一事实源**：样本清单在 `scripts/ops/measure_adapter_capabilities.py`（本文件的样本表由它渲染，
> 改样本请改脚本后重跑生成，避免两处漂移）。

## 1. 为什么要实测

能力书 v3 已把 24 站能力字段化，但「代码/文档能确认的」与「只能实测的」必须分开：

| 字段 | 当前状态 | 能否从代码确认 | 实测要回答 |
|---|---|---|---|
| `capabilities.name_search` | 18 true / 6 false | 能（检索参数是否接受自由文本） | 名称查询是否真的命中 |
| `capabilities.supports_download` | 6 true / 4 false / 14 unknown | 部分（`is_downloadable` 是否显式赋值） | 真实结果里全文是否可得 |
| `constraints.anti_crawl` | 3 已知 / 21 unknown | 部分（session/CSRF/token 可见） | 是否 403/429/验证码 |
| `constraints.timeout_seconds` | 24 已知（代码常量） | 能 | 真实 P90 耗时是否超时 |
| `status.historical_hit_rate` | 24 站全 0.0 | 否 | 每站真实命中率 |
| `status.measurement_status` | 24 unknown | 否 | 首次测量后转 measured |

## 2. 口径（先定义判据，再测）

- **命中**：查询返回 ≥1 条 `_search_candidates()` 结果，且首条 `standard_number` 与输入可解析等价
  （`parse_std_number` 归一化后 code/number 一致）；
- **耗时**：`_search_candidates` 墙钟毫秒（连接+解析，不含外层重试），记录 p50/p90；
- **反爬**：异常/响应文本命中 `403`/`429`/`captcha`/`验证码`/`forbidden`/`too many requests`
  任一即记「疑似反爬」，并回写 `anti_crawl`（cookie/token/session/unknown）；
- **名称查询**：以「中文/英文名称短语」为输入，记录站点是否返回候选（不算精确匹配）；
- **样本量**：每站 4 条/轮，**至少 2 轮**（不同时间段）才把 `measurement_status` 置
  `measured`（`sample_size` = 8，`measured_at` 记最后一轮日期）。

## 3. 24 站样本（每站 3 个已知标准号 + 1 个名称）

| 站点 | 号码 1 | 号码 2 | 号码 3 | 名称查询 | 出处 |
|---|---|---|---|---|---|
| hbba | JB/T 13964-2020 | SH/T 1610-2011 | SH/T 1752-2006 | 石油化工 | probe+e2e+doc |
| api_webstore | API 610-2004 | API SPEC 6D-2021 | API 579-1/ASME FFS-1 | centrifugal pump | e2e+doc |
| asme | ASME B16.5-2020 | ASME PTC 4-2013 | ASME BPVC Section VIII Div.1-2021 | pressure vessel | e2e+fixture |
| ahbz | NB/T 47016-2023 | GB/T 1.1-2020 | GB 50974-2014 | 压力容器 | probe+real |
| gongbiaoku | GB 50974-2014 | GB 50352-2019 | GB 50015-2019 | 消防给水 | fixture |
| njbz365 | NB/T 47033-2013 | API 610-2004 | SH/T 1610-2011 | 离心泵 | probe+e2e |
| std_gov | GB/T 10827.6-2023 | GB/T 1.1-2020 | GB/T 24001-2016 | 压力容器 | probe+real+e2e |
| csres | GB/T 17395-2024 | GB/T 8165-2008 | GB 50974-2014 | 压力容器 | probe+fixture |
| cssn | GB/T 8165-2008 | GB/T 35081-2018 | GB/T 16855.1-2018 | 机械安全 | probe+fixture |
| jjg | JJG 141-2013 | JJG 2099-2026 | JJG 806-2026 | 计量 | probe+fixture |
| dbba | DB50/T 1982-2026 | DB11/T 1951-2021 | DB50/T 950-2026 | 地方标准 | probe+e2e+fixture |
| ttbz | T/BSCA 0006-2026 | T/CECS 1998-2025 | T/CAS 123-2024 | 团体标准 | fixture+doc |
| cqis | DB50/T 950-2026 | DB50/T 1982-2026 | DB50/T 1234-2021 | 地方标准 | fixture+probe+e2e |
| iso_gov | ISO 16852:2016 | ISO 9001:2015 | ISO 8068:2006 | 质量管理体系 | probe+e2e+fixture |
| miit | SH/T 3167-2012 | SJ/T 11364-2014 | YD/T 1591-2009 | 通信 | fixture+real |
| jtst | JT/T 1601-2026 | JT/T 1600-2026 | JTG B01-2014 | 公路 | fixture+real |
| mee | GB 37822-2019 | HJ 164-2020 | HJ 700-2014 | 排放 | probe+fixture |
| nrsis | GB/T 958-2015 | GB/T 9151-2023 | GB/T 7931-2008 | 地质 | fixture |
| sppt | GB 2760-2024 | GB 7718-2011 | GB 28050-2011 | 食品添加剂 | fixture+real |
| sppt_local | DB S32/003-2025 | DB 31/2009-2026 | DB S45/053-2024 | 食品安全地方标准 | fixture |
| tdpress | TB 10621-2014 | TB 10623-2014 | TB 10001-2016 | 铁路 | fixture+real |
| ncha | WW/T 0118-2023 | GB/T 33290.21-2024 | WW/T 0001-2007 | 文物保护 | fixture+real |
| energy | NB/T 47016-2023 | DL/T 1189-2026 | NB/T 47033-2013 | 能源 | fixture+probe |
| ccsn | T/CECS 1998-2025 | T/CECS 1995-2025 | CECS 220-2007 | 工程建设 | fixture+real |

> 出处：`probe`=`health_probe.py::PROBES` 已校准探针；`fixture`=`tests/fixtures/` 冻结真实响应；
> `e2e`=`tests/test_e2e_adapters.py` 联网用例；`doc`=适配器注释示例；`real`=公开通用标准号。
> **预期失败是有效数据**：`iso_gov` 的纯名称样本预期被适配器代码门槛拒绝（记录为「名称检索不可用」，
> 用于验证 `name_search=false` 的口径），`ahbz`/`asme`/`cqis`/`miit`/`ttbz` 同理。

## 4. 执行步骤（人工维护窗口）

1. **离线核对计划**（零网络，可随时跑）：
   ```bash
   python scripts/ops/measure_adapter_capabilities.py
   ```
2. **维护窗口内单站试跑**（先 3 站验证脚本，再全量，避免一次性打满 24 站）：
   ```bash
   python scripts/ops/measure_adapter_capabilities.py --live --sites std_gov,csres,api_webstore
   # 确认 JSON 字段正常后：
   python scripts/ops/measure_adapter_capabilities.py --live --json C:/Temp/cap_measure_r1.json
   ```
3. **隔时段复测第二轮**：`--json C:/Temp/cap_measure_r2.json`（至少 2 轮，防「当天抽风」误判）。
4. **人工判定**（脚本只记录原始数据，不做结论）：
   - 命中率 = 命中条数 / 探测条数（按站聚合两轮）；
   - 疑似反爬：看 `anti_crawl_hint` 与失败率，必要时浏览器人工点验；
   - 名称查询：看 `kind=name` 的 `count/first_number`，与 `name_search` 声明比对。
5. **回填能力书**：
   - `status.historical_hit_rate`：优先用 `scripts/backfill_capabilities.py`（读
     `scripts/analyze_router_logs.py` 产出的指标 YAML，只写命中率/延迟两字段）；
   - `status.measurement_status` / `measured_at` / `sample_size`、
     `constraints.anti_crawl`、`capabilities.supports_download`、`capabilities.name_search`：
     **人工按实测结论回填**（门禁 G-059 会校验 measured 三要素一致性）；
   - 回填后重跑：`python scripts/check_site_capabilities.py` 与
     `python scripts/gen_adapter_capability_doc.py`（文档同批更新）。
6. **回写记录**：实测结论、失败站点与原因、复测时间写 `docs/onboarding/27-implementation-log.md`。

## 5. 本次边界与风险

- 本 lane **未执行**任何 `--live` 命令：无外网批量、无生产读写、无迁移；
- 样本号来自 fixtures/探针/公开标准号，**站点未收录**或样本号已废止都属正常测量结果；
- 站点改版（HTML 结构/IP 变更）会让样本时效性下降，建议季度复测；
- `energy`（纯 IP + 自签名证书）、`csres`/`cqis`（仅 HTTP）、`ttbz`（需会话预热）四类站点
  失败概率高，实测前先看 `docs/onboarding/15-query-adapter-matrix.md` 的「逐站请求模式/坑」。

## 6. 完成判据

- 24/24 站的 `measurement_status` 不再全为 `unknown`（允许个别站因不可达保留 `unknown` 并在
  notes 写明原因）；
- 至少 2 轮 96×2 次探测记录 JSON 存档（`C:/Temp`，不入仓）；
- 能力书 + 生成矩阵 + 本文档同批更新，G-059/G-060 双绿。
