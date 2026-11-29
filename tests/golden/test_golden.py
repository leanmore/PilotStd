"""Golden File regression: parse_announcement_detail vs human-annotated expected."""
import re

from pilotstd.announcement.parser import parse_announcement_detail

CRITICAL_FIELDS = ("std_code", "std_name", "publish_date", "implementation_date")


_DASHES = str.maketrans({ "—": "-", "–": "-", "－": "-", "−": "-" })


def _norm_date(value: str) -> str:
    """日期归一：中英文分隔符/前导零差异不改变语义（不同 PDF 抽取库输出形态不同）。"""
    text = value.translate(_DASHES).replace("年", "-").replace("月", "-").replace("日", "")
    parts = [part.strip() for part in text.split("-") if part.strip()]
    if len(parts) == 3 and parts[0].isdigit():
        return f"{int(parts[0]):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
    return " ".join(text.split())


def _normalize(items: list[dict]) -> list[dict]:
    """Sort by std_code + collapse whitespace + normalize line endings.

    PDF 文本抽取在不同平台/库版本下会改变换行与空格；这些差异不改变语义，
    统一折叠后再比较，避免 golden 依赖运行环境。
    """
    for it in items:
        for k, v in it.items():
            if isinstance(v, str):
                if k in ("publish_date", "implementation_date"):
                    it[k] = _norm_date(v)
                elif k == "std_code":
                    # 标准号里的空格不是语义（CI 的 PDF 抽取把 "GSB 02" 抽成 "GSB02"）
                    it[k] = re.sub(r"\s+", "", v.translate(_DASHES).replace("／", "/"))
                elif k == "std_name":
                    # PDF 抽取会把 "WO 3 30" 与 "WO330" 视为不同；名称比较忽略空白
                    it[k] = re.sub(r"\s+", "", v)
                else:
                    it[k] = re.sub(r"\s+", " ", v.replace("\r\n", "\n")).strip()
    return sorted(items, key=lambda x: x.get("std_code", ""))


class TestGoldenAccuracy:
    def test_items_count(self, golden_case):
        result_items, _ = _parse(golden_case)
        expected_count = len(golden_case["expected"]["items"])
        message = (
            f"[{golden_case['stem']}] item count mismatch: "
            f"got={len(result_items)}, expected={expected_count}"
        )
        if len(result_items) != expected_count:
            # 转成 check-run 注解，CI 失败时可直接看到差异（Actions 日志本仓 token 不可读）
            print(f"::error title=golden-count::{message}")
        assert len(result_items) == expected_count, message

    def test_critical_fields_match(self, golden_case):
        result_items, _ = _parse(golden_case)
        got = _normalize(result_items)
        exp = _normalize(golden_case["expected"]["items"])

        mismatches = []
        for i, (g, e) in enumerate(zip(got, exp)):
            for field in CRITICAL_FIELDS:
                gv = g.get(field)
                ev = e.get(field)
                if gv != ev:
                    mismatches.append(
                        f"  item[{i}].{field}: "
                        f"got={gv!r}, expected={ev!r}"
                    )
        if mismatches:
            print(f"::error title=golden-fields::[{golden_case['stem']}] " + " | ".join(mismatches[:6]))
        assert not mismatches, (
            f"[{golden_case['stem']}] critical field mismatch:\n"
            + "\n".join(mismatches)
        )


def _parse(case: dict) -> tuple:
    """Route fixture to parser based on file extension."""
    ext = case["ext"]
    if ext in (".html", ".htm"):
        html = case["raw_bytes"].decode("utf-8", errors="replace")
        return parse_announcement_detail(html=html)
    else:
        return parse_announcement_detail(
            html="<html><body></body></html>",
            attachment_bytes=case["raw_bytes"],
            attachment_filename=case["fixture_path"].name,
        )


class TestGoldenNormalization:
    """锁住 golden 的跨平台归一口径（NEW-47 假红诊断的配套契约）。

    背景：同一份 PDF 在不同平台/不同 `pdfminer` 版本下抽取出的换行、空格、破折号、
    日期分隔符形态不同；这些差异不改变语义，但会让 golden 在 CI 与本地之间抖动。
    `_normalize`/`_norm_date` 是唯一的归一口径，本测试保证它不会在重构中静默失效。
    """

    def test_date_separators_and_padding_are_normalized(self) -> None:
        # 中文年月日、全角/半角破折号、无前导零都应归一到 ISO 形态
        assert _norm_date("2026年1月3日") == "2026-01-03"
        assert _norm_date("2026—01—03") == "2026-01-03"
        assert _norm_date("2026－1－3") == "2026-01-03"
        assert _norm_date("2026–01–03") == "2026-01-03"

    def test_non_date_value_falls_back_to_whitespace_collapse(self) -> None:
        # 非日期文本（如「未标注」）不得被误改，只折叠空白
        assert _norm_date("  未标注  ") == "未标注"

    def test_std_code_ignores_spaces_and_full_width_slash(self) -> None:
        # CI 的 PDF 抽取会把 "GSB 02" 抽成 "GSB02"；空格不是标准号语义
        left = _normalize([{"std_code": "GSB 02-2020"}])
        right = _normalize([{"std_code": "GSB02—2020"}])
        assert left[0]["std_code"] == right[0]["std_code"] == "GSB02-2020"
        assert _normalize([{"std_code": "GB／T 1-2020"}])[0]["std_code"] == "GB/T1-2020"

    def test_std_name_ignores_whitespace(self) -> None:
        left = _normalize([{"std_name": "WO 3 30"}])
        right = _normalize([{"std_name": "WO330"}])
        assert left[0]["std_name"] == right[0]["std_name"]

    def test_free_text_collapses_crlf_and_spaces(self) -> None:
        # Windows 换行 vs Linux 换行只折叠为单空格，不做其它语义改写
        got = _normalize([{"remark": "a\r\n   b\tc"}])[0]["remark"]
        assert got == "a b c"

    def test_items_are_sorted_by_std_code(self) -> None:
        got = _normalize(
            [
                {"std_code": "GB 50016-2014", "std_name": "b"},
                {"std_code": "ASME B16.5-2020", "std_name": "a"},
            ]
        )
        assert [it["std_code"] for it in got] == ["ASMEB16.5-2020", "GB50016-2014"]

    def test_expected_and_actual_are_compared_on_same_caliber(self) -> None:
        # 同一语义、不同平台形态的两组数据归一后必须判等（golden 比较的实际用法）
        actual = [{"std_code": "GSB 02-2020", "std_name": "X Y", "publish_date": "2026年1月3日"}]
        expected = [{"std_code": "GSB02—2020", "std_name": "XY", "publish_date": "2026-01-03"}]
        assert _normalize(actual) == _normalize(expected)

