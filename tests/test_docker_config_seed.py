"""P2-14 / v0.272.0：fresh Docker 的能力书播种与版本比对契约。

- Dockerfile 必须把默认能力书放到 `/app/config-defaults/`；
- entrypoint 不再「只缺失才播种」，而是调 `docker/bootstrap_capabilities.py`：
  卷缺失→播种；镜像 `book_version` 更新→备份后覆盖；同版本 hash 不同/版本非法→ERROR 继续用卷；
  唯一 fail-fast = 卷缺失 + 镜像不合法；
- bootstrap 同时把镜像内置实测 JSON 只补不覆盖地播种到数据卷。
"""

from __future__ import annotations

import re
from pathlib import Path

ENTRYPOINT = Path("docker/entrypoint.sh")
BOOTSTRAP = Path("docker/bootstrap_capabilities.py")


def test_dockerfile_ships_default_capabilities():
    text = Path("docker/Dockerfile").read_text(encoding="utf-8")
    assert "COPY config/site_capabilities.yaml /app/config-defaults/site_capabilities.yaml" in text


def test_entrypoint_calls_version_bootstrap():
    text = ENTRYPOINT.read_text(encoding="utf-8")
    assert "python /app/docker/bootstrap_capabilities.py" in text
    # 旧「只在缺失时 cp」逻辑已由版本比对脚本替代，不得回潮
    assert "[ ! -f /app/config/site_capabilities.yaml ]" not in text
    assert "cp /app/config-defaults/site_capabilities.yaml /app/config/site_capabilities.yaml" not in text


def test_bootstrap_script_contract():
    text = BOOTSTRAP.read_text(encoding="utf-8")
    assert "/app/config-defaults/site_capabilities.yaml" in text
    assert "/app/config/site_capabilities.yaml" in text
    assert "book_version" in text
    assert ".bak." in text  # 覆盖前备份
    assert "实测" in text and "capability_measurements" in text  # 测量 JSON 只补不覆盖播种
    # bootstrap 必须零业务 import（启动早期不依赖 pilotstd；docstring 提及除外）
    assert re.search(r"^\s*(?:from|import)\s+pilotstd", text, re.MULTILINE) is None
