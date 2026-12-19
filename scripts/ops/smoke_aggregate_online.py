#!/usr/bin/env python3
"""聚合搜索线上冒烟（需用户授权的短窗口开关）。

流程（**始终恢复开关**，异常也会在 finally 里关回 false）：
1. 校验目标环境已是 v0.210.0（否则端点不存在，直接退出，不写任何配置）；
2. PUT /api/settings 临时开启 `query.aggregate.enabled=true`；
3. GET /api/query/aggregate 跑 3 条用例（标准号 / 半精确 / 关键词），记录条目数、来源站、耗时；
4. 无论成败都 PUT 关回 false，并验证再次请求返回 **409**；
5. 输出 JSON + 控制台摘要，退出码 0 表示冒烟通过且已关回。

用法：
  python scripts/ops/smoke_aggregate_online.py                 # 默认 http://192.168.1.18:9028
  python scripts/ops/smoke_aggregate_online.py --base-url http://192.168.1.18:9028 --json C:/Temp/agg_smoke.json

安全：只读业务数据；唯一写操作是临时改 `query.aggregate.enabled` 并在 finally 恢复。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ── 设计说明（注释密度要求；也是后续维护者最需要的三件事）──────────────────
# 一、为什么必须无条件恢复：聚合开关是系统级配置，忘记关会让线上长期处于
#     「跨站并发查询」状态，既有风控含义也有性能含义；因此无论中间哪个用例失败，
#     都必须在收尾分支把开关写回关闭，并再次验证接口返回拒绝码。
# 二、为什么先校验版本再写配置：旧版本没有聚合端点，若先开开关再发现端点不存在，
#     会在线上留下一个「看似开启却没有消费方」的配置；先读版本可保证零副作用退出。
# 三、为什么凭据从仓库外读：本机运行配置含混排注释且不入库；脚本按行提取字段，
#     不整体解析结构化文本，避免注释导致解码失败。

ROOT = Path(__file__).resolve().parents[2]

CASES = [
    ("exact", "GB/T 1.1-2020"),
    ("semi", "GB/T 1.1"),
    ("keyword", "压力容器"),
]


def _read_creds() -> tuple[str, str]:
    """从仓库外配置读取生产管理员凭据（GBK 注释混排：按行正则，不整体 JSON 解析）。"""
    raw = (ROOT / "config" / "docker_creds.json").read_text(encoding="utf-8", errors="replace")
    user = re.search(r'"username"\s*:\s*"([^"]+)"', raw)
    password = re.search(r'"password"\s*:\s*"([^"]+)"', raw)
    if not user or not password:
        raise SystemExit("credentials not found in config/docker_creds.json")
    return user.group(1), password.group(1)


def _client(base_url: str):
    """登录并返回带 CSRF 头的客户端（只读调用 + 设置写入都需要同一会话）。"""
    import httpx

    user, password = _read_creds()
    client = httpx.Client(base_url=base_url, timeout=60, verify=False)
    client.post("/api/login", data={"username": user, "password": password})
    csrf = client.cookies.get("csrf_token", "")
    client.headers["X-CSRF-Token"] = csrf
    return client


def _set_enabled(client, enabled: bool) -> int:
    resp = client.put("/api/settings", json={"query": {"aggregate.enabled": enabled}})
    return resp.status_code


def main(argv: list[str] | None = None) -> int:
    """入口：版本闸门 → 默认关闭校验 → 临时开启 → 3 条用例 → finally 恢复 → 汇总。"""
    ap = argparse.ArgumentParser(description="聚合搜索线上冒烟（临时开关，自动恢复）")
    ap.add_argument("--base-url", default="http://192.168.1.18:9028")
    ap.add_argument("--json", default="C:/Temp/aggregate_smoke.json")
    ap.add_argument("--min-version", default="0.210.0")
    args = ap.parse_args(argv)

    client = _client(args.base_url)
    version = str(client.get("/api/system/version").json().get("version", ""))
    if version < args.min_version:
        print(f"[SKIP] 目标环境版本 {version} < {args.min_version}：聚合端点尚不存在，未做任何写操作。")
        return 2

    disabled_first = client.get("/api/query/aggregate", params={"query": "GB/T 1.1-2020"})
    if disabled_first.status_code != 409:
        print(f"[FAIL] 默认关闭校验失败：expected 409 got {disabled_first.status_code}")
        return 1
    print("[OK] 默认关闭：409（零网络请求）")

    results: dict[str, object] = {"version": version, "cases": {}}
    enabled = False
    try:
        code = _set_enabled(client, True)
        if code != 200:
            print(f"[FAIL] 开启开关 HTTP {code}")
            return 1
        enabled = True
        print("[OK] 开关已临时开启（query.aggregate.enabled=true）")
        for kind, term in CASES:
            resp = client.get("/api/query/aggregate", params={"query": term, "max_sites": 6})
            if resp.status_code != 200:
                results["cases"][kind] = {"term": term, "status": resp.status_code, "error": resp.text[:200]}
                print(f"[FAIL] {kind} `{term}` → {resp.status_code} {resp.text[:120]}")
                continue
            payload = resp.json()
            item = {
                "term": term,
                "status": 200,
                "items": len(payload.get("items", [])),
                "sites": [
                    {"site": s.get("site"), "ok": s.get("ok"), "count": s.get("count"), "ms": s.get("elapsed_ms")}
                    for s in payload.get("sites", [])
                ],
                "elapsed_ms": payload.get("elapsed_ms"),
                "sample": (payload.get("items") or [{}])[0],
            }
            results["cases"][kind] = item
            first = item["sample"]
            print(
                f"[OK] {kind} `{term}` → items={item['items']} 耗时 {item['elapsed_ms']}ms "
                f"首条={first.get('standard_number', '-')} sources={first.get('sources', [])}"
            )
    finally:
        # 脚本会临时开启 query.aggregate.enabled；仅当本次确实开启过（enabled=True）时 finally 把它关回 false，
        # 并验证接口恢复 409。
        # 这样即使中途异常也不会把线上聚合开关留在开启状态；恢复失败会记录 restored_409=False 使脚本整体判失败。
        if enabled:
            code = _set_enabled(client, False)
            print(f"[{'OK' if code == 200 else 'FAIL'}] 开关已关回 false（HTTP {code}）")
        verify = client.get("/api/query/aggregate", params={"query": "GB/T 1.1-2020"})
        results["restored_409"] = verify.status_code == 409
        print(f"[{'OK' if verify.status_code == 409 else 'FAIL'}] 恢复校验：{verify.status_code}（期望 409）")

    Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 结果写入 {args.json}")
    ok = (
        len(results["cases"]) == len(CASES)
        and all(results["cases"][k]["status"] == 200 and results["cases"][k]["items"] >= 1 for k, _ in CASES)
        and results.get("restored_409") is True
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
