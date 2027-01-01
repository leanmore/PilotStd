#!/usr/bin/env python3
"""test-backend 分层（fast / full）的唯一事实来源 — CI 提速 lane（2026-11-29）。

背景
----
``test-backend`` 全量后端套件（576 文件 / 7469 用例，ubuntu-latest 上 ~18 分钟）是 PR 反馈
时延的主项。本模块把「后端测试集合」拆两层，**只裁剪一次运行跑哪些文件**：不改断言、不放宽
忽略集、不降覆盖率阈值。

* ``fast``：门禁自测 + 高风险模块回归（PR 必跑，目标 ≤6 分钟）。三条入选判据：
  ① 门禁自身正确性（门禁错了会让假绿扩散全仓）；② 历史事故模块 / 掌握数据与权限写入的模块；
  ③ 预算 —— 昂贵的大套件（``FAST_EXCLUDED``）留在 full，不进 PR 关键路径。
* ``full``：CI 现有忽略集之外的**全部**测试，集合与改造前逐字一致。触发：main push、
  每日 schedule、PR 打 ``ci:full`` 标签、workflow_dispatch。full 路径保留
  ``--cov-fail-under=45`` 与 G-034；fast 只跑子集（覆盖率必然更低），故 fast 不设覆盖率阈值
  —— 阈值口径由 full 兜底，不是放宽。

判据与测量
----------
入选判据是**风险**，裁剪依据是**实测耗时**（2026-11-29 本地 8 核全量 junit：7469 用例累计
2836s，fast 初版 297 文件 1240s = 43.7%）。按 CI（4 核，实测并行效率≈3.6）换算：671s ≈ 185s。
分组依据写在 ``GROUPS[*].rationale``，排除依据写在 ``FAST_EXCLUDED`` 注释里。

单一事实来源
------------
``IGNORED_*`` 与 ``.github/workflows/ci.yml`` 的 ``--ignore`` 清单由
``tests/test_ci_workflow_contract.py`` 逐项比对；fast 层用本脚本输出（bash mapfile 逐行传入，
不经过 shell 词分割）。新增测试文件默认进 full（动态枚举），不会漏跑。

用法
----
::

    python scripts/ci_test_tiers.py --tier fast   # 一行一个路径（CI 用）
    python scripts/ci_test_tiers.py --tier full
    python scripts/ci_test_tiers.py --stats       # 分组文件数（含依据/排除说明）
    python scripts/ci_test_tiers.py --check       # 静态契约校验（CI fail-fast）
"""

from __future__ import annotations

import argparse
import fnmatch
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ── 与 ci.yml test-backend 一致的忽略集（契约测试逐项比对；G-053 守卫也维护同一份）──
IGNORED_FILES: tuple[str, ...] = (
    "tests/test_regression_architecture.py",
    "tests/test_scan_misc.py",
    "tests/test_groups23_remaining.py",
    "tests/test_last_push.py",
    "tests/test_unified_progress.py",
    "tests/test_platform_notify.py",
    "tests/test_monitor.py",
    "tests/test_query.py",
    "tests/test_ci_scan_fix.py",
)
IGNORED_DIRS: tuple[str, ...] = ("tests/gui/",)
IGNORED_GLOBS: tuple[str, ...] = ("*test_ui*.py",)

# PR fast 预算（秒，pytest 累计耗时口径）与文件数粗护栏。CI 侧由 ci_timing_summary 的
# fast 预算判定（step summary 可见）；超限时改这里必须重新测时并说明理由。
# FAST_BUDGET_SECONDS=360 是 PR fast 档 pytest 累计耗时的观测预算：超限只在 ci_timing_summary 生成的 step summary 标 ❌
# 提示，不是 pytest 或流程失败。
# 调预算必须重新测时并说明理由，防止快档越拖越慢；360 秒的取值依据待作者确认。
FAST_BUDGET_SECONDS = 360
# PR fast 档选中的测试文件超过 320 个时，--check 静态校验直接报错（errors → 非零退出），要求重新测时/裁剪后再上调护栏。
# 它是耗时预算之外的粗护栏，防选择器误扩把 fast 拖成全量；320 的取值依据待作者确认。
FAST_MAX_FILES = 320


@dataclass(frozen=True)
class Group:
    """一组同风险域的 fast 选择器；``rationale`` 是"为什么这些文件必须在 PR 上跑"的依据。"""

    key: str
    rationale: str
    selectors: tuple[tuple[str, str], ...] = field(default_factory=tuple)


GROUPS: tuple[Group, ...] = (
    Group(
        key="gate-selftest",
        rationale="门禁脚本自身回归：判错 = 全仓假绿（G-013/G-029 范围取值事故、G-055 基线漂移、docs_sync 空转）。",
        selectors=(
            ("glob", "tests/test_check_*.py"),
            ("glob", "tests/test_ci_*.py"),
            ("glob", "tests/test_gate_*.py"),
            ("glob", "tests/test_docs_sync_check.py"),
            ("glob", "tests/test_audit_*.py"),
            ("glob", "tests/test_scripts_fail_loud*.py"),
            ("glob", "tests/test_version_forward_jump.py"),
            ("glob", "tests/test_coverage_threshold_single_source.py"),
            ("glob", "tests/test_no_bom.py"),
            ("glob", "tests/test_backend_import_guard.py"),
            ("glob", "tests/test_architecture_mixin_guard.py"),
            ("glob", "tests/test_p2_03_dead_code_removed.py"),
            ("glob", "tests/test_dockerfile_runtime_libs.py"),
        ),
    ),
    Group(
        key="core-infra",
        rationale="pilotstd/core/ 底座（配置/DB/迁移/鉴权/i18n/状态机）：掌握全部数据写入与权限判定。",
        selectors=(
            ("prefix", "tests/core/"),
            ("prefix", "tests/unit/core/"),
            ("glob", "tests/test_core*.py"),
            ("glob", "tests/test_db_*.py"),
            ("glob", "tests/test_migrat*.py"),
            ("glob", "tests/test_config_*.py"),
            ("glob", "tests/test_settings_*.py"),
            ("glob", "tests/test_security*.py"),
            ("glob", "tests/test_*_auth.py"),
            ("glob", "tests/test_session_invalidation.py"),
            ("glob", "tests/test_access_denied_audit.py"),
            ("glob", "tests/test_lockout_audit.py"),
            ("glob", "tests/test_superuser_password_env.py"),
            ("glob", "tests/test_p0_*.py"),
            ("glob", "tests/test_batch5_security.py"),
            ("glob", "tests/test_upload_svg_xss.py"),
            ("glob", "tests/test_api_write_admin_only.py"),
            ("glob", "tests/test_log_redaction.py"),
            ("glob", "tests/test_credentials_merge.py"),
            ("glob", "tests/test_callback_verification.py"),
            ("glob", "tests/test_feishu_signature.py"),
            ("glob", "tests/test_health*.py"),
            ("glob", "tests/test_app_startup_failfast.py"),
        ),
    ),
    Group(
        key="download-chain",
        rationale=(
            "下载链历史重灾区：2026-09-21 发现 session 委派错导致全量下载 3 个月 0 成功，"
            "而 CI 全绿（ci-lessons §7）。"
        ),
        selectors=(
            ("prefix", "tests/download/"),
            ("glob", "tests/test_download*.py"),
            ("glob", "tests/test_backup_download.py"),
            ("glob", "tests/test_favorite_download*.py"),
            ("glob", "tests/test_abandoned_summary.py"),
            ("glob", "tests/test_pending_*.py"),
            ("glob", "tests/test_delivery_health.py"),
        ),
    ),
    Group(
        key="announcement-pipeline",
        rationale=(
            "公告抓取/解析/入库状态机（announcement-pipeline 回写目标）："
            "字段/去重错会污染主数据，golden 归一化是既有教训。"
        ),
        selectors=(
            ("prefix", "tests/announcement/"),
            ("prefix", "tests/announce/"),
            ("prefix", "tests/unit/announcement/"),
            ("prefix", "tests/golden/"),
            ("glob", "tests/test_announce*.py"),
            ("glob", "tests/test_announcement*.py"),
            ("glob", "tests/test_backfill_announce_archive.py"),
            ("glob", "tests/test_foreign_postprocess.py"),
            ("glob", "tests/test_raw_store.py"),
        ),
    ),
    Group(
        key="query-router",
        rationale="查询路由/适配器选择：回退链与评分决定「查不到」是否被误报为「无此标准」（空结果与解析失败必须可区分）。",
        selectors=(
            ("prefix", "tests/query/"),
            ("prefix", "tests/unit/query/"),
            ("glob", "tests/test_router*.py"),
            ("glob", "tests/test_query_*.py"),
            ("glob", "tests/test_routing_scorer.py"),
            ("glob", "tests/test_search_url.py"),
            ("glob", "tests/test_adapter_health.py"),
            ("glob", "tests/test_adapter_hook_anchors.py"),
            ("glob", "tests/test_adapter_contract_framework.py"),
            ("glob", "tests/test_gongbiaoku.py"),
        ),
    ),
    Group(
        key="scan-parser-stdnum",
        rationale="扫描/解析与标准号归一化：标准号判错直接写错文件名与索引（golden 归一化教训）。",
        selectors=(
            ("prefix", "tests/unit/scan/"),
            ("glob", "tests/test_scanner*.py"),
            ("glob", "tests/test_parser*.py"),
            ("glob", "tests/test_classify_std_code.py"),
            ("glob", "tests/test_filename_normalizer.py"),
            ("glob", "tests/test_std_utils*.py"),
            ("glob", "tests/test_scan_*.py"),
            ("glob", "tests/test_file_utils*.py"),
            ("glob", "tests/test_safe_move*.py"),
            ("glob", "tests/test_exact_matcher_branches.py"),
            ("glob", "tests/test_source_code_corrections.py"),
        ),
    ),
    Group(
        key="manager-facade",
        rationale="manager/facade 是任务编排与归档组织的写入路径（G-049 防膨胀）；facade 边界最易漏回归。",
        selectors=(
            ("prefix", "tests/unit/manager/"),
            ("glob", "tests/test_manager*.py"),
            ("exact", "tests/test_facade_auto_full.py"),
            ("exact", "tests/test_facade_download_full.py"),
            ("exact", "tests/test_facade_query_full.py"),
            ("exact", "tests/test_task.py"),
            ("exact", "tests/test_task_scheduler.py"),
            ("exact", "tests/test_task_progress_reporter.py"),
        ),
    ),
    Group(
        key="api-contract",
        rationale="API 契约/权限矩阵快照：G-051 与 response_model 覆盖门禁唯一的行为侧证据。",
        selectors=(
            ("glob", "tests/test_api_contract_coverage.py"),
            ("glob", "tests/test_api_snapshot.py"),
            ("glob", "tests/test_api_identity_resolve.py"),
            ("glob", "tests/test_frontend_contract.py"),
            ("glob", "tests/test_api_user_preference*.py"),
            ("glob", "tests/test_api_backup_drill.py"),
            ("glob", "tests/test_api_deps_and_topic_index.py"),
        ),
    ),
    Group(
        key="release-archive-ops",
        rationale=(
            "发布记录与历史 PDF 回填运维面（REL-01 / GOV-06）：新测试默认进 full，"
            "隔离缺口曾在 main full 才暴露（GOV-14）。2027-01-02 实测这 4 个文件累计 "
            "38.6s（API 回填 22.5s / 控制单测 8.1s / CLI 回填 6.4s / 发布记录 1.6s），"
            "成本可控且直接守护已发生的两次 main 失败面。"
        ),
        selectors=(
            ("exact", "tests/test_api_archive_pdf_backfill.py"),
            ("exact", "tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py"),
            ("exact", "tests/cli/test_archive_pdf_backfill_cli.py"),
            ("exact", "tests/test_release_record.py"),
        ),
    ),
)

# 昂贵套件：留在 full 层（main push / 定时 / ci:full），不进 PR 关键路径。
# 选择依据 = 2026-11-29 全量 junit 实测「单文件耗时」+ 该域是否已有更轻的 fast 代表：
#   test_core.py(86s 历史大文件) / test_docker_auth.py(55s 慢哈希) / 能力表 API 与状态(39+32s) /
#   任务历史(60s) / 迁移历史变体(20s 级) / 快照与性能型用例 —— 全量层仍逐个执行。
FAST_EXCLUDED: tuple[str, ...] = (
    # 历史大文件与慢哈希：full 保留
    "tests/test_core.py", "tests/test_docker_auth.py",
    # 迁移/DB 的昂贵变体（最新 schema、checksum、v60 仍在 fast）
    "tests/test_migration_v70_language.py", "tests/test_migrate_v54.py",
    "tests/test_migrate_v74_validity_keys.py", "tests/test_db_migration_lock_loop.py",
    "tests/test_db_locked_retry.py", "tests/test_db_conn_reclaim.py",
    # 性能/并发型（n+1、多用户集成、启动守卫批量）
    "tests/unit/core/test_n_plus_one_batching.py", "tests/test_p1_multiuser_integration.py",
    "tests/test_batch1_startup_guards.py", "tests/test_superuser_password_env.py",
    # 快照/渲染型（静态 G-045/046 已覆盖契约面）
    "tests/unit/core/notification/test_message_builders_snapshot.py",
    "tests/unit/core/notification/test_callback_wechat.py",
    "tests/unit/core/notification/test_template_i18n_runtime.py",
    # 旧式 core 变体（core 覆盖由 test_core_config/unit core/迁移套件承接）
    "tests/test_core_small_modules.py", "tests/test_core_db_modules.py",
    "tests/test_core_task_manager.py", "tests/test_core_task_model.py",
    "tests/unit/core/test_status_convergence.py",
    "tests/unit/core/test_std_number_format.py", "tests/unit/core/test_std_utils_api_asme_series.py",
    # 任务历史/队列长跑
    "tests/test_task_history.py", "tests/test_task_queue_pause.py",
    "tests/test_manager_unit.py", "tests/unit/manager/test_classifier_coverage.py",
    # 下载能力表 API（服务层 test_download_capability_service 仍保留）
    "tests/test_download_capability_api.py", "tests/test_favorites_download_status.py",
    "tests/test_download_capability_migration.py", "tests/test_download_engine_capability.py",
    # 公告昂贵变体（parser/engine/golden 代表仍保留）
    "tests/test_announce_records_paginated.py", "tests/test_announcement_matcher_slash_code.py",
    "tests/test_announcement_base_full.py", "tests/test_announce_detail.py",
    "tests/test_announcement_real_samples.py", "tests/test_industry_lookup.py",
    "tests/test_content_cleaner.py",
    # 标准号 ASME 长表（test_std_utils/classify/filename_normalizer 仍保留）
    "tests/test_std_utils_asme.py",
)

# 锚点：分层后最容易失去 PR 覆盖的关键回归。`--check` 强制它们在 fast 内；删除需显式改本清单。
REQUIRED_FAST_FILES: tuple[str, ...] = (
    "tests/test_ci_backend_flake_guard.py",
    "tests/test_ci_pr_gate_config.py",
    "tests/test_check_g_013_range.py",
    "tests/test_check_g_029_range.py",
    "tests/test_check_g_034_coverage_threshold.py",
    "tests/test_docs_sync_check.py",
    "tests/test_check_no_conflict_markers.py",
    "tests/test_download.py",
    "tests/download/adapters/test_openstd_download.py",
    "tests/download/test_engine_save_guard.py",
    "tests/test_announcement_parser.py",
    "tests/test_announcement_parser_full.py",
    "tests/golden/test_golden.py",
    "tests/test_router_v2.py",
    "tests/unit/query/test_query_target_construction.py",
    "tests/test_security.py",
    "tests/test_migrations_full.py",
    "tests/test_migration_checksum_guard.py",
    "tests/test_p0_security_endpoints.py",
    "tests/test_core_config.py",
    "tests/core/test_validity_move_rollback.py",
    "tests/unit/core/test_std_utils.py",
    # GOV-14：这些新测试曾只在 main full 运行，CI 全局 env 隔离缺口到合并后才暴露；
    # 锚点确保不会在后续分层微调中被静默移出 PR fast。
    "tests/test_api_archive_pdf_backfill.py",
    "tests/unit/archive_pdf/test_archive_pdf_b_web_backfill.py",
    "tests/cli/test_archive_pdf_backfill_cli.py",
    "tests/test_release_record.py",
)


def _norm(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def _is_ignored(rel: str) -> bool:
    """判断该相对路径是否落在 CI 后端作业的忽略集内（目录前缀 / 精确文件名 / 通配三类）。"""
    if rel in IGNORED_FILES:
        return True
    if any(rel.startswith(d) for d in IGNORED_DIRS):
        return True
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(rel, g) or fnmatch.fnmatchcase(name, g) for g in IGNORED_GLOBS)


def full_files() -> list[str]:
    """full：tests/ 下 pytest 会收集、且不在 CI 忽略集内的全部文件（动态枚举，新增自动纳入）。"""
    files: list[str] = []
    for path in sorted((ROOT / "tests").rglob("*.py")):
        if not (path.name.startswith("test_") or path.name.endswith("_test.py")):
            continue
        rel = _norm(path)
        if not _is_ignored(rel):
            files.append(rel)
    return files


def _matches(rel: str, selector: tuple[str, str]) -> bool:
    """判断相对路径是否命中一条选择器（精确 / 前缀 / 通配三种类型）。"""
    kind, pattern = selector
    if kind == "exact":
        return rel == pattern
    if kind == "prefix":
        return rel.startswith(pattern)
    if kind == "glob":
        return fnmatch.fnmatchcase(rel, pattern) or fnmatch.fnmatchcase(rel.rsplit("/", 1)[-1], pattern)
    raise ValueError(f"未知选择器类型: {kind!r}")


def fast_by_group() -> dict[str, list[str]]:
    """fast 按组分桶（先取并集，再剔除 FAST_EXCLUDED）。"""
    excluded = set(FAST_EXCLUDED)
    universe = [rel for rel in full_files() if rel not in excluded]
    return {g.key: [rel for rel in universe if any(_matches(rel, s) for s in g.selectors)] for g in GROUPS}


def fast_files() -> list[str]:
    """fast 集合：全部分组并集剔除昂贵排除项后，按路径排序去重。"""
    seen: set[str] = set()
    for files in fast_by_group().values():
        seen.update(files)
    return sorted(seen)


def verify() -> list[str]:
    """静态契约校验；返回错误列表（空 = PASS）。"""
    errors: list[str] = []
    full = set(full_files())
    excluded = set(FAST_EXCLUDED)
    fast = fast_files()
    buckets = fast_by_group()

    if not fast:
        errors.append("fast 集合为空 —— 分层配置失效")
    if len(fast) > FAST_MAX_FILES:
        errors.append(f"fast 文件数 {len(fast)} 超过护栏 {FAST_MAX_FILES}：请重新测时/裁剪后同步上调")
    unknown_excluded = sorted(excluded - full)
    if unknown_excluded:
        errors.append(f"FAST_EXCLUDED 引用了不存在/已忽略的文件: {unknown_excluded}")
    overlapping = sorted(excluded & set(fast))
    if overlapping:
        errors.append(f"文件既在 fast 又被排除（语义矛盾）: {overlapping}")
    for rel in fast:
        if not (ROOT / rel).is_file():
            errors.append(f"fast 引用了不存在的文件: {rel}")
        if rel not in full:
            errors.append(f"fast 引用了 CI 忽略集内的文件（Linux 收集会红）: {rel}")
    owners: dict[str, str] = {}
    for key, files in buckets.items():
        for rel in files:
            if rel in owners:
                errors.append(f"文件同时命中两组（{owners[rel]} / {key}）: {rel}")
            else:
                owners[rel] = key
    for rel in REQUIRED_FAST_FILES:
        if rel not in owners:
            errors.append(f"关键回归锚点不在 fast 内: {rel} —— 分层不得静默削减关键模块的 PR 覆盖")
    return errors


def _cmd_check() -> int:
    """--check 子命令：跑静态契约校验，打印结论并返回退出码（0 通过 / 2 违规）。"""
    errors = verify()
    if errors:
        print("[tiers] FAIL —— fast 分层契约不满足：")
        for err in errors:
            print(f"  - {err}")
        return 2
    print(
        f"[tiers] PASS —— fast {len(fast_files())} 文件 / full {len(full_files())} 文件，"
        f"排除 {len(FAST_EXCLUDED)} 个昂贵套件；锚点 {len(REQUIRED_FAST_FILES)} 个均在 fast 内"
    )
    return 0


def _cmd_stats() -> int:
    """--stats 子命令：打印分组清单、每组依据与 full-only 清单，供审计/复测时对照。"""
    buckets = fast_by_group()
    print(f"full: {len(full_files())} 文件")
    print(f"fast: {len(fast_files())} 文件（预算 {FAST_BUDGET_SECONDS}s / 护栏 {FAST_MAX_FILES} 文件）")
    for group in GROUPS:
        print(f"\n[{group.key}] {len(buckets[group.key])} 文件 —— {group.rationale}")
        for rel in buckets[group.key]:
            print(f"    {rel}")
    print(f"\n[full-only] {len(FAST_EXCLUDED)} 个昂贵套件留在 full 层：")
    for rel in FAST_EXCLUDED:
        print(f"    {rel}")
    return 0


def main() -> int:
    """命令行入口：按参数分派到 --tier / --check / --stats 三条路径。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tier", choices=("fast", "full"), help="打印该层 pytest 路径参数（一行一个）")
    parser.add_argument("--check", action="store_true", help="静态契约校验（CI fail-fast 步骤）")
    parser.add_argument("--stats", action="store_true", help="打印分组清单与依据")
    args = parser.parse_args()
    if args.tier:
        for rel in fast_files() if args.tier == "fast" else full_files():
            print(rel)
        return 0
    if args.check:
        return _cmd_check()
    if args.stats:
        return _cmd_stats()
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
