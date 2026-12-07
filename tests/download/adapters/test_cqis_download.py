# tests/download/adapters/test_cqis_download.py
"""重庆标准平台下载适配器（`cqis_download`）单元测试（离线，网络层打桩）。

真实链路事实（2026-12-07 联网实测，见适配器模块 docstring）：
- 检索 `POST /LocalStandard/GetDB50ShareList`（form：`queryJson.FinishCode`）；
- 行内 `AttachmentUrl` 是站内相对路径（含中文/空格）；
- 实测 `DB50/T 950-2026` → 218,475 B、`%PDF-1.7`。

测试重点：
1. 路由：只接管 DB50/DB50/T，不抢 GB 与非重庆地方标准；
2. 行匹配：按 `Project_FinishCODE` 归一化精确匹配（不能取首行/别的标准）；
3. 失败分类：错误文案必须能被 `failures.classify_task` 归到预期 reason（复用现有分类，不另造一套）。
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
import requests

from pilotstd.download.adapters.cqis_download import CqisDownloadAdapter
from pilotstd.download.failures import classify_message
from pilotstd.download.models import DownloadTask

PDF_BYTES = b"%PDF-1.7\n" + b"x" * 2048 + b"\n%%EOF"


def _task(number: str = "DB50/T 950-2026") -> DownloadTask:
    return DownloadTask(standard_number=number, source_site="cqis")


def _adapter(session: MagicMock) -> CqisDownloadAdapter:
    return CqisDownloadAdapter(session=session)


def _resp(status: int = 200, *, json_data=None, text: str = "", content: bytes = b"", headers=None):
    resp = MagicMock()
    resp.status_code = status
    if json_data is not None:
        resp.json = MagicMock(return_value=json_data)
    else:
        resp.json = MagicMock(side_effect=ValueError("not json"))
    resp.text = text
    resp.content = content
    resp.headers = headers or {}
    return resp


def _row(
    code: str = "DB50/T 950-2026",
    attachment: str = "/UploadFile/2026/DB50_BZProjectPublic/x/DB50T 950-2026 荣昌卤鹅加工技术规范.pdf",
) -> dict:
    return {
        "Project_FinishCODE": code,
        "BZName": "荣昌卤鹅加工技术规范",
        "ReleaseStatus": "现行",
        "AttachmentUrl": attachment,
    }


# ── 路由：只接管 DB50 族 ────────────────────────────────────────────


def test_site_name_is_download_namespace() -> None:
    """下载出口名与查询站 `cqis` 分属两套命名（避免被查询结果 source_site 误命中）。"""
    assert CqisDownloadAdapter(session=MagicMock()).site_name == "cqis_download"


@pytest.mark.parametrize("number", ["DB50/T 950-2026", "DB50 1-2020", "db50/t 950-2026"])
def test_can_handle_db50_family(number: str) -> None:
    assert _adapter(MagicMock()).can_handle(_task(number)) is True


@pytest.mark.parametrize(
    "number",
    ["GB/T 1-2020", "GB 2894-2025", "AQ/T 9007-2019", "DB11/T 1000-2020", "API 610-2004", "", "not-a-code"],
)
def test_can_handle_rejects_others(number: str) -> None:
    """不抢 GB/openstd 链，也不抢其它省份地方标准（各自站点/无适配器）。"""
    assert _adapter(MagicMock()).can_handle(_task(number)) is False


# ── 下载主流程 ────────────────────────────────────────────────────


def test_download_happy_path_matches_exact_row() -> None:
    """检索返回多行时按标准号精确取目标行（第 2 行），再取附件 PDF。"""
    session = MagicMock()
    other = _row(code="DB50/T 950-2019", attachment="/UploadFile/2020/old.pdf")
    session.post.return_value = _resp(json_data={"rows": [other, _row()]})
    session.get.return_value = _resp(content=PDF_BYTES, headers={"Content-Type": "application/pdf"})

    task = _task()
    content = _adapter(session).download(task)

    assert content == PDF_BYTES
    assert task.error_message == ""
    # 请求的是第 2 行（目标）的附件绝对地址，不是首行
    called_url = session.get.call_args.args[0]
    assert called_url == (
        "http://db.cqis.cn/UploadFile/2026/DB50_BZProjectPublic/x/"
        "DB50T 950-2026 荣昌卤鹅加工技术规范.pdf"
    )


def test_download_encodes_form_with_finish_code() -> None:
    """检索表单必须用 `queryJson.FinishCode`（BZName 匹配的是名称）。"""
    import json

    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.return_value = _resp(content=PDF_BYTES)

    _adapter(session).download(_task())

    data = session.post.call_args.kwargs["data"]
    query = json.loads(data["queryJson"])
    assert query["FinishCode"] == "DB50/T 950-2026"
    assert data["page"] == "1"


def test_download_no_matching_row_is_not_found() -> None:
    """检索有结果但没有目标标准号 → `not_found`（终态，不重试）。"""
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row(code="DB50/T 950-2019")]})

    task = _task()
    assert _adapter(session).download(task) is None
    assert "未匹配" in task.error_message
    assert classify_message(task.error_message) == "not_found"
    session.get.assert_not_called()


def test_download_empty_rows_is_not_found() -> None:
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": []})

    task = _task()
    assert _adapter(session).download(task) is None
    assert classify_message(task.error_message) == "not_found"


def test_download_without_attachment_is_not_found() -> None:
    """行存在但 `AttachmentUrl` 缺失（只有题录）→ 暂无全文，终态。"""
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row(attachment="")]})

    task = _task()
    assert _adapter(session).download(task) is None
    assert "暂无全文" in task.error_message
    assert classify_message(task.error_message) == "not_found"


# ── 失败分类（复用 failures.py 关键词口径）────────────────────────


def test_search_request_exception_is_network() -> None:
    session = MagicMock()
    session.post.side_effect = requests.ConnectionError("connection reset")

    task = _task()
    assert _adapter(session).download(task) is None
    assert classify_message(task.error_message) == "network"


def test_search_http_error_is_retryable_other() -> None:
    session = MagicMock()
    session.post.return_value = _resp(status=503)

    task = _task()
    assert _adapter(session).download(task) is None
    assert "HTTP 503" in task.error_message
    assert classify_message(task.error_message) != "not_found"


def test_search_bad_json_is_reported() -> None:
    session = MagicMock()
    session.post.return_value = _resp(text="<html>维护中</html>")

    task = _task()
    assert _adapter(session).download(task) is None
    assert "解析失败" in task.error_message


def test_attachment_request_exception_is_network() -> None:
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.side_effect = requests.Timeout("timed out")

    task = _task()
    assert _adapter(session).download(task) is None
    assert classify_message(task.error_message) == "network"


def test_attachment_http_error_reported() -> None:
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.return_value = _resp(status=404)

    task = _task()
    assert _adapter(session).download(task) is None
    assert "HTTP 404" in task.error_message


def test_attachment_empty_content_is_not_found() -> None:
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.return_value = _resp(content=b"")

    task = _task()
    assert _adapter(session).download(task) is None
    assert classify_message(task.error_message) == "not_found"


def test_attachment_html_error_page_rejected() -> None:
    """站点错误页/空壳文档必须拒绝（与引擎落盘校验同口径），不能当标准文件入库。"""
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.return_value = _resp(content=b"<html>error</html>")

    task = _task()
    assert _adapter(session).download(task) is None
    assert "非 PDF" in task.error_message


def test_attachment_content_disposition_filename_captured() -> None:
    session = MagicMock()
    session.post.return_value = _resp(json_data={"rows": [_row()]})
    session.get.return_value = _resp(
        content=PDF_BYTES,
        headers={"Content-Disposition": 'attachment; filename="DB50T 950-2026.pdf"'},
    )

    task = _task()
    assert _adapter(session).download(task) == PDF_BYTES
    assert task.extra["filename_from_header"] == "DB50T 950-2026.pdf"
