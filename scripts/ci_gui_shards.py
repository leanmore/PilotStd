#!/usr/bin/env python3
"""CI GUI 单元测试分片：按历史耗时贪心均衡（2027-01-02 P1）。

背景：原 Windows GUI 单元任务按文件名字典序 ``IndexOf % 3`` 分组，实测 shard 0 为 10.8–13.1 分钟，
另外两组 5.4–8.4 分钟（PR 关键路径被 shard 0 拖住）。现改为读取
``scripts/ci_gui_shard_weights.json``（2027-01-02 两次 run × 3 分片 job 日志按逐测试完成时间戳解析，
单位秒，取两次平均）后按 LPT 贪心分配（重文件优先放入当前最轻组）。

边界：
- 权重缺失/新增文件用已知权重中位数兜底，保证新测试文件总会被分到某组、不丢测；
- ``test_e2e_*.py`` 不参与分片：它们由 ``test-e2e`` 任务以 ``-m e2e`` 单独执行（原 shards 的
  ``--ignore-glob`` 对显式文件列表不生效，e2e 文件被重复执行；本次 shard 命令改用 ``-m "not e2e"``）；
- 分片只是执行调度变化：断言、测试集合（非 e2e 部分）与全量覆盖率任务不变。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS_NAME = "ci_gui_shard_weights.json"


def gui_unit_files(root: Path = ROOT) -> list[str]:
    """参与单元分片的文件：tests/gui/test_*.py 去掉 test_e2e_*.py（e2e 由 test-e2e 单独跑）。"""
    gui = root / "tests" / "gui"
    files = sorted(f"tests/gui/{p.name}" for p in gui.glob("test_*.py"))
    # e2e 文件单独由 test-e2e 任务执行，单元分片排除以避免重复（2027-01-02）
    return [f for f in files if not Path(f).name.startswith("test_e2e_")]


def load_weights(root: Path = ROOT) -> dict[str, float]:
    """读取历史耗时权重（秒）；缺失按配置异常抛错，避免静默退化。"""
    path = root / "scripts" / WEIGHTS_NAME
    # 权重文件缺失视为配置异常：让 CI 快速红，而不是退化成无权重随机分片（保守）
    if not path.is_file():
        raise FileNotFoundError(f"缺少 GUI 分片权重文件: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    return {str(key): float(value) for key, value in data.items()}


def assign(
    files: list[str], weights: dict[str, float], groups: int = 3
) -> tuple[dict[int, list[str]], dict[int, float]]:
    """按权重降序贪心分配到当前最轻组；返回 (分组文件, 各组总权重秒)。"""
    # 分组数必须为正整数，否则下面的分组字典与取模语义都不成立
    if groups < 1:
        raise ValueError("groups 必须 >= 1")
    known = sorted(weights[f] for f in files if f in weights)
    # 新文件/缺权重时用已知中位数兜底，避免 0 权重让新文件全挤进同一组
    default = known[len(known) // 2] if known else 1.0
    buckets: dict[int, list[str]] = {g: [] for g in range(groups)}
    totals: dict[int, float] = {g: 0.0 for g in range(groups)}
    # 重文件优先（LPT）；同权重按文件名排序保证跨运行确定性
    for f in sorted(files, key=lambda x: (-weights.get(x, default), x)):
        target = min(range(groups), key=lambda g: (totals[g], g))
        buckets[target].append(f)
        totals[target] += weights.get(f, default)
    return buckets, totals


def main(argv: list[str] | None = None) -> int:
    """命令行入口：--group N 输出该组文件（一行一个）；--stats 打印均衡摘要。"""
    parser = argparse.ArgumentParser(description="CI GUI 单元测试分片（历史耗时均衡）")
    parser.add_argument("--group", type=int, default=0)
    parser.add_argument("--groups", type=int, default=3)
    parser.add_argument("--stats", action="store_true", help="打印各组文件数与预计耗时")
    args = parser.parse_args(argv)
    files = gui_unit_files()
    weights = load_weights()
    # 防止分组数/组号异常导致 --group 越界：显式校验，避免空清单被 pytest 当成“无测试通过”
    if args.group < 0 or args.group >= args.groups:
        parser.error(f"--group 必须在 [0, {args.groups - 1}] 内")
    buckets, totals = assign(files, weights, args.groups)
    # --stats 只做审计展示，不影响分片输出；CI 用默认模式拿文件清单
    if args.stats:
        for g in range(args.groups):
            print(f"group {g}: {len(buckets[g])} files, ~{totals[g] / 60:.1f} min (measured)")
        return 0
    print("\n".join(buckets[args.group]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
