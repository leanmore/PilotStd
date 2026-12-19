# scripts/ops/repair_27414.py
"""Runbook command for 0.274.14 repair (dry-run by default; --apply to write).

Usage: python scripts/ops/repair_27414.py [--apply]
"""

from __future__ import annotations

import argparse
import json
import sys

import requests

sys.path.insert(0, ".")
from scripts.ops._probe_common import read_creds  # noqa: E402


def main() -> int:
    # 单条命令入口：默认 dry-run，--apply 才写库
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    c = read_creds()
    # 登录后复用 CSRF cookie；不打印凭据
    s = requests.Session()
    s.post(c.base_url + "/api/login", data={"username": c.username, "password": c.password}, timeout=20)
    csrf = s.cookies.get("csrf_token") or ""
    h = s.get(c.base_url + "/api/health", timeout=20).json()
    print("health", h.get("version", "")[:8], h.get("schema_version"))
    dry = s.post(
        c.base_url + "/api/maintenance/ops/root_consistency_repair/dry-run",        json={},
        headers={"X-CSRF-Token": csrf},
        timeout=600,
    )
    print("dry", dry.status_code, json.dumps(dry.json().get("counts"), ensure_ascii=False))
    for item in dry.json().get("items") or []:
        print(" ", item.get("kind"), item.get("row_id"), item.get("path"))
    if not args.apply:
        print("dry-run only; add --apply to execute")
        return 0
    apply = s.post(
        c.base_url + "/api/maintenance/ops/root_consistency_repair/apply",
        json={"plan_token": dry.json()["plan_token"], "confirm": True},
        headers={"X-CSRF-Token": csrf},
        timeout=600,
    )
    print("apply", apply.status_code, apply.text[:500])
    if apply.status_code != 200:
        return 1
    items = (s.get(c.base_url + "/api/files", params={"path": "/standards"}, timeout=60).json() or {}).get(
        "files"
    ) or []
    root = sum(1 for x in items if x.get("type") == "file")
    rows = {}
    for sql in (
        "SELECT COUNT(*) AS c FROM file_index",
        "SELECT COUNT(*) AS c FROM doc_index",
        "SELECT COUNT(*) AS c FROM standards WHERE local_path IS NULL",
    ):
        q = s.post(c.base_url + "/query", json={"sql": sql}, timeout=30)
        rows[sql] = q.json().get("rows")
    preview = s.get(c.base_url + "/api/monitor/data-reconcile/preview", timeout=600).json()
    drift = {
        g["group"]: g["drift"]
        for g in preview.get("groups") or []
        if g.get("group")
        in ("file_index_missing_on_disk", "doc_index_missing_on_disk", "disk_orphan_unregistered", "duplicate_sha256")
    }
    print("root", root, "rows", rows, "drift", drift)
    ok = (
        # 修复验收要求 /standards 根登记数恰好回到 900（现场基线），同时三类漂移为 0；换库或基线不同时该断言不再适用，
        # 不是通用阈值。
        # 900 的来源与适用范围待作者确认（文档记录的是 root 0→900）。
        root == 900
        and drift.get("file_index_missing_on_disk") == 0
        and drift.get("disk_orphan_unregistered") == 0
        and drift.get("duplicate_sha256") == 0
    )
    print("PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
