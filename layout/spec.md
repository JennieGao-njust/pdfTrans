# PP-DocLayoutV2 本地部署规格说明书

> 版本: 1.0
> 日期: 2026-04-18
> 状态: ✅ 实现完成

---

## 1. 概述

### 1.1 背景

当前 PDF RAG 切片服务使用 MinerU 的 `PPDocLayoutV2LayoutModel` 进行版面检测。该模型需要：

- 安装 `mineru` 包
- 下载约 200MB 的模型权重文件
- 有 GPU/CPU 推理环境

**目标**: 在 `layout/` 目录下创建一个独立的版面检测微服务，不依赖 MinerU 主包。

### 1.2 需求确认结果


| 需求项  | 决策         | 说明                          |
| ---- | ---------- | --------------------------- |
| 部署原因 | 独立微服务      | 与主服务解耦，可独立扩展                |
| 部署形式 | FastAPI 服务 | REST API 接口                 |
| 推理设备 | GPU (CUDA) | 支持 GPU 加速                   |
| 阅读顺序 | **需要**     | 完整 PP-DocLayoutV2，支持多栏/混排文档 |


### 1.3 模型架构

```
PP-DocLayoutV2 (完整版，带阅读顺序头)
│
├── Backbone: HGNetV2-L (~100M params)
│   └── 特征提取
│
├── RT-DETR Head (~50M params)
│   └── 检测: bbox + label (25类) + score
│
└── Reading Order Head (~10M params)
    └── 阅读顺序: index (多栏/混排文档支持)
```

**总参数量**: ~160M
**模型大小**: ~200MB

---

## 2. PP-DocLayoutV2 模型分析

### 2.1 模型架构

```
PP-DocLayoutV2
├── Backbone: HGNetV2-L (特征提取)
├── Encoder-Decoder: RT-DETR (目标检测)
└── Reading Order Head: Transformer (阅读顺序)
```

### 2.2 依赖项

从 `MinerU/mineru/model/layout/pp_doclayoutv2.py` 分析：

```python
# 核心依赖
torch                    # PyTorch
transformers             # HuggingFace Transformers
torchvision              # 图像预处理
Pillow                   # 图像处理
numpy                    # 数组操作

# Transformers 组件
transformers.models.rt_detr          # RT-DETR 模型
transformers.models.layoutlmv3       # LayoutLMv3 embeddings
transformers.activations             # 激活函数
```

### 2.3 模型文件结构

```
models/Layout/PP-DocLayoutV2/
├── config.json              # 模型配置
├── preprocessor_config.json # 预处理配置
├── model.safetensors        # 模型权重 (~200MB)
└── (其他权重文件)
```

### 2.4 输入输出规格

#### 输入

```python
image: Union[np.ndarray, Image.Image]  # 单张图片 (H, W, 3)
# 或
images: List[Union[np.ndarray, Image.Image]]  # 批量图片
```

#### 输出

```python
[
    {
        "cls_id": int,      # 类别 ID (0-24)
        "label": str,       # 类别名称
        "score": float,     # 置信度 (0.0-1.0)
        "bbox": [xmin, ymin, xmax, ymax],  # 边界框
        "index": int,       # 阅读顺序索引
    },
    ...
]
```

#### 支持的 25 个类别

```python
PP_DOCLAYOUT_V2_LABELS = [
    "abstract",           # 0  论文摘要
    "algorithm",          # 1  算法
    "aside_text",         # 2  页边注文本
    "chart",              # 3  图表
    "content",            # 4  目录块
    "display_formula",    # 5  独立公式
    "doc_title",          # 6  文章标题
    "figure_title",       # 7  图表标题
    "footer",             # 8  页脚文本
    "footer_image",       # 9  页脚图片
    "footnote",           # 10 页脚注释
    "formula_number",     # 11 公式编号
    "header",             # 12 页眉文本
    "header_image",       # 13 页眉图片
    "image",              # 14 图片
    "inline_formula",     # 15 行内公式
    "number",             # 16 页码
    "paragraph_title",    # 17 段落标题
    "reference",          # 18 参考文献
    "reference_content",  # 19 参考文献内容
    "seal",               # 20 印章
    "table",              # 21 表格
    "text",               # 22 一般文本
    "vertical_text",      # 23 竖排文本
    "vision_footnote",    # 24 图表脚注
]
```

---

## 3. 部署方案

### 方案 A: 独立 Python 模块

最小依赖，直接复制核心代码。

**优点**:

- 无需额外服务
- 集成简单

**缺点**:

- 与主服务耦合
- 无法独立扩展

### 方案 B: FastAPI 服务

独立 HTTP 服务，提供 REST API。

**优点**:

- 服务解耦
- 可独立部署/扩展
- 支持多语言调用

**缺点**:

- 需要额外进程管理
- 网络开销

### 方案 C: Docker 容器

容器化部署，包含所有依赖。

**优点**:

- 环境隔离
- 部署标准化
- 易于迁移

**缺点**:

- 需要容器运行时
- 资源开销略高

---

## 4. 推荐架构（FastAPI 服务）

```
layout/
├── spec.md                 # 本规格文档
├── todo.md                 # 任务清单
├── README.md               # 使用说明
├── requirements.txt        # Python 依赖
├── Dockerfile              # Docker 构建文件
├── config/
│   └── settings.py         # 配置管理
├── models/
│   └── pp_doclayoutv2/     # 模型代码（从 MinerU 提取）
├── api/
│   ├── __init__.py
│   ├── main.py             # FastAPI 入口
│   └── routes/
│       ├── __init__.py
│       └── layout.py       # Layout 检测接口
├── services/
│   ├── __init__.py
│   └── layout_service.py   # 业务逻辑
└── tests/
    ├── __init__.py
    └── test_layout.py      # 测试用例
```

---

## 5. API 设计（草稿）

### 5.1 单图检测

```http
POST /api/v1/layout/detect
Content-Type: multipart/form-data

image: <binary>
```

**响应**:

```json
{
    "success": true,
    "result": [
        {
            "cls_id": 22,
            "label": "text",
            "score": 0.95,
            "bbox": [100, 200, 500, 400],
            "index": 1
        }
    ],
    "elapsed_ms": 150
}
```

### 5.2 批量检测

```http
POST /api/v1/layout/detect/batch
Content-Type: multipart/form-data

images: [<binary>, <binary>, ...]
batch_size: 1
```

### 5.3 Base64 输入

```http
POST /api/v1/layout/detect
Content-Type: application/json

{
    "image_base64": "data:image/png;base64,..."
}
```

---

## 6. 性能指标


| 指标   | 目标值      | 说明     |
| ---- | -------- | ------ |
| 单图延迟 | < 200ms  | GPU 推理 |
| 吞吐量  | > 10 图/秒 | 单实例    |
| 显存占用 | < 2GB    | 模型加载后  |
| 模型大小 | ~200MB   | 权重文件   |


---

## 7. 下一步行动

1. **确认需求**: 回答第 1.2 节的问题
2. **选择方案**: 根据需求选择部署形式
3. **详细设计**: 完成接口和代码设计
4. **实现开发**: 编写代码和测试
5. **集成测试**: 与主服务联调

---

## 附录 A: 相关文件参考


| 文件                                             | 说明      |
| ---------------------------------------------- | ------- |
| `MinerU/mineru/model/layout/pp_doclayoutv2.py` | 原始模型实现  |
| `docs/model-spec.md`                           | 模型规格说明  |
| `pdfslice/adapters/__init__.py`                | 当前适配器实现 |


