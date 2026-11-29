#!/usr/bin/env python3
# 模块：脚本/运维—备份可恢复性演练离线入口（零网络、零生产库写入）
"""备份可恢复性演练的离线命令行入口。

两种模式：

1. `--dry-run`：在临时目录**现造一个假备份**（只含关键表的最小 schema + 少量行），
   走与生产相同的"恢复 → 完整性 → 元数据 → 抽样"校验链路。全程零网络、零生产库，
   用于验证演练逻辑本身（CI/开发机安全）。
2. 不带参数：对**本机 data 目录**执行真实演练（只读最近备份，临时目录恢复；不写生产库、
   不发通知、不联网），适合部署后人工复核。

退出码：0 = 演练通过（report.ok 为真）；1 = 演练未通过（含无可用备份）。
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pilotstd.manager.backup_drill import run_backup_drill  # noqa: E402
from pilotstd.manager.backup_paths import get_backup_dir  # noqa: E402

# 假备份的最小建表语句：字段名与生产一致，供演练的元数据/抽样校验读取
_FAKE_DDL = (
    "CREATE TABLE file_index (file_path TEXT NOT NULL, logical_code TEXT NOT NULL DEFAULT '')",
    "CREATE TABLE standards (code TEXT NOT NULL, name TEXT NOT NULL)",
    "CREATE TABLE notification_log (event_type TEXT NOT NULL)",
)
_FAKE_ROWS = {
    "file_index": [("D:/library/GB_T_1-2024.pdf", "GB/T 1"), ("D:/library/GB_T_2-2024.pdf", "GB/T 2")],
    "standards": [("GB/T 1-2024", "标准化工作导则"), ("GB/T 2-2024", "示例标准")],
    "notification_log": [("auto_backup",), ("scan_complete",)],
}


def _create_fake_backup(backup_dir: Path) -> Path:
    """在备份目录造一个最小的假备份（文件名符合 `pilotstd_*.bak` 约定）。"""
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / "pilotstd_20260101_050000.bak"
    conn = sqlite3.connect(backup_path)
    try:
        for ddl in _FAKE_DDL:
            conn.execute(ddl)
        for table, rows in _FAKE_ROWS.items():
            placeholders = ",".join("?" for _ in rows[0])
            conn.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
        conn.commit()
    finally:
        conn.close()
    return backup_path


def _print_summary(report: dict, db_path: str) -> None:
    """打印人类可读摘要（完整报告由调用方按 JSON 输出）。"""
    verdict = "通过" if report.get("ok") else "未通过"
    print(f"备份演练：{verdict}（原因：{report.get('reason')}）")
    print(f"数据库：{db_path}")
    print(f"备份文件：{report.get('backup_file') or '（无）'}")
    print(f"耗时：{report.get('elapsed_ms')} ms；表数：{report.get('table_count')}")
    print(f"完整性校验：{report.get('integrity_check') or '（未执行）'}")
    for check in report.get("checks", []):
        flag = "OK" if check.get("ok") else "FAIL"
        print(f"  [{flag}] {check.get('name')} {check.get('detail', '')}".rstrip())


def _run_dry_run() -> int:
    """用临时假备份验证演练逻辑（零网络、零生产库）。"""
    with tempfile.TemporaryDirectory(prefix="pilotstd_backup_drill_cli_") as tmp:
        data_dir = Path(tmp) / "data"
        db_path = str(data_dir / "pilotstd.db")
        _create_fake_backup(Path(get_backup_dir(db_path)))
        report = run_backup_drill(db_path, report_path=str(Path(tmp) / "report.json"), trigger="dry_run")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        _print_summary(report, db_path)
        return 0 if report.get("ok") else 1


def _run_real() -> int:
    """对本机 data 目录执行真实演练（只读备份；不写生产库、不发通知）。"""
    from pilotstd.core.config import get_db_path

    db_path = get_db_path()
    report = run_backup_drill(db_path, trigger="manual")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    _print_summary(report, db_path)
    return 0 if report.get("ok") else 1


def main(argv: list[str] | None = None) -> int:
    """命令行入口：`--dry-run` 走临时假备份，否则对本机数据目录执行。"""
    parser = argparse.ArgumentParser(description="备份可恢复性演练（离线，零网络）")
    parser.add_argument("--dry-run", action="store_true", help="用临时假备份验证演练逻辑（不碰生产库）")
    args = parser.parse_args(argv)
    return _run_dry_run() if args.dry_run else _run_real()


if __name__ == "__main__":
    sys.exit(main())
