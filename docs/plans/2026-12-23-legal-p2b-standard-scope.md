# P2-B 口径：强制标准与被引用/采用推荐性标准（2026-12-23）

> 依据 v6.4 §0.5/§3.2：标准依据不止强制性；强制性国家标准必须，被法律法规/强标引用、企业自我声明采用、合同约定、企业文件自己引用的推荐性标准同样有约束力。**前提是标准库现行有效性数据最新**。
> 本轮只补“范围/适用口径 + 提供器门”，不实现合规审查、引用关系自动抽取或 P4 报告。

## 1. 范围矩阵

| 标准号/来源 | 默认范围 | 放行要求 |
|---|---|---|
| `GB`（非 `GB/T`、`GB/Z`） | 强制国家标准 | 强制范围确认；仍须 status 现行 + L2 证据 + fresh standard witness + 适用性/来源启用 |
| `GB/T`、`GB/Z` | 推荐性 | 必须提供引用/采用依据：`adoption_basis ∈ {law_reference, mandatory_standard_reference, enterprise_declaration, contract, enterprise_document}` 且 `adoption_evidence` 非空（记录引用条款/声明/合同/制度文件位置）；否则 `recommended_not_referenced` |
| 其它编号（如 `DB35/T`、行业/团体标准） | 未确认 | 必须 `scope_override="mandatory"` 或 `"recommended"` 且 `scope_evidence` 非空；推荐性仍须 adoption；缺范围证据 `scope_evidence_missing`，未确认 `scope_unverifiable` |

- **不猜**：仅凭“页面还能打开/名称没废止/发布年份新”不构成强制或被引用；无法确认范围、现行有效、文本可得或引用关系 → **不引用**。
- **适用范围**：`applicability_match` 仍由调用方按具体业务/条款判断；提供器不替代 P4 适用性审查。
- **证据**：`adoption_evidence` 至少可回查引用出处（法规/强标条款号、合同编号与条款、企业声明文件、制度文件）；`scope_evidence` 为范围判定依据。当前提供器只校验字段非空与枚举，**不自动抓取/验证外部引用文件**（调用方/后续审查层负责取证留档）。

## 2. 提供器接口（`pilotstd/legal/standard_basis.py`）

```python
check_standard_basis(
    db, standard_number, *, now,
    applicability_match=True, enabled_source=True, live_status=None,
    scope_override="", scope_evidence="",
    adoption_basis="", adoption_evidence="",
) -> GateDecision
```

判定顺序：
1. `standard_validity` 无行 → `not_found`；
2. 范围闸：`resolve_standard_scope` → `mandatory` / `adopted_recommended` / `recommended_not_referenced` / `scope_evidence_missing` / `scope_unverifiable`；
3. 现行状态 + L2 存在性证据（现行行 + `last_checked_at`）；
4. 单一 `standard` 见证 `usable_until`（`next_check_at`，空则远期常量）+ `based_on_generation == 当前 generation`；
5. 适用性、来源启用（含 `standard_basis` task_state=`disabled` 拒绝）与 live_status（只加严）。

- `classify_standard_scope(number)` 仅按编号前缀给出建议范围，**不是**自动取证；非 GB 编号不能仅凭分类放行。
- `FAR_FUTURE=9999-12-31T23:59:59+08:00` 仅用于无明确到期日的推荐性标准；实际失效靠标准公告刷新同事务 bump generation。

## 3. 失效与刷新链

- **标准公告刷新**：`announcement/_persist.py::persist_batch` 公告三写事务内 bump `legal_source_state(standard_basis).state_generation`；公告写失败回滚则 generation 不变；旧 `based_on_generation` 见证 stale，重算/新读前不得放行。
- **来源配置启用/禁用**：`set_standard_basis_enabled` 改 task_state 并 bump（状态不变不重复 bump）。
- **单一见证**：标准提供器不进入 drift_mode 三态、不要求 list/detail 双见证；`task_state` 仅 `scheduled/disabled`。
- 本轮不修改 `standards`/`standard_validity` 主表，不写标准链，不注册 `ALL_ADAPTERS`。

## 4. 验收与边界

- 单测：`tests/unit/legal/test_standard_basis_v64.py::test_p2b_scope_mandatory_or_referenced_adopted`（GB 强制、GB/T 无依据拒绝、合同/声明等有依据放行、未知编号及 scope 证据边界）；`test_standard_announcement_bump_v64.py`（同事务 bump + 回滚）；既有单见证/远期/拒绝测试继续通过。
- 边界：引用/采用关系与 `scope_evidence` 的取证由调用方/后续审查层完成；未实现从法规条款自动抽取引用、未接入 P4 `compliance_basis_snapshot` 事件驱动重审、未对强制性行标/地标做默认推断；标准库有效性最新仍依赖标准公告/时效检查正常运行。
