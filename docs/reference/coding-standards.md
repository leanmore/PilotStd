# 编码规范详细版

## Python 规范

### 异常处理

| ✅ 正确 | ❌ 错误 |
|---------|---------|
| `except (ValueError, TypeError) as e:` | `except:` |
| `except Exception as e: logger.error(...)` | `except Exception: pass` |
| 捕获具体异常类型 | 裸 except 吞掉所有异常 |

### 日志

| ✅ 正确 | ❌ 错误 |
|---------|---------|
| `LoggerManager().info(...)` | `print(...)` |
| `LoggerManager().error("msg", exc_info=True)` | `_log("msg")` |
| 使用 `exc_info=True` 记录堆栈 | 手动拼接 traceback |

### 数据库

| ✅ 正确 | ❌ 错误 |
|---------|---------|
| 查询字段加索引 | 全表扫描 |
| 使用参数化查询 | 字符串拼接 SQL |
| 迁移脚本管理 Schema 变更 | 手动 ALTER TABLE |

## 分支意图注释（G-064，阻断级）

- **只写 why，不写 what**：兜底/守卫/降级/异常回退/配置开关特例/非显然常量阈值的分支，落笔前先回答三句：
  1. **何时走到**这里（触发前提/环境/数据条件）；
  2. **正常路径为什么走不到**（或为什么正常不触发）；
  3. **走到后会发生什么**（返回默认值、跳过、保留旧数据、丢失/泄漏/性能代价等后果）。
  落笔 1–2 行说清即可；禁止只把代码翻成中文（“当 try 命中异常时走降级”）或复述条件。
- **依据先查再写**：读调用方、测试、文档；找不到原因依据时写“原因/取值依据待作者确认”，不编造历史或动机。
  已有说清 why 的注释不推倒重写；缺哪句补哪句。A=必须补 why；B=可补可不补/决定不写须带理由；
  C=无需（自明类型/空值/边界检查、纯 re-raise 等，必须记录具体理由，不能只写“显然”）。
- **G-064 全仓门禁**：Python AST + TypeScript AST 扫全仓候选（不按 diff）；候选须紧邻 why 注释、
  显式 `# 无需注释: <理由>`，或命中 `scripts/intent_comment_baseline.json` 的 C/决定不写 B 记录。
  基线按 file+代码指纹匹配（不按行号），每条带理由，**只减不增**；新增/行内豁免也须 PR 写明理由并经评审。
- **G-012 的 3% 密度只是底线**：用于防“裸代码”，不是注释质量或“注释率”考核指标；不调高 3%，不以行数/比例替代 why 质量。

## TypeScript / Vue 规范

### 类型安全

| ✅ 正确 | ❌ 错误 |
|---------|---------|
| `const status: ParseStatus = res.status` | `const status = res.status as any` |
| 接口返回类型明确定义 | 使用 `any` 接收 API 响应 |
| `v-if` 控制渲染 | `v-show` 隐藏含敏感数据的元素 |

### 组件

| ✅ 正确 | ❌ 错误 |
|---------|---------|
| Composition API + `<script setup>` | Options API |
| Props 定义类型 | Props 无类型约束 |
| 响应式数据用 `ref` / `reactive` | 直接修改 props |

## 通用规则

- 单文件有效代码行 ≤500 行（>400 警告，>500 阻断且须提供拆分证据：同目录 `{文件名}/` 子目录或 `{文件名}_*.py` 模块；G-010）
- 新增函数必须有单元测试（G-034）
- 提交前 Ruff / Mypy 零错误（G-031）
- 禁止引入未使用的 import（G-020）

- **通知文案 emoji**：信息类标题允许保留 emoji（如聚合通知 `📦`，已在 `glossary.json` 记录）；错误类文案禁止 emoji。新增例外必须写入 glossary，避免未来去 emoji 治理误删。
