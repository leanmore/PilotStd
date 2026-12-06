# 能力书回写 P0（文件型维护 op + 热加载）设计（retro-doc）

> 2026-12-06。**本文按已实现代码回填**，不是事前设计稿；与最初口述设计的差异，见文末「实现差异」。
> 目标：把「测量 → 聚合 → 回填 YAML」从手工 `cp` 改成受控维护 op，具备 dry-run、备份、审计、回滚，
> 写入后无需重启即生效；不自动 apply，不改路由字段/站点集，不改 Win 打包。

## 一、四个既定决策（实现依据）

1. **YAML 写入用 `ruamel.yaml`**（round-trip，保注释/顺序）；仅 Docker 安装并锁 `>=0.18,<0.19`；
   Win 继续 PyYAML 只读、不打包 ruamel；op/写层内 **lazy import**。
2. **文件备份/审计放 op 内**；`MaintenanceOp` 契约与 `maintenance_ops.py` **一行不改**（有效 399 行），
   框架只提供单飞锁、一次性 `plan_token`、任务执行历史原语。
3. **`QuotaManager` 保留并按站点集对齐**：新增站点初始化默认配额、删除站点清理状态、
   现有站点保留已用计数；热加载重建 `RoutingService` 时复用配额。
4. **注册在 `docker/app.py` lifespan**：`ensure_registered()` 失败 `logger.error` 后继续启动，
   不 fail-fast；幂等；不在 import 期注册；不启动 lifespan 时注册表仍只有原 3 个 op。

## 二、op 契约

- `op_id=capability_book_apply`，risk `medium`，`mutates_db=false`（写文件），
  `backup_required=false`（**文件型 op 不触发 DB 备份**），`dry_run_supported=true`，timeout 300s；
- 输入：`rounds=[id1,id2]`，两个实测 JSON 标识，限定
  `<data_dir>/capability_measurements/<run_id>.json`（Docker `/app/data/capability_measurements/`）；
  **不放 config/**（config 是权威配置/人工可改，实测 JSON 是运行时数据）；
- 校验：两轮 ID 合法/不越界、文件存在/JSON/结构合法、`rounds[0]` 不晚、结束时间间隔 ≥6h；
- 聚合：`aggregate_status` 唯一实现（都 exact→exact；一 exact 一 semi/都 semi→semi+unstable；
  任一 miss→miss+unstable；任一轮缺站→不写该站）；
- 只写 `status.measurement_*` 六字段（`measurement_status/measured_at/sample_size/
  measurement_round1/measurement_round2/measurement_aggregate`），保留 round1/2 原始计数，
  不改 `historical_hit_rate`/路由字段/站点集；
- dry-run 只读：返回 `plan_hash/plan_token/expires_in_seconds/sites_changed/sites_unchanged/
  unstable/missing/unknown/diff`；不写 YAML/实测文件、不 touch mtime、不写审计；
- apply：重算 plan 校验 hash → 文件备份 `site_capabilities.yaml.bak.<YYYYMMDDHHMMSS>` →
  ruamel round-trip 写 `.tmp` → `os.replace` 原子替换 → 强制热加载 → op 域审计
  `CAPABILITY_BOOK_APPLY`；任一步失败自动恢复 `.bak`（reload 失败还回滚 reload）并 5xx；
- API：`POST /api/maintenance/ops/capability_book_apply/dry-run|apply`（admin + CSRF）；
  `maintenance.py` 通用端点按 `mutates_db` 分流；不新增路由。

## 三、热加载与配额

- `pilotstd/query/routing/service_cache.py`（独立模块，避免 `router_v2.py` 撞 G-010）：
  缓存键 `(realpath,mtime_ns,size)`；键变锁内重建；未变复用；重建失败保留旧对象 + `logger.error`；
  `reload_routing_service(force=True)` 供 op 用，失败抛出；`reset_routing_service()` 仅测试；
- 保留配额：按站点 ID 对齐（新增初始化、删除清理、存量保留）；换路径不继承；
- 聚合服务端/工厂每次新建 `RoutingService`，天然读最新文件；Win 端不跑 op，随发版更新。

## 四、注册与错误处理

- `pilotstd/monitor/capability_book_apply.py::ensure_registered()` 幂等注册；
- `docker/app.py` lifespan 在 LoggerManager 后调用；失败 `logger.error`，继续启动；
- 已知文件型 op 才允许分流；其它 `mutates_db=false` 的未知 op dry-run/apply 均 422 拒绝。

## 五、测试与验收

- 93 例：聚合 6 组合、dry-run 只读、令牌一次性/漂移/并发 409、原子写与 `.tmp` 清理、
  备份逐字节恢复、reload 失败回退、Quota 对齐、lifespan 注册/不注册、24 站点 round-trip、
  API admin/CSRF、未知文件型 op 拒绝；
- 门禁：G-059/G-060、G-010/G-013/G-031/G-048/G-052；`check_all --fast --ci` 绿；无迁移；
- 生产：先部署（ops 列表 4 个 + 普通查询/聚合抽样一致）→ 投放两轮 JSON → dry-run → 人工确认 → apply。

## 六、实现差异（相对最初口述设计）

1. **输入目录**：设计稿写 `{"rounds":[...]}` 但未定位置；实现按主控 2026-12-06 决策放
   **`data/capability_measurements/`**（数据卷），而非 config/；
2. **文件型 apply 路径**：框架 `apply()` 对 `mutates_db=false` 直接 422；为不改契约，文件型
   apply 在 op 内实现（复用框架单飞锁/令牌/任务历史），API 按 `mutates_db` 分流；
3. **注册位置**：用户最初分析写 `docker/api/maintenance.py`，后改为 **lifespan**（`docker/app.py`），
   避免 import 期副作用；实现按后者；
4. **热加载模块**：未直接膨胀 `router_v2.py`，新增 `service_cache.py`（`router_v2` 再导出），
   以守 G-010；语义与设计一致；
5. **rounds 文件时间**：结束时间取 `finished_at` → `generated_at` → 文件名时间兜底；
   设计稿未细化，实现取保守顺序；
6. **响应字段**：按设计保留 `plan_hash/plan_token/backup_path/audit_id/reloaded`，另加
   `applied/already_clean/missing/unknown/diff_truncated` 等可观测字段；
7. **设计稿文件**：原 `docs/plans/2026-12-06-capability-book-writeback-design.md` 不在仓库，
   本文为按代码回填的 retro-doc；手写同步路径已在 08/27 标停用。
