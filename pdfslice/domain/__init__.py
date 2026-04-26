"""
PDF RAG 切片服务 - 领域核心模块

包含纯业务逻辑，无IO依赖
"""

from __future__ import annotations

import re
from typing import Any, Optional

from pdfslice.schemas import (
    BlockType,
    BboxInfo,
    ContentType,
    DiscardedBlock,
    DiscardReason,
    ImageRagUnit,
    LatexSpanInfo,
    Line,
    MaxTokensConfig,
    ProcessingConfig,
    RagUnit,
    SourceBlock,
    Span,
    TableRagUnit,
)
from pdfslice.utils import TokenCounter, get_logger, generate_unit_id

logger = get_logger(__name__)


# ============================================================================
# 切片配置
# ============================================================================


CHUNK_CONFIG = {
    "title": {"max_tokens": 100, "split": False},
    "text": {"max_tokens": 350, "split": True, "overlap": 30},
    "clause": {"max_tokens": None, "split": False},
    "table": {"max_tokens": 800, "split": False},
    "image": {"max_tokens": 200, "split": False},
    "interline_equation": {"max_tokens": 150, "split": False},
    "fallback": {"max_tokens": 512, "split": True}
}


# ============================================================================
# 多版本文本生成器
# ============================================================================


def aggregate_spans(
    lines: list[Line],
    form: str = "original"
) -> str:
    """聚合成多版本文本

    Args:
        lines: 行列表
        form: 版本类型
            - original: 原始文本
            - display: 展示用，公式用$包裹
            - embedding: 向量化用，公式用【公式:xxx】占位

    Returns:
        聚合后的文本
    """
    texts = []

    for line in lines:
        for span in line.spans:
            content = span.content or ""
            span_type = span.type

            if span_type == ContentType.INLINE_EQUATION:
                latex = span.latex or content
                if form == "display":
                    texts.append(f"${latex}$")
                elif form == "embedding":
                    texts.append(f"【公式:{latex}】")
                else:
                    texts.append(content)
            elif span_type == ContentType.INTERLINE_EQUATION:
                latex = span.latex or content
                if form == "display":
                    texts.append(f"\n$$\n{latex}\n$$\n")
                elif form == "embedding":
                    texts.append(f"【公式:{latex}】")
                else:
                    texts.append(content)
            else:
                texts.append(content)

    return " ".join(texts)


def generate_multi_version_text(block: SourceBlock) -> dict[str, str]:
    """为块生成多版本文本

    Returns:
        {
            "source_text": str,
            "display_text": str,
            "embedding_text": str
        }
    """
    lines = block.lines or []

    # 如果有 lines，从 spans 聚合
    if lines and any(line.spans for line in lines):
        return {
            "source_text": aggregate_spans(lines, "original"),
            "display_text": aggregate_spans(lines, "display"),
            "embedding_text": aggregate_spans(lines, "embedding")
        }

    # 否则使用 block 的 source_text 作为基础
    source_text = block.source_text or ""

    # 检查是否有 latex_spans（公式块）
    latex_spans = block.latex_spans or []
    if latex_spans:
        # 有公式，生成多版本
        display_text = source_text
        embedding_text = source_text

        for span in latex_spans:
            latex = span.get("latex", "")
            if latex:
                # 在 display_text 中用 $ 包裹
                if span.get("is_inline"):
                    display_text = display_text.replace(latex, f"${latex}$")
                else:
                    display_text = display_text.replace(latex, f"\n$$\n{latex}\n$$\n")
                # 在 embedding_text 中用占位符
                embedding_text = embedding_text.replace(latex, f"【公式:{latex}】")

        return {
            "source_text": source_text,
            "display_text": display_text,
            "embedding_text": embedding_text
        }

    # 普通文本块，三个版本相同
    return {
        "source_text": source_text,
        "display_text": source_text,
        "embedding_text": source_text
    }


def extract_latex_spans(block: SourceBlock) -> list[dict]:
    """提取所有公式span，用于高亮"""
    latex_spans = []

    for line in block.lines:
        for span in line.spans:
            if span.type in (ContentType.INLINE_EQUATION, ContentType.INTERLINE_EQUATION):
                latex_spans.append({
                    "bbox": span.bbox,
                    "latex": span.latex or span.content,
                    "is_inline": span.type == ContentType.INLINE_EQUATION
                })

    return latex_spans


# ============================================================================
# Section Path 构建器
# ============================================================================


def detect_title_level(block: SourceBlock) -> int:
    """检测标题级别"""
    text = block.source_text.strip()

    # 检测编号格式
    # 第一章、第二章 -> level 1
    if re.match(r'^第[一二三四五六七八九十]+[章节篇部]', text):
        return 1

    # 1.1, 1.2 -> level 2
    if re.match(r'^\d+\.\d+', text):
        return 2

    # 1.1.1 -> level 3
    if re.match(r'^\d+\.\d+\.\d+', text):
        return 3

    # 第一条、第二条 -> 条款级别
    if re.match(r'^第[一二三四五六七八九十百]+条', text):
        return 4

    # 默认根据视觉特征判断
    if block.level and block.level > 0:
        return block.level

    return 1


def extract_title_text(block: SourceBlock) -> str:
    """提取标题文本"""
    return block.source_text.strip()


def extract_clause_no(block: SourceBlock) -> Optional[str]:
    """提取条款编号"""
    text = block.source_text.strip()

    # 匹配 "第一条"、"第二条" 等
    match = re.match(r'^第([一二三四五六七八九十百]+)条', text)
    if match:
        return f"第{match.group(1)}条"

    # 匹配 "1."、"2." 等数字编号
    match = re.match(r'^(\d+)\.', text)
    if match:
        return f"第{match.group(1)}条"

    return None


def build_section_path(
    blocks: list[SourceBlock]
) -> list[SourceBlock]:
    """根据标题块构建section_path

    使用栈结构处理多级标题
    """
    title_stack = []  # [(level, title_text)]

    for block in blocks:
        if block.type == BlockType.TITLE or block.type == BlockType.DOC_TITLE:
            # 更新标题栈
            level = detect_title_level(block)

            # 弹出更深层标题
            title_stack = [(l, t) for l, t in title_stack if l < level]

            # 添加当前标题
            title_text = extract_title_text(block)
            title_stack.append((level, title_text))

            # 设置当前块的section_path
            block.section_path = [t for _, t in title_stack]
            block.section_titles = block.section_path.copy()
            block.level = level
            block.clause_no = extract_clause_no(block)

        elif block.type == BlockType.TEXT:
            # 继承最近的标题路径
            block.section_path = [t for _, t in title_stack]
            block.section_titles = block.section_path.copy()

            # 尝试提取条款编号
            clause = extract_clause_no(block)
            if clause:
                block.clause_no = clause

        elif block.type == BlockType.TABLE:
            block.section_path = [t for _, t in title_stack]
            block.section_titles = block.section_path.copy()

        elif block.type == BlockType.IMAGE:
            block.section_path = [t for _, t in title_stack]
            block.section_titles = block.section_path.copy()

        elif block.type == BlockType.INTERLINE_EQUATION:
            block.section_path = [t for _, t in title_stack]
            block.section_titles = block.section_path.copy()

    return blocks


# ============================================================================
# 跨页合并器
# ============================================================================


def is_visually_continuous(
    prev_block: SourceBlock,
    curr_block: SourceBlock,
    page_height: float = 1000.0
) -> bool:
    """判断两个块是否视觉连续

    上一页底部 + 当前页顶部
    """
    if not prev_block.bbox or not curr_block.bbox:
        return False

    # 上一页块的底部位置 (越大越靠下)
    prev_bottom = prev_block.bbox[3]

    # 当前页块的顶部位置
    curr_top = curr_block.bbox[1]

    # 上一页块应该接近页面底部 (底部位置 > 页面高度的70%)
    # 当前页块应该接近页面顶部 (顶部位置 < 页面高度的30%)
    prev_near_bottom = prev_bottom > page_height * 0.7
    curr_near_top = curr_top < page_height * 0.3

    return prev_near_bottom and curr_near_top


def can_merge_with_previous(
    current: SourceBlock,
    previous: Optional[SourceBlock],
    page_height: float = 1000.0
) -> bool:
    """判断是否应该与上一块合并"""
    if previous is None:
        return False

    # 条件1: 类型相同
    if current.type != previous.type:
        return False

    # 条件2: 同一section_path下
    if current.section_path != previous.section_path:
        return False

    # 条件3: 视觉连续 (跨页)
    if current.page_num == previous.page_num:
        # 同一页不合并
        return False

    if not is_visually_continuous(previous, current, page_height):
        return False

    # 条件4: 表格特殊处理
    if current.type == BlockType.TABLE:
        return is_cross_page_table(previous, current)

    return True


def is_cross_page_table(prev_table: SourceBlock, curr_table: SourceBlock) -> bool:
    """检测跨页表格

    通过检查表头重复和视觉连续性判断
    """
    # 简单判断: 如果两个表格在同一section下且视觉连续，认为可能跨页
    # 实际可能需要更复杂的逻辑，如检查表头行是否重复
    return True


def merge_blocks(target: SourceBlock, source: SourceBlock) -> None:
    """合并两个块

    将source的内容合并到target中
    """
    # 合并lines
    target.lines.extend(source.lines)

    # 合并source_text
    target.source_text = target.source_text + " " + source.source_text

    # 更新多版本文本
    texts = generate_multi_version_text(target)
    target.source_text = texts["source_text"]

    # 更新页范围
    target.page_span = [target.page_num, source.page_num]
    target.is_cross_page = True

    # 合并latex_spans
    target.latex_spans.extend(source.latex_spans)


def merge_cross_page_blocks(
    page_blocks: list[list[SourceBlock]],
    page_heights: Optional[list[float]] = None
) -> list[SourceBlock]:
    """跨页合并

    Args:
        page_blocks: 每页的块列表
        page_heights: 每页的高度

    Returns:
        合并后的块列表
    """
    merged = []

    for page_idx, blocks in enumerate(page_blocks):
        page_height = page_heights[page_idx] if page_heights else 1000.0

        for block in blocks:
            # 检查是否与上一页末尾块应该合并
            if merged and can_merge_with_previous(block, merged[-1], page_height):
                previous = merged[-1]
                merge_blocks(previous, block)
            else:
                merged.append(block)

    return merged


# ============================================================================
# RAG Unit 派生器
# ============================================================================


def derive_rag_unit(
    block: SourceBlock,
    unit_index: int,
    config: ProcessingConfig,
    token_counter: TokenCounter
) -> RagUnit:
    """从SourceBlock派生RagUnit"""
    unit_id = generate_unit_id(block.doc_id, block.type.value, unit_index)

    # 生成多版本文本
    texts = generate_multi_version_text(block)

    # 构建bbox_list
    bbox_list = [
        BboxInfo(
            page_num=block.page_num,
            bbox=block.bbox
        )
    ]

    # 构建latex_spans
    latex_spans = [
        LatexSpanInfo(
            page_num=block.page_num,
            bbox=span["bbox"],
            latex=span["latex"]
        )
        for span in block.latex_spans
    ]

    # 计算token数量
    token_count = token_counter.count(texts["source_text"])
    char_count = len(texts["source_text"])

    # 构建section_path_text
    section_path_text = " > ".join(block.section_path) if block.section_path else ""

    # 检查特殊标记
    has_formula = len(latex_spans) > 0

    unit = RagUnit(
        unit_id=unit_id,
        doc_id=block.doc_id,
        source_block_ids=[block.block_id],
        page_span=block.page_span,
        section_path=block.section_path,
        section_path_text=section_path_text,
        clause_no=block.clause_no,
        block_types=[block.type.value],
        has_table=block.type == BlockType.TABLE,
        has_formula=has_formula,
        has_image=block.type == BlockType.IMAGE,
        source_text=texts["source_text"],
        display_text=texts["display_text"],
        embedding_text=texts["embedding_text"],
        bbox_list=bbox_list,
        latex_spans=latex_spans,
        token_count=token_count,
        char_count=char_count,
        created_from="original"
    )

    return unit


def derive_table_rag_unit(
    block: SourceBlock,
    unit_index: int,
    config: ProcessingConfig,
    token_counter: TokenCounter
) -> TableRagUnit:
    """派生表格类型的RagUnit"""
    unit_id = generate_unit_id(block.doc_id, "table", unit_index)

    # 表格文本 = Caption + Body + Footnote
    parts = []
    if block.table_caption_text:
        parts.append(block.table_caption_text)
    if block.table_body_markdown:
        parts.append(block.table_body_markdown)
    if block.table_footnote_text:
        parts.append(block.table_footnote_text)

    # 如果没有 VLM 结果，使用 source_text
    source_text = "\n".join(parts) if parts else (block.source_text or "")

    # embedding文本：展开为自然语言
    embedding_text = source_text.replace("|", " ").replace("\n", " ")
    if block.table_caption_text:
        embedding_text = f"{block.table_caption_text}。{embedding_text}"

    bbox_list = [
        BboxInfo(page_num=block.page_num, bbox=block.bbox)
    ]

    section_path_text = " > ".join(block.section_path) if block.section_path else ""

    return TableRagUnit(
        unit_id=unit_id,
        doc_id=block.doc_id,
        source_block_ids=[block.block_id],
        page_span=block.page_span,
        section_path=block.section_path,
        section_path_text=section_path_text,
        clause_no=block.clause_no,
        block_types=["table"],
        has_table=True,
        source_text=source_text,
        display_text=source_text,
        embedding_text=embedding_text,
        table_body_markdown=block.table_body_markdown or "",
        table_caption_text=block.table_caption_text or "",
        table_footnote_text=block.table_footnote_text or "",
        bbox_list=bbox_list,
        token_count=token_counter.count(source_text),
        char_count=len(source_text),
        retrieval_weight=1.2  # 表格权重稍高
    )


def derive_image_rag_unit(
    block: SourceBlock,
    unit_index: int,
    config: ProcessingConfig,
    token_counter: TokenCounter
) -> ImageRagUnit:
    """派生图片类型的RagUnit"""
    unit_id = generate_unit_id(block.doc_id, "img", unit_index)

    # 图片文本 = Caption + 描述 + 上下文
    parts = []
    if block.image_caption_text:
        parts.append(block.image_caption_text)
    if block.image_description_text:
        parts.append(block.image_description_text)

    # 如果没有 VLM 结果，使用 source_text
    source_text = "\n".join(parts) if parts else (block.source_text or "")

    # embedding文本
    embedding_text = source_text
    if block.nearby_text:
        embedding_text = f"{embedding_text}。相关内容: {block.nearby_text}"

    bbox_list = [
        BboxInfo(page_num=block.page_num, bbox=block.bbox)
    ]

    section_path_text = " > ".join(block.section_path) if block.section_path else ""

    return ImageRagUnit(
        unit_id=unit_id,
        doc_id=block.doc_id,
        source_block_ids=[block.block_id],
        page_span=block.page_span,
        section_path=block.section_path,
        section_path_text=section_path_text,
        clause_no=block.clause_no,
        block_types=["image"],
        has_image=True,
        source_text=source_text,
        display_text=source_text,
        embedding_text=embedding_text,
        image_caption_text=block.image_caption_text or "",
        image_description_text=block.image_description_text,
        nearby_text=block.nearby_text or "",
        image_path=block.image_body_path,
        bbox_list=bbox_list,
        token_count=token_counter.count(source_text),
        char_count=len(source_text),
        retrieval_weight=0.8  # 图片权重稍低
    )


# ============================================================================
# 动态切片器
# ============================================================================


def find_split_points(
    text: str,
    max_tokens: int,
    token_counter: TokenCounter,
    overlap: int = 30
) -> list[int]:
    """寻找切分点

    优先在句子边界切分
    """
    if token_counter.count(text) <= max_tokens:
        return []

    split_points = []
    current_pos = 0
    text_len = len(text)

    while current_pos < text_len:
        # 估算大约需要多少字符才能达到max_tokens
        # 假设平均4字符/token
        approx_chars = max_tokens * 4

        # 寻找最佳切分点
        end_pos = min(current_pos + approx_chars, text_len)

        if end_pos >= text_len:
            break

        # 向后寻找句子边界
        best_split = end_pos
        for i in range(end_pos, min(end_pos + 100, text_len)):
            if text[i] in "。！？\n":
                best_split = i + 1
                break

        split_points.append(best_split)
        current_pos = best_split

    return split_points


def split_block(
    block: SourceBlock,
    split_points: list[int],
    token_counter: TokenCounter
) -> list[SourceBlock]:
    """切分块"""
    if not split_points:
        return [block]

    text = block.source_text
    split_blocks = []

    # 添加起点和终点
    points = [0] + split_points + [len(text)]

    for i in range(len(points) - 1):
        start = points[i]
        end = points[i + 1]

        split_text = text[start:end].strip()
        if not split_text:
            continue

        # 创建新块
        new_block = SourceBlock(
            block_id=f"{block.block_id}_split_{i}",
            type=block.type,
            bbox=block.bbox,
            index=block.index,
            page_num=block.page_num,
            section_path=block.section_path,
            section_titles=block.section_titles,
            clause_no=block.clause_no,
            source_text=split_text,
            page_span=block.page_span,
            doc_id=block.doc_id
        )

        # 更新多版本文本
        texts = generate_multi_version_text(new_block)
        new_block.source_text = texts["source_text"]

        split_blocks.append(new_block)

    return split_blocks


def dynamic_split(
    blocks: list[SourceBlock],
    config: ProcessingConfig,
    token_counter: TokenCounter
) -> list[SourceBlock]:
    """动态切分

    根据块类型和配置动态切分
    """
    result = []

    for block in blocks:
        block_type = block.type.value
        chunk_cfg = CHUNK_CONFIG.get(block_type, CHUNK_CONFIG["fallback"])

        # 不需要切分
        if not chunk_cfg.get("split", False):
            result.append(block)
            continue

        # 检查是否需要切分
        source_text = block.source_text
        max_tokens = config.max_tokens.text if block_type == "text" else config.max_tokens.fallback

        token_count = token_counter.count(source_text)
        if token_count <= max_tokens:
            result.append(block)
            continue

        # 需要切分
        overlap = chunk_cfg.get("overlap", 30)
        split_points = find_split_points(source_text, max_tokens, token_counter, overlap)
        split_blocks = split_block(block, split_points, token_counter)
        result.extend(split_blocks)

    return result


# ============================================================================
# 父上下文注入
# ============================================================================


def inject_section_context(unit: RagUnit) -> RagUnit:
    """用section_path注入上下文"""
    if unit.section_path:
        context_prefix = f"【{' > '.join(unit.section_path)}】"
        unit.embedding_text = context_prefix + unit.embedding_text

    return unit


# ============================================================================
# 关系构建器
# ============================================================================


def build_relationships(units: list[RagUnit]) -> list[RagUnit]:
    """建立prev/next关系"""
    for i, unit in enumerate(units):
        if i > 0:
            unit.prev_id = units[i - 1].unit_id
        if i < len(units) - 1:
            unit.next_id = units[i + 1].unit_id

    return units


# ============================================================================
# Discarded Block 处理
# ============================================================================


def create_discarded_block(
    doc_id: str,
    item: dict,
    page_num: int,
    index: int
) -> DiscardedBlock:
    """创建丢弃块"""
    label = item.get("label", "")

    # 映射丢弃原因
    reason_map = {
        "header": DiscardReason.PAGE_HEADER,
        "footer": DiscardReason.PAGE_FOOTER,
        "number": DiscardReason.PAGE_NUMBER,
        "aside_text": DiscardReason.ASIDE_TEXT,
    }

    discard_reason = reason_map.get(label, DiscardReason.PAGE_HEADER)

    return DiscardedBlock(
        block_id=f"{doc_id}_discarded_{index:04d}",
        type=label,
        page_num=page_num,
        bbox=item.get("bbox", []),
        content=item.get("content", ""),
        discard_reason=discard_reason
    )


def filter_discarded_blocks(
    layout_items: list[dict]
) -> tuple[list[dict], list[dict]]:
    """过滤出需要丢弃的块

    Returns:
        (kept_items, discarded_items)
    """
    discarded_labels = {"header", "footer", "number", "header_image", "footer_image"}

    kept = []
    discarded = []

    for item in layout_items:
        label = item.get("label", "")
        if label in discarded_labels:
            discarded.append(item)
        else:
            kept.append(item)

    return kept, discarded
