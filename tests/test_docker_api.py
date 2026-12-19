# tests/test_docker_api.py
"""docker/api/*.py API 端点测试"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from jose import jwt

from docker.auth import COOKIE_NAME
from docker.manager import get_manager_dep
from pilotstd.core.status import Status
from tests._auth_helpers import admin_cookies, admin_request


def _admin_token() -> str:
    """生成 admin 角色 JWT token，用于测试绕过认证。"""
    from docker.auth import SECRET

    return jwt.encode(
        {
            "sub": "1",
            "role": "admin",
            "iat": datetime.now(timezone.utc),
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        },
        SECRET,
        algorithm="HS256",
    )


class TestAPIEndpoints(unittest.TestCase):
    client: TestClient

    @classmethod
    def setUpClass(cls):
        app = FastAPI()
        from docker.api.adapter import router as adapter_router
        from docker.api.announce import router as announce_router
        from docker.api.archive import router as archive_router
        from docker.api.download import router as download_router
        from docker.api.logs import router as logs_router
        from docker.api.normalize import router as normalize_router
        from docker.api.organize import router as organize_router
        from docker.api.pending import router as pending_router
        from docker.api.query import router as query_router
        from docker.api.scan import router as scan_router
        from docker.api.settings import router as settings_router
        from docker.api.stats import router as stats_router
        from docker.api.system import router as system_router
        from docker.api.upload import router as upload_router
        from docker.api.users import router as users_router

        app.include_router(stats_router)
        app.include_router(scan_router)
        app.include_router(organize_router)
        app.include_router(pending_router)
        app.include_router(adapter_router)
        app.include_router(announce_router)
        app.include_router(settings_router)
        app.include_router(system_router)
        app.include_router(normalize_router)
        app.include_router(archive_router)
        app.include_router(upload_router)
        app.include_router(logs_router)
        app.include_router(query_router)
        app.include_router(download_router)
        app.include_router(users_router)
        cls.client = TestClient(app, cookies=admin_cookies())

    def setUp(self):
        """注入 admin JWT cookie + 覆盖 get_current_user_id。"""
        from docker.auth import get_current_user_id as _gci

        self.client.app.dependency_overrides.clear()
        self.client.app.dependency_overrides[_gci] = lambda: 1
        self.client.cookies.set(COOKIE_NAME, _admin_token())

    def tearDown(self):
        """清除 dependency_overrides，防止测试间污染。"""
        self.client.app.dependency_overrides.clear()

    # ── Stats ──

    def test_stats_returns_zero_counts_when_empty(self):
        mock_mgr = MagicMock()
        mock_mgr.file_index.get_status_stats.return_value = {
            "current": 0,
            "expired": 0,
            "pending": 0,
            "upcoming": 0,
        }
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/stats")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["current"], 0)
        self.assertEqual(data["expired"], 0)
        self.assertEqual(data["pending"], 0)

    # ── Scan ──

    @patch("docker.api.scan._validate_path")
    def test_scan_returns_file_list(self, mock_validate):
        """POST /api/scan 返回扫描到的文件列表及统计。"""
        mock_validate.return_value = "/inbox"
        mock_mgr = MagicMock()
        from pilotstd.models import ParsedStdInfo

        mock_parsed = ParsedStdInfo(
            raw_filename="GB_T_1-2020.pdf",
            logical_code="GB/T",
            number=1,
            year=2020,
            std_name="测试",
        )
        mock_parsed.source_path = "/inbox/GB_T_1-2020.pdf"
        mock_mgr.scan_directory.return_value = [mock_parsed]
        mock_mgr._last_skipped_dirs = []
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post("/api/scan", params={"path": "/inbox"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["pdf_count"], 1)
        self.assertEqual(data["files"][0]["name"], "GB_T_1-2020.pdf")

    @patch("docker.api.scan._validate_path")
    def test_scan_invalid_path_returns_400(self, mock_validate):
        """扫描路径不在允许范围时返回 400。"""
        mock_validate.side_effect = ValueError("路径不在允许的目录范围内")
        r = self.client.post("/api/scan", params={"path": "/etc"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("error", r.json())

    # ── Organize ──

    @patch("docker.api.organize._validate_path")
    @patch("docker.api.organize.os.path.exists", return_value=True)
    @patch("docker.api.organize.os.scandir")
    def test_files_lists_directory(self, mock_scandir, mock_exists, mock_validate):
        mock_validate.return_value = "/standards"
        mock_entry = MagicMock()
        mock_entry.name = "test.pdf"
        mock_entry.is_dir.return_value = False
        mock_entry.stat.return_value.st_size = 1024
        mock_scandir.return_value = [mock_entry]

        r = self.client.get("/api/files?path=/standards")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(len(data["files"]), 1)
        self.assertEqual(data["files"][0]["name"], "test.pdf")

    @patch("docker.api.organize._validate_path")
    @patch("docker.api.organize.os.path.exists", return_value=False)
    def test_files_nonexistent_path_returns_404(self, mock_exists, mock_validate):
        """路径不存在时返回 404。路径校验通过，但文件系统找不到。"""
        mock_validate.return_value = "/nonexistent"
        r = self.client.get("/api/files?path=/nonexistent")
        self.assertEqual(r.status_code, 404)

    @patch("docker.api.organize._validate_path")
    def test_clean_empty_removes_dirs(self, mock_validate):
        """空目录（含仅垃圾文件的目录）被清掉，非空目录保留（2026-11-20 与 monitor 同口径）。"""
        import shutil
        import tempfile

        tmp = tempfile.mkdtemp(prefix="clean_empty_")
        try:
            os.makedirs(os.path.join(tmp, "empty", "sub"))
            os.makedirs(os.path.join(tmp, "keep"))
            with open(os.path.join(tmp, "keep", "a.pdf"), "w", encoding="utf-8") as fh:
                fh.write("x")
            os.makedirs(os.path.join(tmp, "junk"))
            with open(os.path.join(tmp, "junk", "Thumbs.db"), "w", encoding="utf-8") as fh:
                fh.write("x")
            mock_validate.return_value = tmp

            r = self.client.post("/api/clean-empty", params={"path": tmp})
            self.assertEqual(r.status_code, 200)
            # empty/sub + empty + junk（只含 Thumbs.db）= 3
            self.assertEqual(r.json()["cleaned"], 3)
            self.assertFalse(os.path.exists(os.path.join(tmp, "empty")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "junk")))
            self.assertTrue(os.path.exists(os.path.join(tmp, "keep", "a.pdf")))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    # ── Settings ──

    @patch("docker.api.settings.update_job")
    def test_get_settings_returns_all_sections(self, mock_update):
        mock_mgr = MagicMock()
        mock_mgr.cfg.get.return_value = []
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        for section in ["storage", "scan", "query", "tasks", "appearance"]:
            self.assertIn(section, data, f"Missing section: {section}")

    @patch("docker.api.settings.update_job")
    def test_put_settings_calls_update_job(self, mock_update):
        mock_mgr = MagicMock()
        mock_mgr.cfg.get.return_value = False
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        data = {
            "tasks": {
                "auto_scan_enabled": True,
                "auto_scan_cron": "0 4 * * *",
            }
        }
        r = self.client.put("/api/settings", json=data)
        self.assertEqual(r.status_code, 200)
        # put_settings 对所有 3 个 job 都调用 update_job；此处验证关键调用存在
        mock_update.assert_any_call("auto_scan", "0 4 * * *", True)

    # ── Adapter ──

    def test_adapter_status_query_cooldown(self):
        """type=query 的适配器处于冷却时返回 status=cooldown。"""
        mock_mgr = MagicMock()
        mock_mgr.adapter_manager.get_all_health.return_value = []
        mock_mgr.adapter_manager.get_adapter_status.return_value = {"remaining_seconds": 120}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/adapter/status", params={"type": "query"})
        self.assertEqual(r.status_code, 200)
        adapters = r.json()["adapters"]
        self.assertTrue(len(adapters) > 0)
        for a in adapters:
            self.assertEqual(a["status"], "cooldown")
            self.assertEqual(a["remaining_seconds"], 120)
            self.assertIsNone(a["last_health_check"])
            self.assertIsNone(a["health_status"])

    def test_adapter_status_query_normal(self):
        """type=query 的适配器无冷却无熔断时返回 status=normal。"""
        mock_mgr = MagicMock()
        mock_mgr.adapter_manager.get_all_health.return_value = []
        mock_mgr.adapter_manager.get_adapter_status.return_value = {"remaining_seconds": 0}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/adapter/status", params={"type": "query"})
        self.assertEqual(r.status_code, 200)
        for a in r.json()["adapters"]:
            self.assertEqual(a["status"], "normal")
            self.assertEqual(a["remaining_seconds"], 0)
            self.assertIsNone(a["last_health_check"])
            self.assertIsNone(a["health_status"])

    def test_adapter_status_returns_health_fields(self):
        """端点透传 last_health_check 和 health_status 字段。"""
        mock_mgr = MagicMock()
        mock_mgr.adapter_manager.get_all_health.return_value = [
            {
                "adapter_name": "ahbz",
                "frozen_until": None,
                "freeze_count": 0,
                "fail_streak": 0,
                "first_freeze_time": None,
                "last_health_check": "2026-08-15T00:00:00+00:00",
                "health_status": "up",
            }
        ]
        mock_mgr.adapter_manager.get_adapter_status.return_value = {"remaining_seconds": 0}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/adapter/status", params={"type": "query"})
        self.assertEqual(r.status_code, 200)
        adapters = r.json()["adapters"]
        ahbz = next((a for a in adapters if a["name"] == "ahbz"), None)
        self.assertIsNotNone(ahbz)
        self.assertEqual(ahbz["last_health_check"], "2026-08-15T00:00:00+00:00")
        self.assertEqual(ahbz["health_status"], "up")

    def test_adapter_status_announcement_reads_frozen(self):
        """公告适配器熔断状态按 standard_type key 正确读取。"""
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        mock_mgr = MagicMock()
        mock_mgr.adapter_manager.get_all_health.return_value = [
            {
                "adapter_name": "gb",
                "frozen_until": future,
                "freeze_count": 1,
                "fail_streak": 0,
                "first_freeze_time": None,
                "last_health_check": None,
                "health_status": None,
            },
            {
                "adapter_name": "hb",
                "frozen_until": None,
                "freeze_count": 0,
                "fail_streak": 0,
                "first_freeze_time": None,
                "last_health_check": None,
                "health_status": None,
            },
            {
                "adapter_name": "db",
                "frozen_until": None,
                "freeze_count": 0,
                "fail_streak": 0,
                "first_freeze_time": None,
                "last_health_check": None,
                "health_status": None,
            },
        ]
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/adapter/status", params={"type": "announcement"})
        self.assertEqual(r.status_code, 200)
        adapters = {a["name"]: a for a in r.json()["adapters"]}
        self.assertEqual(adapters["gb"]["status"], "frozen")
        self.assertEqual(adapters["gb"]["freeze_count"], 1)
        self.assertEqual(adapters["hb"]["status"], "normal")
        self.assertEqual(adapters["db"]["status"], "normal")

    # ── Pending ──

    def test_requery_pending_returns_results(self):
        mock_result = MagicMock()
        mock_result.standard_number = "GB/T 1-2020"
        mock_result.standard_name = "测试"
        mock_result.status = Status.ACTIVE.value
        mock_result.source_site = "test"
        mock_stats = MagicMock()
        mock_mgr = MagicMock()
        mock_mgr.query_by_numbers.return_value = ([mock_result], mock_stats)
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr

        # numbers: list[str] 是 body 参数，FastAPI 期望 JSON 数组而非对象
        r = self.client.post("/api/pending/requery", json=["GB/T 1-2020"])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["results"]), 1)
        self.assertEqual(r.json()["results"][0]["standard_number"], "GB/T 1-2020")

    def test_get_pending_returns_items(self):
        """GET /api/pending 返回待确认标准列表。"""
        mock_mgr = MagicMock()
        mock_mgr.get_pending_items.return_value = [
            {
                "standard_number": "GB/T 1-2020",
                "status": Status.PENDING.value,
                "source_site": "njbz365",
            }
        ]
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/pending")
        self.assertEqual(r.status_code, 200)
        items = r.json()["items"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["standard_number"], "GB/T 1-2020")

    # ── Announce ──

    def test_check_announce_returns_count(self):
        mock_mgr = MagicMock()
        mock_mgr.check_announcements_filtered.return_value = {
            "gb": {"matched": 2, "updated": 1, "total_announcements": 3},
            "hb": {"matched": 0, "updated": 0, "total_announcements": 0},
            "db": {"matched": 0, "updated": 0, "total_announcements": 0},
        }
        mock_mgr.db.fetchall.return_value = []
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post("/api/announce/check")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        # 公告抓取已改为后台异步执行，返回 msg 而非 count
        self.assertIn("msg", r.json())

    def test_announce_results_initially_empty(self):
        mock_mgr = MagicMock()
        mock_mgr.db.fetchall.return_value = []
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.get("/api/announce/results")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["results"], [])

    # ── Normalize ──

    def test_normalize_returns_results(self):
        """POST /api/normalize 返回规范化后的文件名列表。"""
        mock_mgr = MagicMock()
        mock_mgr.normalize_files_stream.return_value = [
            {"source": "/inbox/test.pdf", "normalized": "GB_T_1-2020.pdf"},
        ]
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post(
            "/api/normalize",
            json={
                "items": [{"source_path": "/inbox/test.pdf", "logical_code": "GB/T", "number": 1, "year": 2020}],
                "run_id": "test-run",
            },
        )
        self.assertEqual(r.status_code, 200)
        results = r.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["source_path"], "/inbox/test.pdf")
        self.assertEqual(results[0]["new_filename"], "GB_T_1-2020.pdf")

    def test_normalize_accepts_list_body(self):
        """POST /api/normalize 必须包含 items 和 run_id（Body embed 模式）。"""
        mock_mgr = MagicMock()
        mock_mgr.normalize_files_stream.return_value = []
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        # Body(embed=True) 要求 {"items": [...], "run_id": "..."}
        r = self.client.post("/api/normalize", json={"items": [], "run_id": "test-run"})
        self.assertEqual(r.status_code, 200)
        # 缺 run_id 返回 422
        r2 = self.client.post("/api/normalize", json={"items": []})
        self.assertEqual(r2.status_code, 422)

    # ── Archive ──

    def test_archive_calls_organize(self):
        """POST /api/archive 将文件移动到分类目录。"""
        mock_mgr = MagicMock()
        mock_mgr.archive_standards.return_value = {"moved": 1, "errors": []}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post(
            "/api/archive",
            json={
                "items": [
                    {
                        "source_path": "/inbox/GB_T_1-2020.pdf",
                        "logical_code": "GB/T 1-2020",
                        "number": 1,
                        "year": 2020,
                        "std_name": "测试标准",
                        "num_prefix": "GB/T",
                        "num_suffix": "",
                        "language": "zh",
                        "ext": "pdf",
                    }
                ],
                "word_source_root": "/word",
                "run_id": "test-run",
            },
        )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["moved"], 1)
        # 验证 archive_standards 被调用且 word_source_root 正确传递
        mock_mgr.archive_standards.assert_called_once()
        args, kwargs = mock_mgr.archive_standards.call_args
        self.assertEqual(kwargs["word_source_root"], "/word")
        parsed_list = args[0]
        self.assertEqual(len(parsed_list), 1)
        self.assertEqual(parsed_list[0].logical_code, "GB/T 1-2020")

    def test_archive_rejects_empty_logical_code(self):
        """POST /api/archive 拒绝 logical_code 为空的 item，抛出 ValueError 并记录文件名。"""
        from docker.api.archive import archive_files

        mock_mgr = MagicMock()
        with self.assertLogs("docker.api.archive", level="WARNING") as cm:
            with self.assertRaises(ValueError):
                archive_files(
                    admin_request(method="POST", path="/api/archive"),
                    items=[{"source_path": "/inbox/GB 150-2011.pdf", "logical_code": ""}],
                    run_id="test-run",
                    word_source_root="",
                    mgr=mock_mgr,
                )
        self.assertTrue(any("GB 150-2011.pdf" in line for line in cm.output))
        # 校验失败时不应调用 archive_standards
        mock_mgr.archive_standards.assert_not_called()

    def test_archive_rejects_source_path_outside_roots(self):
        """D-22：客户端指定库外路径（如 /etc/passwd）必须 400，且不得进入归档。"""
        mock_mgr = MagicMock()
        mock_mgr.cfg.get.return_value = "/tmp/library"
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post(
            "/api/archive",
            json={
                "items": [
                    {
                        "source_path": "/etc/passwd",
                        "logical_code": "GB/T 1-2020",
                        "number": 1,
                        "year": 2020,
                    }
                ],
                "word_source_root": "",
                "run_id": "test-run",
            },
        )
        self.assertEqual(r.status_code, 400)
        self.assertIn("outside allowed roots", r.text)
        mock_mgr.archive_standards.assert_not_called()

    def test_validate_source_path_helper(self):
        """D-22：允许根内通过、根外抛 400。"""
        from fastapi import HTTPException

        from docker.api.archive import _validate_source_path

        _validate_source_path("/inbox/a.pdf", "")  # Docker 固定挂载点内
        with self.assertRaises(HTTPException) as ctx:
            _validate_source_path("/etc/passwd", "")
        self.assertEqual(ctx.exception.status_code, 400)

    # ── Query ──

    def test_query_standards_returns_results(self):
        """POST /api/query 返回查询结果及统计。"""
        from pilotstd.query.models import QueryResult

        mock_result = QueryResult(
            standard_number="GB/T 1-2020",
            standard_name="测试标准",
            status=Status.ACTIVE.value,
            source_site="njbz365",
            match_status="exact",
        )
        mock_stats = MagicMock()
        mock_stats.total = 1
        mock_stats.found = 1
        mock_stats.downloadable = 1
        mock_stats.not_found = 0
        mock_stats.unrecognized = 0
        mock_stats.failed = 0
        mock_mgr = MagicMock()
        mock_mgr.query_by_numbers.return_value = ([mock_result], mock_stats)
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post("/api/query", json={"numbers": ["GB/T 1-2020"], "run_id": "test-run"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["stats"]["total"], 1)
        self.assertEqual(data["stats"]["found"], 1)
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["standard_number"], "GB/T 1-2020")

    def test_query_stats_four_categories_and_result_kind(self):
        """0.240.0 契约：stats 四分类 + `results[].result_kind`（向后兼容字段齐全）。"""
        from pilotstd.query.models import BatchQueryStats, QueryResult

        classified = [
            QueryResult(
                standard_number="GB/T 1-2020",
                standard_name="甲",
                raw_input="GB/T 1-2020",
                input_kind="number",
            ),
            QueryResult(
                standard_number="GB/T 2-2020",
                error_message="未找到匹配结果",
                raw_input="GB/T 2-2020 某标准",
                input_kind="mixed_with_name",
            ),
            QueryResult(
                standard_number="气瓶安全技术规程",
                raw_input="气瓶安全技术规程",
                input_kind="name_only",
                result_kind="unrecognized",
            ),
            QueryResult(
                standard_number="GB/T 3-2020",
                error_message="网络错误",
                raw_input="GB/T 3-2020",
                input_kind="number",
            ),
        ]
        mock_mgr = MagicMock()
        mock_mgr.query_by_numbers.return_value = (classified, BatchQueryStats.from_results(classified))
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post(
            "/api/query", json={"numbers": ["GB/T 1-2020", "x"], "run_id": "test-run-2"}
        )
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["stats"]["unrecognized"], 1)
        self.assertEqual(data["stats"]["failed"], 1)
        self.assertEqual(data["stats"]["not_found"], 1)
        self.assertEqual(data["stats"]["found"], 1)
        self.assertEqual(data["stats"]["total"], 4)
        kinds = [item["result_kind"] for item in data["results"]]
        self.assertEqual(kinds, ["matched", "not_found", "unrecognized", "site_failed"])
        # 0.246.0：三类结果行都必须带 input_kind/raw_input（生产 v0.245 只有 unrecognized 有值）
        self.assertEqual(
            [item["input_kind"] for item in data["results"]],
            ["number", "mixed_with_name", "name_only", "number"],
        )
        self.assertEqual(
            [item["raw_input"] for item in data["results"]],
            ["GB/T 1-2020", "GB/T 2-2020 某标准", "气瓶安全技术规程", "GB/T 3-2020"],
        )
        # Q-07：未识别行给可读引导 + 聚合页深链（q 参数 URL 编码）
        guide = data["results"][2]
        self.assertIn("聚合页", guide["guidance"])
        self.assertEqual(
            guide["guidance_url"],
            "/aggregate?q=%E6%B0%94%E7%93%B6%E5%AE%89%E5%85%A8%E6%8A%80%E6%9C%AF%E8%A7%84%E7%A8%8B",
        )
        self.assertEqual(data["results"][0]["guidance"], "")
        self.assertEqual(data["results"][0]["guidance_url"], "")

    @patch("builtins.open")
    def test_query_save_persists_results(self, mock_open):
        """POST /api/query/save 保存查询结果到文件。"""
        r = self.client.post(
            "/api/query/save",
            json=[{"standard_number": "GB/T 1-2020", "standard_name": "测试"}],
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(r.json()["count"], 1)

    @patch("docker.api.query.os.path.exists")
    def test_query_results_initially_empty(self, mock_exists):
        """查询结果文件不存在时返回空列表。"""
        mock_exists.return_value = False
        r = self.client.get("/api/query/results")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["results"], [])

    # ── Download ──

    def test_download_standards_returns_results(self):
        """POST /api/download 返回下载任务状态。"""
        mock_task = MagicMock()
        mock_task.standard_number = "GB/T 1-2020"
        mock_task.status = MagicMock(value="success")
        mock_task.saved_path = "/standards/GB/GB_T_1-2020.pdf"
        mock_task.error_message = ""
        mock_task.query_result = None
        mock_stats = MagicMock()
        mock_stats.total = 1
        mock_stats.success = 1
        mock_stats.failed = 0
        mock_stats.skipped_adopted = 0
        mock_mgr = MagicMock()
        mock_mgr.download_by_numbers.return_value = ([mock_task], mock_stats)
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.post("/api/download", json={"numbers": ["GB/T 1-2020"], "run_id": "test-run"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["stats"]["total"], 1)
        self.assertEqual(data["stats"]["success"], 1)
        self.assertEqual(len(data["results"]), 1)
        self.assertEqual(data["results"][0]["status"], "success")
        self.assertEqual(data["results"][0]["saved_path"], "/standards/GB/GB_T_1-2020.pdf")

    # ── Upload ──

    @patch("builtins.open")
    @patch("uuid.uuid4")
    def test_upload_valid_image_returns_url(self, mock_uuid, mock_open):
        """上传合法 JPEG 图片返回访问 URL。"""
        mock_uuid.return_value.hex = "abc123def456"
        # 最小合法 JPEG（SOI + JFIF 头）
        jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00"
        r = self.client.post("/api/upload", files={"file": ("test.jpg", jpeg_bytes, "image/jpeg")})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("url", data)
        self.assertIn("abc123def456.jpg", data["url"])

    def test_upload_invalid_extension_returns_400(self):
        """上传不支持扩展名返回 400。"""
        r = self.client.post(
            "/api/upload",
            files={"file": ("test.exe", b"data", "application/octet-stream")},
        )
        self.assertEqual(r.status_code, 400)

    def test_upload_wrong_magic_returns_400(self):
        """扩展名 .jpg 但内容是 PNG 魔数：返回 400。"""
        # PNG 文件头魔数
        png_header = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        r = self.client.post("/api/upload", files={"file": ("fake.jpg", png_header, "image/jpeg")})
        self.assertEqual(r.status_code, 400)

    def test_backgrounds_not_found_returns_404(self):
        """请求不存在的背景图返回 404。——上传测试没真实写盘，文件自然不存在。"""
        r = self.client.get("/api/backgrounds/nonexistent_file_xyz.png")
        self.assertEqual(r.status_code, 404)

    # ── Logs ──

    @patch("builtins.open")
    @patch("docker.api.logs.os.path.exists")
    def test_logs_returns_lines(self, mock_exists, mock_open):
        """GET /api/logs 返回最近 N 行日志。"""
        mock_exists.return_value = True
        mock_open.return_value.__enter__.return_value.readlines.return_value = [
            "line 1\n",
            "line 2\n",
            "line 3\n",
        ]
        r = self.client.get("/api/logs?tail=10")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(len(data["lines"]), 3)
        self.assertEqual(data["total"], 3)

    @patch("docker.api.logs.os.path.exists")
    def test_logs_file_not_exist_returns_note(self, mock_exists):
        """日志文件尚未生成时返回提示信息。"""
        mock_exists.return_value = False
        r = self.client.get("/api/logs")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["lines"], [])
        self.assertIn("尚未生成", data.get("note", ""))

    # ── Users ──

    @patch("docker.api.users.list_users")
    def test_list_users_returns_list(self, mock_list):
        """GET /api/users 返回用户列表。"""
        mock_list.return_value = [{"id": 1, "username": "admin", "role": "admin"}]
        r = self.client.get("/api/users")
        self.assertEqual(r.status_code, 200)
        users = r.json()["users"]
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0]["username"], "admin")

    @patch("docker.api.users.add_user")
    def test_add_user_returns_ok(self, mock_add):
        """POST /api/users 添加用户成功返回 ok。"""
        mock_add.return_value = True
        r = self.client.post(
            "/api/users",
            json={"username": "newuser", "password": "pass1234", "role": "user"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    @patch("docker.api.users.add_user")
    def test_add_user_empty_username_returns_400(self, mock_add):
        """空用户名返回 400。"""
        r = self.client.post("/api/users", json={"username": "", "password": "pass1234"})
        self.assertEqual(r.status_code, 400)

    @patch("docker.api.users.add_user")
    def test_add_user_duplicate_returns_409(self, mock_add):
        """用户名已存在返回 409。"""
        mock_add.return_value = False
        r = self.client.post(
            "/api/users",
            json={"username": "admin", "password": "pass1234", "role": "admin"},
        )
        self.assertEqual(r.status_code, 409)

    @patch("docker.api.users.add_user")
    def test_add_user_weak_password_rejected_by_canonical_policy(self, mock_add):
        """管理员新增用户与改密/注册同规则：8位纯字母/纯数字/短密码都先400且不调用底层。"""
        for password, detail in [
            ("abcdefgh", "密码必须包含至少一个数字"),
            ("12345678", "密码必须包含至少一个字母"),
            ("abc1234", "密码长度不能少于 8 位"),
        ]:
            r = self.client.post(
                "/api/users", json={"username": "newuser", "password": password, "role": "user"}
            )
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.json()["detail"], detail)
        mock_add.assert_not_called()

    @patch("docker.api.users.delete_user")
    def test_delete_user_returns_ok(self, mock_delete):
        """DELETE /api/users/{id} 删除成功返回 ok。"""
        mock_delete.return_value = True
        mock_mgr = MagicMock()
        mock_mgr.user_service.get_user_by_id.return_value = {"id": 2, "username": "testuser", "role": "user"}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.delete("/api/users/2")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])

    @patch("docker.api.users.delete_user")
    def test_delete_user_not_found_returns_400(self, mock_delete):
        """删除不存在的用户返回 400。"""
        mock_delete.return_value = False
        mock_mgr = MagicMock()
        mock_mgr.user_service.get_user_by_id.return_value = {"id": 99, "username": "testuser", "role": "user"}
        self.client.app.dependency_overrides[get_manager_dep] = lambda: mock_mgr
        r = self.client.delete("/api/users/99")
        self.assertEqual(r.status_code, 400)

    @patch("docker.api.users.get_user_by_id")
    @patch("docker.api.users.get_current_user_id")
    @patch("docker.api.users.change_password")
    def test_change_password_returns_ok(self, mock_change, mock_user, mock_lookup):
        """PUT /api/users/password 修改密码成功返回 ok。

        新密码需满足 users._validate_password 的规则（≥8 位 + 至少一个字母 + 至少一个数字）：
        第 2 批（安全审计闭环）把端点自校验从"≥4 位"改为复用同一套规则，
        消除了原实现"端点判 4 位、底层判 8 位"的口径分裂引发的 500。

        **L-03 更新**：`change_password` 现返回 `(是否成功, 撤销的会话数)`，故
        `sessions_revoked` 由硬编码 `False` 转为**真实计数**。原断言
        `assertFalse(r.json()["sessions_revoked"])` 已不成立——它锁定的是裁决 D-2 的
        "改密不失效会话"限制，而该限制已由 L-03 修复。
        """
        mock_user.return_value = 1
        mock_change.return_value = (True, 2)  # 本次撤销 2 个会话
        # 路由内 get_user_by_id 走真实 DB；隔离 fixture 将 get_db_path 重定向到空临时库
        # （无种子用户 → 会命中"用户不存在"400），故 mock 为用户存在场景
        mock_lookup.return_value = {"id": 1, "username": "admin", "role": "admin"}
        r = self.client.put(
            "/api/users/password",
            json={"old_password": "old", "new_password": "newpass123"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        # L-03：响应必须回传底层的真实撤销数（非硬编码 False）
        self.assertEqual(r.json()["sessions_revoked"], 2)

    @patch("docker.api.users.get_user_by_id")
    @patch("docker.api.users.get_current_user_id")
    @patch("docker.api.users.change_password")
    def test_change_password_audit_records_real_revoked_count(self, mock_change, mock_user, mock_lookup):
        """★ L-03 联动：审计 detail 记录**真实撤销数**，且不再写已失效的 `known_limitation`。

        判别力：把 `sessions_revoked=sessions_revoked` 改回硬编码 `False` → 本用例 FAIL；
        把 `known_limitation` 声明加回 → 同样 FAIL（该限制已由 L-03 修复，声明它会陈述错误事实）。
        """
        mock_user.return_value = 1
        mock_change.return_value = (True, 3)
        mock_lookup.return_value = {"id": 1, "username": "admin", "role": "admin"}
        with patch("docker.api.users.write_audit") as wa:
            r = self.client.put(
                "/api/users/password",
                json={"old_password": "old", "new_password": "newpass123"},
            )
        self.assertEqual(r.status_code, 200)
        detail = wa.call_args.kwargs["detail"]
        self.assertEqual(detail["sessions_revoked"], 3, "审计须记录真实撤销数")

    @patch("docker.api.users.get_user_by_id")
    @patch("docker.api.users.get_current_user_id")
    @patch("docker.api.users.change_password")
    def test_change_password_audit_has_no_stale_limitation(self, mock_change, mock_user, mock_lookup):
        """★ 审计不得再声明已失效的 `known_limitation=existing_sessions_not_revoked`。

        **为何用撤销数 0**：原实现在 `not sessions_revoked` 时才追加该键；若用非零值，
        该分支本就不进入，注入"加回声明"的坏形态也检测不到（测试就成了假绿）。
        故取 0 —— 正是原实现会写入该键的场景。

        判别力：加回 `if not sessions_revoked: detail["known_limitation"] = ...` → 本用例 FAIL。
        """
        mock_user.return_value = 1
        mock_change.return_value = (True, 0)  # 无活跃会话 → 原实现会写 known_limitation
        mock_lookup.return_value = {"id": 1, "username": "admin", "role": "admin"}
        with patch("docker.api.users.write_audit") as wa:
            r = self.client.put(
                "/api/users/password",
                json={"old_password": "old", "new_password": "newpass123"},
            )
        self.assertEqual(r.status_code, 200)
        detail = wa.call_args.kwargs["detail"]
        self.assertEqual(detail["sessions_revoked"], 0)
        self.assertNotIn(
            "known_limitation", detail,
            "D-2 的 existing_sessions_not_revoked 限制已由 L-03 修复，不得再声明",
        )

    @patch("docker.api.users.get_user_by_id")
    @patch("docker.api.users.get_current_user_id")
    @patch("docker.api.users.change_password")
    def test_change_password_weak_returns_400_not_500(self, mock_change, mock_user, mock_lookup):
        """弱密码必须返回 400，且**不得**落到 change_password 内部抛 ValueError（原为 500）。

        回归点：原实现端点只判 len<4，弱密码穿透到 users._validate_password 抛
        ValueError 而无人捕获 → HTTP 500，且审计/告警语句永不执行。
        """
        mock_user.return_value = 1
        mock_change.return_value = True
        mock_lookup.return_value = {"id": 1, "username": "admin", "role": "admin"}
        # 8 位以上但缺数字 → 满足旧的 len<4 判定，会被原实现放进 change_password
        r = self.client.put(
            "/api/users/password",
            json={"old_password": "old", "new_password": "onlyletters"},
        )
        self.assertEqual(r.status_code, 400)
        mock_change.assert_not_called()

    @patch("docker.api.users.get_user_by_id")
    @patch("docker.api.users.get_current_user_id")
    def test_change_password_short_returns_400(self, mock_user, mock_lookup):
        """新密码不满足强度规则（≥8 位 + 字母 + 数字）返回 400。"""
        mock_user.return_value = 1
        mock_lookup.return_value = {"id": 1, "username": "admin", "role": "admin"}
        r = self.client.put("/api/users/password", json={"old_password": "old", "new_password": "ab"})
        self.assertEqual(r.status_code, 400)

    # ── System: version ──

    def test_system_version_returns_ok(self):
        r = self.client.get("/api/system/version")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertIn("version", data)
        self.assertIn("image", data)

    # ── System: update ──

    @patch("docker.api.system.os.path.exists", return_value=False)
    @patch("docker.api.system.os.environ.get", return_value="")
    @patch("docker.api.system._get_container_id", return_value="")
    def test_update_no_container_id_returns_500(self, mock_cid, mock_env, mock_exists):
        """无法获取容器 ID 时返回 500。"""
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 500)

    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_same_digest_returns_not_updated(self, mock_run, mock_cid):
        """新旧 digest 相同时返回 updated=False。"""
        inspect_out = json.dumps([{"Image": "sha256:old"}])
        digest_out = "ghcr.io/leanmore/pilotstd@sha256:abc123"
        mock_run.side_effect = [
            MagicMock(stdout=inspect_out),  # inspect cid
            MagicMock(stdout=digest_out),  # image inspect old
            MagicMock(stdout="Downloaded newer"),  # pull
            MagicMock(stdout=digest_out),  # image inspect new
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["updated"])

    @patch("docker.api.system.os.path.exists", return_value=False)
    @patch("docker.api.system.os.environ.get", return_value="")
    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_no_compose_returns_restarted_false(self, mock_run, mock_cid, mock_env, mock_exists):
        """无 compose 配置时，拉取成功但 restart 为 false。"""
        old_digest = "ghcr.io/leanmore/pilotstd@sha256:aaa"
        new_digest = "ghcr.io/leanmore/pilotstd@sha256:bbb"
        mock_run.side_effect = [
            MagicMock(stdout=json.dumps([{"Image": "sha256:old"}])),
            MagicMock(stdout=old_digest),
            MagicMock(stdout="Downloaded newer"),
            MagicMock(stdout=new_digest),
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["updated"])
        self.assertFalse(data["restarted"])
        self.assertIn("compose", data["message"].lower())

    @patch("docker.api.system.os.path.exists", return_value=True)
    @patch("docker.api.system.os.environ.get")
    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_with_compose_succeeds(self, mock_run, mock_cid, mock_env, mock_exists):
        """有 compose 配置时，compose up 成功后 restarted=True。"""
        mock_env.side_effect = lambda k, d="": {
            "COMPOSE_FILE": "/app/docker-compose.yml",
            "COMPOSE_PROJECT_NAME": "pilotstd",
        }.get(k, d)
        old_digest = "ghcr.io/leanmore/pilotstd@sha256:aaa"
        new_digest = "ghcr.io/leanmore/pilotstd@sha256:bbb"
        mock_run.side_effect = [
            MagicMock(stdout=json.dumps([{"Image": "sha256:old"}])),
            MagicMock(stdout=old_digest),
            MagicMock(stdout="Downloaded newer"),
            MagicMock(stdout=new_digest),
            MagicMock(stdout=""),  # compose up 成功
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["updated"])
        self.assertTrue(data["restarted"])
        self.assertEqual(data["method"], "compose")

    @patch("docker.api.system.os.path.exists", return_value=True)
    @patch("docker.api.system.os.environ.get")
    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_compose_fails_returns_restarted_false(self, mock_run, mock_cid, mock_env, mock_exists):
        """compose up 抛异常时 restarted=False。"""
        mock_env.side_effect = lambda k, d="": {
            "COMPOSE_FILE": "/app/docker-compose.yml",
            "COMPOSE_PROJECT_NAME": "pilotstd",
        }.get(k, d)
        old_digest = "ghcr.io/leanmore/pilotstd@sha256:aaa"
        new_digest = "ghcr.io/leanmore/pilotstd@sha256:bbb"
        mock_run.side_effect = [
            MagicMock(stdout=json.dumps([{"Image": "sha256:old"}])),
            MagicMock(stdout=old_digest),
            MagicMock(stdout="Downloaded newer"),
            MagicMock(stdout=new_digest),
            Exception("compose 网络错误"),  # compose up 失败
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["updated"])
        self.assertFalse(data["restarted"])

    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_docker_sock_not_found_returns_503(self, mock_run, mock_cid):
        """docker.sock 未挂载时返回 503。"""
        mock_run.side_effect = RuntimeError("docker.sock 未挂载")
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 503)

    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_pull_timeout_returns_504(self, mock_run, mock_cid):
        """pull 超时返回 504（_run_docker 抛 TimeoutExpired 时 subprocess 模块抛出）。"""
        import subprocess

        # inspect 成功但 pull 超时
        mock_run.side_effect = [
            MagicMock(stdout=json.dumps([{"Image": "sha256:old"}])),
            MagicMock(stdout=""),
            subprocess.TimeoutExpired(cmd="docker pull", timeout=300),
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 504)

    @patch("docker.api.system.os.path.exists", return_value=False)
    @patch("docker.api.system.os.environ.get", return_value="")
    @patch("docker.api.system._get_container_id", return_value="abc123")
    @patch("docker.api.system._run_docker")
    def test_update_old_digest_empty_still_triggers_update(self, mock_run, mock_cid, mock_env, mock_exists):
        """旧 digest 获取失败时（image inspect 抛异常），仍应触发更新流程。"""
        new_digest = "ghcr.io/leanmore/pilotstd@sha256:bbb"
        mock_run.side_effect = [
            MagicMock(stdout=json.dumps([{"Image": "sha256:old"}])),
            Exception("image inspect 失败"),  # old_digest 获取失败
            MagicMock(stdout="Pulled"),
            MagicMock(stdout=new_digest),
        ]
        r = self.client.post("/api/system/update")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["updated"])

    # ── Path Guard ──

    def test_get_allowed_roots_includes_inbox_and_standards(self):
        """回归门禁：get_allowed_roots 必须包含 inbox 和 standards（Docker 挂载点）。"""
        from pilotstd.core.path_guard import get_allowed_roots

        roots = get_allowed_roots("/standards")
        # 用 basename 做跨平台比较，避免 Windows 反斜杠 vs Linux 正斜杠差异
        basenames = [r.replace("\\", "/").rstrip("/").split("/")[-1] for r in roots]
        self.assertIn("inbox", basenames, f"/inbox 不在允许的目录范围内: {roots}")
        self.assertIn("standards", basenames, f"/standards 不在允许的目录范围内: {roots}")
def test_tasks_response_models_contract():
    """tasks 路由响应模型字段与前端所需字段保持一致。"""
    from docker.api.tasks import TaskItem, TaskListResponse

    assert {"task_id", "task_type", "status", "created_at"} <= set(TaskItem.model_fields)
    assert {"total", "page", "page_size", "items"} == set(TaskListResponse.model_fields)
