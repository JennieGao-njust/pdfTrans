# PDF RAG 切片服务规格说明书 (SDD)

> 版本: 1.1
> 日期: 2026-04-18
> 状态: Draft
> 变更说明: v1.1 重构输出模型为两层结构，修正流水线顺序，保留 MinerU 中间语义结构

---

## 1. 概述

### 1.1 项目背景

基于 MinerU 的 PDF 解析能力，构建一个标准化的 RAG 切片服务。**核心原则：先保结构，再做检索适配；生成内容只做增强，不做替代。**

### 1.2 核心目标

1. **结构保真**: 保留 MinerU 的阅读顺序、层级关系、span 级细粒度信息
2. **语义完整**: 跨页合并优先于切片，保证语义单元完整性
3. **可追溯性**: 保留原始位置信息，支持溯源高亮到 span 级别
4. **检索友好**: 区分展示文本与向量化文本，支持混合检索

### 1.3 约束条件

| 约束项 | 说明 |
|--------|------|
| 部署环境 | 单机单卡 GPU |
| 文档规模 | < 1000 篇 |
| 语言支持 | 仅中文 |
| 处理模式 | 批量离线导入 |

---

## 2. 核心设计原则

### 2.1 两层输出模型

```
┌─────────────────────────────────────────────────────────────────┐
│                    source_blocks (结构层)                        │
│    尽量贴近 MinerU middle_json 的原始结构                        │
│    保留: index, type, spans, 子块关系, discarded_blocks          │
└─────────────────────────────────────────────────────────────────┘
                              │
                              │ 派生
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                    rag_units (检索单元层)                        │
│    面向向量库/检索库的切片对象                                    │
│    包含: display_text, embedding_text, summary_text, keywords   │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 流水线顺序原则

**错误顺序** (v1.0): Layout → 切片 → 跨页合并 ❌

**正确顺序** (v1.1): Layout → 阅读顺序恢复 → 结构块重建 → 跨页合并 → 切片 ✓

```
先尽量还原文档真实语义单元，再做面向 embedding 的二次切分
```

### 2.3 文本分层原则

| 字段 | 用途 | 来源 |
|------|------|------|
| `source_text` | 原始抽取文本，尽量贴近文档 | MinerU 输出 |
| `display_text` | 适合展示，含公式占位符 | source_text 格式化 |
| `embedding_text` | 做向量化，适度归一化 | source_text + 策略 |
| `summary_text` | LLM 生成摘要，**仅用于补召回** | LLM 增强 |

---

## 3. 输入规格

### 3.1 支持的文档类型

| 类型 | 特点 | 处理要点 |
|------|------|---------|
| 通用文档 | 无特殊格式 | 标准切片流程 |
| 合同/法律文档 | 条款、表格、签章 | 保留条款编号、section_path |

### 3.2 输入格式

```python
{
    "task_id": "uuid",
    "documents": [
        {
            "doc_id": "doc_001",
            "file_path": "/data/pdfs/contract.pdf",
            "metadata": {
                "title": "采购合同",
                "category": "合同",
                "created_at": "2026-01-01"
            }
        }
    ],
    "config": {
        "chunk_strategy": "semantic_first",  # semantic_first / fixed_length / hybrid
        "max_tokens": {
            "title": 100,
            "text": 350,
            "table": 800,
            "fallback": 512
        },
        "enable_vlm": true,
        "enable_llm_summary": true
    }
}
```

---

## 4. 输出规格

### 4.1 完整输出结构

```python
{
    "doc_id": "doc_001",
    "metadata": {
        "title": "采购合同",
        "page_count": 10,
        "processed_at": "2026-04-18T10:00:00Z",
        "file_hash": "sha256:abc123...",
        "page_hashes": ["sha256:page1...", ...],  # 细粒度增量更新
    },

    # ===== 第一层: 结构层 (保留 MinerU 原始语义结构) =====
    "source_blocks": [
        # 见 4.2 详细定义
    ],

    # ===== 第二层: 检索单元层 (面向 RAG) =====
    "rag_units": [
        # 见 4.3 详细定义
    ],

    # ===== 丢弃块 (页眉页脚等，不入库但保留调试) =====
    "discarded_blocks": [
        {
            "block_id": "doc_001_block_header_001",
            "type": "header",
            "page_num": 1,
            "bbox": [100, 0, 500, 50],
            "content": "采购合同 第1页",
            "discard_reason": "page_header"
        }
    ],

    # ===== 特殊对象索引 =====
    "tables": [...],    # 表格详情
    "images": [...],    # 图片详情
    "formulas": [...]   # 公式详情
}
```

### 4.2 source_blocks 结构定义

**保留 MinerU 的完整中间结构，不做简化**:

```python
{
    "block_id": "doc_001_block_001",
    "type": "text",                    # BlockType
    "bbox": [100, 200, 500, 300],
    "index": 1,                        # MinerU 阅读顺序索引
    "score": 0.95,
    "page_num": 1,

    # 层级信息
    "section_path": ["第一章", "1.1 采购范围", "第一条"],
    "section_titles": ["第一章", "1.1 采购范围", "第一条"],
    "clause_no": "第一条",
    "level": 3,
    "parent_block_id": "doc_001_block_title_003",

    # MinerU 的 lines/spans 结构 (保留!)
    "lines": [
        {
            "bbox": [100, 200, 500, 220],
            "spans": [
                {
                    "type": "text",
                    "content": "本合同采购项目为",
                    "bbox": [100, 200, 200, 220],
                    "score": 0.98
                },
                {
                    "type": "inline_equation",   # 行内公式作为 span 保留!
                    "content": "E = mc^2",
                    "bbox": [200, 200, 250, 220],
                    "latex": "E = mc^2",
                    "score": 0.95
                },
                {
                    "type": "text",
                    "content": "，采购数量如下表所示。",
                    "bbox": [250, 200, 400, 220],
                    "score": 0.97
                }
            ]
        }
    ],

    # 细粒度定位信息
    "latex_spans": [                    # 所有公式 span
        {"bbox": [200, 200, 250, 220], "latex": "E = mc^2", "is_inline": true}
    ],

    # 内容快照 (便于下游使用)
    "source_text": "本合同采购项目为 E = mc^2，采购数量如下表所示。",
    "span_types": ["text", "inline_equation", "text"],

    # 跨页标记
    "is_cross_page": false,
    "cross_page_group_id": null,
    "page_span": [1, 1]                 # 起始页, 结束页
}
```

### 4.2.1 表格 source_block 结构

```python
{
    "block_id": "doc_001_block_table_001",
    "type": "table",
    "bbox": [100, 400, 500, 600],
    "index": 5,
    "page_num": 2,

    # 子块关系 (保留 MinerU 的 body/caption/footnote 结构!)
    "blocks": [
        {
            "type": "table_body",
            "bbox": [100, 400, 500, 550],
            "html": "<table><tr><td>项目</td><td>数量</td></tr></table>",
            "markdown": "| 项目 | 数量 |\n|---|---|",
            "index": 5
        },
        {
            "type": "table_caption",
            "bbox": [100, 550, 500, 575],
            "lines": [{"spans": [...]}],
            "source_text": "表1 采购清单",
            "index": 6
        },
        {
            "type": "table_footnote",
            "bbox": [100, 575, 500, 600],
            "lines": [{"spans": [...]}],
            "source_text": "注: 价格单位为元",
            "index": 7
        }
    ],

    # 附属信息聚合
    "table_caption_text": "表1 采购清单",
    "table_footnote_text": "注: 价格单位为元",
    "table_body_markdown": "| 项目 | 数量 |\n|---|---|",
    "table_body_html": "<table>...</table>",

    # LLM 生成 (辅助字段，不替代原始内容)
    "table_summary_text": "采购清单表格，包含项目和数量两列",
    "table_keywords": ["采购清单", "项目", "数量"],

    "section_path": ["第一章", "1.1 采购范围"],
    "page_span": [2, 2]
}
```

### 4.2.2 图片 source_block 结构

```python
{
    "block_id": "doc_001_block_img_001",
    "type": "image",
    "bbox": [100, 300, 400, 500],
    "index": 8,
    "page_num": 5,

    # 子块关系
    "blocks": [
        {
            "type": "image_body",
            "bbox": [100, 300, 400, 450],
            "image_path": "/data/images/doc_001_img_001.png",
            "index": 8
        },
        {
            "type": "image_caption",
            "bbox": [100, 450, 400, 500],
            "lines": [{"spans": [...]}],
            "source_text": "图1 签章示例",
            "index": 9
        }
    ],

    # 附属信息聚合
    "image_caption_text": "图1 签章示例",
    "image_body_path": "/data/images/doc_001_img_001.png",

    # VLM 生成 (辅助字段)
    "image_description_text": "合同签章区域，包含甲方公章和法定代表人签字",

    # 关联的文本块 (图片周围的上下文)
    "nearby_block_ids": ["doc_001_block_007", "doc_001_block_009"],
    "nearby_text": "根据本合同第七条规定，双方应在...",  # 聚合的上下文

    "section_path": ["第二章", "2.1 签章要求"],
    "page_span": [5, 5]
}
```

### 4.2.3 独立公式 source_block 结构

```python
{
    "block_id": "doc_001_block_formula_001",
    "type": "interline_equation",
    "bbox": [100, 200, 400, 250],
    "index": 10,
    "page_num": 6,

    "lines": [
        {
            "bbox": [100, 200, 400, 250],
            "spans": [
                {
                    "type": "interline_equation",
                    "content": "\\frac{d}{dx}f(x) = f'(x)",
                    "bbox": [100, 200, 400, 250]
                }
            ]
        }
    ],

    "latex": "\\frac{d}{dx}f(x) = f'(x)",
    "formula_number": "(1)",           # 公式编号

    # LLM 生成 (辅助字段)
    "formula_description_text": "导数的定义公式，表示函数在某点的变化率",

    "section_path": ["第三章", "3.1 数学基础"],
    "page_span": [6, 6]
}
```

### 4.3 rag_units 结构定义

**从 source_blocks 派生，面向向量检索**:

```python
{
    "unit_id": "doc_001_unit_001",
    "doc_id": "doc_001",

    # 来源追溯
    "source_block_ids": ["doc_001_block_001", "doc_001_block_002"],  # 可能来自多个 block
    "page_span": [1, 2],               # 跨页时记录

    # 层级信息 (对合同/法规检索至关重要)
    "section_path": ["第一章", "1.1 采购范围", "第一条"],
    "section_path_text": "第一章 > 1.1 采购范围 > 第一条",
    "clause_no": "第一条",

    # 块类型标记 (用于 rerank 和过滤)
    "block_types": ["text"],
    "has_table": false,
    "has_formula": true,
    "has_image": false,

    # 多版本文本 (核心!)
    "source_text": "本合同采购项目为 E = mc^2，采购数量如下表所示。",  # 原始
    "display_text": "本合同采购项目为 $E = mc^2$，采购数量如下表所示。",  # 展示用
    "embedding_text": "本合同采购项目为【公式:E=mc^2】，采购数量如下表所示。",  # 向量化用

    # LLM 增强 (辅助召回，不替代原始内容)
    "summary_text": "规定了采购项目的基本公式和数量要求",  # 可选
    "keywords": ["采购项目", "公式", "采购数量"],         # 可选

    # 定位信息 (支持高亮)
    "bbox_list": [
        {"page_num": 1, "bbox": [100, 200, 500, 220]},
        {"page_num": 1, "bbox": [100, 220, 500, 240]}
    ],

    # 公式定位 (支持精确高亮)
    "latex_spans": [
        {"page_num": 1, "bbox": [200, 200, 250, 220], "latex": "E = mc^2"}
    ],

    # 关系
    "parent_unit_id": "doc_001_unit_title_003",  # 所属章节
    "prev_id": "doc_001_unit_000",
    "next_id": "doc_001_unit_002",

    # 检索权重
    "retrieval_weight": 1.0,           # 可根据块类型调整

    # 元数据
    "token_count": 128,
    "char_count": 256,
    "created_from": "merge",           # merge / split / original
    "split_reason": null               # 如果是切分产生的，记录原因
}
```

### 4.3.1 表格 rag_unit 结构

```python
{
    "unit_id": "doc_001_unit_table_001",
    "source_block_ids": ["doc_001_block_table_001"],
    "page_span": [2, 2],

    "section_path": ["第一章", "1.1 采购范围"],
    "block_types": ["table"],
    "has_table": true,

    # 表格特有: 主内容 + 附属上下文
    "source_text": "表1 采购清单\n| 项目 | 数量 |\n|---|---|\n| A | 100 |\n注: 价格单位为元",
    "display_text": "表1 采购清单\n| 项目 | 数量 |\n|---|---|\n| A | 100 |\n注: 价格单位为元",
    "embedding_text": "表1 采购清单。项目A，数量100。注: 价格单位为元。",  # 表格展开为文本

    # LLM 增强
    "summary_text": "采购清单，列出项目A数量为100",
    "keywords": ["采购清单", "项目A", "数量100"],

    # 原始结构保留
    "table_body_markdown": "| 项目 | 数量 |\n|---|---|\n| A | 100 |",
    "table_caption_text": "表1 采购清单",
    "table_footnote_text": "注: 价格单位为元",

    "bbox_list": [{"page_num": 2, "bbox": [100, 400, 500, 600]}],
    "token_count": 150,
    "retrieval_weight": 1.2  # 表格权重稍高
}
```

### 4.3.2 图片 rag_unit 结构

```python
{
    "unit_id": "doc_001_unit_img_001",
    "source_block_ids": ["doc_001_block_img_001"],
    "page_span": [5, 5],

    "section_path": ["第二章", "2.1 签章要求"],
    "block_types": ["image"],
    "has_image": true,

    # 图片文本 = Caption + 描述 + 上下文
    "source_text": "图1 签章示例",
    "display_text": "图1 签章示例",
    "embedding_text": "图1 签章示例。合同签章区域，包含甲方公章和法定代表人签字。相关条款: 根据本合同第七条规定...",

    # LLM/VLM 增强
    "image_caption_text": "图1 签章示例",
    "image_description_text": "合同签章区域，包含甲方公章和法定代表人签字",
    "nearby_text": "根据本合同第七条规定，双方应在...",

    "image_path": "/data/images/doc_001_img_001.png",
    "bbox_list": [{"page_num": 5, "bbox": [100, 300, 400, 500]}],
    "retrieval_weight": 0.8  # 图片权重稍低
}
```

### 4.4 元数据字段速查

| 字段 | 层级 | 必填 | 说明 |
|------|------|------|------|
| `section_path` | rag_unit | ✓ | 层级路径数组，用于混合检索 |
| `section_path_text` | rag_unit | ✓ | 层级路径文本，便于展示 |
| `clause_no` | rag_unit | | 条款编号，合同/法规专用 |
| `source_text` | rag_unit | ✓ | 原始文本，尽量贴近文档 |
| `display_text` | rag_unit | ✓ | 展示文本，含格式占位符 |
| `embedding_text` | rag_unit | ✓ | 向量化文本，适度归一化 |
| `summary_text` | rag_unit | | LLM 摘要，**仅用于补召回** |
| `latex_spans` | rag_unit | | 公式 span 列表，支持精确高亮 |
| `bbox_list` | rag_unit | ✓ | bbox 列表，支持多 span 定位 |
| `retrieval_weight` | rag_unit | | 检索权重，按块类型调整 |

---

## 5. 处理流水线

### 5.1 正确的处理顺序

```
┌─────────────────────────────────────────────────────────────────┐
│              Step 1: Layout 检测 + 特殊对象识别                  │
│    PPDocLayoutV2 → 检测 bbox + label + index                    │
│    同时识别: inline_formula, display_formula, table, image      │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 2: 按 page 生成 source_blocks                  │
│    保留 MinerU 的: index, type, spans, lines, 子块关系          │
│    处理 inline_formula: 作为 span 保留，不独立成块               │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 3: 恢复阅读顺序 + 标题层级                     │
│    利用 block.index 恢复页内阅读顺序                             │
│    构建标题树 → section_path                                     │
│    处理多栏、图文混排的顺序问题                                   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 4: 跨页合并 (先合并，再切分!)                   │
│    合并跨页段落 (同一 section_path 下，视觉连续)                 │
│    合并跨页表格 (检测表头重复、视觉连续)                         │
│    Caption/Footnote 归并到父块                                   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 5: 特殊对象内容处理                            │
│    • display_formula → MFR 识别 LaTeX → LLM 生成描述            │
│    • table → 表格识别 → Markdown + LLM 摘要                      │
│    • image → 提取 Caption → VLM 描述 → 关联上下文                │
│    注意: inline_formula 已在 Step 2 作为 span 保留               │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 6: 生成 rag_units                              │
│    从 source_blocks 派生检索单元                                 │
│    生成: source_text, display_text, embedding_text              │
│    可选: summary_text, keywords (LLM 增强)                       │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 7: 动态切分 (结构优先，长度兜底)                │
│    标题: 独立保存，不参与长切分                                   │
│    条款: 按条/款/项切                                            │
│    表格: 整表 + 可选行级摘要                                      │
│    段落: 200-350 token (比 512 更稳)                             │
│    注入 section_path 作为父上下文，而非大 overlap                │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              Step 8: 建立关系 + 输出                             │
│    建立 parent/prev/next/evidence_refs 关系                      │
│    输出: source_blocks + rag_units + discarded_blocks           │
└─────────────────────────────────────────────────────────────────┘
```

### 5.2 关键处理逻辑

#### 5.2.1 行内公式处理

**原则: 行内公式不独立成块，作为 span 保留**

```python
def process_inline_formula(block: dict) -> dict:
    """
    行内公式作为 span 保留，生成多版本文本
    """
    for line in block.get("lines", []):
        for span in line.get("spans", []):
            if span.get("type") == "inline_equation":
                latex = span.get("latex", span.get("content", ""))

                # 生成多版本文本
                span["display_form"] = f"${latex}$"           # 展示用
                span["embedding_form"] = f"【公式:{latex}】"   # 向量化用

    # 聚合生成 block 级别的多版本文本
    block["source_text"] = aggregate_spans(block, form="original")
    block["display_text"] = aggregate_spans(block, form="display")
    block["embedding_text"] = aggregate_spans(block, form="embedding")

    # 保留 latex_spans 用于高亮
    block["latex_spans"] = extract_latex_spans(block)

    return block
```

#### 5.2.2 跨页合并 (先于切分)

```python
def merge_cross_page_blocks(page_blocks: list[list[dict]]) -> list[dict]:
    """
    跨页合并: 在切分之前完成，保证语义完整
    """
    merged = []

    for page_idx, blocks in enumerate(page_blocks):
        for block in blocks:
            # 检查是否与上一页末尾块应该合并
            if can_merge_with_previous(block, merged):
                previous = merged[-1]
                merge_blocks(previous, block)
                previous["is_cross_page"] = True
                previous["page_span"] = [previous["page_num"], block["page_num"]]
            else:
                merged.append(block)

    return merged


def can_merge_with_previous(current: dict, previous_blocks: list) -> bool:
    """
    判断是否应该与上一块合并
    """
    if not previous_blocks:
        return False

    prev = previous_blocks[-1]

    # 条件 1: 类型相同
    if current["type"] != prev["type"]:
        return False

    # 条件 2: 同一 section_path 下
    if current.get("section_path") != prev.get("section_path"):
        return False

    # 条件 3: 视觉连续 (上一页底部 + 当前页顶部)
    if not is_visually_continuous(prev, current):
        return False

    # 条件 4: 表格特殊处理 - 检测表头重复
    if current["type"] == "table":
        return is_cross_page_table(prev, current)

    return True
```

#### 5.2.3 section_path 构建

```python
def build_section_path(blocks: list[dict]) -> list[dict]:
    """
    根据 title 块构建 section_path
    """
    title_stack = []  # 栈结构，处理多级标题

    for block in blocks:
        if block["type"] == "title":
            # 更新标题栈
            level = detect_title_level(block)
            title_stack = title_stack[:level]  # 弹出更深层标题
            title_stack.append(extract_title_text(block))

            block["section_path"] = title_stack.copy()
            block["section_titles"] = title_stack.copy()
            block["clause_no"] = extract_clause_no(block)  # 提取条款编号

        elif block["type"] == "text":
            # 继承最近的标题路径
            block["section_path"] = title_stack.copy()
            block["section_titles"] = title_stack.copy()

        elif block["type"] == "table":
            block["section_path"] = title_stack.copy()
            # 表格 caption 可能提供额外上下文
            ...

    return blocks
```

---

## 6. 动态切分策略

### 6.1 按内容类型区分

| 块类型 | 切分策略 | 最大 token |
|--------|---------|-----------|
| title | 独立保存，不切分 | 100 |
| text (段落) | 按语义边界切分 | 350 |
| text (条款) | 按条/款/项切 | 不限 |
| table | 整表 + 可选行摘要 | 800 |
| image | Caption + 描述 | 200 |
| interline_equation | 独立保存 | 150 |

### 6.2 切分实现

```python
CHUNK_CONFIG = {
    "title": {"max_tokens": 100, "split": False},
    "text": {"max_tokens": 350, "split": True, "overlap": 30},
    "clause": {"max_tokens": None, "split": False},  # 条款不切
    "table": {"max_tokens": 800, "split": False},
    "image": {"max_tokens": 200, "split": False},
    "interline_equation": {"max_tokens": 150, "split": False},
    "fallback": {"max_tokens": 512, "split": True}
}


def dynamic_split(block: dict) -> list[dict]:
    """
    根据块类型动态切分
    """
    block_type = block.get("type", "text")
    config = CHUNK_CONFIG.get(block_type, CHUNK_CONFIG["fallback"])

    if not config["split"]:
        return [block]

    source_text = block.get("source_text", "")
    token_count = count_tokens(source_text)

    if token_count <= config["max_tokens"]:
        return [block]

    # 需要切分
    split_points = find_split_points(source_text, config["max_tokens"])
    return split_block(block, split_points)
```

### 6.3 父上下文注入

```python
def inject_section_context(rag_unit: dict) -> dict:
    """
    用 section_path 注入上下文，而非大 overlap
    """
    section_path = rag_unit.get("section_path", [])

    if section_path:
        # 在 embedding_text 开头注入层级信息
        context_prefix = f"【{' > '.join(section_path)}】"
        rag_unit["embedding_text"] = context_prefix + rag_unit["embedding_text"]

    return rag_unit
```

---

## 7. MinerU 模块复用

### 7.1 复用的模块

| 模块 | 文件路径 | 用途 |
|------|---------|------|
| **Layout 检测** | `model/layout/pp_doclayoutv2.py` | bbox + label + index |
| **公式识别** | `model/mfr/unimernet/` | LaTeX 识别 |
| **表格识别** | `model/table/rec/slanet_plus/` | 无线表格 |
| **表格识别** | `model/table/rec/unet_table/` | 有线表格 |
| **阅读顺序** | `block.index` | **保留 MinerU 的顺序信息!** |
| **中间结构** | `MagicModel` 输出 | **保留 lines/spans/子块关系!** |

### 7.2 保留但简化的模块

| 模块 | 说明 |
|------|------|
| `MagicModel` | 保留其输出结构，用于构建 source_blocks |
| `para_split` | 改用动态切分策略 |
| `discarded_blocks` | **保留输出，便于调试和元数据提取** |

### 7.3 不复用的模块

| 模块 | 原因 |
|------|------|
| OCR 模块 | 原生 PDF 无需 OCR |
| LLM 辅助标题 | 使用规则提取 |
| PDF I/O | 改为内存处理 |

### 7.4 需要自建的模块

| 模块 | 功能 |
|------|------|
| **source_block 构建器** | 从 MinerU 输出构建保留结构的 blocks |
| **section_path 构建器** | 根据标题树构建层级路径 |
| **跨页合并器** | 合并跨页内容 (在切分前!) |
| **rag_unit 派生器** | 从 source_blocks 派生检索单元 |
| **多版本文本生成器** | source_text / display_text / embedding_text |
| **动态切片器** | 按内容类型动态切分 |

---

## 8. 增量更新机制

### 8.1 细粒度变更检测

```python
{
    "doc_id": "doc_001",
    "file_hash": "sha256:full_doc_hash...",
    "page_hashes": [
        "sha256:page_0_hash...",
        "sha256:page_1_hash...",
        ...
    ],
    "block_hashes": {
        "doc_001_block_001": "sha256:block_content_hash...",
        ...
    }
}
```

### 8.2 稳定 chunk 键

```python
def generate_stable_chunk_id(doc_id: str, section_path: list, block_order: int, content_hash: str) -> str:
    """
    生成稳定的 chunk ID，避免页码变化导致全量漂移
    """
    section_key = "_".join(section_path) if section_path else "root"
    return f"{doc_id}_{hashlib.md5(section_key.encode()).hexdigest()[:8]}_{block_order}_{content_hash[:8]}"
```

### 8.3 增量更新流程

```python
def incremental_update(old_doc: dict, new_doc: dict) -> dict:
    """
    增量更新: 只处理变化的部分
    """
    changes = detect_changes(old_doc, new_doc)

    result = {
        "added": [],
        "updated": [],
        "deleted": [],
        "unchanged": []
    }

    for block_id in changes["deleted"]:
        result["deleted"].append(block_id)

    for block_id in changes["added"]:
        result["added"].append(generate_rag_unit(new_doc["source_blocks"][block_id]))

    for block_id in changes["updated"]:
        result["updated"].append(generate_rag_unit(new_doc["source_blocks"][block_id]))

    for block_id in changes["unchanged"]:
        result["unchanged"].append(block_id)

    return result
```

---

## 9. 接口设计

### 9.1 批量导入接口

```python
POST /api/v1/import

Request:
{
    "task_id": "uuid",
    "documents": [...],
    "config": {
        "chunk_strategy": "semantic_first",
        "max_tokens": {
            "text": 350,
            "table": 800,
            "fallback": 512
        },
        "enable_vlm": true,
        "enable_llm_summary": true,
        "output_format": "full"  # full / rag_units_only
    }
}

Response:
{
    "task_id": "uuid",
    "status": "accepted"
}
```

### 9.2 结果获取

```python
GET /api/v1/results/{task_id}

Response:
{
    "task_id": "uuid",
    "status": "completed",
    "result": {
        "source_blocks": [...],
        "rag_units": [...],
        "discarded_blocks": [...],
        "metadata": {...}
    }
}
```

---

## 10. 性能指标

| 指标 | 目标值 | 说明 |
|------|--------|------|
| 单文档处理时间 | < 30s | 10 页 PDF |
| 吞吐量 | > 100 页/分钟 | 批量处理 |
| 内存占用 | < 8 GB | 单文档处理 |
| GPU 显存 | < 12 GB | 单卡运行 |
| LLM 调用 | 按需 | 仅表格/图片/公式，可异步 |

---

## 11. 测试用例

### 11.1 结构保真测试

| 用例 | 输入 | 预期输出 |
|------|------|---------|
| 行内公式 | "文本 $E=mc^2$ 文本" | single rag_unit, latex_spans 保留 |
| 跨页段落 | 两页连续段落 | 合并为 1 个 source_block |
| 表格+caption | 表格带标题脚注 | 单个 table block 含 blocks 子结构 |
| 多栏文档 | 双栏论文 | 按 index 恢复正确阅读顺序 |

### 11.2 切分策略测试

| 用例 | 输入 | 预期输出 |
|------|------|---------|
| 标题块 | "第一章 概述" | 独立 unit，不切分 |
| 长段落 | 800 字段落 | 2-3 个 unit，每个 < 350 tokens |
| 条款块 | "第一条 ... 第二款 ..." | 按条款切分，保留 clause_no |
| 大表格 | 20 行表格 | 整表 unit + 可选行级摘要 |

---

## 12. 后续迭代计划

### Phase 1 (MVP)
- [ ] source_blocks 生成 (保留 MinerU 结构)
- [ ] rag_units 派生
- [ ] 行内公式 span 保留
- [ ] section_path 构建

### Phase 2
- [ ] 跨页合并
- [ ] 动态切分策略
- [ ] 增量更新
- [ ] LLM/VLM 增强

### Phase 3
- [ ] 多语言支持
- [ ] 扫描件 OCR
- [ ] 混合检索优化
- [ ] 答案高亮到 span 级别

---

## 附录 A: 与 v1.0 的关键差异

| 项目 | v1.0 | v1.1 |
|------|------|------|
| 输出模型 | 单层 chunks | source_blocks + rag_units 两层 |
| 流水线顺序 | Layout → 切片 → 合并 | Layout → 合并 → 切片 |
| 行内公式 | 独立成块 | 作为 span 保留 |
| 阅读顺序 | 丢弃，自建 | 保留 block.index |
| 文本字段 | 单一 content | source/display/embedding/summary 多版本 |
| 切分策略 | 固定 512 tokens | 按类型动态切分 |
| section_path | 无 | 必须包含 |
| discarded_blocks | 丢弃 | 保留输出 |

---

*文档版本历史:*
- v1.0 (2026-04-18): 初始版本
- v1.1 (2026-04-18): 重构为两层输出模型，修正流水线顺序，保留 MinerU 中间语义结构
