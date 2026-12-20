"""flk HTTP 客户端离线测试（httpx.MockTransport）。"""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest

from tests.unit.legal.helpers import DOC_BBBS, sample_detail, sample_docx, sample_list_row


def _client(handler, events=None, **kwargs):
    from pilotstd.legal.flk_client import FlkClient

    return FlkClient(
        http=httpx.Client(transport=httpx.MockTransport(handler)),
        qps=0,
        on_response=(events.append if events is not None else None),
        **kwargs,
    )


def test_list_detail_and_download_roundtrip_and_events() -> None:
    docx = sample_docx()
    seen: dict[str, object] = {}
    events = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/law-search/search/list":
            seen["list_body"] = json.loads(request.content)
            return httpx.Response(200, json={"code": 200, "total": 31869, "rows": [sample_list_row()]})
        if request.url.path == "/law-search/search/flfgDetails":
            assert request.url.params["bbbs"] == DOC_BBBS
            return httpx.Response(200, json={"code": 200, "data": sample_detail()})
        if request.url.path == "/law-search/download/pc":
            return httpx.Response(
                200,
                json={"code": 200, "data": {"url": "https://files.example.test/prod/test/test.docx?sig=1"}},
            )
        if request.url.host == "files.example.test":
            seen["file_path"] = request.url.path
            return httpx.Response(200, content=docx)
        raise AssertionError(f"unexpected {request.url}")

    client = _client(handler, events)
    page = client.list_page(1, 5, search_content="安全", search_type=1)
    assert page.total == 31869
    assert page.rows[0]["bbbs"] == DOC_BBBS
    body = seen["list_body"]
    assert body["pageNum"] == 1 and body["pageSize"] == 5
    assert body["searchContent"] == "安全" and body["searchType"] == 1
    for key in ("sxrq", "gbrq", "sxx", "gbrqYear", "flfgCodeId", "zdjgCodeId"):
        assert body[key] == []

    got = client.detail(DOC_BBBS)
    assert got.data["title"] == "中华人民共和国安全生产法"

    download = client.download_document(DOC_BBBS, "docx", expected_object_path="prod/test/test.docx")
    assert download.content == docx
    assert download.sha256 == hashlib.sha256(docx).hexdigest()
    assert download.object_path == "prod/test/test.docx"
    assert seen["file_path"] == "/prod/test/test.docx"
    assert [e.fetch_mode for e in events] == [
        "list",
        "detail",
        "download_link:docx",
        "download_file:docx",
    ]
    assert all(len(e.response_sha256) == 64 for e in events)
    assert events[-1].request_url == "https://files.example.test/prod/test/test.docx"
    assert events[-1].request_params_json == "{}"
    assert all("sig=" not in e.request_url for e in events)


def test_redirect_is_rate_limited_and_recorded() -> None:
    from pilotstd.legal.flk_client import FlkRateLimited

    events = []
    client = _client(lambda request: httpx.Response(307, headers={"Location": "/slow"}), events)
    with pytest.raises(FlkRateLimited):
        client.list_page()
    assert len(events) == 1
    assert events[0].http_status == 307


def test_empty_and_non_json_are_transient() -> None:
    from pilotstd.legal.flk_client import FlkTransientError

    for response in (httpx.Response(200, content=b""), httpx.Response(200, content=b"<html>slow</html>")):
        client = _client(lambda request, response=response: response)
        with pytest.raises(FlkTransientError):
            client.list_page()


def test_protocol_business_error_is_not_transient() -> None:
    from pilotstd.legal.flk_client import FlkProtocolError

    client = _client(lambda request: httpx.Response(200, json={"code": 500, "msg": "err"}))
    with pytest.raises(FlkProtocolError):
        client.list_page()


def test_download_rejects_object_path_mismatch_before_file_get() -> None:
    from pilotstd.legal.flk_client import FlkProtocolError

    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if request.url.path == "/law-search/download/pc":
            return httpx.Response(
                200, json={"code": 200, "data": {"url": "https://files.example.test/prod/test/other.docx"}}
            )
        return httpx.Response(200, content=b"should not be fetched")

    client = _client(handler)
    with pytest.raises(FlkProtocolError):
        client.download_document(DOC_BBBS, "docx", expected_object_path="prod/test/test.docx")
    assert calls["n"] == 1


def test_bad_page_args_raise_value_error() -> None:
    client = _client(lambda request: httpx.Response(200, json={"total": 0, "rows": []}))
    with pytest.raises(ValueError):
        client.list_page(0)
    with pytest.raises(ValueError):
        client.list_page(1, 201)


def test_before_request_hook_can_block_dispatch() -> None:
    def block() -> None:
        raise RuntimeError("blocked")

    client = _client(lambda request: httpx.Response(200, json={"total": 0, "rows": []}), before_request=block)
    with pytest.raises(RuntimeError, match="blocked"):
        client.list_page()
