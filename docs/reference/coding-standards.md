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

### UI 文案与 i18n（先于模板）

**i18n 不是事后补翻，也不是靠门禁兜底；它是写 UI 的第一步。** 开始写组件前，先把本次会出现的所有可见文案列出来，在三套语言包登记 key，再写模板。

1. **三语同提交**：任何用户可见文案（标题、标签、按钮、占位、帮助、选项、错误、空状态、`title`/`aria-label`）都必须在同一个提交中补齐对应端的 `zh-CN`、`en`、`zh-TW` 语言包；Web 是 `web/src/locales/*.json`，Win 是 `pilotstd/i18n/*.json`；通知/API 错误按其语言包同步。禁止先写中文或英文、等门禁或 reviewer 发现。
2. **只在语言包里写文案**：Vue 模板、`<script setup>`、store/composable、Win 界面代码中不写用户可见字面量；不用 `t(key) || '中文兜底'` 绕过，Win 端使用 `_("key")`；也不把翻译结果存进 state。`# i18n-allow` 仅限非 UI 元数据或测试夹具，且须在评审中说明理由。
3. **先定 key，再写模板**：key 按页面/功能命名（如 `settings.llm.base_url`），用 `t(key)`；动态标签/选项传 `labelKey` 后在渲染期 `t()`，不要在模块初始化时把 `t()` 结果存成常量（切语言不会更新）。
4. **Schema 驱动的设置字段**：后端 schema 的 `help_text` / `placeholder` / `options.label` 只是接口元数据与兜底，不是三语翻译层。通用渲染器的约定是：
   - 标签：`settings.<key>`
   - 帮助：`settings.<key>_help`
   - 占位：`settings.<key>_placeholder`
   - 选项：`settings.<key>_options.<value>`（空值写 `default`）
   新增或修改 schema 可见字段时，字段定义和三语 key 同一个提交；不要等前端渲染时显示后端中文。
5. **测试是新组件的验收项**：新页面/新设置区至少有一条切换 `zh-CN` 与 `en`（涉及繁体时加 `zh-TW`）后文案实际变化的测试；Schema 字段的 key 完整性由 `tests/test_settings_e2e_consistency.py` 守护。测试是安全网，不替代上面的编码习惯。
6. **声明式布局优先，专用组件是最后手段**：设置 Tab 需要分组/折叠/条件显示时，先在 `web/src/config/settingsTabLayouts.ts` 声明布局并由 `SettingsTabSchema` 统一渲染；只有声明式表达不了时，才允许专用组件，且字段读写与标签/帮助/选项仍必须复用 `DynamicSettingField`。不要为单个 Tab 复制布局——2027-01-01 已删除 LLM 专用的 `SettingsTabLlm.vue` 并收回通用渲染器。
7. **跨端同能力一起看**：新增/修改一个用户能力时，按 `docs/reference/ui-surface-map.md` 查 Web 与 Win 的现有入口；对端缺失要如实登记，不能用“本轮只做 Web”掩盖；文案、入口命名、数据/API 复用尽量保持一致。
8. **日期/时间也是文案**：用户可见日期/时间随当前应用语言格式化（Web 用 `new Date(iso).toLocaleString(locale.value)` / `toLocaleDateString(locale.value)`，不写死 `zh-CN`、不依赖浏览器默认 locale；Win 显示期统一走 `pilotstd/i18n/datetime_format.py`，格式模板在三语包，存储保持 ISO/原始值）；新增页面至少用中英文验证日期格式确实随语言变化。日志、文件名、审计、诊断 JSON 与数据导出保持机器格式，不随显示语言变化。
9. **后端注册的可见枚举/操作 id 也要有文案**：状态、错误码、维护操作等由后端注册、前端展示的 id，注册时同时在 Web/Win 对应三语包补 title/desc/label，不能让界面退回显示英文 `op_id`；新增这类枚举要有“注册表 ↔ 三语包”覆盖测试。

最简单的正例：

```vue
<script setup lang="ts">
import { useI18n } from 'vue-i18n'
const { t } = useI18n()
</script>

<template>
  <AppInput :placeholder="t('settings.llm.base_url_placeholder')" />
</template>
```

反例：模板直接写 `placeholder="例如 https://..."`，或从后端 schema 直接渲染 `help_text` 而不提供三语 key——后者在英文/繁体界面会整段显示中文。

## 通用规则

- 单文件有效代码行 ≤500 行（>400 警告，>500 阻断且须提供拆分证据：同目录 `{文件名}/` 子目录或 `{文件名}_*.py` 模块；G-010）
- 新增函数必须有单元测试（G-034）
- 提交前 Ruff / Mypy 零错误（G-031）
- 禁止引入未使用的 import（G-020）

- **通知文案 emoji**：信息类标题允许保留 emoji（如聚合通知 `📦`，已在 `glossary.json` 记录）；错误类文案禁止 emoji。新增例外必须写入 glossary，避免未来去 emoji 治理误删。
