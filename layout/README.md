# PP-DocLayoutV2 Layout Detection Service

独立部署的文档版面检测微服务，支持 25 种版面元素检测和阅读顺序恢复。

## 特性

- **25 种版面类别**: text, title, table, image, formula 等
- **阅读顺序恢复**: 支持多栏/混排文档的正确阅读顺序
- **批量处理**: 支持多图批量检测
- **自动下载**: 首次运行自动从 HuggingFace 下载模型

## 快速开始

### 安装依赖

```bash
pip install -r requirements.txt
```

### 启动服务

```bash
python main.py
```

服务将在 `http://localhost:8001` 启动。

### 首次运行

首次启动时会自动从 HuggingFace 下载模型 (~200MB)，请确保网络通畅。

如果下载缓慢，可以使用 ModelScope 镜像：

```bash
export MINERU_MODEL_SOURCE=modelscope
python main.py
```

## API 文档

启动服务后访问：
- Swagger UI: http://localhost:8001/docs
- ReDoc: http://localhost:8001/redoc

### 接口说明

#### 1. 健康检查

```http
GET /api/v1/health
```

#### 2. 获取标签列表

```http
GET /api/v1/labels
```

#### 3. 单图检测 (Base64)

```http
POST /api/v1/detect
Content-Type: application/json

{
    "image_base64": "..."
}
```

#### 4. 单图检测 (文件上传)

```http
POST /api/v1/detect/file
Content-Type: multipart/form-data

file: <image_file>
```

#### 5. 批量检测

```http
POST /api/v1/detect/batch
Content-Type: application/json

{
    "images_base64": ["...", "..."],
    "batch_size": 1
}
```

### 响应格式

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
    "elapsed_ms": 150.5
}
```

## 支持的标签

| cls_id | label | 说明 |
|--------|-------|------|
| 0 | abstract | 论文摘要 |
| 5 | display_formula | 独立公式 |
| 6 | doc_title | 文章标题 |
| 14 | image | 图片 |
| 15 | inline_formula | 行内公式 |
| 17 | paragraph_title | 段落标题 |
| 21 | table | 表格 |
| 22 | text | 一般文本 |
| ... | ... | ... |

完整列表请访问 `/api/v1/labels` 接口。

## 配置

环境变量：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `MINERU_MODEL_SOURCE` | huggingface | 模型下载源 (huggingface/modelscope) |

代码配置见 `config.py`：

```python
# 服务配置
host = "0.0.0.0"
port = 8001

# 模型配置
device = "cuda"  # 或 "cpu"
confidence_threshold = 0.5
```

## 测试

```bash
# 运行测试
pytest tests/ -v

# 跳过需要模型的测试
pytest tests/ -v -m "not gpu"
```

## 性能指标

| 指标 | GPU | CPU |
|------|-----|-----|
| 单图延迟 | ~150ms | ~500ms |
| 批处理吞吐 | ~10 图/秒 | ~2 图/秒 |
| 显存占用 | ~2GB | - |

## 项目结构

```
layout/
├── main.py              # FastAPI 入口
├── config.py            # 配置
├── requirements.txt     # 依赖
├── models/
│   └── pp_doclayoutv2.py  # 模型实现
├── api/
│   ├── schemas.py       # 请求/响应模型
│   └── routes.py        # API 路由
├── services/
│   └── layout_service.py  # 业务逻辑
└── tests/
    └── test_layout.py   # 测试用例
```

## 与主服务集成

在 `pdfslice/adapters/__init__.py` 中添加远程调用适配器：

```python
class RemoteLayoutAdapter:
    """远程 Layout 服务适配器"""

    def __init__(self, base_url: str = "http://localhost:8001"):
        self.base_url = base_url

    def predict(self, image) -> list[dict]:
        import requests
        import base64
        from io import BytesIO

        # 编码图片
        buffer = BytesIO()
        Image.fromarray(image).save(buffer, format="PNG")
        img_base64 = base64.b64encode(buffer.getvalue()).decode()

        # 调用远程服务
        response = requests.post(
            f"{self.base_url}/api/v1/detect",
            json={"image_base64": img_base64}
        )
        response.raise_for_status()
        return response.json()["result"]
```

## 许可证

基于 MinerU 开源许可证，详见 LICENSE。
