"""
PDF RAG 切片服务 - 数据契约定义

根据 docs/spec.md 定义所有输入输出模型
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, field_validator


# ============================================================================
# 枚举类型
# ============================================================================


class BlockType(str, Enum):
    """块类型枚举"""

    TEXT = "text"
    TITLE = "title"
    INTERLINE_EQUATION = "interline_equation"
    IMAGE = "image"
    TABLE = "table"
    CHART = "chart"
    CODE = "code"
    ABSTRACT = "abstract"
    DOC_TITLE = "doc_title"
    PARAGRAPH_TITLE = "paragraph_title"
    REF_TEXT = "ref_text"
    SEAL = "seal"


class ContentType(str, Enum):
    """Span内容类型"""

    TEXT = "text"
    IMAGE = "image"
    TABLE = "table"
    CHART = "chart"
    INTERLINE_EQUATION = "interline_equation"
    INLINE_EQUATION = "inline_equation"
    HYPERLINK = "hyperlink"
    SEAL = "seal"


class ChunkStrategy(str, Enum):
    """切片策略"""

    SEMANTIC_FIRST = "semantic_first"
    FIXED_LENGTH = "fixed_length"
    HYBRID = "hybrid"


class OutputFormat(str, Enum):
    """输出格式"""

    FULL = "full"
    RAG_UNITS_ONLY = "rag_units_only"


class TaskStatus(str, Enum):
    """任务状态"""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class DiscardReason(str, Enum):
    """丢弃原因"""

    PAGE_HEADER = "page_header"
    PAGE_FOOTER = "page_footer"
    PAGE_NUMBER = "page_number"
    ASIDE_TEXT = "aside_text"


# ============================================================================
# Span 和 Line 结构
# ============================================================================


class Span(BaseModel):
    """文本Span"""

    type: ContentType = ContentType.TEXT
    content: str = ""
    bbox: list[float] = Field(default_factory=list)
    score: float = 1.0
    latex: Optional[str] = None  # 公式类型时使用
    is_inline: Optional[bool] = None  # 公式是否为行内


class Line(BaseModel):
    """文本行"""

    bbox: list[float] = Field(default_factory=list)
    spans: list[Span] = Field(default_factory=list)


# ============================================================================
# Source Block 子结构
# ============================================================================


class TableBodyBlock(BaseModel):
    """表格主体"""

    type: str = "table_body"
    bbox: list[float] = Field(default_factory=list)
    html: Optional[str] = None
    markdown: Optional[str] = None
    index: int = 0


class TableCaptionBlock(BaseModel):
    """表格标题"""

    type: str = "table_caption"
    bbox: list[float] = Field(default_factory=list)
    lines: list[Line] = Field(default_factory=list)
    source_text: str = ""
    index: int = 0


class TableFootnoteBlock(BaseModel):
    """表格脚注"""

    type: str = "table_footnote"
    bbox: list[float] = Field(default_factory=list)
    lines: list[Line] = Field(default_factory=list)
    source_text: str = ""
    index: int = 0


class ImageBodyBlock(BaseModel):
    """图片主体"""

    type: str = "image_body"
    bbox: list[float] = Field(default_factory=list)
    image_path: Optional[str] = None
    index: int = 0


class ImageCaptionBlock(BaseModel):
    """图片标题"""

    type: str = "image_caption"
    bbox: list[float] = Field(default_factory=list)
    lines: list[Line] = Field(default_factory=list)
    source_text: str = ""
    index: int = 0


# ============================================================================
# Source Block (结构层)
# ============================================================================


class SourceBlock(BaseModel):
    """结构层块 - 保留MinerU原始语义结构"""

    block_id: str
    type: BlockType
    doc_id: str = ""  # 所属文档ID
    bbox: list[float] = Field(default_factory=list)
    index: int = 0
    score: float = 1.0
    page_num: int = 1

    # 层级信息
    section_path: list[str] = Field(default_factory=list)
    section_titles: list[str] = Field(default_factory=list)
    clause_no: Optional[str] = None
    level: int = 0
    parent_block_id: Optional[str] = None

    # 文本内容
    lines: list[Line] = Field(default_factory=list)

    # 细粒度定位
    latex_spans: list[dict[str, Any]] = Field(default_factory=list)

    # 内容快照
    source_text: str = ""
    span_types: list[str] = Field(default_factory=list)

    # 跨页标记
    is_cross_page: bool = False
    cross_page_group_id: Optional[str] = None
    page_span: list[int] = Field(default_factory=lambda: [1, 1])


class TextSourceBlock(SourceBlock):
    """文本块"""

    type: BlockType = BlockType.TEXT


class TitleSourceBlock(SourceBlock):
    """标题块"""

    type: BlockType = BlockType.TITLE
    level: int = 1


class TableSourceBlock(SourceBlock):
    """表格块"""

    type: BlockType = BlockType.TABLE

    # 子块关系
    blocks: list[dict[str, Any]] = Field(default_factory=list)

    # 附属信息聚合
    table_caption_text: str = ""
    table_footnote_text: str = ""
    table_body_markdown: str = ""
    table_body_html: str = ""

    # LLM生成
    table_summary_text: Optional[str] = None
    table_keywords: list[str] = Field(default_factory=list)


class ImageSourceBlock(SourceBlock):
    """图片块"""

    type: BlockType = BlockType.IMAGE

    # 子块关系
    blocks: list[dict[str, Any]] = Field(default_factory=list)

    # 附属信息
    image_caption_text: str = ""
    image_body_path: Optional[str] = None

    # VLM生成
    image_description_text: Optional[str] = None

    # 关联上下文
    nearby_block_ids: list[str] = Field(default_factory=list)
    nearby_text: str = ""


class FormulaSourceBlock(SourceBlock):
    """公式块"""

    type: BlockType = BlockType.INTERLINE_EQUATION

    latex: str = ""
    formula_number: Optional[str] = None

    # LLM生成
    formula_description_text: Optional[str] = None


# ============================================================================
# RAG Unit (检索单元层)
# ============================================================================


class BboxInfo(BaseModel):
    """边界框信息"""

    page_num: int
    bbox: list[float]


class LatexSpanInfo(BaseModel):
    """公式Span信息"""

    page_num: int
    bbox: list[float]
    latex: str


class RagUnit(BaseModel):
    """检索单元 - 面向向量检索"""

    unit_id: str
    doc_id: str

    # 来源追溯
    source_block_ids: list[str] = Field(default_factory=list)
    page_span: list[int] = Field(default_factory=lambda: [1, 1])

    # 层级信息
    section_path: list[str] = Field(default_factory=list)
    section_path_text: str = ""
    clause_no: Optional[str] = None

    # 块类型标记
    block_types: list[str] = Field(default_factory=list)
    has_table: bool = False
    has_formula: bool = False
    has_image: bool = False

    # 多版本文本
    source_text: str = ""
    display_text: str = ""
    embedding_text: str = ""

    # LLM增强
    summary_text: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)

    # 定位信息
    bbox_list: list[BboxInfo] = Field(default_factory=list)
    latex_spans: list[LatexSpanInfo] = Field(default_factory=list)

    # 关系
    parent_unit_id: Optional[str] = None
    prev_id: Optional[str] = None
    next_id: Optional[str] = None

    # 检索权重
    retrieval_weight: float = 1.0

    # 元数据
    token_count: int = 0
    char_count: int = 0
    created_from: str = "original"  # merge / split / original
    split_reason: Optional[str] = None


class TableRagUnit(RagUnit):
    """表格检索单元"""

    has_table: bool = True

    table_body_markdown: str = ""
    table_caption_text: str = ""
    table_footnote_text: str = ""


class ImageRagUnit(RagUnit):
    """图片检索单元"""

    has_image: bool = True

    image_caption_text: str = ""
    image_description_text: Optional[str] = None
    nearby_text: str = ""
    image_path: Optional[str] = None


# ============================================================================
# Discarded Block
# ============================================================================


class DiscardedBlock(BaseModel):
    """丢弃块"""

    block_id: str
    type: str
    page_num: int
    bbox: list[float] = Field(default_factory=list)
    content: str = ""
    discard_reason: DiscardReason


# ============================================================================
# 文档输出
# ============================================================================


class DocumentMetadata(BaseModel):
    """文档元数据"""

    title: Optional[str] = None
    page_count: int = 0
    processed_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    file_hash: Optional[str] = None
    page_hashes: list[str] = Field(default_factory=list)


class DocumentOutput(BaseModel):
    """文档处理输出"""

    doc_id: str
    metadata: DocumentMetadata = Field(default_factory=DocumentMetadata)

    # 结构层
    source_blocks: list[SourceBlock] = Field(default_factory=list)

    # 检索单元层
    rag_units: list[RagUnit] = Field(default_factory=list)

    # 丢弃块
    discarded_blocks: list[DiscardedBlock] = Field(default_factory=list)

    # 特殊对象索引
    tables: list[dict[str, Any]] = Field(default_factory=list)
    images: list[dict[str, Any]] = Field(default_factory=list)
    formulas: list[dict[str, Any]] = Field(default_factory=list)


# ============================================================================
# API 输入输出
# ============================================================================


class MaxTokensConfig(BaseModel):
    """Token上限配置"""

    title: int = 100
    text: int = 350
    table: int = 800
    fallback: int = 512


class ProcessingConfig(BaseModel):
    """处理配置"""

    chunk_strategy: ChunkStrategy = ChunkStrategy.SEMANTIC_FIRST
    max_tokens: MaxTokensConfig = Field(default_factory=MaxTokensConfig)
    enable_vlm: bool = True
    enable_llm_summary: bool = True
    output_format: OutputFormat = OutputFormat.FULL


class DocumentInput(BaseModel):
    """文档输入"""

    doc_id: str
    file_path: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class ImportRequest(BaseModel):
    """导入请求"""

    task_id: str
    documents: list[DocumentInput]
    config: ProcessingConfig = Field(default_factory=ProcessingConfig)


class ImportResponse(BaseModel):
    """导入响应"""

    task_id: str
    status: str = "accepted"


class ResultResponse(BaseModel):
    """结果响应"""

    task_id: str
    status: TaskStatus
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None


# ============================================================================
# 内部处理模型
# ============================================================================


class PageLayout(BaseModel):
    """页面Layout结果"""

    page_idx: int
    page_size: tuple[float, float] = (0.0, 0.0)
    layout_items: list[dict[str, Any]] = Field(default_factory=list)


class ProcessingContext(BaseModel):
    """处理上下文"""

    task_id: str
    doc_id: str
    config: ProcessingConfig
    current_page: int = 0
    title_stack: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
