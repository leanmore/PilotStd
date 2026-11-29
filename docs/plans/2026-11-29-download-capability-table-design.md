# 可下载站点 / 下载类型表设计评估（数据库 vs 配置文件）

> 背景：聚合搜索（P2 页 /aggregate）后续要接入「收藏 / 下载」链路，需要在结果行上直接回答：
> **这条标准能不能下载？用什么下载适配器？下载类型是什么（全文/仅元数据/需登录/无适配器）？**
> 当前这些判断散落在 `pilotstd/download/engine.py` 的 `_QUERY_TO_DOWNLOAD_SITE` 字典与按标准代号的分支里（代码硬编码）。

## 1. 现状（问题）

| 现状 | 问题 |
|---|---|
| `_QUERY_TO_DOWNLOAD_SITE`（查询站→下载站映射）硬编码在 engine.py | 新增/变更站点要改代码发版；无法运营 |
| 「GB 类→openstd」按标准代号分支 | 隐式规则；A-46 已暴露「非国标无适配器 / GB 无 hcno」是**能力边界**，但无数据化表达 |
| `config/site_capabilities.yaml` 只有查询侧能力（supported_types/batch_limit） | **没有下载侧字段**（适配器、是否需 hcno、全文/元数据、限流） |
| 聚合结果无「可下载性」标注 | UI 无法展示 badge，用户点了才知道失败 |

## 2. 方案对比

| 维度 | 配置文件（YAML/JSON） | **数据库表（推荐）** |
|---|---|---|
| 与查询结果 join（聚合结果逐条标注） | 每次读文件 + 内存匹配，尚可 | SQL join / 预加载缓存，自然 |
| 运行时变更（启用/禁用站点、限流调整） | 需改文件 + 重启/热载 | admin API 即时生效 |
| 运营元数据（last_verified_at、failure_count、rate_limit 实测） | 不适合（文件变脏、易冲突） | 表字段天然支持 |
| 历史审计（谁在何时改了某站能力） | 无 | 可配审计日志 |
| 版本管理/Code Review | ✅ 天然 | 需 seed 迁移 |
| 个人自用复杂度 | 低 | 中（一张表 + seed + API） |

**结论：主数据放数据库（SQLite，随迁移 seed 现有规则），配置文件只保留全局开关/低频默认值**。理由：
1. 聚合/下载是**运行时高频 join**场景，且要按站统计（成功率/失败原因），DB 更合适；
2. 站点能力会**持续演进**（新增适配器、A-27/A-46 类能力边界），需要可运营；
3. seed 迁移保证「代码仓仍是唯一事实源的初始值」，满足可复现/可 review。

## 3. 建议表结构（v1）

```sql
-- 下载站点（一个下载出口一个站点）
CREATE TABLE download_site (
  id INTEGER PRIMARY KEY,
  site_key TEXT UNIQUE NOT NULL,        -- openstd_download / ...
  display_name TEXT NOT NULL,           -- 展示名（i18n key 或中文，后续 i18n）
  adapter_module TEXT NOT NULL,         -- 下载适配器模块/类
  enabled INTEGER NOT NULL DEFAULT 1,
  base_url TEXT DEFAULT '',
  proxy_url TEXT DEFAULT '',
  rate_limit_per_min INTEGER DEFAULT 0, -- 0=不限
  notes TEXT DEFAULT '',
  updated_at TEXT NOT NULL
);

-- 下载类型（细粒度能力）
CREATE TABLE download_type (
  id INTEGER PRIMARY KEY,
  type_key TEXT UNIQUE NOT NULL,        -- full_text / metadata_only / requires_login / unsupported
  display_name TEXT NOT NULL,
  description TEXT DEFAULT ''
);

-- 站点 × 标准类型 能力矩阵（核心：聚合结果按「标准类型 + 查询来源站」判定可下载性）
CREATE TABLE site_download_capability (
  id INTEGER PRIMARY KEY,
  site_id INTEGER NOT NULL REFERENCES download_site(id),
  std_type TEXT NOT NULL,               -- GB / 行标 / 地标 / 团标 / 国际 / ASME ...
  download_type_id INTEGER NOT NULL REFERENCES download_type(id),
  requires_hcno INTEGER NOT NULL DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1,
  last_verified_at TEXT,
  failure_count INTEGER NOT NULL DEFAULT 0,
  UNIQUE(site_id, std_type)
);
```

Seed（迁移脚本）：把现网 `_QUERY_TO_DOWNLOAD_SITE` + 「GB→openstd（需 hcno）」+ 「非国标无适配器」规则写入；
engine.py 改为**查表判定**（带进程内 LRU 缓存 + 配置变更失效），表缺失/未命中时回退现有代码分支（安全网）。

## 4. 接入点

| 层 | 变更 |
|---|---|
| 迁移 | 新增 v? 迁移建 3 表 + seed（含 `openstd_download` 与现有映射） |
| 服务 | `pilotstd/download/capability_service.py`：`resolve(std_number, source_site) -> Capability{downloadable, type, adapter, reason}` |
| 引擎 | `engine.py` 选适配器改走 capability_service；保留代码兜底 |
| API | `GET /api/download/capabilities?numbers=...`（批量标注，供聚合页/收藏页）；`PUT /api/download/capabilities/{site}/{std_type}`（admin 维护，写审计） |
| 聚合页 | 结果行 badge：`可下载` / `仅元数据` / `无适配器`（点击跳现有下载/收藏动作，不新链路） |
| 观测 | 每次下载失败按 `failure_count` 累计；周巡检（#2 数据对账）纳入「能力表 vs 实际失败」偏差检查 |

## 5. 工作量与排期建议

| 批次 | 内容 | 估时 |
|---|---|---|
| D1 | 迁移建表 + seed + capability_service + 单元测试（矩阵判定/回退） | 0.5–1 天 |
| D2 | engine 接入 + `GET /api/download/capabilities` + 聚合页 badge | 0.5–1 天 |
| D3 | admin PUT + 审计 + 与数据对账联动（能力表 vs 实际失败偏差） | 0.5 天 |

> 建议纳入「聚合体验打磨」同一波（#7）之后执行（依赖聚合页收口），也可与 #6 下载链失败分类合并批次。
