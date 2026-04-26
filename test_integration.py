#!/usr/bin/env python3
"""
测试 Layout 服务集成

验证:
1. LayoutServiceAdapter 能正确初始化
2. Mock 模式能正常工作
3. PDF 处理流程完整
"""

import os
import sys
import tempfile
from pathlib import Path

# 添加项目路径
sys.path.insert(0, str(Path(__file__).parent))

import fitz  # PyMuPDF


def test_layout_adapter():
    """测试 Layout 适配器"""
    print("=" * 60)
    print("测试 Layout 适配器")
    print("=" * 60)

    from pdfslice.adapters import AdapterFactory, LayoutServiceAdapter

    # 1. 测试 HTTP API 适配器初始化
    print("\n1. 测试 LayoutServiceAdapter 初始化...")
    adapter = LayoutServiceAdapter("http://localhost:8001")
    print(f"   服务地址: {adapter.service_url}")
    print(f"   超时: {adapter.timeout}")

    # 2. 测试健康检查 (服务未运行时应返回 False)
    print("\n2. 测试健康检查...")
    healthy = adapter._check_health()
    print(f"   服务健康: {healthy}")

    # 3. 测试 Mock 适配器
    print("\n3. 测试 Mock 适配器...")
    mock_adapter = AdapterFactory.create_layout_adapter(use_mock=True)
    import numpy as np
    test_img = np.zeros((100, 100, 3), dtype=np.uint8)
    result = mock_adapter.predict(test_img)
    print(f"   Mock 预测结果: {result}")

    print("\n✅ Layout 适配器测试通过")


def test_pipeline_mock():
    """测试 Pipeline (Mock 模式)"""
    print("\n" + "=" * 60)
    print("测试 Pipeline (Mock 模式)")
    print("=" * 60)

    from pdfslice.pipeline import PDFPipeline
    from pdfslice.schemas import DocumentInput, ProcessingConfig

    # 创建测试 PDF
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((100, 100), "这是测试文档的标题")
        page.insert_text((100, 200), "这是第一段正文内容，用于测试切片功能。")
        page.insert_text((100, 300), "这是第二段正文内容，包含更多的文本信息。")
        doc.save(f.name)
        doc.close()
        pdf_path = f.name

    try:
        # 初始化 Pipeline (Mock 模式)
        print("\n1. 初始化 Pipeline...")
        pipeline = PDFPipeline(use_mock=True)
        print("   Pipeline 初始化成功")

        # 处理文档
        print("\n2. 处理测试 PDF...")
        doc_input = DocumentInput(
            doc_id="test_doc_001",
            file_path=pdf_path,
            metadata={"title": "测试文档"}
        )

        config = ProcessingConfig(
            chunk_strategy="semantic_first",
            enable_vlm=False,  # Mock 模式不需要 VLM
            enable_llm_summary=False
        )

        result = pipeline.process_document(doc_input, config)

        print(f"\n3. 处理结果:")
        print(f"   文档 ID: {result.doc_id}")
        print(f"   页数: {result.metadata.page_count}")
        print(f"   Source Blocks: {len(result.source_blocks)}")
        print(f"   RAG Units: {len(result.rag_units)}")

        # 打印前几个 RAG Units
        for i, unit in enumerate(result.rag_units[:3]):
            print(f"\n   Unit {i+1}:")
            print(f"     ID: {unit.unit_id}")
            print(f"     类型: {unit.block_types}")
            print(f"     文本预览: {unit.source_text[:80] if unit.source_text else '(空)'}...")

        print("\n✅ Pipeline 测试通过")

    finally:
        os.unlink(pdf_path)


def test_with_real_layout_service():
    """使用真实 Layout 服务测试"""
    print("\n" + "=" * 60)
    print("测试真实 Layout 服务 (test/2207.pdf)")
    print("=" * 60)

    pdf_path = "/home/gjn/project/pdfTrans/test/2207.pdf"

    if not Path(pdf_path).exists():
        print(f"   PDF 文件不存在: {pdf_path}")
        return

    from pdfslice.adapters import LayoutServiceAdapter
    import numpy as np

    # 检查 Layout 服务是否可用
    print("\n1. 检查 Layout 服务...")
    adapter = LayoutServiceAdapter("http://localhost:8001")
    if not adapter._check_health():
        print("   ⚠️ Layout 服务不可用，跳过此测试")
        return

    print(f"   ✓ Layout 服务已就绪: {adapter.service_url}")

    from pdfslice.pipeline import PDFPipeline
    from pdfslice.schemas import DocumentInput, ProcessingConfig

    # 初始化 Pipeline (使用真实服务，非 Mock)
    print("\n2. 初始化 Pipeline (真实 Layout 服务)...")
    pipeline = PDFPipeline(use_mock=False)

    # 处理文档
    print(f"\n3. 处理 PDF: {pdf_path}")
    doc_input = DocumentInput(
        doc_id="real_layout_001",
        file_path=pdf_path,
        metadata={"title": "测试 PDF 2207 - 真实 Layout"}
    )

    config = ProcessingConfig(
        chunk_strategy="semantic_first",
        enable_vlm=True,  # 启用 VLM
        enable_llm_summary=False
    )

    result = pipeline.process_document(doc_input, config)

    print(f"\n4. 处理结果:")
    print(f"   文档 ID: {result.doc_id}")
    print(f"   页数: {result.metadata.page_count}")
    print(f"   Source Blocks: {len(result.source_blocks)}")
    print(f"   RAG Units: {len(result.rag_units)}")
    print(f"   Discarded Blocks: {len(result.discarded_blocks)}")

    # 打印块类型统计
    block_types = {}
    for block in result.source_blocks:
        t = block.type.value
        block_types[t] = block_types.get(t, 0) + 1
    print(f"   块类型分布: {block_types}")

    # 打印前几个 RAG Units
    for i, unit in enumerate(result.rag_units[:3]):
        print(f"\n   Unit {i+1}:")
        print(f"     ID: {unit.unit_id}")
        print(f"     类型: {unit.block_types}")
        text_preview = unit.source_text[:100] if unit.source_text else "(空)"
        print(f"     文本预览: {text_preview}...")

    # 保存结果
    output_dir = Path("/tmp/pdfslice/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / "real_layout_result.json"

    import json
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(), f, ensure_ascii=False, indent=2, default=str)

    print(f"\n   结果已保存: {output_file}")
    print("\n✅ 真实 Layout 服务测试通过")


def test_with_real_pdf():
    """使用真实 PDF 测试 (Mock 模式)"""
    print("\n" + "=" * 60)
    print("测试真实 PDF (test/2207.pdf) - Mock 模式")
    print("=" * 60)

    pdf_path = "/home/gjn/project/pdfTrans/test/2207.pdf"

    if not Path(pdf_path).exists():
        print(f"   PDF 文件不存在: {pdf_path}")
        return

    from pdfslice.pipeline import PDFPipeline
    from pdfslice.schemas import DocumentInput, ProcessingConfig

    # 初始化 Pipeline (Mock 模式)
    print("\n1. 初始化 Pipeline...")
    pipeline = PDFPipeline(use_mock=True)

    # 处理文档
    print(f"\n2. 处理 PDF: {pdf_path}")
    doc_input = DocumentInput(
        doc_id="real_pdf_001",
        file_path=pdf_path,
        metadata={"title": "测试 PDF 2207"}
    )

    config = ProcessingConfig(
        chunk_strategy="semantic_first",
        enable_vlm=False,
        enable_llm_summary=False
    )

    result = pipeline.process_document(doc_input, config)

    print(f"\n3. 处理结果:")
    print(f"   文档 ID: {result.doc_id}")
    print(f"   页数: {result.metadata.page_count}")
    print(f"   Source Blocks: {len(result.source_blocks)}")
    print(f"   RAG Units: {len(result.rag_units)}")
    print(f"   Discarded Blocks: {len(result.discarded_blocks)}")

    # 保存结果
    output_dir = Path("/tmp/pdfslice/output")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_file = output_dir / "test_result.json"

    import json
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(result.model_dump(), f, ensure_ascii=False, indent=2, default=str)

    print(f"\n   结果已保存: {output_file}")
    print("\n✅ 真实 PDF 测试通过")


def main():
    print("""
╔═══════════════════════════════════════════════════════════╗
║           PDF RAG 切片服务 - 集成测试                       ║
╚═══════════════════════════════════════════════════════════╝
""")

    try:
        test_layout_adapter()
        test_pipeline_mock()
        test_with_real_layout_service()  # 新增：使用真实 Layout 服务
        test_with_real_pdf()  # Mock 模式

        print("\n" + "=" * 60)
        print("🎉 所有测试通过!")
        print("=" * 60)

    except Exception as e:
        import traceback
        print(f"\n❌ 测试失败: {e}")
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
