"""
PDF RAG 切片服务 - 处理流水线

架构:
- LayoutV2: 版面分析 + 阅读顺序
- OCR: 从 PDF 直接提取 (PyMuPDF)
- VLM (API): 公式、表格、图片统一处理
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

import numpy as np
from PIL import Image

import fitz  # PyMuPDF

from pdfslice.adapters import (
    AdapterFactory,
    LayoutDetector,
    LLMClient,
    VLMClient,
)
from pdfslice.domain import (
    build_section_path,
    build_relationships,
    create_discarded_block,
    derive_rag_unit,
    derive_table_rag_unit,
    derive_image_rag_unit,
    dynamic_split,
    filter_discarded_blocks,
    inject_section_context,
    merge_cross_page_blocks,
)
from pdfslice.schemas import (
    BlockType,
    ContentType,
    DocumentInput,
    DocumentMetadata,
    DocumentOutput,
    Line,
    ProcessingConfig,
    RagUnit,
    SourceBlock,
    Span,
    TableSourceBlock,
    ImageSourceBlock,
    FormulaSourceBlock,
)
from pdfslice.utils import (
    Config,
    TokenCounter,
    Timer,
    compute_file_hash,
    ensure_dir,
    generate_block_id,
    generate_doc_id,
    get_logger,
)

logger = get_logger(__name__)


# ============================================================================
# PDF 处理流水线
# ============================================================================


class PDFPipeline:
    """PDF处理流水线

    处理顺序:
    1. 加载 PDF → 提取文本 + 渲染图像
    2. Layout 检测 → 版面分析 + 阅读顺序
    3. 生成 source_blocks → 结构化块
    4. 跨页合并 → 连续内容
    5. VLM 处理 → 公式/表格/图片识别
    6. 生成 rag_units → 切片
    """

    def __init__(
        self,
        config: Optional[Config] = None,
        use_mock: bool = False
    ):
        self.config = config or Config()
        self.use_mock = use_mock

        # 初始化适配器
        self._init_adapters()

        # Token计数器
        self.token_counter = TokenCounter(
            tokenizer_type=self.config.TOKENIZER_TYPE,
            model=self.config.TOKENIZER_MODEL
        )

        # 存储目录
        self.output_dir = ensure_dir(self.config.OUTPUT_DIR)
        self.temp_dir = ensure_dir(self.config.TEMP_DIR)

    def _init_adapters(self):
        """初始化模型适配器"""
        model_dir = self.config.MINERU_MODEL_DIR
        device = self.config.DEVICE
        layout_service_url = self.config.LAYOUT_SERVICE_URL

        # Layout 检测器 (HTTP API 调用 layout 服务)
        self.layout_adapter: LayoutDetector = AdapterFactory.create_layout_adapter(
            model_dir, device, self.use_mock, layout_service_url
        )

        # VLM 客户端 (DashScope) - 统一处理公式、表格、图片
        self.vlm_adapter: VLMClient = AdapterFactory.create_vlm_adapter(
            self.config.DASHSCOPE_API_KEY,
            self.config.VLM_MODEL,
            self.use_mock
        )

        # LLM 客户端 (DashScope) - 文本增强
        self.llm_adapter: LLMClient = AdapterFactory.create_llm_adapter(
            self.config.DASHSCOPE_API_KEY,
            self.config.LLM_MODEL,
            self.use_mock
        )

    def process_document(
        self,
        doc_input: DocumentInput,
        processing_config: ProcessingConfig
    ) -> DocumentOutput:
        """处理单个文档"""
        doc_id = doc_input.doc_id
        file_path = doc_input.file_path

        logger.info(f"开始处理文档: {doc_id}", file_path=file_path)

        with Timer("文档处理", logger):
            # Step 1: 加载PDF
            pdf_doc, page_images, page_hashes, page_texts = self._load_pdf(file_path)

            # Step 2: Layout检测
            page_layouts = self._detect_layout(page_images)

            # Step 3: 按页生成source_blocks
            page_blocks = []
            discarded_blocks = []
            page_heights = []

            for page_idx, (page_img, layout, page_text) in enumerate(zip(page_images, page_layouts, page_texts)):
                page_num = page_idx + 1
                page_heights.append(page_img.shape[0])

                # 过滤丢弃块
                kept_items, discarded_items = filter_discarded_blocks(layout.layout_items)

                # 创建丢弃块记录
                for item in discarded_items:
                    discarded_blocks.append(
                        create_discarded_block(doc_id, item, page_num, len(discarded_blocks))
                    )

                # 生成source_blocks (传入PDF提取的文本)
                blocks = self._generate_source_blocks(
                    doc_id, page_img, kept_items, page_num, processing_config, page_text
                )
                page_blocks.append(blocks)

            # Step 4: 恢复阅读顺序 + 标题层级
            all_blocks = []
            for blocks in page_blocks:
                all_blocks.extend(blocks)

            all_blocks = build_section_path(all_blocks)

            # Step 5: 跨页合并
            merged_blocks = merge_cross_page_blocks(page_blocks, page_heights)

            # Step 6: VLM处理特殊对象
            all_blocks = self._process_special_objects(
                merged_blocks, page_images, processing_config
            )

            # Step 7: 生成rag_units
            rag_units = self._generate_rag_units(all_blocks, processing_config)

            # Step 8: 动态切分
            split_blocks = dynamic_split(all_blocks, processing_config, self.token_counter)

            # 如果有切分，重新生成rag_units
            if len(split_blocks) > len(all_blocks):
                rag_units = self._generate_rag_units(split_blocks, processing_config)

            # Step 9: 注入上下文 + 建立关系
            rag_units = [inject_section_context(u) for u in rag_units]
            rag_units = build_relationships(rag_units)

            # 构建输出
            output = DocumentOutput(
                doc_id=doc_id,
                metadata=DocumentMetadata(
                    title=doc_input.metadata.get("title"),
                    page_count=len(page_images),
                    file_hash=compute_file_hash(file_path),
                    page_hashes=page_hashes
                ),
                source_blocks=all_blocks,
                rag_units=rag_units,
                discarded_blocks=discarded_blocks
            )

            logger.info(f"文档处理完成: {doc_id}",
                       source_blocks=len(all_blocks),
                       rag_units=len(rag_units))

            return output

    def _load_pdf(
        self,
        file_path: str
    ) -> tuple[Any, list[np.ndarray], list[str], list[dict]]:
        """加载PDF文件

        Returns:
            (pdf_doc, page_images, page_hashes, page_texts)
            - page_texts: 每页的文本块信息，用于后续填充source_block
        """
        logger.info(f"加载PDF: {file_path}")

        pdf_doc = fitz.open(file_path)
        page_images = []
        page_hashes = []
        page_texts = []

        for page_idx in range(pdf_doc.page_count):
            page = pdf_doc[page_idx]

            # 渲染为图像 (用于 Layout 检测)
            mat = fitz.Matrix(2.0, 2.0)  # 2x缩放
            pix = page.get_pixmap(matrix=mat)

            img = np.frombuffer(pix.samples, dtype=np.uint8)
            img = img.reshape(pix.height, pix.width, pix.n)
            page_images.append(img)

            # 计算页面哈希
            h = hash(img.tobytes())
            page_hashes.append(f"page_{page_idx}:{h}")

            # 提取文本块 (用于填充 content)
            try:
                text_dict = page.get_text("dict")
                blocks = text_dict.get("blocks", [])
            except Exception:
                # 降级处理
                blocks = []
            page_texts.append({
                "width": page.rect.width,
                "height": page.rect.height,
                "blocks": blocks
            })

        return pdf_doc, page_images, page_hashes, page_texts

    def _detect_layout(
        self,
        page_images: list[np.ndarray]
    ) -> list[Any]:
        """Layout检测"""
        logger.info("开始Layout检测", pages=len(page_images))

        with Timer("Layout检测", logger):
            layouts = []

            for page_idx, page_img in enumerate(page_images):
                layout_items = self.layout_adapter.predict(page_img)

                # 按index排序
                layout_items.sort(key=lambda x: x.get("index", 0))

                from pdfslice.schemas import PageLayout
                layouts.append(PageLayout(
                    page_idx=page_idx,
                    page_size=(page_img.shape[1], page_img.shape[0]),
                    layout_items=layout_items
                ))

        return layouts

    def _extract_text_from_bbox(
        self,
        page_text: dict,
        bbox: list,
        scale: float = 2.0
    ) -> str:
        """从PDF提取的文本中，按bbox范围提取文字

        Args:
            page_text: PDF页面的文本字典
            bbox: [x0, y0, x1, y1] 坐标 (图像坐标系)
            scale: 图像相对PDF的缩放比例
        """
        if not bbox or len(bbox) != 4:
            return ""

        # 图像坐标转PDF坐标
        x0, y0, x1, y1 = [v / scale for v in bbox]

        # 收集所有文本 span 及其位置
        text_spans = []

        def extract_from_block(block):
            """递归提取块中的文本"""
            # 跳过图片块 (type=1)
            if block.get("type") == 1:
                return

            # 如果有 lines，提取行文本
            for line in block.get("lines", []):
                line_bbox = line.get("bbox", [])
                line_text = ""

                for span in line.get("spans", []):
                    span_text = span.get("text", "")
                    span_bbox = span.get("bbox", line_bbox)

                    if span_text.strip() and span_bbox:
                        # 检查 span 是否在目标 bbox 范围内（允许部分重叠）
                        sx0, sy0, sx1, sy1 = span_bbox
                        # 使用更宽松的重叠判断：只要中心点在范围内，或有一定重叠
                        center_x = (sx0 + sx1) / 2
                        center_y = (sy0 + sy1) / 2

                        # 检查是否有重叠
                        overlap_x = max(0, min(sx1, x1) - max(sx0, x0))
                        overlap_y = max(0, min(sy1, y1) - max(sy0, y0))
                        span_area = (sx1 - sx0) * (sy1 - sy0) if (sx1 - sx0) > 0 and (sy1 - sy0) > 0 else 1
                        overlap_area = overlap_x * overlap_y
                        overlap_ratio = overlap_area / span_area if span_area > 0 else 0

                        # 如果重叠超过 30%，或者中心点在范围内
                        if overlap_ratio > 0.3 or (x0 <= center_x <= x1 and y0 <= center_y <= y1):
                            line_text += span_text

                if line_text.strip():
                    # 使用 span bbox 或 line bbox 作为位置
                    pos_y = line_bbox[1] if line_bbox else 0
                    text_spans.append((pos_y, line_text.strip()))

            # 处理子块（如表格中的单元格）
            for sub_block in block.get("blocks", []):
                extract_from_block(sub_block)

        # 从所有块中提取
        for block in page_text.get("blocks", []):
            extract_from_block(block)

        # 按 Y 坐标排序（从上到下）
        text_spans.sort(key=lambda x: x[0])

        return "\n".join([t[1] for t in text_spans])

    def _generate_source_blocks(
        self,
        doc_id: str,
        page_img: np.ndarray,
        layout_items: list[dict],
        page_num: int,
        config: ProcessingConfig,
        page_text: dict
    ) -> list[SourceBlock]:
        """生成source_blocks"""
        blocks = []
        block_index = 0

        for item in layout_items:
            label = item.get("label", "")
            bbox = item.get("bbox", [])
            index = item.get("index", 0)
            score = item.get("score", 1.0)

            # 跳过非内容类型
            if label in {"header", "footer", "number", "header_image", "footer_image"}:
                continue

            # 映射label到BlockType
            block_type = self._map_label_to_block_type(label)

            # 创建SourceBlock
            block_id = generate_block_id(doc_id, block_type.value, index)

            # 从PDF提取文本 (不需要OCR)
            content_text = self._extract_text_from_bbox(page_text, bbox)

            block = SourceBlock(
                block_id=block_id,
                type=block_type,
                bbox=bbox,
                index=index,
                score=score,
                page_num=page_num,
                source_text=content_text,
                page_span=[page_num, page_num],
                doc_id=doc_id
            )

            # 处理特殊类型
            if label == "inline_formula":
                block = self._process_inline_formula(block, item, page_img, config)

            elif label == "display_formula":
                block = self._process_display_formula(block, item, page_img, config)

            elif label == "table":
                block = self._process_table(block, item, page_img, config)

            elif label == "image":
                block = self._process_image(block, item, page_img, config)

            elif label == "chart":
                block = self._process_chart(block, item, page_img, config)

            blocks.append(block)
            block_index += 1

        return blocks

    def _map_label_to_block_type(self, label: str) -> BlockType:
        """映射Layout label到BlockType"""
        mapping = {
            "text": BlockType.TEXT,
            "title": BlockType.TITLE,
            "doc_title": BlockType.DOC_TITLE,
            "paragraph_title": BlockType.TITLE,
            "display_formula": BlockType.INTERLINE_EQUATION,
            "inline_formula": BlockType.TEXT,
            "table": BlockType.TABLE,
            "image": BlockType.IMAGE,
            "chart": BlockType.CHART,
            "code": BlockType.CODE,
            "abstract": BlockType.ABSTRACT,
        }
        return mapping.get(label, BlockType.TEXT)

    def _process_inline_formula(
        self,
        block: SourceBlock,
        item: dict,
        page_img: np.ndarray,
        config: ProcessingConfig = None
    ) -> SourceBlock:
        """处理行内公式 - 使用VLM识别"""
        bbox = item.get("bbox", [])
        latex = ""

        # 检查是否启用 VLM
        enable_vlm = config.enable_vlm if config else True

        # 裁剪公式区域
        if bbox and len(bbox) == 4:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            if 0 <= y0 < y1 <= page_img.shape[0] and 0 <= x0 < x1 <= page_img.shape[1]:
                crop = page_img[y0:y1, x0:x1]
                if crop.size > 0 and enable_vlm:
                    # VLM识别公式
                    try:
                        result = self.vlm_adapter.recognize_formula(crop)
                        latex = result.get("latex", "")
                    except Exception as e:
                        logger.warning(f"公式识别失败: {e}")

        span = Span(
            type=ContentType.INLINE_EQUATION,
            content=latex or block.source_text,
            bbox=bbox,
            latex=latex,
            is_inline=True
        )

        line = Line(bbox=bbox, spans=[span])
        block.lines = [line]
        block.source_text = f"${latex}$" if latex else block.source_text
        block.latex_spans = [{
            "bbox": bbox,
            "latex": latex,
            "is_inline": True
        }]

        return block

    def _process_display_formula(
        self,
        block: SourceBlock,
        item: dict,
        page_img: np.ndarray,
        config: ProcessingConfig = None
    ) -> FormulaSourceBlock:
        """处理独立公式 - 使用VLM识别"""
        bbox = item.get("bbox", [])
        latex = ""
        description = ""

        # 检查是否启用 VLM
        enable_vlm = config.enable_vlm if config else True

        # 裁剪公式区域
        if bbox and len(bbox) == 4:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            if 0 <= y0 < y1 <= page_img.shape[0] and 0 <= x0 < x1 <= page_img.shape[1]:
                crop = page_img[y0:y1, x0:x1]
                if crop.size > 0 and enable_vlm:
                    # VLM识别公式
                    try:
                        result = self.vlm_adapter.recognize_formula(crop)
                        latex = result.get("latex", "")
                        description = result.get("description", "")
                    except Exception as e:
                        logger.warning(f"公式识别失败: {e}")

        formula_block = FormulaSourceBlock(
            block_id=block.block_id,
            type=BlockType.INTERLINE_EQUATION,
            bbox=bbox,
            index=block.index,
            score=block.score,
            page_num=block.page_num,
            latex=latex or "",
            source_text=f"\n$$\n{latex}\n$$\n" if latex else block.source_text,
            page_span=block.page_span,
            doc_id=block.doc_id
        )

        # VLM 生成的公式描述
        if description:
            formula_block.formula_description_text = description

        # 保留 latex_spans 用于后续多版本文本生成
        if latex:
            formula_block.latex_spans = [{
                "bbox": bbox,
                "latex": latex,
                "is_inline": False
            }]

        return formula_block

    def _process_table(
        self,
        block: SourceBlock,
        item: dict,
        page_img: np.ndarray,
        config: ProcessingConfig
    ) -> TableSourceBlock:
        """处理表格 - 使用VLM识别

        根据 spec.md 要求:
        - table_body_markdown: Markdown 格式表格
        - table_summary_text: 表格摘要
        - table_keywords: 关键词列表
        """
        bbox = item.get("bbox", [])

        table_block = TableSourceBlock(
            block_id=block.block_id,
            type=BlockType.TABLE,
            bbox=bbox,
            index=block.index,
            score=block.score,
            page_num=block.page_num,
            page_span=block.page_span,
            doc_id=block.doc_id,
            # 保留 PDF 提取的文本作为默认值
            source_text=block.source_text
        )

        # 检查是否启用 VLM
        if not config.enable_vlm:
            return table_block

        # 裁剪表格区域
        if bbox and len(bbox) == 4:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            if 0 <= y0 < y1 <= page_img.shape[0] and 0 <= x0 < x1 <= page_img.shape[1]:
                crop = page_img[y0:y1, x0:x1]
                if crop.size > 0:
                    # VLM识别表格
                    try:
                        result = self.vlm_adapter.recognize_table(crop)
                        markdown = result.get("markdown", "")
                        if markdown:
                            table_block.table_body_markdown = markdown
                            table_block.source_text = markdown
                        table_block.table_summary_text = result.get("description", "")
                        table_block.table_keywords = result.get("keywords", [])
                    except Exception as e:
                        logger.warning(f"表格识别失败: {e}")

        return table_block

    def _process_image(
        self,
        block: SourceBlock,
        item: dict,
        page_img: np.ndarray,
        config: ProcessingConfig
    ) -> ImageSourceBlock:
        """处理图片 - 使用VLM描述

        根据 spec.md 要求:
        - image_description_text: 图片内容描述
        - image_caption_text: 图片标题（如有）
        """
        bbox = item.get("bbox", [])

        image_block = ImageSourceBlock(
            block_id=block.block_id,
            type=BlockType.IMAGE,
            bbox=bbox,
            index=block.index,
            score=block.score,
            page_num=block.page_num,
            page_span=block.page_span,
            doc_id=block.doc_id,
            # 保留 PDF 提取的文本作为默认值
            source_text=block.source_text
        )

        # 裁剪图片区域
        if bbox and len(bbox) == 4:
            x0, y0, x1, y1 = [int(v) for v in bbox]
            if 0 <= y0 < y1 <= page_img.shape[0] and 0 <= x0 < x1 <= page_img.shape[1]:
                crop = page_img[y0:y1, x0:x1]
                if crop.size > 0:
                    # 保存图片
                    img_path = self.temp_dir / f"{block.block_id}.png"
                    Image.fromarray(crop).save(img_path)
                    image_block.image_body_path = str(img_path)

                    # VLM生成描述
                    if config.enable_vlm:
                        try:
                            result = self.vlm_adapter.describe_image(crop)
                            description = result.get("description", "")
                            if description:
                                image_block.image_description_text = description
                                image_block.source_text = description
                            image_block.image_caption_text = result.get("caption", "")
                        except Exception as e:
                            logger.warning(f"图片描述生成失败: {e}")

        return image_block

    def _process_chart(
        self,
        block: SourceBlock,
        item: dict,
        page_img: np.ndarray,
        config: ProcessingConfig
    ) -> ImageSourceBlock:
        """处理图表 - 使用VLM描述"""
        # 图表和图片处理方式相同
        return self._process_image(block, item, page_img, config)

    def _process_special_objects(
        self,
        blocks: list[SourceBlock],
        page_images: list[np.ndarray],
        config: ProcessingConfig
    ) -> list[SourceBlock]:
        """处理特殊对象 (已在生成时处理)"""
        logger.info("处理特殊对象")
        return blocks

    def _generate_rag_units(
        self,
        blocks: list[SourceBlock],
        config: ProcessingConfig
    ) -> list[RagUnit]:
        """生成rag_units"""
        logger.info("生成rag_units")

        rag_units = []

        for idx, block in enumerate(blocks):
            if block.type == BlockType.TABLE:
                unit = derive_table_rag_unit(block, idx, config, self.token_counter)
            elif block.type == BlockType.IMAGE:
                unit = derive_image_rag_unit(block, idx, config, self.token_counter)
            else:
                unit = derive_rag_unit(block, idx, config, self.token_counter)

            rag_units.append(unit)

        return rag_units


# ============================================================================
# 批量处理器
# ============================================================================


class BatchProcessor:
    """批量文档处理器"""

    def __init__(
        self,
        pipeline: PDFPipeline,
        max_workers: int = 4
    ):
        self.pipeline = pipeline
        self.max_workers = max_workers

    def process_batch(
        self,
        documents: list[DocumentInput],
        config: ProcessingConfig
    ) -> list[DocumentOutput]:
        """批量处理文档"""
        from concurrent.futures import ThreadPoolExecutor, as_completed

        results = []

        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            futures = {
                executor.submit(
                    self.pipeline.process_document,
                    doc,
                    config
                ): doc for doc in documents
            }

            for future in as_completed(futures):
                doc = futures[future]
                try:
                    result = future.result()
                    results.append(result)
                except Exception as e:
                    logger.error(f"处理文档失败: {doc.doc_id}", error=str(e))
                    results.append(DocumentOutput(
                        doc_id=doc.doc_id,
                        metadata=DocumentMetadata(title=doc.metadata.get("title"))
                    ))

        return results
