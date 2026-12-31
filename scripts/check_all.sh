#!/usr/bin/env bash
# ============================================================
# 统一门禁入口 (Single Source of Truth for Gates)
# 用法: bash scripts/check_all.sh [--fast|--deep|--docs|--all] [--ci]
# ============================================================
set -euo pipefail

# ============================================================
# 参数解析：支持叠加多个模式（如 pre-commit 的 `--fast --guards`）
#  历史缺陷：原实现只取 $1（MODE="${1:---fast}"），
#  钩子里写的 `--fast --docs` 实际只跑了 --fast，
#  导致 docs/治理类门禁从未参与提交校验（实测日志中无 docs 步骤）。
# ============================================================
MODES=()
WITH_LINT=0
for arg in "$@"; do
    case "$arg" in
        --fast|--docs|--deep|--guards|--local|--all|--ci) MODES+=("$arg") ;;
        --with-lint) WITH_LINT=1 ;;
        *)
            echo "Usage: $0 [--fast|--docs|--deep|--guards|--local|--all|--ci] [--with-lint]" >&2
            exit 1
            ;;
    esac
done
if [ ${#MODES[@]} -eq 0 ]; then
    MODES=(--fast)
fi
EXIT_CODE=0

# --- 颜色定义 ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

log_pass() { echo -e "${GREEN}✅ [PASS]${NC} $1"; }
log_fail() { echo -e "${RED}❌ [FAIL]${NC} $1"; EXIT_CODE=1; }
log_warn() { echo -e "${YELLOW}⚠️  [WARN]${NC} $1"; }

# ============================================================
# --fast: 本地提交快速检查 (<10s)
# ============================================================
run_fast() {
    echo "🔍 Running FAST checks..."

    # G-010: 代码规模控制
    if python scripts/check_g_010_code_size.py; then
        log_pass "G-010 代码规模控制"
    else
        log_fail "G-010 代码规模控制"
    fi

    # G-011: 动态属性完整性
    if python scripts/check_g_011_attr_integrity.py; then
        log_pass "G-011 动态属性完整性"
    else
        log_fail "G-011 动态属性完整性"
    fi

    # G-015: 相对导入有效性
    if python scripts/check_g_015_relative_imports.py; then
        log_pass "G-015 相对导入有效性"
    else
        log_fail "G-015 相对导入有效性"
    fi

    # G-005: 日志规范（禁止 _log()、裸 print 与 print(stderr)；pilotstd/templates/ 已排除）
    # 2026-10-16 接线：该门禁此前**从未被任何入口调用**（check_all.sh / CI / husky 三处零命中），
    # 于是"rglob 走进 cookiecutter 模板 → ast.parse 崩"的自身缺陷长期不可见。修复后首次跑到
    # 结尾即报出两处真实违规（pilotstd/ui 下的 print(stderr)，已同批改为 logger）。
    if python scripts/check_g_005_log_tags.py; then
        log_pass "G-005 日志规范"
    else
        log_fail "G-005 日志规范"
    fi

    # G-012: SQL Schema 完整性
    if python scripts/check_g_012_sql_schema.py; then
        log_pass "G-012 SQL Schema"
    else
        log_fail "G-012 SQL Schema"
    fi

    # G-012: 注释密度
    if python scripts/check_g_012_comment_density.py; then
        log_pass "G-012 注释密度"
    else
        log_fail "G-012 注释密度"
    fi

    # G-048: 架构文档模块计数一致性（core.md 的「子模块数」= 包内实际 .py 数）
    # 起因：该行曾连续漂移 12 个文件而无人察觉（无门禁比对内容数字，只比对文档是否存在）
    if python scripts/check_g_048_core_module_count.py; then
        log_pass "G-048 架构文档模块计数"
    else
        log_fail "G-048 架构文档模块计数"
    fi

    if python scripts/check_g_049_manager_size.py; then
        log_pass "G-049 manager.py 防膨胀"
    else
        log_fail "G-049 manager.py 防膨胀"
    fi

    # G-050: 静默吞错棘轮（体检 D-8/D-9/D-10）——存量锁在基线，新增即阻断
    # 基线：scripts/silent_errors_baseline.json（pass 43 / return 44 / debug 112，2026-10-17）
    if python scripts/check_g_050_silent_errors.py; then
        log_pass "G-050 静默吞错棘轮"
    else
        log_fail "G-050 静默吞错棘轮"
    fi

    # G-065: tests/unit/ui 的 PyQt6 导入必须在导入前 importorskip，防 full 后端作业收集阶段红
    if python scripts/check_g_065_ui_test_imports.py; then
        log_pass "G-065 UI 单测 PyQt6 导入守卫"
    else
        log_fail "G-065 UI 单测 PyQt6 导入守卫"
    fi

    # E-5: capabilities 注册表不得残留 migrating（此前该脚本无任何调用方）
    if bash scripts/check_no_migrating.sh >/dev/null 2>&1; then
        log_pass "E-5 capabilities 无 migrating"
    else
        log_fail "E-5 capabilities 无 migrating"
    fi

    # E-1: 能力矩阵必须与代码同步（AGENTS §七此前无强制；--check 忽略时间戳）
    if python scripts/generate_capabilities.py --check >/dev/null 2>&1; then
        log_pass "E-1 capabilities 矩阵已同步"
    else
        log_fail "E-1 capabilities 矩阵已同步"
    fi

    # G-039: 冲突标记检查（禁止 <<<<<<< / ======= / >>>>>>> 入库）
    # 起因（2026-09-26）：一次合并产生了带冲突标记的提交，却通过了当时全部门禁
    if python scripts/check_no_conflict_markers.py; then
        log_pass "G-039 冲突标记检查"
    else
        log_fail "G-039 冲突标记检查"
    fi

    # G-040: i18n 硬编码检查（组件里不得新写死中文，只拦新增）
    # 起因（2026-09-26）：SettingsTabSchedule.vue 整页 0 处 t()、文案全硬编码中文，
    # 而当时没有任何门禁能拦住——check_i18n_key_count.py 只比 locales 顶层 key，
    # 与"组件是否真的用了 i18n"无关。存量记入 scripts/i18n_hardcoded_baseline.txt，
    # 只有**超出基线**（新写死的中文）才 FAIL。
    if python scripts/check_i18n_hardcoded.py; then
        log_pass "G-040 i18n 硬编码检查"
    else
        log_fail "G-040 i18n 硬编码检查"
    fi

    # G-047: Python 侧 i18n 硬编码中文（只拦新增）
    # 起因（技术债阶段批次⑤）：G-040 只扫 web/src/**/*.{vue,ts}，**Python 侧完全无门禁**
    # ——今天往 pilotstd/ 写死中文，13 道 CI 全绿（实测存量 249 文件 / 2055 处）。
    # 判定：AST 字符串字面量含 CJK，**跳过 docstring**——因为 check_g_012_comment_density.py
    # 强制要求注释与 docstring 用中文；若走行级正则会命中约 8791 行（误报比约 4.6:1）并把
    # 门禁强制的规范判为违规（自我否证）。
    # 存量记入 scripts/i18n_hardcoded_python_baseline.json，只有**超出基线**的新增才 FAIL。
    # 注意：必须写成 if 条件形式（脚本开头 set -euo pipefail，裸命令非 0 会直接终止脚本）。
    if python scripts/check_i18n_hardcoded_python.py; then
        log_pass "G-047 Python 侧 i18n 硬编码检查"
    else
        log_fail "G-047 Python 侧 i18n 硬编码检查"
    fi

    # G-055: 设计令牌门禁（只拦新增硬编码视觉样式）
    # 起因（2026-11-21 设计令牌治理）：全量替换把 979 条可映射硬编码改成令牌后，
    # 若没有门禁，新代码会立刻把技术债写回去（沿用 G-040 的"只拦新增 + 基线"先例）。
    # 判定：A 类（值可映射到已定义令牌）必须为 0；B/C 类不得超过基线次数；
    # 次数减少只打 [STALE] 提示，不阻断、不自动改基线（基线由人工维护）。
    # 必须写成 if 形式（set -euo pipefail 下裸命令非 0 会直接终止脚本）。
    if python scripts/check_design_tokens.py; then
        log_pass "G-055 设计令牌门禁"
    else
        log_fail "G-055 设计令牌门禁"
    fi

    # G-058: Win 视觉字面量门禁（pilotstd/ui + main.py 不得写死 hex/rgba/rgb/hsl）
    # 起因（2026-12-04 视觉令牌收口 A1~A3）：themes.py 手写 QSS 配色与约 22 处控件内联色值
    # 已收敛到「Web 源 → gen_win_tokens → tokens_generated → themes/theme_tokens」单链；
    # 允许清单只有生成产物 tokens_generated.py（颜色字面量是它的正当内容），不设基线、A=0。
    if python scripts/check_win_visual_literals.py; then
        log_pass "G-058 Win 视觉字面量门禁"
    else
        log_fail "G-058 Win 视觉字面量门禁"
    fi

    # G-059: 站点能力书一致性（config/site_capabilities.yaml v3 ↔ ALL_ADAPTERS ↔ BaseAdapter）
    # 起因（2026-12-04，v0.266.0 能力书 v3）：能力书是 Web 路由/聚合与 Win 聚合窗口共用的事实源，
    # 但 24 个生产适配器与能力书无任何门禁核对；v3 要求 schema 3.0、24/24 站点、v3 必填字段
    # 齐全（值可为 unknown，不许缺省）、supports_replaces_detail 逐站等于类属性。
    if python scripts/check_site_capabilities.py; then
        log_pass "G-059 站点能力书一致性"
    else
        log_fail "G-059 站点能力书一致性"
    fi

    # G-060: 适配器能力矩阵文档与能力书同步（文档由 YAML 生成，不一致即红）
    # 起因：docs/reference/adapter-capabilities.md 由 gen_adapter_capability_doc.py 生成；
    # 手工维护必然漂移（历史教训：实现摘要写 21 站、实际 24 站）。--check 逐字节比较。
    if python scripts/gen_adapter_capability_doc.py --check; then
        log_pass "G-060 能力矩阵文档与能力书同步"
    else
        log_fail "G-060 能力矩阵文档与能力书同步"
    fi

    # G-061: Win UI i18n 文案门禁（pilotstd/ui/** 不得残留未翻译中文文案，UI 层收紧为 0）
    # 起因（2026-12-04 硬编码审计 §三-C）：72 处 UI 上下文中文串未走 _()/tr()，zh_TW/en 下仍显示
    # 简体中文；G-047 的 UI 文案埋在全库大基线里无法逐项收紧。AST 判定，排除 docstring/日志/
    # # i18n-allow/_() 包裹；整文件豁免仅 4 个非 UI 模块（scripts/win_ui_i18n_baseline.json 附理由）。
    if python scripts/check_win_ui_i18n_literals.py; then
        log_pass "G-061 Win UI i18n 文案门禁"
    else
        log_fail "G-061 Win UI i18n 文案门禁"
    fi

    # G-062: 门禁只读源码硬规则——门禁脚本不得运行期 import 被测业务代码（pilotstd/docker）
    # 起因（2026-12 第二次同类病）：G-059 import 适配器缺 httpx、i18n 测试 import UI 缺 PyQt6，
    # 都让与业务无关的门禁作业假红。规矩：门禁一律 AST/文本解析；本门禁机械校验
    # scripts/check_*.py（含 scripts/ops/check_*.py）零业务 import、零 importlib/exec 间接加载。
    if python scripts/check_gate_ast_only.py; then
        log_pass "G-062 门禁只读源码（禁止运行期 import 被测代码）"
    else
        log_fail "G-062 门禁只读源码（禁止运行期 import 被测代码）"
    fi

    # 跨端令牌一致性（DS 阶段一）：Win 端产物必须与 Web 源同步。
    # 生成脚本只读 Web 源、只写产物；此处只做「是否已同步」的校验，不改文件。
    if python scripts/gen_win_tokens.py --check; then
        log_pass "跨端令牌一致（Win 与 Web 同源）"
    else
        log_fail "跨端令牌不一致（请运行 python scripts/gen_win_tokens.py 后提交）"
    fi

    # G-043: 敏感端点审计接线（凭证生命周期 / 权限与身份边界 / 不可逆批量销毁）
    # 起因（2026-09-26，第 2 批安全审计闭环）：全库仅 4 处 write_audit，而 @require_role
    # 端点有 61 处；改密、轮换静态令牌、改写通知渠道凭证这三类 P0 操作「放行不写审计」
    # 此前无门禁拦截。判定按**模块**粒度，待接入的 P1/P2 端点在脚本 EXEMPT_ROUTES
    # 显式登记（每条带理由，禁止无理由豁免）。
    if python scripts/check_sensitive_endpoint_audit.py; then
        log_pass "G-043 敏感端点审计接线"
    else
        log_fail "G-043 敏感端点审计接线"
    fi

    # G-044: 术语与禁用词检查（notification.* 文案术语一致 + 禁用词）
    # 起因（2026-09-26，第 5 批术语治理）：语言包中同一概念多译法（归档/保存、
    # 废止/作废、无法识别/未识别、未查询到/未命中）+ 技术黑话残留（适配器/堆栈）。
    # 术语唯一数据源 docs/governance/glossary.json；作用域限 notification.*
    # （界面标签用词自由度更高，全量扫描会命中"保存项目"等正确用法）。
    if python scripts/check_terminology.py; then
        log_pass "G-044 术语与禁用词检查"
    else
        log_fail "G-044 术语与禁用词检查"
    fi

    # G-045: 通知系统覆盖度基线（41 事件 × i18n/e2e/审计/术语）
    # 起因（2026-09-26，第 11 批收尾审计）：无门禁则基线必腐化——实测 5 处
    # trigger_file 元数据失真长期潜伏（3 处指向已删除文件、3 处记为投递管道
    # 而非触发端点，其中后者会让审计维度误判为"安全事件无审计"）。
    # 判定：i18n 键齐备 + e2e 覆盖且 trigger_file 存在 + 安全事件有 write_audit
    # 为阻断项；术语登记为跟踪项（--strict 才升阻断），故不会因登记率低而常红。
    if python scripts/audit_notification_coverage.py; then
        log_pass "G-045 通知系统覆盖度基线"
    else
        log_fail "G-045 通知系统覆盖度基线"
    fi

    # G-046: 通知链路审计（吞错 / 空文本风险 / 缺空值守卫）
    # 起因（L-08，第 13 批）：该脚本早已存在但**未接入 CI**——因其判定逻辑有 3 类缺陷
    # （问题数 79 全为误报：A-1 是恒真式、A-2 过粗 74.8%、A-3 不解析 EVENT_* 常量），
    # 接入即常红。修复判定后问题数归零（实测 79 -> 0），故可零基线接入。
    # 判定：退出码非 0 即阻断（--strict 声明"不接受任何发现"）。**不设静默基线**——
    # 本仓库当前问题数为 0，任何新发现都应立即阻断（P-104 门禁不绕过）。
    # 注意：必须写成 if 条件形式（脚本开头 set -euo pipefail，裸命令非 0 会直接终止脚本）。
    if python scripts/audit_notification_chain.py --strict; then
        log_pass "G-046 通知链路审计"
    else
        log_fail "G-046 通知链路审计"
    fi

    # 前端类型检查（对齐 CI 的 `pnpm run type-check`，即 -p tsconfig.app.json）
    # 两个缺陷都在这一处（2026-09-26 实测）：
    # ① 必须把命令写进 if 条件：脚本开头是 set -euo pipefail，裸命令一旦返回非 0 会立刻
    #    终止整个脚本，下面的 log_fail 分支永远不可达——表现为"没有任何 FAIL 行、退出码 1"，
    #    会把"vue-tsc 工具缺失或类型错误"误报成"门禁莫名其妙挂了"。
    # ② 必须显式 -p tsconfig.app.json：web/tsconfig.json 是方案式配置（"files": [] + 仅
    #    references），不带 -p 时 vue-tsc 不检查任何文件、恒返回 0 → 这一步曾是**假绿**
    #    （注入真实 TS2322 后仍 PASS，而带 -p 立即报错），与 CI 的真检查口径不一致。
    if [ -d "web" ]; then
        if (cd web && npx vue-tsc -p tsconfig.app.json --noEmit 2>/dev/null); then
            log_pass "vue-tsc 类型检查"
        else
            log_fail "vue-tsc 类型检查"
        fi
    fi

    # G-027: Vue 组件 defineOptions（对齐 CI 的 test-frontend 步骤）
    # 2026-09-21 纳入本地：此前只在 CI 跑，新增组件漏写 defineOptions 会"本地全绿、CI 红"
    # 并连带阻断版本发布与镜像构建，代价是多跑一整轮 CI。
    if python scripts/check_g_027_define_options.py; then
        log_pass "G-027 组件 defineOptions"
    else
        log_fail "G-027 组件 defineOptions"
    fi

    # G-XXX: _wait_worker 防回潮（ADR-008）
    _wait_violations=$(grep -rn '_wait_worker' tests/ --include='*.py' \
        --exclude='helpers/__init__.py' 2>/dev/null || true)
    if [ -z "$_wait_violations" ]; then
        log_pass "G-XXX _wait_worker 防回潮"
    else
        echo "$_wait_violations"
        log_fail "G-XXX _wait_worker 防回潮 — 请使用 wait_for_worker_and_ui"
    fi

    # G-052 第二阶段（P2-07，2026-11-14）：近 3 个月改动文档里的计数类声明，
    # 必须登记在 COUNT_CLAIMS（由 G-052 校验数字）或在 scripts/count_claims_exempt.json
    # 里写明理由。拿不到 git 历史时脚本自行降级 WARN，不会误红浅克隆环境。
    if python scripts/audit_count_claims.py --strict; then
        log_pass "G-052 计数声明全覆盖审计"
    else
        log_fail "G-052 计数声明全覆盖审计"
    fi

    # G-064: 分支意图注释门禁（与 CI test-frontend 同脚本；全仓扫描，依赖 Node/TS）
    # 2026-12-30 合并后教训：本地未跑此门禁，导致 CI 首次暴露 111 个候选；必须本地先拦。
    if python scripts/check_g_064_intent_comments.py; then
        log_pass "G-064 分支意图注释门禁"
    else
        log_fail "G-064 分支意图注释门禁"
    fi

    # 入仓合规（与 CI repo-compliance 同脚本；本地按 origin/main...HEAD，CI push 用 COMPLIANCE_RANGE）
    # 定向例外只认 .github/scripts/repo_compliance_exceptions.txt 的精确历史证据路径。
    if bash .github/scripts/check-repo-compliance.sh; then
        log_pass "入仓合规检查（repo-compliance 同口径）"
    else
        log_fail "入仓合规检查（repo-compliance 同口径）"
    fi
}

# ============================================================
# --docs: 文档生成 + 守护 (顺序不可逆，生成失败不进入守护)
# ============================================================
run_docs() {
    echo "📄 Running DOCS pipeline (Generate → Guard)..."

    # Step 1: 生成数据文件（如果缺失）
    if [ ! -f "coverage.xml" ]; then
        echo "   ⏳ coverage.xml 不存在，正在生成..."
        python -m pytest tests/ -q --tb=short --cov=pilotstd --cov-report=xml \
            --ignore=tests/gui/ \
            --ignore=tests/test_regression_architecture.py \
            --ignore-glob="*test_ui*.py" \
            --ignore=tests/test_scan_misc.py \
            --ignore=tests/test_groups23_remaining.py \
            --ignore=tests/test_last_push.py \
            --ignore=tests/test_unified_progress.py \
            --ignore=tests/test_ci_scan_fix.py \
            -n auto 2>/dev/null || log_warn "coverage.xml 生成失败，生成器将使用降级数据"
    fi

    # Step 2: 生成器（失败则直接阻断，不进入守护）
    echo "   📊 运行 generate_status_metrics.py..."
    if python scripts/generate_status_metrics.py; then
        log_pass "generate_status_metrics.py"
    else
        log_fail "[G-032] 指标生成失败，跳过守护检查"
        exit 1
    fi

    echo "   📊 运行 generate_coverage_report.py..."
    if python scripts/generate_coverage_report.py; then
        log_pass "generate_coverage_report.py"
    else
        log_fail "[G-032] 覆盖率报告生成失败，跳过守护检查"
        exit 1
    fi

    # G-034: 覆盖率阈值（必须紧跟在报告生成之后，否则会读到上一次的旧数）
    # 2026-10-17 接线（体检 A-3/B-1）：脚本此前从未被任何入口调用，修好解析与阈值来源后在此落地。
    if python scripts/check_g_034_coverage_threshold.py; then
        log_pass "G-034 覆盖率阈值"
    else
        log_fail "G-034 覆盖率阈值"
    fi

    # Step 3: 守护器
    echo "   🛡️  运行 G-032 守护器..."
    if python scripts/check_g_032_doc_health.py; then
        log_pass "G-032 文档健康度守护"
    else
        log_fail "G-032 文档健康度守护"
    fi
}

# ============================================================
# --guards: 治理守护（只读、校验**入库产物**，CI 与本地共用）
#   pre-commit 钩子也跑一份作为 fail-fast，但权威执行点仍是 CI。
#   含 G-032：它同时覆盖本地产物（STATUS.md，gitignored）与入库文档
#   （coverage-report.md 等）；本地能完整校验四维度，CI 因无 STATUS.md
#   自动放行相关维度（gates.md G-032 章节已说明，属设计决策）。
#   G-038（ruff+mypy+裸 noqa）需要 PATH 上存在 ruff/mypy 可执行文件，
#   不同开发机是否安装不一致，故仍留在 --deep，不纳入提交时门禁。
# ============================================================
run_guards() {
    echo "🛡️  Running GOVERNANCE guards (read-only)..."

    # Schema 一致性
    if python scripts/check_schema_consistency.py; then
        log_pass "Schema 一致性"
    else
        log_fail "Schema 一致性"
    fi

    # G-032: 文档健康度守护（不生成，只校验）
    if python scripts/check_g_032_doc_health.py; then
        log_pass "G-032 文档健康度守护"
    else
        log_fail "G-032 文档健康度守护"
    fi

    # G-056: 文档死链扫描（markdown 相对链接；G-032 只查反引号里的全路径引用）
    if python scripts/check_g_056_doc_deadlinks.py; then
        log_pass "G-056 文档死链扫描"
    else
        log_fail "G-056 文档死链扫描"
    fi

    # G-037: 触发条件对齐
    if python scripts/check_g_037_trigger_alignment.py; then
        log_pass "G-037 触发条件对齐"
    else
        log_fail "G-037 触发条件对齐"
    fi

    # G-030: 技术债联动
    if python scripts/check_g_030_tech_debt.py; then
        log_pass "G-030 技术债联动"
    else
        log_fail "G-030 技术债联动"
    fi

    # G-033: ADR 完整性
    if python scripts/check_g_033_adr_integrity.py; then
        log_pass "G-033 ADR 完整性"
    else
        log_fail "G-033 ADR 完整性"
    fi
}

# ============================================================
# --local: 本地专属检查（输入的可靠性只存在于本地，**不得进 CI**）
#   G-031 文档联动：它比对 base..HEAD 的变更集，而本仓库以直推 main 为主，
#   CI 里该 diff 恒为空 → 只会打印"无变更文件"放行（假绿）。
#   本地则由 check_g_031_docs_sync.py 并入暂存区变更，提交前即可拦住
#   "改了代码忘了同步文档"。
# ============================================================
run_local() {
    echo "🏠 Running LOCAL-ONLY checks..."

    if python scripts/check_g_031_docs_sync.py; then
        log_pass "G-031 文档联动同步（本地）"
    else
        log_fail "G-031 文档联动同步（本地）"
    fi

    # 2026-11-14：本地 `--local` 不跑 CI 的严格模式（docs_sync_check --strict-block /
    # check_module_doc_mappings --strict-block），改这些路径时会出现"本地绿、CI 红"
    # （实测：改 .github/workflows/ci.yml 要同批改 docs/ci-lessons.md；改 pilotstd/ui/
    # 要同批改 docs/architecture/modules/ui.md）。这里只做提醒、不自动跑：
    # 严格模式需要一个真实的提交范围，未提交时自动跑会误判。
    local sensitive
    sensitive=$( { git diff --cached --name-only --diff-filter=ACMR; git diff --name-only --diff-filter=ACMR; } 2>/dev/null \
        | grep -E '^(\.github/workflows/|pilotstd/ui/|scripts/|docs/architecture/modules/)' || true )
    if [ -n "$sensitive" ]; then
        log_warn "以下变更会触发 CI 严格模式（本地 --local 不覆盖）：$(echo "$sensitive" | tr '\n' ' ')"
        log_warn "提交前请跑：bash scripts/check_all.sh --ci（复刻 docs_sync_check / module_doc_mappings 的 --strict-block）"
    fi
}

# ============================================================
# --deep: 全量静态分析 (<60s)
# ============================================================
run_deep() {
    echo "🔬 Running DEEP checks..."

    # Ruff 全量检查（工具调用收口，2026-10-03：改用 `python -m`，原因见 run_lint_fast）
    if python -m ruff check pilotstd/ docker/ tests/ scripts/; then
        log_pass "Ruff 全量检查"
    else
        log_fail "Ruff 全量检查"
    fi

    # Mypy 类型检查（工具调用收口：同上）
    if python -m mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports; then
        log_pass "Mypy 类型检查"
    else
        log_fail "Mypy 类型检查"
    fi

    # G-020: Vulture 死代码
    # 工具调用收口（2026-10-03）：调用由 PATH 上的 `vulture` 改为 `python -m vulture`（与 ruff/mypy 同批）。
    # 起因：本机 vulture 已安装（`python -m vulture --version` = 2.16）但可执行文件不在 PATH，
    # 裸命令报 `vulture: command not found` → G-020 误报 FAIL、`--deep` 整体红灯。勿改回裸命令。
    # T-34（2026-10-01 第十三轮 R13-2）：口径与 CI 对齐——原为 `vulture pilotstd/ --min-confidence 80`，
    # 而 CI（`.github/workflows/ci.yml`）为 `vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100`，
    # 范围少 3 个目录、阈值低 20 → `tests/` 等处的 100% 置信度死代码本地看不见（R13-1 实测：本地 --deep 全绿、CI test-backend 红）。
    if python -m vulture pilotstd/ docker/ tests/ scripts/ whitelist.py --min-confidence=100; then
        log_pass "G-020 Vulture 死代码"
    else
        log_fail "G-020 Vulture 死代码"
    fi

    # G-038: 历史遗留错误清零（ruff + mypy + 裸 noqa）
    if python scripts/check_g_038_legacy_errors.py; then
        log_pass "G-038 历史遗留错误清零"
    else
        log_fail "G-038 历史遗留错误清零"
    fi

    # 治理守护（与 --guards 同一实现，避免两处漂移）
    run_guards
}

# ============================================================
# L1/L2（T-24，2026-09-27）：ruff + mypy 快速通道
# ------------------------------------------------------------
# 起因：`scripts/update_docs.archived.py` 头部 4 行超 ruff line-length=120（E501），
# 而 ruff/mypy 只在 `--deep` 与 CI 中执行 → 本地 `--fast` 全绿、CI 连续 3 次红灯
# （run 36300484047 / 36301031251 / 36301267833），并连带 skipped 4 个 job。
# L1：`--fast` 下若**暂存变更含 .py/.pyi/.pyw**（含 scripts/ 路径），自动增跑 ruff+mypy（<5s）；
#     T-32（2026-09-27 第十二轮）：原触发式只认 `.py$`，而 G-038 的 ruff 范围**包含 .pyi**
#     → 改 `.pyi` 时本地漏检、CI 才报错，故补齐 `\.py[wi]?$`。
# L2：`--with-lint` 显式强制增跑（不依赖暂存区），供不提交时自查。
# 目标与参数与 G-038 完全一致（ruff 4 目录；mypy 仅 pilotstd/ docker/）；
# 工具缺失时**降级为 WARN 不阻断**（各机 PATH 不一致，与 G-038 不进 --fast 的既有理由一致）。
# 工具调用收口（2026-10-03）：探测与调用由 PATH 上的 `ruff`/`mypy` 可执行文件改为 `python -m ruff` /
#     `python -m mypy`。起因：本机两者**已安装**（模块可导入）但可执行文件不在 PATH，
#     `command -v` 遂判定「未安装」→ 降级 WARN 跳过，**所有改 .py 的提交都漏检 lint**
#     （C1 批次实测抓到 1 个真实 F401）。勿改回裸命令：那会让本项再次静默跳过。
# ============================================================
run_lint_fast() {
    echo ""
    echo "🔎 L1/L2 快速 lint（ruff + mypy，T-24）..."

    local staged_relevant
    staged_relevant=$(git diff --cached --name-only --diff-filter=ACMR 2>/dev/null | grep -E '^scripts/|\.py[wi]?$' || true)
    if [ "$WITH_LINT" -ne 1 ] && [ -z "$staged_relevant" ]; then
        echo "   ⏭  暂存区无 scripts/ 或 *.py/.pyi/.pyw 变更，跳过（可用 --with-lint 强制）"
        return 0
    fi
    if [ -n "$staged_relevant" ]; then
        echo "   📋 暂存 .py/.pyi/.pyw/scripts 变更：$(echo "$staged_relevant" | tr '\n' ' ')"
    fi

    if ! python -m ruff --version >/dev/null 2>&1; then
        log_warn "L1 ruff 未安装（pip install ruff）→ 跳过；**改 .py 的提交请改用 --deep 或先装 ruff/mypy**"
    elif python -m ruff check pilotstd/ docker/ tests/ scripts/; then
        log_pass "L1 ruff check（4 目录，G-038 同口径）"
    else
        log_fail "L1 ruff check — 与 CI G-038 同口径，请当场修复"
    fi

    if ! python -m mypy --version >/dev/null 2>&1; then
        log_warn "L1 mypy 未安装（pip install mypy）→ 跳过；**改 .py 的提交请改用 --deep 或先装 ruff/mypy**"
    elif python -m mypy pilotstd/ docker/ --follow-imports=skip --ignore-missing-imports; then
        log_pass "L1 mypy（pilotstd/ docker/，G-038 同口径）"
    else
        log_fail "L1 mypy — 与 CI G-038 同口径，请当场修复"
    fi
}

# ============================================================
# 门禁受控测试自查（R16 P0，2026-10-01）
# ------------------------------------------------------------
# 起因（技术债「`tests/` 受控测试不在本地门禁路径」）：批 6 把 G-040 存量基线清零，
# 而 tests/test_check_i18n_hardcoded.py 断言「基线文件存在」，CI test-backend 红
# （run 36293074107），本地 `--fast --guards --local` 却全绿——因为 G-040 只跑门禁脚本
# 本体，不跑它自己的受控测试。
# 处置：① `--fast` 下暂存变更命中「G-040 基线 / 其门禁脚本」时自动跑对应受控测试；
#       ② `--deep` 无条件跑一遍（CI 的 deep-gate 会执行 `--deep`，故 CI 侧同样兜住）。
# 扩展方式：新增门禁基线时，在下方 case 里加一条「基线路径 → 受控测试」映射。
# ============================================================
run_gate_selftests() {
    local force="${1:-0}"
    echo ""
    echo "🧪 门禁受控测试自查（R16 P0）..."

    if [ "$force" -ne 1 ] && [ "$WITH_LINT" -ne 1 ]; then
        local staged_gate
        # G-040（前端）+ G-047（Python 侧）：两者的基线或门禁脚本任一变更即触发受控测试
        staged_gate=$(git diff --cached --name-only --diff-filter=ACMRD 2>/dev/null \
            | grep -E '^scripts/(i18n_hardcoded(_python)?_baseline\.txt|check_i18n_hardcoded(_python)?\.py)$' || true)
        if [ -z "$staged_gate" ]; then
            echo "   ⏭  暂存区未触及 G-040/G-047 基线或门禁脚本，跳过（--deep 会无条件跑）"
            return 0
        fi
        echo "   📋 命中门禁变更：$(echo "$staged_gate" | tr '\n' ' ')"
    fi

    if python -m pytest tests/test_check_i18n_hardcoded.py -q; then
        log_pass "门禁受控测试（G-040 基线）"
    else
        log_fail "门禁受控测试失败 — 改基线/门禁脚本后必须让对应受控测试通过"
    fi

    if python -m pytest tests/test_check_i18n_hardcoded_python.py -q; then
        log_pass "门禁受控测试（G-047 Python 侧基线）"
    else
        log_fail "门禁受控测试失败 — 改基线/门禁脚本后必须让对应受控测试通过"
    fi
}

# ============================================================
# --ci: CI 口径复刻（本地提前发现「本地绿、CI 红」）
#   这两个脚本在 CI 用 `DOCS_SYNC_RANGE + 阻断模式` 运行，本地默认
#   不跑它们 → 2026-11-09 实测：本地 check_all 全绿，CI repo-compliance
#   连红（「测试文件数大幅变化」要求同批改文档）。本模式把口径搬到本地。
#   范围默认 origin/<base>..HEAD（可用 BASE_BRANCH / CI_RANGE 覆盖）。
#   默认不属于任何模式，故不影响既有行为。
# ============================================================
run_ci() {
    echo "🤖 Running CI-PARITY checks..."
    local base="${BASE_BRANCH:-main}"
    local range="${CI_RANGE:-}"
    if [ -z "$range" ]; then
        if git rev-parse --verify --quiet "origin/${base}" >/dev/null 2>&1; then
            range="origin/${base}..HEAD"
        else
            # 无远端基点（浅克隆/未 fetch）→ 退化为最近一次提交，仍能拦住本批
            range="HEAD~1..HEAD"
        fi
    fi
    echo "   CI 变更范围: ${range}"

    if DOCS_SYNC_RANGE="$range" BASE_BRANCH="$base" AUTO_FIX_DOCS=false \
        python scripts/docs_sync_check.py --strict-block; then
        log_pass "docs_sync_check（CI 严格模式）"
    else
        log_fail "docs_sync_check（CI 严格模式）"
    fi

    if DOCS_SYNC_RANGE="$range" BASE_BRANCH="$base" \
        python scripts/check_module_doc_mappings.py --strict; then
        log_pass "check_module_doc_mappings（CI 严格模式）"
    else
        log_fail "check_module_doc_mappings（CI 严格模式）"
    fi
}

# ============================================================
# 阶段四补充 C：D:\PilotStd-tmp 只读体积告警
# 每次常规执行收尾打印当前体积；>=10GB 时提示人工回收。
# 只统计与打印，绝不执行删除；清理命令见 docs/ci-lessons.md。
# ============================================================
report_pilotstd_tmp_size() {
    local tmp_dir="${PILOTSTD_TMP_DIR:-}"
    if [ -n "$tmp_dir" ] && [ ! -d "$tmp_dir" ]; then
        echo "ℹ️  [INFO] PilotStd-tmp 体积检查跳过：目录不存在（$tmp_dir）"
        return 0
    fi
    if [ -z "$tmp_dir" ]; then
        if [ -d "/d/PilotStd-tmp" ]; then
            tmp_dir="/d/PilotStd-tmp"
        elif [ -d "D:/PilotStd-tmp" ]; then
            tmp_dir="D:/PilotStd-tmp"
        else
            echo "ℹ️  [INFO] PilotStd-tmp 体积检查跳过：本机无 D:\PilotStd-tmp（CI/非本机环境）"
            return 0
        fi
    fi
    local bytes
    bytes=$(du -sb "$tmp_dir" 2>/dev/null | awk '{print $1}' || true)
    case "$bytes" in
        ''|*[!0-9]*)
            echo "⚠️  [WARN] PilotStd-tmp 体积统计失败：$tmp_dir"
            return 0
            ;;
    esac
    local gb
    gb=$(awk -v b="$bytes" 'BEGIN { printf "%.2f", b / 1073741824 }')
    if awk -v b="$bytes" 'BEGIN { exit !(b >= 10737418240) }'; then
        echo "WARNING: PilotStd-tmp = ${gb} GB (>= 10 GB): 请先按 docs/ci-lessons.md 的阶段四回收命令人工回收（先 -WhatIf 预览），再继续；本脚本不执行任何删除。"
    else
        echo "ℹ️  [INFO] PilotStd-tmp = ${gb} GB (< 10 GB)"
    fi
}

# ============================================================
# 主调度
# ============================================================
for _mode in "${MODES[@]}"; do
    case "$_mode" in
        --fast)
            run_fast
            run_lint_fast
            run_gate_selftests 0
            ;;
        --docs)
            run_docs
            ;;
        --deep)
            run_deep
            run_gate_selftests 1
            ;;
        --guards)
            run_guards
            ;;
        --local)
            run_local
            ;;
        --ci)
            run_ci
            ;;
        --all)
            run_fast
            echo ""
            run_docs
            echo ""
            run_deep
            ;;
    esac
done

# 阶段四补充 C：收尾只读体积告警（不改变 EXIT_CODE，不执行删除）
report_pilotstd_tmp_size

if [ $EXIT_CODE -eq 0 ]; then
    echo -e "\n${GREEN}✅ 所有检查通过！${NC}"
else
    echo -e "\n${RED}❌ 存在未通过的检查，请修复后重试。${NC}"
fi
exit $EXIT_CODE
