"""生成 P4 制度 OCR 质量门用的可复现扫描 PDF（无文本层，合成样例、不含真实制度）。

Windows 字体：SimSun/SimHei；输出 scan_policy_sample.pdf 是 300dpi 两页图像 PDF，
含页眉、页脚、页码、附表/表格与红色公章（干扰项）；生成脚本与样例一起入仓。
"""

from __future__ import annotations

import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
OUT = HERE / "scan_policy_sample.pdf"
FONT = r"C:\Windows\Fonts\simsun.ttc"
FONT_B = r"C:\Windows\Fonts\simhei.ttf"
W, H = 2480, 3508  # A4 @ 300dpi（2x 坐标/字体，图像无文本层）
HEADER = "××公司文件  ×安〔2026〕12号"
FOOTER = "第 {page} 页 共 2 页"
TITLE = "××公司安全生产管理制度"
CLAUSES = [
    ("第一条", "为加强安全生产管理，落实安全生产责任，制定本制度。"),
    ("第二条", "公司应当依法取得生产许可，方可从事生产活动。"),
    ("第三条", "公司应当建立安全生产责任制，明确各岗位责任人员。"),
    ("第四条", "公司应当定期开展安全检查，及时发现并消除事故隐患。"),
    ("第五条", "公司应当如实记录安全检查情况，记录保存期限不少于三年。"),
    ("第六条", "本制度自发布之日起施行。"),
]
TABLE_TITLE = "附表：安全检查记录表"
TABLE_ROWS = [
    ["检查项目", "检查频次", "责任人"],
    ["消防设施", "每月一次", "安全员"],
    ["用电线路", "每季度一次", "电工"],
]
SEAL_LINES = ("安全生产", "管理专用章", "××公司")


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_B if bold else FONT, size)


def _page_one() -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.text((180, 110), HEADER, font=_font(52), fill=(60, 60, 60))
    d.line((180, 190, W - 180, 190), fill=(80, 80, 80), width=3)
    d.text((W // 2 - 580, 260), TITLE, font=_font(100, True), fill="black")
    y = 480
    for no, text in CLAUSES[:4]:
        d.text((190, y), no, font=_font(72, True), fill="black")
        d.text((470, y), text, font=_font(72), fill="black")
        y += 220
    d.text(
        (190, 1520),
        "公司各部门及全体员工应当遵守本制度，并接受安全生产管理部门的监督检查。",
        font=_font(64),
        fill="black",
    )
    d.text((190, 1660), "违反本制度规定的，依照公司有关奖惩规定处理。", font=_font(64), fill="black")
    d.text((W // 2 - 120, H - 180), FOOTER.format(page=1), font=_font(52), fill=(70, 70, 70))
    return img


def _page_two() -> Image.Image:
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.text((180, 110), HEADER.replace("12号", "12号（续）"), font=_font(52), fill=(60, 60, 60))
    d.line((180, 190, W - 180, 190), fill=(80, 80, 80), width=3)
    y = 300
    for no, text in CLAUSES[4:]:
        d.text((190, y), no, font=_font(72, True), fill="black")
        d.text((470, y), text, font=_font(72), fill="black")
        y += 220
    d.text((190, 1000), TABLE_TITLE, font=_font(68, True), fill="black")
    top = 1130
    col_x = [190, 960, 1520, 2260]
    row_h = 144
    for r, row in enumerate(TABLE_ROWS):
        for c, cell in enumerate(row):
            d.rectangle((col_x[c], top + r * row_h, col_x[c + 1], top + (r + 1) * row_h), outline="black", width=4)
            d.text((col_x[c] + 40, top + r * row_h + 35), cell, font=_font(60), fill="black")
    cx, cy, rad = 1800, 2360, 300
    red = (210, 20, 20)
    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=red, width=18)
    d.ellipse((cx - rad + 40, cy - rad + 40, cx + rad - 40, cy + rad - 40), outline=red, width=8)
    d.text((cx - 190, cy - 180), SEAL_LINES[0], font=_font(100, True), fill=red)
    d.text((cx - 190, cy - 50), SEAL_LINES[1], font=_font(100, True), fill=red)
    d.text((cx - 140, cy + 90), SEAL_LINES[2], font=_font(78), fill=red)
    d.text((W // 2 - 120, H - 180), FOOTER.format(page=2), font=_font(52), fill=(70, 70, 70))
    return img


def build_pdf() -> bytes:
    """输出两页图像型 PDF（Pillow 内嵌 JPEG，无文本层）。"""
    imgs = [_page_one().convert("L").convert("RGB"), _page_two().convert("L").convert("RGB")]
    buf = io.BytesIO()
    imgs[0].save(buf, "PDF", resolution=300.0, save_all=True, append_images=imgs[1:])
    return buf.getvalue()


def main() -> None:
    OUT.write_bytes(build_pdf())
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
