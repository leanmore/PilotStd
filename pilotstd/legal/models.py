"""法规域数据模型（纯数据，不依赖 UI / Web / 数据库驱动）。"""

# 模型约定：
# 一、文档身份只由 source_site 与 source_doc_id 共同决定，不使用标准号唯一键。
# 二、正文哈希与原始文件哈希分开保存：前者判断条款是否变化，后者追溯官方文件。
# 三、content_status 区分待解析、已解析、无法解析与失败，失败不得伪造正文。
# 四、适用地区与适用标签保留为空/空数组，需求明确后再从来源回填。
# 五、条款哈希由规范化正文计算，供版本内去重与引用定位。
# 六、模型不含任何状态写入或网络调用，只做纯数据承载。

from __future__ import annotations

import hashlib
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class LegalDocumentRecord:
    """`legal_document` 一行；身份由 source_site + source_doc_id 决定。"""

    source_site: str
    source_doc_id: str
    title: str
    doc_type: str
    issuing_authority: str
    publish_date: str
    effective_date: str
    validity_status: str
    raw_status_code: str
    source_url: str
    flfg_code_id: str
    doc_no: str = ""
    jurisdiction: str = ""
    applicability_tags_json: str = "[]"
    content_hash: str = ""
    raw_file_sha256: str = ""
    content_status: str = "pending"
    evidence_level: str = "L2"
    meta_json: str = "{}"


@dataclass(frozen=True, slots=True)
class LegalVersionRecord:
    """`legal_version` 一行：来源 `lsyg` 的历史版本条目。"""

    version_key: str
    title: str
    publish_date: str
    source_doc_id: str
    is_current: bool = False
    status: str = ""


@dataclass(frozen=True, slots=True)
class ParsedClause:
    """从官方文档解析出的条款（尚未落库，无主键）。"""

    clause_no: str
    text: str
    ordinal: int

    def text_hash(self) -> str:
        """条款正文的 SHA-256，用于版本内去重与变更检测。"""
        return hashlib.sha256(self.text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class LegalClauseRecord:
    """`legal_clause` 一行（已带稳定哈希）。"""

    clause_no: str
    text: str
    text_hash: str
    ordinal: int
    parent_id: int | None = None
