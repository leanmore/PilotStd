#!/usr/bin/env python3
# 模块：脚本/运维/抗造防线探针命令行
"""抗造防线探针（只读）——站点反爬 / 接口结构变化巡检。

用途：手动复跑每日巡检（cron 走 `pilotstd/query/defense_probe.py` 的同一条实现），
或出工单/贴群时直接生成 Markdown 报告。

用法：
  python scripts/ops/defense_probe.py --dry-run        # 零网络：只打印站点清单与结构
  python scripts/ops/defense_probe.py --markdown       # 真实巡检 + 打印 Markdown 报告
  python scripts/ops/defense_probe.py --json --out report.json
  python scripts/ops/defense_probe.py --notify         # 巡检后按现有渠道发通知（异常才发）

退出码：0 = 巡检完成且无告警；1 = 巡检完成但有告警；2 = 巡检本身失败（配置/依赖异常）。
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any

# 以脚本方式运行时把仓库根加入 sys.path，保证 `pilotstd` 可导入（与 scripts/ 其余工具一致）
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pilotstd.query import defense_probe  # noqa: E402

EXIT_OK = 0
EXIT_ALERT = 1
EXIT_FAILED = 2

# 命令行工具日志走错误输出流（不污染标准输出的报告/JSON 输出）
logger = logging.getLogger("pilotstd.ops.defense_probe")


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """解析命令行参数。"""
    parser = argparse.ArgumentParser(
        description="defense probe: read-only site anti-crawl / schema-change check",
    )
    parser.add_argument("--dry-run", action="store_true", help="zero network; print site skeleton")
    parser.add_argument("--json", action="store_true", help="print report as JSON")
    parser.add_argument("--markdown", action="store_true", help="print report as Markdown (default)")
    parser.add_argument("--out", metavar="PATH", default="", help="also write the JSON report to PATH")
    parser.add_argument("--notify", action="store_true", help="send alert via existing notification channels")
    return parser.parse_args(argv)


def _emit(report: dict[str, Any], as_json: bool) -> None:
    """把报告输出到 stdout：`--json` 输出单对象 JSON，否则输出 Markdown。"""
    if as_json:
        sys.stdout.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    else:
        sys.stdout.write(defense_probe.render_markdown(report) + "\n")


def main(argv: list[str] | None = None) -> int:
    """命令行入口：巡检 → 输出报告 → 可选通知 → 按告警数返回退出码。"""
    args = _parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        if args.notify and not args.dry_run:
            # 走调度器同一条实现：巡检 + 异常告警（通知失败只会记日志，不影响报告）
            report = defense_probe.run_probe_and_notify()
        else:
            report = defense_probe.run_probe(dry_run=args.dry_run)
    except Exception:  # noqa: BLE001 - 命令行必须给出明确退出码，不能抛 traceback 当结果
        logger.exception("defense_probe: probe failed")
        return EXIT_FAILED
    _emit(report, args.json)
    out = str(args.out or "").strip()
    if out:
        try:
            Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            logger.exception("defense_probe: write --out failed: %s", out)
            return EXIT_FAILED
    alerts = report.get("alerts") or []
    return EXIT_ALERT if alerts else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
