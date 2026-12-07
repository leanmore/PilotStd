# 模块：项目/下载/适配器/____脚本
from .base import BaseDownloadAdapter
from .cqis_download import CqisDownloadAdapter
from .openstd_download import OpenstdDownloadAdapter

__all__ = ["BaseDownloadAdapter", "CqisDownloadAdapter", "OpenstdDownloadAdapter"]
