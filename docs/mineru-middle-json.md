# MinerU 中间格式 (middle_json) 结构说明

> 本文档说明 PDF 解析输出的中间格式结构，便于后续处理和转换。

## 1. middle_json 顶层结构

```python
{
    "pdf_info": [
        # 每个元素代表一页
        {
            "preproc_blocks": [...],   # 主要内容块
            "discarded_blocks": [...], # 丢弃块 (页眉页脚等)
            "page_idx": 0,
            "page_size": [width, height]
        }
    ],
    "_backend": "pipeline",
    "_version_name": "x.x.x"
}
```

## 2. Block 结构

### 2.1 通用字段

```python
{
    "type": "text",           # 块类型，见 BlockType 枚举
    "bbox": [x0, y0, x1, y1], # 边界框坐标
    "index": 1,               # 阅读顺序索引
    "score": 0.95             # 置信度
}
```

### 2.2 各类型 Block 结构

#### 文本块 (text, title, abstract, etc.)

```python
{
    "type": "text",
    "bbox": [100, 200, 500, 250],
    "index": 1,
    "lines": [
        {
            "bbox": [100, 200, 500, 220],
            "spans": [
                {
                    "type": "text",
                    "content": "这是一段文本",
                    "bbox": [100, 200, 200, 220],
                    "score": 0.98
                },
                {
                    "type": "inline_equation",
                    "content": "E = mc^2",
                    "bbox": [200, 200, 250, 220],
                    "score": 0.95
                }
            ]
        }
    ]
}
```

#### 独立公式块 (interline_equation)

```python
{
    "type": "interline_equation",
    "bbox": [100, 300, 400, 350],
    "index": 2,
    "lines": [
        {
            "bbox": [100, 300, 400, 350],
            "spans": [
                {
                    "type": "interline_equation",
                    "content": "\\frac{d}{dx}f(x) = f'(x)",  # LaTeX 格式
                    "bbox": [100, 300, 400, 350]
                }
            ]
        }
    ]
}
```

#### 图片块 (image)

```python
{
    "type": "image",
    "bbox": [100, 400, 400, 600],
    "index": 3,
    "blocks": [  # 包含子块
        {
            "type": "image_body",
            "bbox": [100, 400, 400, 550],
            "index": 3
        },
        {
            "type": "image_caption",
            "bbox": [100, 550, 400, 600],
            "index": 4,
            "lines": [...]
        }
    ]
}
```

#### 表格块 (table)

```python
{
    "type": "table",
    "bbox": [100, 700, 500, 900],
    "index": 5,
    "blocks": [
        {
            "type": "table_body",
            "bbox": [100, 700, 500, 850],
            "html": "<table><tr><td>...</td></tr></table>",
            "index": 5
        },
        {
            "type": "table_caption",
            "bbox": [100, 850, 500, 875],
            "lines": [...],
            "index": 6
        },
        {
            "type": "table_footnote",
            "bbox": [100, 875, 500, 900],
            "lines": [...],
            "index": 7
        }
    ]
}
```

---

## 3. Span 类型说明

| type | 说明 | content 格式 |
|------|------|-------------|
| `text` | 普通文本 | 字符串 |
| `inline_equation` | 行内公式 | LaTeX 字符串 |
| `interline_equation` | 独立公式 | LaTeX 字符串 |
| `image` | 图片 | 图片路径或 base64 |
| `table` | 表格 | HTML 字符串 |
| `hyperlink` | 超链接 | URL |
| `seal` | 印章 | OCR 识别文本列表 |

---

## 4. BlockType 完整枚举

```python
# 来源: mineru/utils/enum_class.py

class BlockType:
    # 内容块
    TEXT = 'text'
    TITLE = 'title'
    INTERLINE_EQUATION = 'interline_equation'
    IMAGE = 'image'
    TABLE = 'table'
    CHART = 'chart'
    CODE = 'code'

    # 子块类型
    IMAGE_BODY = 'image_body'
    IMAGE_CAPTION = 'image_caption'
    IMAGE_FOOTNOTE = 'image_footnote'
    TABLE_BODY = 'table_body'
    TABLE_CAPTION = 'table_caption'
    TABLE_FOOTNOTE = 'table_footnote'

    # 特殊内容
    ABSTRACT = 'abstract'
    DOC_TITLE = 'doc_title'
    PARAGRAPH_TITLE = 'paragraph_title'
    REF_TEXT = 'ref_text'
    SEAL = 'seal'

    # 丢弃类型
    HEADER = 'header'
    FOOTER = 'footer'
    PAGE_NUMBER = 'page_number'
    ASIDE_TEXT = 'aside_text'
    PAGE_FOOTNOTE = 'page_footnote'


class ContentType:
    TEXT = 'text'
    IMAGE = 'image'
    TABLE = 'table'
    CHART = 'chart'
    INTERLINE_EQUATION = 'interline_equation'
    INLINE_EQUATION = 'inline_equation'
    HYPERLINK = 'hyperlink'
    SEAL = 'seal'
```

---

## 5. Layout 到 Block 的映射关系

```python
# 来源: pipeline_magic_model.py:19-43

PP_DOCLAYOUT_V2_LABELS_TO_BLOCK_TYPES = {
    "abstract": BlockType.ABSTRACT,
    "algorithm": BlockType.CODE,
    "aside_text": BlockType.ASIDE_TEXT,
    "chart": BlockType.CHART,
    "content": BlockType.INDEX,
    "display_formula": BlockType.INTERLINE_EQUATION,
    "doc_title": BlockType.DOC_TITLE,
    "figure_title": BlockType.CAPTION,
    "footer": BlockType.FOOTER,
    "footer_image": BlockType.FOOTER,
    "footnote": BlockType.PAGE_FOOTNOTE,
    "formula_number": BlockType.FORMULA_NUMBER,
    "header": BlockType.HEADER,
    "header_image": BlockType.HEADER,
    "image": BlockType.IMAGE,
    "number": BlockType.PAGE_NUMBER,
    "paragraph_title": BlockType.PARAGRAPH_TITLE,
    "reference_content": BlockType.REF_TEXT,
    "seal": BlockType.SEAL,
    "table": BlockType.TABLE,
    "text": BlockType.TEXT,
    "vertical_text": BlockType.VERTICAL_TEXT,
    "vision_footnote": BlockType.FOOTNOTE,
}
```

---

## 6. 公式处理关键代码位置

### 6.1 行内公式提取

**位置**: `pipeline_magic_model.py:163-168`

```python
@staticmethod
def __is_inline_formula_block(layout_det: dict) -> bool:
    return (
        layout_det.get("label") == "inline_formula"
        or layout_det.get("cls_id") == 15
    )
```

### 6.2 行内公式后处理

**位置**: `pipeline_magic_model.py:299-311`

```python
def __post_process(self):
    for layout_det in layout_dets:
        if self.__is_inline_formula_block(layout_det):
            layout_det.pop("index", None)
            self.page_inline_formula.append({
                "bbox": layout_det["bbox"],
                "type": ContentType.INLINE_EQUATION,
                "content": layout_det["latex"],
                "score": layout_det["score"],
            })
```

### 6.3 公式编号合并

**位置**: `pipeline_analyze.py:169-204`

```python
def _append_formula_number_tag(equation_block, formula_number_block):
    """将公式编号合并到 LaTeX 中"""
    equation_span = _get_interline_equation_span(equation_block)
    tag_content = _normalize_formula_tag_content(
        _extract_text_from_block(formula_number_block)
    )
    if equation_span is not None:
        formula = equation_span.get("content", "")
        equation_span["content"] = f"{formula}\\tag{{{tag_content}}}"
```

---

## 7. 表格处理关键代码位置

### 7.1 表格区域提取

**位置**: `batch_analyze.py:379-413`

```python
ocr_res_list, table_res_list, single_page_mfdetrec_res = (
    get_res_list_from_layout_res(layout_res)
)

for table_res in table_res_list:
    # 获取表格 crop
    wireless_table_img = get_crop_table_img(scale=1)
    wired_table_img = get_crop_table_img(scale=10/3)  # 高分辨率
```

### 7.2 表格分类

**位置**: `batch_analyze.py:436-456`

```python
# 表格分类
table_cls_model = atom_model_manager.get_atom_model(
    atom_model_name=AtomicModel.TableCls,
)
table_cls_model.batch_predict(table_res_list_all_page,
                              batch_size=TABLE_Wired_Wireless_CLS_BATCH_SIZE)

# 根据分类结果选择模型
if table_res_dict["table_res"]["cls_label"] == AtomicModel.WiredTable:
    # 使用有线表格模型
    html = wired_table_model.predict(...)
else:
    # 使用无线表格模型
    html = wireless_table_model.predict(...)
```

### 7.3 表格内嵌对象

**位置**: `batch_analyze.py:215-301`

```python
def _extract_table_inline_objects(cls, layout_res, np_img, formula_enable):
    """提取表格内的公式和图片"""
    for layout_item in layout_res:
        label = layout_item.get("label")
        if label not in {"image", "inline_formula", "display_formula"}:
            continue

        # 检查是否在表格内
        if cls._is_point_in_bbox(item_center, table_bbox):
            # 转换为表格内的相对坐标
            rel_overlap_bbox = cls._bbox_to_relative_bbox(overlap_bbox, table_bbox)

            if label == "image":
                content = f'<img src="{image_src}"/>'
            else:
                content = f"<eq>{html.escape(latex)}</eq>"
```

---

## 8. 中间格式转 Markdown 示例

```python
def block_to_markdown(block: dict) -> str:
    """将 block 转换为 markdown"""
    block_type = block.get("type")

    if block_type == "text":
        lines = block.get("lines", [])
        return " ".join(
            span.get("content", "")
            for line in lines
            for span in line.get("spans", [])
        )

    elif block_type == "title":
        level = block.get("level", 1)
        text = extract_text(block)
        return f"{'#' * level} {text}"

    elif block_type == "interline_equation":
        latex = extract_latex(block)
        return f"\n$$\n{latex}\n$$\n"

    elif block_type == "image":
        # 找到 image_body
        for sub in block.get("blocks", []):
            if sub.get("type") == "image_body":
                return f"![image]({sub.get('image_path', '')})"

    elif block_type == "table":
        for sub in block.get("blocks", []):
            if sub.get("type") == "table_body":
                return sub.get("html", "")

    elif block_type == "code":
        lang = block.get("guess_lang", "")
        code = extract_text(block)
        return f"```{lang}\n{code}\n```"

    return ""
```

---

## 9. 关键数据结构速查

### 9.1 Layout 检测输出

```python
[
    {
        "cls_id": 5,                    # 类别 ID
        "label": "display_formula",     # 类别名称
        "score": 0.95,                  # 置信度
        "bbox": [100, 200, 400, 300],   # 边界框
        "index": 1,                     # 阅读顺序
        "latex": "E=mc^2"               # 公式识别结果 (如果是公式)
    },
    ...
]
```

### 9.2 OCR 输出

```python
[
    [
        [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],  # 四边形坐标
        ("识别文本", 0.95)                       # 文本和置信度
    ],
    ...
]
```

### 9.3 表格输出

```python
{
    "bbox": [100, 200, 500, 400],
    "html": "<table><tr><td>单元格</td></tr></table>",
    "rotate_label": "0"  # 旋转角度
}
```

---

*文档生成时间: 2026-04-18*
