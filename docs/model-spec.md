# PDF RAG 切片服务 — 视觉模型规格清单

> **目标读者**: 视觉算法工程师、模型算法工程师
> **目的**: 提供当前使用模型的输入输出规格，便于评估和替换优化方案
> **更新日期**: 2026-04-18

---

## 1. 模型总览

| 序号 | 模块 | 当前模型 | 路径 | 调用频率 | 可替换性 |
|------|------|---------|------|---------|---------|
| 1 | Layout 检测 | PP-DocLayoutV2 | `mineru/model/layout/pp_doclayoutv2.py` | 每页 1 次 | 高 |
| 2 | 公式识别 (MFR) | Unimernet | `mineru/model/mfr/unimernet/` | 每个公式 1 次 | 高 |
| 3 | 表格识别 (无线) | SLANet-Plus | `mineru/model/table/rec/slanet_plus/` | 每个表格 1 次 | 高 |
| 4 | 表格识别 (有线) | UNet-Table | `mineru/model/table/rec/unet_table/` | 每个表格 1 次 | 高 |
| 5 | OCR 文本检测 | PaddleOCR-Det | `mineru/model/ocr/` | 按需 | 中 |
| 6 | OCR 文本识别 | PaddleOCR-Rec | `mineru/model/ocr/` | 按需 | 中 |
| 7 | 页面方向分类 | PaddleOrientationCls | `mineru/model/ori_cls/` | 每个表格 1 次 | 中 |
| 8 | VLM | vLLM 服务 | `mineru/model/vlm/` | 每张图片 1 次 | 高 |

---

## 2. 详细规格 — 核心模型

### 2.1 Layout 检测模型 (PP-DocLayoutV2)

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | PP-DocLayoutV2 |
| 框架 | PyTorch + Transformers |
| 输入尺寸 | 800×800 (可配置) |
| 设备 | GPU/CPU |

#### 输入规格
```python
# 输入类型
image: Union[np.ndarray, Image.Image]  # 单张图片

# 批量输入
images: List[Union[np.ndarray, Image.Image]]  # 图片列表
batch_size: int = 1  # 批大小
```

#### 输出规格
```python
# 输出类型: List[Dict]
[
    {
        "cls_id": int,      # 类别 ID (0-24)
        "label": str,       # 类别名称
        "score": float,     # 置信度 (0.0-1.0)
        "bbox": List[int],  # [xmin, ymin, xmax, ymax]
        "index": int,       # 阅读顺序索引
    },
    ...
]
```

#### 支持的类别标签 (25 类)
```python
PP_DOCLAYOUT_V2_LABELS = [
    "abstract",           # 0  论文摘要
    "algorithm",          # 1  算法
    "aside_text",         # 2  页边注文本
    "chart",              # 3  图表
    "content",            # 4  目录块
    "display_formula",    # 5  独立公式 ⭐
    "doc_title",          # 6  文章标题 ⭐
    "figure_title",       # 7  图表标题 (caption)
    "footer",             # 8  页脚文本 ⭐ (discard)
    "footer_image",       # 9  页脚图片
    "footnote",           # 10 页脚注释
    "formula_number",     # 11 公式编号
    "header",             # 12 页眉文本 ⭐ (discard)
    "header_image",       # 13 页眉图片
    "image",              # 14 图片 ⭐
    "inline_formula",     # 15 行内公式 ⭐
    "number",             # 16 页码 ⭐ (discard)
    "paragraph_title",    # 17 段落标题 ⭐
    "reference",          # 18 参考文献块
    "reference_content",  # 19 参考文献内容
    "seal",               # 20 印章
    "table",              # 21 表格 ⭐
    "text",               # 22 一般文本 ⭐
    "vertical_text",      # 23 竖排文本
    "vision_footnote",    # 24 图表脚注
]

# ⭐ = 核心类别，必须支持
```

#### 关键输出字段用途
| 字段 | 用途 | 后续处理 |
|------|------|---------|
| `label` | 确定块类型 | 用于选择不同处理策略 |
| `bbox` | 位置信息 | 用于裁剪、高亮、跨页合并判断 |
| `index` | 阅读顺序 | 用于恢复正确的阅读顺序 |
| `score` | 置信度 | 用于过滤低质量检测结果 |

#### 替换模型要求
- **必须输出**: `bbox` (4 个坐标) + `label` (类别) + `index` (阅读顺序)
- **类别覆盖**: 至少支持 `text`, `table`, `image`, `display_formula`, `inline_formula`, `doc_title`, `paragraph_title`
- **阅读顺序**: 必须提供阅读顺序索引，用于多栏/混排文档

---

### 2.2 公式识别模型

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | Unimernet |
| 框架 | PyTorch + HuggingFace |
| 输入 | 公式区域图片 |

#### 输入规格
```python
# 输入类型
mfd_res: List[Dict]  # 公式检测结果 (来自 Layout)
[
    {
        "label": "inline_formula" | "display_formula",
        "bbox": [xmin, ymin, xmax, ymax],
    },
    ...
]

image: np.ndarray  # 完整页面图片 (H, W, 3)
```

#### 输出规格
```python
# 输出类型: List[Dict]
[
    {
        "label": "inline_formula" | "display_formula",
        "bbox": [xmin, ymin, xmax, ymax],
        "latex": str,  # ⭐ 核心: LaTeX 代码
        "score": float,
    },
    ...
]
```

#### 关键输出字段用途
| 字段 | 用途 | 后续处理 |
|------|------|---------|
| `latex` | LaTeX 代码 | 用于 `display_text` (包裹 `$...$`) 和 `embedding_text` (归一化) |
| `bbox` | 位置信息 | 用于精确高亮定位 |
| `label` | 公式类型 | 行内公式不独立成块，独立公式独立成块 |

#### 替换模型要求
- **必须输出**: `latex` 字符串 (标准 LaTeX 语法)
- **支持类型**: 行内公式 + 独立公式
- **精度要求**: 常见数学公式、希腊字母、上下标、分数、矩阵等

---

### 2.3 表格识别模型 (SLANet-Plus / UNet-Table)

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | SLANet-Plus (无线表格) / UNet-Table (有线表格) |
| 框架 | PaddleOCR / PyTorch |
| 输入 | 表格区域图片 + OCR 结果 |

#### 输入规格
```python
# 输入类型
img: np.ndarray  # 表格区域图片 (H, W, 3)

ocr_result: List[List]  # OCR 检测+识别结果
[
    [
        [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],  # 文本框四点坐标
        ("文本内容", 置信度),
    ],
    ...
]
```

#### 输出规格
```python
@dataclass
class PaddleTableOutput:
    pred_html: str              # ⭐ 核心: HTML 表格代码
    cell_bboxes: np.ndarray     # 单元格边界框 (N, 4)
    logic_points: np.ndarray    # 逻辑坐标 (行/列关系)
    elapse: float               # 处理耗时
```

#### 关键输出字段用途
| 字段 | 用途 | 后续处理 |
|------|------|---------|
| `pred_html` | HTML 表格 | 转换为 Markdown，用于 `source_text` |
| `cell_bboxes` | 单元格位置 | 用于单元格级高亮 (可选) |
| `logic_points` | 逻辑结构 | 用于跨页表格合并判断 |

#### 替换模型要求
- **必须输出**: `pred_html` (标准 HTML 表格语法)
- **支持类型**: 有线表格 + 无线表格
- **复杂表格**: 支持合并单元格、嵌套表格

---

### 2.4 OCR 模型 (PaddleOCR)

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | PaddleOCR (检测 + 识别) |
| 框架 | PaddleOCR / ONNX |
| 用途 | 表格内文字识别、扫描件 OCR (非主路径) |

#### 输入规格
```python
# 输入类型
img: np.ndarray  # 图片 (H, W, 3) BGR 格式
```

#### 输出规格
```python
# 输出类型: List[List]
[
    [
        [[x1,y1], [x2,y2], [x3,y3], [x4,y4]],  # 文本框四点坐标
        ("文本内容", 置信度),
    ],
    ...
]
```

#### 关键输出字段用途
| 字段 | 用途 | 后续处理 |
|------|------|---------|
| 四点坐标 | 文本位置 | 用于表格单元格匹配 |
| 文本内容 | OCR 识别结果 | 用于表格 HTML 生成 |

#### 替换模型要求
- **必须输出**: 文本框坐标 + 文本内容 + 置信度
- **语言支持**: 中文 (当前项目约束)
- **倾斜文本**: 支持四点坐标表示

---

### 2.5 页面方向分类模型

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | PaddleOrientationClassification |
| 框架 | ONNX Runtime |
| 输入尺寸 | 224×224 |
| 用途 | 表格旋转检测 |

#### 输入规格
```python
# 输入类型
input_img: Union[Image.Image, np.ndarray]  # 图片
```

#### 输出规格
```python
# 输出类型: str
rotate_label: "0" | "90" | "180" | "270"  # 旋转角度
```

#### 替换模型要求
- **必须输出**: 旋转角度 (0/90/180/270)
- **触发条件**: 仅在竖版文档且检测到大量竖向文本时触发

---

### 2.6 VLM 模型

#### 基本信息
| 项目 | 说明 |
|------|------|
| 模型名称 | MinerU2.5-Pro-2604-1.2B (可配置) |
| 框架 | vLLM / LMdeploy |
| 用途 | 图片内容描述 |

#### 输入规格
```python
# 输入类型
image: np.ndarray | str  # 图片或图片路径
prompt: str              # 描述提示词
```

#### 输出规格
```python
# 输出类型: str
image_description_text: str  # 图片内容描述
```

#### 关键输出字段用途
| 字段 | 用途 | 后续处理 |
|------|------|---------|
| `image_description_text` | 图片描述 | 用于 `rag_unit.embedding_text` 增强检索 |

#### 替换模型要求
- **必须支持**: 图片 + 文本多模态输入
- **输出**: 自然语言描述
- **语言**: 中文

---

## 3. 模型调用链路

```
┌─────────────────────────────────────────────────────────────────┐
│                    PDF 页面图片                                   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│              1. Layout 检测 (PP-DocLayoutV2)                     │
│    输入: 页面图片                                                 │
│    输出: List[{label, bbox, index, score}]                       │
└─────────────────────────────────────────────────────────────────┘
                              │
          ┌───────────────────┼───────────────────┐
          ▼                   ▼                   ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│ 2a. 公式识别    │  │ 2b. 表格识别    │  │ 2c. 图片描述    │
│ (Unimernet)     │  │ (SLANet/UNet)   │  │ (VLM)          │
│ 输入: 公式区域   │  │ 输入: 表格区域   │  │ 输入: 图片区域  │
│ 输出: latex     │  │ 输出: HTML      │  │ 输出: 描述文本  │
└─────────────────┘  └─────────────────┘  └─────────────────┘
```

---

## 4. 替换模型评估标准

### 4.1 必须满足的条件

| 条件 | 说明 |
|------|------|
| 输出兼容 | 输出字段必须与当前规格一致 |
| 性能要求 | 单页处理 < 1s (Layout)、单个对象 < 0.5s (其他) |
| 内存约束 | GPU 显存 < 12GB (单卡运行) |
| 类别覆盖 | 必须支持核心类别 (见各模型规格) |

### 4.2 优先考虑的优化方向

| 优化方向 | 当前问题 | 期望改进 |
|---------|---------|---------|
| 速度 | 大文档处理慢 | 批处理优化、模型轻量化 |
| 精度 | 复杂表格/公式识别率低 | 提升识别准确率 |
| 跨页合并 | 表格跨页合并判断依赖启发式规则 | 基于视觉的连续性判断 |
| 阅读顺序 | 多栏/混排文档顺序恢复 | 更鲁棒的阅读顺序模型 |

### 4.3 测试评估流程

```python
# 1. 单元测试
# - 对比新旧模型输出字段一致性
# - 对比处理速度
# - 对比识别精度 (golden dataset)

# 2. 集成测试
# - 替换模型后运行完整 pipeline
# - 验证 rag_unit 输出正确性
# - 对比端到端处理时间

# 3. 回归测试
# - 使用脱敏 PDF 样本集
# - 对比 source_blocks / rag_units 结构
# - 人工抽检输出质量
```

---

## 5. 接口适配层设计

为便于模型替换，建议在业务代码中通过适配器调用：

```python
# 示例: Layout 模型适配器接口
from typing import Protocol, List, Dict
from abc import abstractmethod

class LayoutModelAdapter(Protocol):
    """Layout 检测模型适配器接口"""

    @abstractmethod
    def predict(
        self,
        image: np.ndarray,
    ) -> List[Dict]:
        """
        输入: 页面图片
        输出: [
            {
                "cls_id": int,
                "label": str,
                "score": float,
                "bbox": List[int],  # [xmin, ymin, xmax, ymax]
                "index": int,       # 阅读顺序
            },
            ...
        ]
        """
        ...

    @abstractmethod
    def batch_predict(
        self,
        images: List[np.ndarray],
        batch_size: int = 1,
    ) -> List[List[Dict]]:
        """批量预测"""
        ...


# 当前实现
class PPDocLayoutV2Adapter:
    def __init__(self, weight: str, device: str = "cuda"):
        from mineru.model.layout.pp_doclayoutv2 import PPDocLayoutV2LayoutModel
        self.model = PPDocLayoutV2LayoutModel(weight=weight, device=device)

    def predict(self, image: np.ndarray) -> List[Dict]:
        return self.model.predict(image)

    def batch_predict(self, images: List[np.ndarray], batch_size: int = 1) -> List[List[Dict]]:
        return self.model.batch_predict(images, batch_size=batch_size)


# 替换实现示例
class NewLayoutModelAdapter:
    def __init__(self, weight: str, device: str = "cuda"):
        # 加载新模型
        ...

    def predict(self, image: np.ndarray) -> List[Dict]:
        # 调用新模型，转换为统一输出格式
        raw_output = self.new_model(image)
        return self._convert_output(raw_output)

    def _convert_output(self, raw_output) -> List[Dict]:
        # 格式转换逻辑
        ...
```

---

## 6. 附录

### 6.1 类别 ID 与标签映射表

| cls_id | label | 核心类别 | 说明 |
|--------|-------|---------|------|
| 5 | display_formula | ✓ | 独立公式 |
| 6 | doc_title | ✓ | 文章标题 |
| 8 | footer | ✗ | 页脚 (discard) |
| 12 | header | ✗ | 页眉 (discard) |
| 14 | image | ✓ | 图片 |
| 15 | inline_formula | ✓ | 行内公式 |
| 16 | number | ✗ | 页码 (discard) |
| 17 | paragraph_title | ✓ | 段落标题 |
| 21 | table | ✓ | 表格 |
| 22 | text | ✓ | 一般文本 |

### 6.2 性能基准

| 模型 | 单次调用耗时 | 批处理加速比 |
|------|------------|-------------|
| Layout | ~200ms | 2-3x |
| MFR | ~50ms/公式 | 3-5x |
| Table | ~300ms | 2-3x |
| VLM | ~500ms | N/A |

### 6.3 参考链接

- [PP-DocLayoutV2 论文](https://arxiv.org/)
- [Unimernet GitHub](https://github.com/)
- [PaddleOCR 文档](https://github.com/PaddlePaddle/PaddleOCR)
- [vLLM 文档](https://docs.vllm.ai/)
