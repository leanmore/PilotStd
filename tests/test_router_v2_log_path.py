"""#6 路由决策日志路径：由宿主数据目录派生（U 盘/只读程序目录不写程序目录）。

背景（`docs/onboarding/08-known-boundaries.md` #6）：`router_v2_metrics` 的 JSONL 埋点
过去是模块级常量 `Path(__file__).../logs/router_v2_decisions.jsonl` ⇒ 便携 exe 下写到
**程序目录**；只读 U 盘/Program Files 场景直接写失败，且埋点不属于用户数据目录。

本测试锁三条契约：
1. 源码树开发模式（未注入路径端口）仍写仓库根 `logs/`；
2. 桌面冻结 + exe 同级只读 → 逐级回退到 `%APPDATA%/PilotStd/logs/`，埋点真实落盘在数据目录；
3. 程序目录**不得**产生日志文件。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from pilotstd.core.config import host_paths
from pilotstd.core.config.host_paths import PathSet
from pilotstd.query.routing import router_v2_metrics as metrics

ROOT = Path(__file__).resolve().parent.parent


def _path_set(root: Path) -> PathSet:
    """构造一个把三目录都放在 root 下的 PathSet（模拟宿主已解析结果）。"""
    return PathSet(
        config_dir=str(root / "config"),
        data_dir=str(root / "data"),
        log_dir=str(root / "logs"),
        backup_dir=str(root / "data" / "backups"),
        model_dir=str(root / "data" / "models"),
        source="appdata",
    )


@pytest.fixture(autouse=True)
def _isolate_path_port() -> None:
    """每个用例前后复位路径端口并排空埋点队列，避免跨用例串写。"""
    metrics.flush_pending()
    host_paths.reset()
    yield
    assert metrics.flush_pending(3.0), "路由埋点队列未在超时内排空"
    host_paths.reset()


def test_dev_default_path_stays_in_repo_logs() -> None:
    """源码树开发模式：未注入路径端口时仍是仓库根 `logs/`（不破坏既有开发体验）。"""
    expected = ROOT / "logs" / metrics.LOG_FILENAME
    assert metrics.log_path() == expected
    # host_paths 默认语义（服务端/开发一致）：日志目录就是仓库根 logs/
    assert Path(host_paths.current().log_dir) == ROOT / "logs"


def test_injected_data_dir_is_used(tmp_path: Path) -> None:
    """注入的 PathSet.log_dir 即落盘目录（不依赖 __file__ 所在目录）。"""
    root = tmp_path / "PilotStd"
    host_paths.configure_static(_path_set(root))

    assert metrics.log_path() == root / "logs" / metrics.LOG_FILENAME


def test_frozen_readonly_exe_writes_to_appdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """冻结 + exe 同级只读：路由埋点写到回退数据目录，程序目录不出现日志文件。"""
    from pilotstd.platform import portable_paths as pp

    exe_dir = tmp_path / "usb" / "PilotStd"
    exe_dir.mkdir(parents=True)
    appdata_root = tmp_path / "appdata" / "PilotStd"
    temp_root = tmp_path / "temp" / "PilotStd"

    # 冻结态 + 真实可执行文件路径（exe 同级 = 模拟的只读 U 盘目录）
    monkeypatch.setattr(pp, "is_frozen", lambda: True)
    monkeypatch.setattr(sys, "executable", str(exe_dir / "PilotStd.exe"))

    # 只读模拟：exe 同级候选的写探测一律失败（不动真实 ACL，避免平台相关）
    real_probe = pp._probe_writable

    def _probe(path: str) -> bool:
        if str(path).startswith(str(exe_dir)):
            return False
        return real_probe(path)

    monkeypatch.setattr(pp, "_probe_writable", _probe)

    path_set = pp.configure_portable_paths(
        executable=str(exe_dir / "PilotStd.exe"),
        appdata_root=str(appdata_root),
        temp_root=str(temp_root),
    )
    assert path_set.source == pp.SOURCE_APPDATA

    # 路径派生：走解析出的数据目录，而不是程序目录
    target = Path(path_set.log_dir) / metrics.LOG_FILENAME
    assert metrics.log_path() == target

    # 真实异步落盘（队列 → 后台线程 → 文件）
    metrics.record_decision({"query_hash": "deadbeef", "routing_version": "v2"})
    assert metrics.flush_pending(3.0), "埋点未在超时内写盘"
    assert target.is_file(), f"埋点未写到数据目录: {target}"
    assert '"routing_version": "v2"' in target.read_text(encoding="utf-8")

    # 程序目录（只读 U 盘）不得产生任何日志目录/文件
    assert not (exe_dir / "logs").exists()
    assert not (exe_dir / metrics.LOG_FILENAME).exists()


def test_configure_after_import_is_honored(tmp_path: Path) -> None:
    """路径在写盘时解析：入口 `configure_*` 晚于模块 import 也能生效（旧实现是 import 期常量）。"""
    root = tmp_path / "late"
    # 模拟「import 已完成」：模块已加载；随后入口才注入路径
    host_paths.configure_static(_path_set(root))

    metrics.record_decision({"query_hash": "cafebabe", "routing_version": "v2_skipped"})
    assert metrics.flush_pending(3.0)
    assert (root / "logs" / metrics.LOG_FILENAME).is_file()
