"""归档 PDF B 通道（只读文本索引）配置、算法与快照哈希。

所有阈值显式传入，不提供生产默认值：不同实例/批次可用不同配置，配置快照参与
job_key 与 index_version，避免同一血缘下不同阈值互相覆盖索引。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

# 算法与流水线版本分开：正文/阈值口径变化升算法，作业编排变化升流水线；两者共同进入快照。
B_ALGORITHM = "b-text-v1"
B_PIPELINE_VERSION = "archive-pdf-b-v1"


@dataclass(frozen=True)
class BChannelConfig:
    """B 通道一次索引运行的完整配置；字段变更会改变快照哈希与索引版本。"""

    # 文字层判定阈值；数值由实例按样本/环境显式传入，不在代码里固化生产口径。
    effective_chars_min: int
    coverage_min: float
    header_band_ratio: float
    footer_band_ratio: float
    repeated_line_min_pages: int
    repeated_line_page_ratio: float
    repeated_line_max_chars: int
    # 空白检测与 OCR 参数；决定哪些页需要渲染、OCR 页数/边长上限与最低置信度。
    blank_render_dpi: int
    blank_nonwhite_max: float
    blank_pixel_threshold: int
    ocr_dpi: int
    ocr_max_pages: int
    ocr_max_side: int
    min_ocr_score: float

    def __post_init__(self) -> None:
        """拒绝会产生误判或资源失控的阈值组合。"""
        # 非法阈值会让“所有页都低文字/都高文字”或 OCR 无上限；配置阶段直接拒绝，避免带病运行。
        if self.effective_chars_min < 0:
            # i18n-allow: 内部配置校验
            raise ValueError("effective_chars_min 不能为负")
        if not 0.0 < self.coverage_min <= 1.0:
            # i18n-allow: 内部配置校验
            raise ValueError("coverage_min 必须在 (0, 1] 内")
        # 页眉+页脚带若覆盖整页，正文会被清空而误判为低文字页，故必须留出正文带。
        if not (0.0 <= self.header_band_ratio < 1.0 and 0.0 <= self.footer_band_ratio < 1.0):
            # i18n-allow: 内部配置校验
            raise ValueError("页眉/页脚带比例必须在 [0, 1) 内")
        if self.header_band_ratio + self.footer_band_ratio >= 1.0:
            # i18n-allow: 内部配置校验
            raise ValueError("页眉+页脚带比例必须小于 1")
        if self.repeated_line_min_pages < 1:
            # i18n-allow: 内部配置校验
            raise ValueError("repeated_line_min_pages 至少为 1")
        if not 0.0 < self.repeated_line_page_ratio <= 1.0:
            # i18n-allow: 内部配置校验
            raise ValueError("repeated_line_page_ratio 必须在 (0, 1] 内")
        if self.repeated_line_max_chars < 2:
            # i18n-allow: 内部配置校验
            raise ValueError("repeated_line_max_chars 至少为 2")
        if self.blank_render_dpi <= 0 or self.ocr_dpi <= 0 or self.ocr_max_side <= 0:
            # i18n-allow: 内部配置校验
            raise ValueError("DPI 与 OCR 最大边长必须为正")
        if not 0.0 <= self.blank_nonwhite_max < 1.0:
            # i18n-allow: 内部配置校验
            raise ValueError("blank_nonwhite_max 必须在 [0, 1) 内")
        if not 0 <= self.blank_pixel_threshold <= 255:
            # i18n-allow: 内部配置校验
            raise ValueError("blank_pixel_threshold 必须在 [0, 255] 内")
        if self.ocr_max_pages < 0:
            # i18n-allow: 内部配置校验
            raise ValueError("ocr_max_pages 不能为负")
        if not 0.0 <= self.min_ocr_score <= 1.0:
            # i18n-allow: 内部配置校验
            raise ValueError("min_ocr_score 必须在 [0, 1] 内")

    def snapshot_json(self) -> str:
        """规范化配置快照 JSON（键排序、无多余空白，供哈希与审计）。"""
        # 键排序保证同一配置在不同进程/字典插入顺序下哈希一致，job_key 才具备幂等性。
        payload = {"algorithm": B_ALGORITHM, "pipeline_version": B_PIPELINE_VERSION, **asdict(self)}
        return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def snapshot_hash(self) -> str:
        """配置快照 SHA-256（64 位小写 hex）。"""
        return hashlib.sha256(self.snapshot_json().encode("utf-8")).hexdigest()

    def index_version(self) -> str:
        """索引版本绑定配置哈希前缀，避免不同阈值在同版本号下复用/覆盖旧行。"""
        return f"{B_ALGORITHM}:{self.snapshot_hash()[:16]}"
