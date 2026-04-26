"""
PDF RAG 切片服务 - 测试用例

测试核心功能
"""

import os
import sys
import tempfile
from pathlib import Path

import pytest

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from pdfslice.schemas import (
    BlockType,
    ContentType,
    Line,
    MaxTokensConfig,
    ProcessingConfig,
    RagUnit,
    SourceBlock,
    Span,
)
from pdfslice.domain import (
    aggregate_spans,
    build_section_path,
    can_merge_with_previous,
    derive_rag_unit,
    dynamic_split,
    extract_clause_no,
    extract_latex_spans,
    generate_multi_version_text,
    inject_section_context,
    is_visually_continuous,
    merge_blocks,
)
from pdfslice.utils import (
    TokenCounter,
    compute_content_hash,
    compute_dict_hash,
    generate_block_id,
    generate_stable_chunk_id,
    generate_unit_id,
)


# ============================================================================
# Fixtures
# ============================================================================


@pytest.fixture
def token_counter():
    return TokenCounter(tokenizer_type="simple")


@pytest.fixture
def processing_config():
    return ProcessingConfig(
        chunk_strategy="semantic_first",
        max_tokens=MaxTokensConfig(
            title=100,
            text=350,
            table=800,
            fallback=512
        )
    )


@pytest.fixture
def sample_block():
    """创建示例块"""
    return SourceBlock(
        block_id="doc_001_block_text_0001",
        type=BlockType.TEXT,
        bbox=[100, 200, 500, 300],
        index=1,
        page_num=1,
        doc_id="doc_001",
        lines=[
            Line(
                bbox=[100, 200, 500, 220],
                spans=[
                    Span(type=ContentType.TEXT, content="这是一段测试文本"),
                    Span(
                        type=ContentType.INLINE_EQUATION,
                        content="E=mc^2",
                        latex="E=mc^2",
                        is_inline=True
                    ),
                    Span(type=ContentType.TEXT, content="，继续测试。")
                ]
            )
        ],
        source_text="这是一段测试文本 E=mc^2，继续测试。",
        page_span=[1, 1]
    )


# ============================================================================
# Token Counter Tests
# ============================================================================


def test_token_counter_simple(token_counter):
    """测试简单token计数"""
    text = "这是一段中文测试文本"
    count = token_counter.count(text)
    assert count > 0


def test_token_counter_empty(token_counter):
    """测试空文本"""
    count = token_counter.count("")
    assert count == 0


def test_token_counter_truncate(token_counter):
    """测试截断"""
    text = "这是一段很长的测试文本" * 100
    truncated = token_counter.truncate(text, 10)
    assert token_counter.count(truncated) <= 10


# ============================================================================
# Hash Tests
# ============================================================================


def test_content_hash():
    """测试内容哈希"""
    content = "测试内容"
    h = compute_content_hash(content)
    assert h.startswith("sha256:")
    assert len(h) > 10


def test_dict_hash():
    """测试字典哈希"""
    data = {"a": 1, "b": 2}
    h1 = compute_dict_hash(data)
    h2 = compute_dict_hash({"b": 2, "a": 1})  # 顺序不同
    assert h1 == h2  # 应该相同


# ============================================================================
# ID Generation Tests
# ============================================================================


def test_block_id():
    """测试块ID生成"""
    block_id = generate_block_id("doc_001", "text", 1)
    assert "doc_001" in block_id
    assert "block" in block_id


def test_unit_id():
    """测试单元ID生成"""
    unit_id = generate_unit_id("doc_001", "text", 1)
    assert "doc_001" in unit_id
    assert "unit" in unit_id


def test_stable_chunk_id():
    """测试稳定chunk ID"""
    chunk_id = generate_stable_chunk_id(
        "doc_001",
        ["第一章", "1.1 概述"],
        1,
        "sha256:abc123"
    )
    assert "doc_001" in chunk_id


# ============================================================================
# Multi-version Text Tests
# ============================================================================


def test_aggregate_spans_original(sample_block):
    """测试原始文本聚合"""
    text = aggregate_spans(sample_block.lines, "original")
    assert "E=mc^2" in text


def test_aggregate_spans_display(sample_block):
    """测试展示文本聚合"""
    text = aggregate_spans(sample_block.lines, "display")
    assert "$E=mc^2$" in text


def test_aggregate_spans_embedding(sample_block):
    """测试向量化文本聚合"""
    text = aggregate_spans(sample_block.lines, "embedding")
    assert "【公式:E=mc^2】" in text


def test_generate_multi_version_text(sample_block):
    """测试多版本文本生成"""
    texts = generate_multi_version_text(sample_block)
    assert "source_text" in texts
    assert "display_text" in texts
    assert "embedding_text" in texts


def test_extract_latex_spans(sample_block):
    """测试公式span提取"""
    latex_spans = extract_latex_spans(sample_block)
    assert len(latex_spans) == 1
    assert latex_spans[0]["latex"] == "E=mc^2"


# ============================================================================
# Section Path Tests
# ============================================================================


def test_extract_clause_no():
    """测试条款编号提取"""
    block = SourceBlock(
        block_id="test",
        type=BlockType.TEXT,
        source_text="第一条 采购范围"
    )
    clause = extract_clause_no(block)
    assert clause == "第一条"


def test_build_section_path():
    """测试section_path构建"""
    blocks = [
        SourceBlock(
            block_id="doc_001_block_title_0001",
            type=BlockType.TITLE,
            source_text="第一章 概述",
            doc_id="doc_001"
        ),
        SourceBlock(
            block_id="doc_001_block_text_0002",
            type=BlockType.TEXT,
            source_text="这是正文内容",
            doc_id="doc_001"
        ),
    ]

    result = build_section_path(blocks)

    assert result[0].section_path == ["第一章 概述"]
    assert result[1].section_path == ["第一章 概述"]


# ============================================================================
# Merge Tests
# ============================================================================


def test_is_visually_continuous():
    """测试视觉连续性判断"""
    prev_block = SourceBlock(
        block_id="prev",
        type=BlockType.TEXT,
        bbox=[100, 100, 500, 900],  # 底部位置高
        page_num=1
    )

    curr_block = SourceBlock(
        block_id="curr",
        type=BlockType.TEXT,
        bbox=[100, 50, 500, 200],  # 顶部位置低
        page_num=2
    )

    assert is_visually_continuous(prev_block, curr_block, page_height=1000)


def test_can_merge_with_previous():
    """测试是否可合并"""
    prev_block = SourceBlock(
        block_id="prev",
        type=BlockType.TEXT,
        bbox=[100, 100, 500, 900],
        page_num=1,
        section_path=["第一章"],
        doc_id="doc_001"
    )

    curr_block = SourceBlock(
        block_id="curr",
        type=BlockType.TEXT,
        bbox=[100, 50, 500, 200],
        page_num=2,
        section_path=["第一章"],
        doc_id="doc_001"
    )

    result = can_merge_with_previous(curr_block, prev_block, page_height=1000)
    assert result


def test_merge_blocks():
    """测试块合并"""
    target = SourceBlock(
        block_id="target",
        type=BlockType.TEXT,
        source_text="第一段",
        lines=[],
        latex_spans=[],
        page_num=1,
        doc_id="doc_001"
    )

    source = SourceBlock(
        block_id="source",
        type=BlockType.TEXT,
        source_text="第二段",
        lines=[],
        latex_spans=[],
        page_num=2,
        doc_id="doc_001"
    )

    merge_blocks(target, source)

    assert target.is_cross_page
    assert target.page_span == [1, 2]


# ============================================================================
# RAG Unit Tests
# ============================================================================


def test_derive_rag_unit(sample_block, processing_config, token_counter):
    """测试RAG单元派生"""
    unit = derive_rag_unit(sample_block, 0, processing_config, token_counter)

    assert unit.doc_id == sample_block.doc_id
    assert unit.source_block_ids == [sample_block.block_id]
    assert len(unit.bbox_list) == 1
    assert unit.has_formula


def test_inject_section_context():
    """测试上下文注入"""
    unit = RagUnit(
        unit_id="test_unit",
        doc_id="doc_001",
        section_path=["第一章", "1.1 概述"],
        embedding_text="测试内容"
    )

    result = inject_section_context(unit)

    assert "第一章 > 1.1 概述" in result.embedding_text


# ============================================================================
# Dynamic Split Tests
# ============================================================================


def test_dynamic_split_no_split(processing_config, token_counter):
    """测试不需要切分的情况"""
    blocks = [
        SourceBlock(
            block_id="short",
            type=BlockType.TEXT,
            source_text="短文本",
            doc_id="doc_001"
        )
    ]

    result = dynamic_split(blocks, processing_config, token_counter)
    assert len(result) == 1


def test_dynamic_split_title(processing_config, token_counter):
    """测试标题不切分"""
    blocks = [
        SourceBlock(
            block_id="title",
            type=BlockType.TITLE,
            source_text="这是一个很长的标题" * 50,
            doc_id="doc_001"
        )
    ]

    result = dynamic_split(blocks, processing_config, token_counter)
    assert len(result) == 1  # 标题不切分


# ============================================================================
# Integration Tests
# ============================================================================


@pytest.mark.asyncio
async def test_pipeline_mock():
    """测试处理流水线（Mock模式）"""
    from pdfslice.pipeline import PDFPipeline
    from pdfslice.schemas import DocumentInput

    pipeline = PDFPipeline(use_mock=True)

    # 创建测试PDF
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        # 创建一个简单的PDF
        import fitz
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((100, 100), "测试文本内容")
        doc.save(f.name)
        doc.close()

        pdf_path = f.name

    try:
        doc_input = DocumentInput(
            doc_id="test_doc",
            file_path=pdf_path,
            metadata={"title": "测试文档"}
        )

        result = pipeline.process_document(doc_input, ProcessingConfig())

        assert result.doc_id == "test_doc"
        assert result.metadata.page_count == 1

    finally:
        os.unlink(pdf_path)


# ============================================================================
# API Tests
# ============================================================================


def test_api_import():
    """测试导入API"""
    from fastapi.testclient import TestClient
    from pdfslice.api import app

    client = TestClient(app)

    response = client.post(
        "/api/v1/import",
        json={
            "task_id": "test_task",
            "documents": [],
            "config": {
                "chunk_strategy": "semantic_first"
            }
        }
    )

    assert response.status_code == 200
    data = response.json()
    assert data["task_id"] == "test_task"
    assert data["status"] == "accepted"


def test_api_health():
    """测试健康检查"""
    from fastapi.testclient import TestClient
    from pdfslice.api import app

    client = TestClient(app)

    response = client.get("/health")
    assert response.status_code == 200


# ============================================================================
# Run Tests
# ============================================================================


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
