# 模块：项目/归类/移动器脚本
# 文件移动与规范化：将标准文件归入对应代号目录

import logging
import os
from typing import Optional

from pilotstd.core import status as status_dict

from ..core.file_utils import (
    make_standard_filename,
    safe_move,
    truncate_path,
)
from ..models import ParsedStdInfo
from .dir_builder import DirBuilder
from .industry_lookup import get_folder_name

logger = logging.getLogger(__name__)


class FileMover:
    """将标准文件移动到归类的目录结构中。"""

    def __init__(self, dir_builder: DirBuilder):
        self._dirs = dir_builder
        self._library_root = os.path.abspath(dir_builder.root)  # 库根目录绝对路径，用于路径越界校验

    # ── 路径安全校验 ──

    def _is_safe_path(self, target: str) -> bool:
        """校验目标路径在库根目录内，防止路径遍历越界"""
        return os.path.abspath(target).startswith(os.path.abspath(self._library_root) + os.sep)

    # ── 独立步骤：规范化生成路径 ──

    _EXPIRE_STATUSES = status_dict.ABOLISHED_STATUSES_WITH_EXPIRED

    def normalize_filename(self, parsed: ParsedStdInfo) -> str:
        """仅生成规范文件名和目标路径，不移动文件。返回完整目标路径。"""
        folder = get_folder_name(parsed.logical_code)
        # 废止/过期标准 → 目标路径追加"过期作废"子目录
        if getattr(parsed, "effect_status", "") in self._EXPIRE_STATUSES:
            folder = os.path.join(folder, getattr(self._dirs, "expire_name", "过期作废"))
        # #8 / ARCH-01：final_name 双语义消费端判定。只有带 parsed.ext 结尾的才是
        # 完整文件名；裸名是名称决策，作为 std_name 交给 make_standard_filename。
        # `basename` 限制用户输入不能跳出目标目录。
        final_name = os.path.basename(str(getattr(parsed, "final_name", "") or "").strip())
        source_ext = (parsed.ext or "").strip()
        if final_name and source_ext and final_name.lower().endswith(source_ext.lower()):
            filename = final_name
        else:
            filename = make_standard_filename(
                logical_code=parsed.logical_code,
                number=parsed.number,
                year=parsed.year,
                std_name=final_name or parsed.std_name,
                part=parsed.part,
                ext=source_ext or ".pdf",
                num_suffix=parsed.num_suffix,
                num_prefix=parsed.num_prefix,
                language=parsed.language,
                file_kind=parsed.file_kind,
                raw_number=parsed.raw_number or None,
            )
        return truncate_path(self._dirs.root, folder, filename)

    # ── 独立步骤：仅移动 ──

    def archive(self, src_path: str, dst_path: str, on_exists: str = "skip") -> Optional[str]:
        """仅执行移动操作，不做重命名。成功返回新路径，失败返回 None。"""
        if safe_move(src_path, dst_path, on_exists=on_exists):
            return dst_path
        return None

    # ── 合并步骤（旧接口，保持兼容）──

    def move_to_code_dir(self, src_path: str, parsed: ParsedStdInfo, on_exists: str = "skip") -> Optional[str]:
        """将文件移动到对应代号目录下，按规范生成文件名。成功返回新路径，失败返回 None。"""
        logger.debug(
            "移动: %s → 代号=%s 号=%s 年=%s",
            os.path.basename(src_path),
            parsed.logical_code,
            parsed.raw_number or str(parsed.number),
            parsed.year,
        )
        dst = self.normalize_filename(parsed)
        if not self._is_safe_path(dst):
            logger.error("路径越界被拒绝: %s", dst)
            return None
        return self.archive(src_path, dst, on_exists=on_exists)
