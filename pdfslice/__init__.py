"""
PDF RAG 切片服务

基于 Layout 服务 (HTTP API) 的 PDF 解析与 RAG 切片服务

架构:
- Layout 服务 (HTTP): 版面分析 + 阅读顺序 (独立部署)
- OCR: 从 PDF 直接提取文本 (PyMuPDF)
- VLM (API): 公式识别、表格识别、图片描述
"""

from __future__ import annotations

__version__ = "1.0.0"
__author__ = "PDF RAG Team"

from pdfslice.schemas import (
    # 输入输出模型
    ImportRequest,
    ImportResponse,
    ResultResponse,
    DocumentInput,
    DocumentOutput,
    ProcessingConfig,
    # 块模型
    SourceBlock,
    RagUnit,
    BlockType,
    # 任务状态
    TaskStatus,
)
from pdfslice.pipeline import PDFPipeline, BatchProcessor
from pdfslice.adapters import (
    AdapterFactory,
    LayoutServiceAdapter,
    DashScopeVLMAdapter,
    DashScopeLLMAdapter,
    MockLayoutAdapter,
    MockVLMAdapter,
    MockLLMAdapter,
)
from pdfslice.domain import (
    generate_multi_version_text,
    build_section_path,
    merge_cross_page_blocks,
    dynamic_split,
    derive_rag_unit,
)
from pdfslice.utils import (
    Config,
    TokenCounter,
    get_logger,
    setup_logging,
)

__all__ = [
    # 版本
    "__version__",
    "__author__",
    # 核心类
    "PDFPipeline",
    "BatchProcessor",
    "Config",
    "TokenCounter",
    # 输入输出
    "ImportRequest",
    "ImportResponse",
    "ResultResponse",
    "DocumentInput",
    "DocumentOutput",
    "ProcessingConfig",
    # 块模型
    "SourceBlock",
    "RagUnit",
    "BlockType",
    # 任务状态
    "TaskStatus",
    # 适配器
    "AdapterFactory",
    "LayoutServiceAdapter",
    "DashScopeVLMAdapter",
    "DashScopeLLMAdapter",
    # Mock 适配器
    "MockLayoutAdapter",
    "MockVLMAdapter",
    "MockLLMAdapter",
    # 领域函数
    "generate_multi_version_text",
    "build_section_path",
    "merge_cross_page_blocks",
    "dynamic_split",
    "derive_rag_unit",
    # 工具
    "get_logger",
    "setup_logging",
]
