# Task 0 标准 adoption basis 取证来源记录

> 只读核对 `pilotstd/legal/standard_basis.py`（`resolve_standard_scope` / `ADOPTION_BASES`）与已批 P4 任务包；**未联网，未验证任何真实外部样本**。

| adoption_basis | 需要的取证 | Task 0 状态 | P4 处置 |
|---|---|---|---|
| `law_reference` | 法规/强标条款引用该标准的原文、URL、时间、hash | 未验证真实样本；仅代码口径 | 需 `StandardBasisProvider` 提供官方全文+URL+scope 证据；无证据不冻结 |
| `mandatory_standard_reference` | 强制性标准正文引用/官方公告取证 | 未验证 | 同上；不得仅凭标准号判强制 |
| `enterprise_declaration` | 企业标准信息公共服务平台自我声明（编号/页面/日期/快照） | 未联网核对平台可得性/字段 | 需用户/适配器提供证据；缺证据 gate 拒绝 |
| `contract` | 合同约定该标准（合同原文、定位、hash、时间） | 未验证；合同上传不在 P4 MVP | 未提供则不入依据 |
| `enterprise_document` | 制度/文件自身引用该标准（本制度原文+条款定位） | 可作为 scope 输入字段，但真实样本未验 | 用户 scope 提供 `adoption_evidence` 才可通过；否则推荐性标准 gate 拒绝 |

## P4 实现口径

- `scope.standard_adoptions[]` 每项必须含 `standard_number`、`adoption_basis`（5 类之一）、非空 `adoption_evidence`；否则 `scope_adoption_invalid` 422。
- `StandardBasisProvider` 默认不注入 → 标准依据不启用、不联网；标准候选必须同时有官方全文、非空 `source_url`、现行状态、L2 证据、scope/adoption 证据，经 `check_standard_basis` 放行后才能冻结为 `basis_kind=standard`、`legal_clause_id=null` 的快照。
- 无证据/无全文/无 URL → 不入依据，item `unverifiable`；不造标准 finding。
- 真实 adoption 来源可用性、平台字段、法律效力判断**未验证**；P4 不宣称标准依据已覆盖真实业务。
