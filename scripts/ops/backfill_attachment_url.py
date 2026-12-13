"""P2-29 历史附件回填：默认 dry-run，只更新 announcements.attachment_url。

用法：
  python scripts/ops/backfill_attachment_url.py
  python scripts/ops/backfill_attachment_url.py --apply
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, ".")
from pilotstd.announcement.attachment_backfill import apply_plan, build_plan  # noqa: E402
from pilotstd.core.config import get_data_dir, get_db_path  # noqa: E402
from pilotstd.core.db import Database  # noqa: E402


def main() -> int:
    # 默认 dry-run；只有显式 --apply 才 UPDATE attachment_url。
    # 不移动/删除任何附件，未匹配项只打印清单。
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    root = os.path.join(get_data_dir(), "announcements")
    db = Database(get_db_path())
    try:
        plan = build_plan(db, root)
        print("counts", json.dumps(plan.get("counts"), ensure_ascii=False))
        for rel in (plan.get("unmatched") or [])[:50]:
            print("unmatched", rel)
        for rel in (plan.get("ambiguous") or [])[:50]:
            print("ambiguous", rel)
        if not args.apply:
            print("dry-run only; add --apply to update attachment_url")
            return 0
        result = apply_plan(db, plan)
        print("apply", json.dumps(result, ensure_ascii=False))
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
