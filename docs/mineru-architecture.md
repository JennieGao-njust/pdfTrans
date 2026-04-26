# MinerU PDF 解析架构分析

> 本文档梳理 MinerU (magic-pdf) 的 PDF 解析到中间格式的核心调用链路，为后续高并发改造提供参考。

## 1. 核心调用链路

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              入口层                                          │
│  doc_analyze_streaming() → batch_image_analyze() → ModelSingleton           │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                           BatchAnalyze (核心推理)                            │
│  batch_analyze.py:304                                                       │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐        │
│  │   Layout    │→│   Formula   │→│    OCR      │→│   Table     │        │
│  │   Model     │  │   (MFR)     │  │   Model     │  │   Models    │        │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘        │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                          后处理层 (MagicModel)                               │
│  pipeline_magic_model.py:17                                                 │
│  __post_process() → _optimize_formula_number_blocks() → para_split()       │
└─────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                            输出: middle_json                                 │
│  {"pdf_info": [{"preproc_blocks": [...], "discarded_blocks": [...]}]}      │
└─────────────────────────────────────────────────────────────────────────────┘
```

## 2. 详细流程图 (Mermaid)

```mermaid
flowchart TB
    subgraph Entry["入口层"]
        A[doc_analyze_streaming<br/>pipeline_analyze.py:140]
        B[batch_image_analyze<br/>pipeline_analyze.py:295]
    end

    subgraph ModelInit["模型初始化 (单例)"]
        C[ModelSingleton<br/>pipeline_analyze.py:33]
        D[AtomModelSingleton<br/>model_init.py:116]
    end

    subgraph CoreInference["核心推理 BatchAnalyze"]
        E[BatchAnalyze.__call__<br/>batch_analyze.py:304]
    end

    subgraph LayoutModel["Layout 检测"]
        F[PPDocLayoutV2LayoutModel<br/>pp_doclayoutv2.py:888]
        F1[输出: bbox + label + score<br/>display_formula/inline_formula/table]
    end

    subgraph FormulaPipeline["公式处理链路"]
        G1{公式类型判断}
        G2[display_formula<br/>独立公式]
        G3[inline_formula<br/>行内公式]
        G4[MFR Model<br/>Unimernet/FormulaRecognizer<br/>输出 LaTeX]
        G5[Mask 行内公式区域<br/>避免 OCR 干扰]
    end

    subgraph TablePipeline["表格处理链路"]
        H1[表格区域 crop]
        H2[ImgOrientationCls<br/>图像方向分类]
        H3[TableCls<br/>有线/无线分类]
        H4{有线表格?}
        H5[WiredTable<br/>UnetTableModel]
        H6[WirelessTable<br/>PaddleTableModel]
        H7[表格内 OCR<br/>PaddleOCR]
        H8[输出: HTML + bbox]
    end

    subgraph OCRPipeline["OCR 处理"]
        I1[PytorchPaddleOCR]
        I2[文本区域检测]
        I3[文本识别]
    end

    subgraph PostProcess["后处理 MagicModel"]
        J[MagicModel<br/>pipeline_magic_model.py:17]
        J1[__post_process<br/>处理 inline_formula]
        J2[_optimize_formula_number_blocks<br/>公式编号合并]
        J3[para_split<br/>段落分割]
        J4[输出 middle_json]
    end

    A --> C
    B --> C
    C --> D
    D --> E

    E --> F
    F --> F1

    F1 --> G1
    G1 -->|cls_id=5| G2
    G1 -->|cls_id=15| G3
    G2 --> G4
    G3 --> G5
    G5 --> G4

    F1 -->|cls_id=21| H1
    H1 --> H2
    H2 --> H3
    H3 --> H4
    H4 -->|是| H5
    H4 -->|否| H6
    H5 --> H7
    H6 --> H7
    H7 --> H8

    F1 -->|text block| I1
    I1 --> I2
    I2 --> I3

    G4 --> J
    H8 --> J
    I3 --> J

    J --> J1 --> J2 --> J3 --> J4

    style Entry fill:#e1f5fe
    style CoreInference fill:#fff3e0
    style LayoutModel fill:#f3e5f5
    style FormulaPipeline fill:#e8f5e9
    style TablePipeline fill:#fce4ec
    style PostProcess fill:#e0f2f1
```

## 3. 关键源文件索引

| 模块 | 文件路径 | 核心类/函数 |
|------|---------|------------|
| 入口 | `mineru/backend/pipeline/pipeline_analyze.py` | `doc_analyze_streaming()`, `batch_image_analyze()` |
| 批处理推理 | `mineru/backend/pipeline/batch_analyze.py` | `BatchAnalyze` |
| 模型初始化 | `mineru/backend/pipeline/model_init.py` | `AtomModelSingleton`, `MineruPipelineModel` |
| Layout 检测 | `mineru/model/layout/pp_doclayoutv2.py` | `PPDocLayoutV2LayoutModel` |
| 公式识别 | `mineru/model/mfr/unimernet/Unimernet.py` | `UnimernetModel` |
| 公式识别 (备选) | `mineru/model/mfr/pp_formulanet_plus_m/predict_formula.py` | `FormulaRecognizer` |
| 表格识别 (有线) | `mineru/model/table/rec/unet_table/main.py` | `UnetTableModel` |
| 表格识别 (无线) | `mineru/model/table/rec/slanet_plus/main.py` | `PaddleTableModel` |
| OCR | `mineru/model/ocr/pytorch_paddle.py` | `PytorchPaddleOCR` |
| 后处理 | `mineru/backend/pipeline/pipeline_magic_model.py` | `MagicModel` |
| 中间格式转换 | `mineru/backend/pipeline/model_json_to_middle_json.py` | `finalize_middle_json()` |
| 类型枚举 | `mineru/utils/enum_class.py` | `BlockType`, `ContentType` |

## 4. Layout 检测输出标签

`PPDocLayoutV2LayoutModel` 输出的 25 种标签 (定义于 `pp_doclayoutv2.py:33-59`):

| cls_id | label | 说明 | 后续处理 |
|--------|-------|------|---------|
| 0 | abstract | 摘要 | 直接输出 |
| 1 | algorithm | 算法块 | 代码处理 |
| 2 | aside_text | 页边注 | 丢弃 |
| 3 | chart | 图表 | 截图保存 |
| 4 | content | 目录内容 | 直接输出 |
| 5 | **display_formula** | 独立公式 | MFR → LaTeX |
| 6 | doc_title | 文档标题 | 标题处理 |
| 7 | figure_title | 图片标题 | Caption 关联 |
| 8 | footer | 页脚 | 丢弃 |
| 9 | footer_image | 页脚图片 | 丢弃 |
| 10 | footnote | 页脚注释 | 丢弃 |
| 11 | **formula_number** | 公式编号 | 合并到公式 |
| 12 | header | 页眉 | 丢弃 |
| 13 | header_image | 页眉图片 | 丢弃 |
| 14 | image | 图片 | 截图保存 |
| 15 | **inline_formula** | 行内公式 | MFR → LaTeX + Mask |
| 16 | number | 页码 | 丢弃 |
| 17 | paragraph_title | 段落标题 | 标题处理 |
| 18 | reference | 参考文献框 | 列表处理 |
| 19 | reference_content | 参考文献内容 | 列表项处理 |
| 20 | seal | 印章 | OCR 识别 |
| 21 | **table** | 表格 | 表格识别 → HTML |
| 22 | text | 普通文本 | OCR 识别 |
| 23 | vertical_text | 竖排文本 | 竖向 OCR |
| 24 | vision_footnote | 图表脚注 | Caption 关联 |

---

## 5. 公式 (Formula) 处理逻辑

### 5.1 两种公式类型的区分

| 类型 | cls_id | 特征 | 边界处理 |
|------|--------|------|---------|
| `display_formula` | 5 | 独立成行，较大 | Layout bbox 直接截图 |
| `inline_formula` | 15 | 嵌入文本行内 | Layout bbox + Mask OCR 区域 |

### 5.2 行内公式 Mask 机制

**问题**: 行内公式区域如果走 OCR，会产生乱码或错误识别。

**解决方案** (`batch_analyze.py:87-94`):

```python
def _get_masked_det_image(self, bgr_image, mask_boxes):
    """将行内公式区域填充白色，避免 OCR 检测"""
    if not self.mask_inline_formula_for_ocr_det:
        return bgr_image
    return self._apply_mask_boxes_to_image(bgr_image, mask_boxes)

def _apply_mask_boxes_to_image(self, bgr_image, mask_boxes):
    masked_image = bgr_image.copy()
    for mask_box in mask_boxes:
        bbox = mask_box.get("bbox")
        x0, y0, x1, y1 = int_bbox
        masked_image[y0:y1, x0:x1] = 255  # 白色填充
    return masked_image
```

### 5.3 公式编号合并

**位置**: `pipeline_analyze.py:177-204`

**逻辑**:
1. 检测到 `formula_number` 块
2. 查找相邻的 `display_formula` 块
3. 将编号作为 `\tag{}` 合并到公式的 LaTeX 中

```python
def _append_formula_number_tag(equation_block, formula_number_block):
    equation_span["content"] = f"{formula}\\tag{{{tag_content}}}"
```

### 5.4 公式识别模型选择

通过环境变量 `MINERU_FORMULA_CH_SUPPORT` 切换:

| 环境变量值 | 模型 | 特点 |
|-----------|------|------|
| `False` (默认) | `unimernet_small` | 英文公式，速度快 |
| `True` | `pp_formulanet_plus_m` | 支持中文公式 |

---

## 6. 表格 (Table) 处理逻辑

### 6.1 处理流程

```
Layout 检测 table bbox
        │
        ▼
   crop 表格区域
        │
        ▼
   ImgOrientationCls (图像方向分类)
        │
        ▼
   TableCls (有线/无线分类)
        │
   ┌────┴────┐
   ▼         ▼
有线表格   无线表格
   │         │
   ▼         ▼
UnetTable  SlanetPlus
   │         │
   └────┬────┘
        │
        ▼
   表格内 OCR 检测
        │
        ▼
   输出 HTML
```

### 6.2 有线表格 vs 无线表格

| 类型 | 模型 | 适用场景 | 输入 |
|------|------|---------|------|
| 有线表格 | `UnetTableModel` | 有明显边框线的表格 | 高分辨率 crop (scale=10/3) |
| 无线表格 | `PaddleTableModel` | 无边框或虚线边框表格 | 普通分辨率 crop (scale=1) |

### 6.3 表格内嵌对象处理

**位置**: `batch_analyze.py:215-301`

表格区域内的 `inline_formula` 和 `image` 会被特殊处理:
- 提取相对表格的 bbox
- 公式转为 `<eq>latex</eq>` 标签
- 图片转为 base64 内嵌

---

## 7. 可剥离模块分析

### 7.1 ✅ 直接复用 (无状态、线程安全)

| 模块 | 文件路径 | 说明 |
|------|---------|------|
| **Layout 模型** | `model/layout/pp_doclayoutv2.py` | 纯推理，支持 `batch_predict` |
| **MFR 公式识别** | `model/mfr/unimernet/` | 支持 batch，无状态 |
| **MFR 公式识别 (中文)** | `model/mfr/pp_formulanet_plus_m/` | 支持 batch，无状态 |
| **有线表格模型** | `model/table/rec/unet_table/` | 纯 ONNX 推理 |
| **无线表格模型** | `model/table/rec/slanet_plus/` | 纯 ONNX 推理 |
| **表格方向分类** | `model/table/cls/paddle_table_cls.py` | 纯 ONNX 推理 |
| **图像方向分类** | `model/ori_cls/paddle_ori_cls.py` | 纯 ONNX 推理 |
| **OCR** | `model/ocr/pytorch_paddle.py` | 支持 batch 推理 |

### 7.2 ⚠️ 需要改造

| 模块 | 问题 | 改造建议 |
|------|------|---------|
| `AtomModelSingleton` | 全局锁 `PIPELINE_MODEL_INIT_LOCK` | 改为连接池模式或进程级共享 |
| `BatchAnalyze` | 内部有 tqdm 进度条、显存清理 | 移除进度条，显存管理外置 |
| `MagicModel` | 单页处理逻辑与 PDF I/O 耦合 | 只保留 bbox 过滤和类型映射逻辑 |
| `doc_analyze_streaming` | 文件 I/O、流式处理耦合 | 重写为纯内存 API |

### 7.3 ❌ 高并发场景不需要

| 模块 | 原因 |
|------|------|
| PDF 加载逻辑 | 外部预处理完成 |
| `para_split` 段落分割 | 可作为后处理异步执行 |
| LLM 辅助标题识别 | 耗时且非必需 |
| 图片写入 `image_writer` | 改为内存/对象存储 |

---

## 8. 最简调用示例 (剥离后)

```python
import numpy as np
from PIL import Image

from mineru.model.layout.pp_doclayoutv2 import PPDocLayoutV2LayoutModel
from mineru.model.mfr.unimernet.Unimernet import UnimernetModel
from mineru.model.ocr.pytorch_paddle import PytorchPaddleOCR
from mineru.model.table.rec.slanet_plus.main import PaddleTableModel
from mineru.model.table.rec.unet_table.main import UnetTableModel


class PDFProcessor:
    """高并发场景下的精简处理器"""

    def __init__(self, model_dir: str, device: str = "cuda"):
        # 1. Layout 模型
        self.layout = PPDocLayoutV2LayoutModel(
            weight=f"{model_dir}/models/Layout/PP-DocLayoutV2",
            device=device
        )

        # 2. 公式识别模型
        self.mfr = UnimernetModel(
            weight_dir=f"{model_dir}/models/MFR/unimernet_hf_small_2503",
            device=device
        )

        # 3. OCR 模型
        self.ocr = PytorchPaddleOCR(
            det_db_box_thresh=0.3,
            lang="ch"
        )

        # 4. 表格模型
        self.wireless_table = PaddleTableModel(self.ocr)
        self.wired_table = UnetTableModel(self.ocr)

    def process_page(self, pil_image: Image.Image) -> dict:
        """处理单页 PDF 图像"""
        np_image = np.asarray(pil_image)

        # 1. Layout 检测
        layout_res = self.layout.predict(pil_image)

        # 2. 分类处理
        formulas = []
        tables = []
        text_blocks = []

        for item in layout_res:
            label = item["label"]
            bbox = item["bbox"]

            if label in ("display_formula", "inline_formula"):
                # 公式识别
                crop = self._crop_by_bbox(np_image, bbox)
                latex = self.mfr.predict(crop)
                formulas.append({
                    "bbox": bbox,
                    "type": label,
                    "latex": latex,
                    "is_inline": label == "inline_formula"
                })

            elif label == "table":
                # 表格识别
                crop = self._crop_by_bbox(np_image, bbox)
                html = self.wireless_table.predict(crop)
                tables.append({
                    "bbox": bbox,
                    "html": html
                })

            elif label == "text":
                # OCR
                crop = self._crop_by_bbox(np_image, bbox)
                # 注意: 需要先用公式 bbox mask
                text = self.ocr.ocr(crop, det=True, rec=True)
                text_blocks.append({
                    "bbox": bbox,
                    "text": text
                })

        return {
            "formulas": formulas,
            "tables": tables,
            "text_blocks": text_blocks,
            "raw_layout": layout_res
        }

    @staticmethod
    def _crop_by_bbox(image: np.ndarray, bbox: list) -> np.ndarray:
        x0, y0, x1, y1 = bbox
        return image[y0:y1, x0:x1]


# 使用示例
if __name__ == "__main__":
    processor = PDFProcessor(model_dir="/path/to/models", device="cuda:0")

    # 并发处理多页
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(
            processor.process_page,
            [Image.open(f"page_{i}.png") for i in range(10)]
        ))
```

---

## 9. 高并发架构建议

### 9.1 进程隔离

```
                    ┌─────────────────┐
                    │   API Gateway   │
                    └────────┬────────┘
                             │
              ┌──────────────┼──────────────┐
              ▼              ▼              ▼
        ┌──────────┐  ┌──────────┐  ┌──────────┐
        │ Worker 1 │  │ Worker 2 │  │ Worker 3 │
        │ (GPU 0)  │  │ (GPU 1)  │  │ (GPU 2)  │
        └──────────┘  └──────────┘  └──────────┘
              │              │              │
              └──────────────┼──────────────┘
                             ▼
                    ┌─────────────────┐
                    │  Redis / MQ     │
                    └─────────────────┘
```

### 9.2 模型加载策略

```python
# 每个进程初始化一次模型 (避免重复加载)
class ModelPool:
    _instance = None

    @classmethod
    def get_instance(cls, model_dir: str, device: str):
        if cls._instance is None:
            cls._instance = PDFProcessor(model_dir, device)
        return cls._instance
```

### 9.3 批处理优化

```python
# 收集一批请求后批量推理
def batch_process(images: list[Image.Image]) -> list[dict]:
    # 1. 批量 Layout 检测
    layout_results = layout.batch_predict(images, batch_size=8)

    # 2. 收集所有公式区域
    all_formula_crops = []
    for img, layout_res in zip(images, layout_results):
        for item in layout_res:
            if item["label"] in ("display_formula", "inline_formula"):
                all_formula_crops.append((img, item))

    # 3. 批量公式识别
    formula_results = mfr.batch_predict(
        [crop for _, crop in all_formula_crops],
        batch_size=16
    )

    # ... 后续处理
```

---

## 10. 注意事项

1. **显存管理**: 批处理时注意 `clean_vram()` 或使用 `torch.cuda.empty_cache()`
2. **模型下载**: 首次运行会从 ModelScope/HuggingFace 下载模型
3. **ONNX 依赖**: 表格模型使用 ONNX Runtime，需安装 `onnxruntime-gpu`
4. **中文公式**: 设置环境变量 `MINERU_FORMULA_CH_SUPPORT=True` 启用中文公式模型

---

*文档生成时间: 2026-04-18*
*基于 MinerU 源码版本: 最新 main 分支*
