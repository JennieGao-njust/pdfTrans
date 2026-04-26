# pdfTrans

pdfTrans 是一个面向 RAG 场景的 PDF 结构化解析与切片服务。它基于版面检测、文本抽取和多模态模型，将 PDF 转换为可直接入库的检索单元，同时保留页码、坐标、阅读顺序和原始结构，便于后续做向量检索、混合检索和原文高亮溯源。

传统 PDF 切片通常只按字符数或 token 数切分，容易破坏标题层级、表格、图片说明、公式和跨页语义。pdfTrans 的处理方式是先恢复文档结构，再生成面向检索的 `rag_units`。

## Features

- 结构化解析 PDF 页面，识别标题、正文、摘要、表格、图片、公式等版面元素。
- 保留阅读顺序、页码、bbox 坐标和来源块 ID，支持检索结果回溯到 PDF 原位置。
- 输出两类数据：`source_blocks` 用于结构保真，`rag_units` 用于 RAG 入库。
- 为每个检索单元生成 `source_text`、`display_text`、`embedding_text`，分别服务原文、展示和向量化。
- 支持同步处理和异步任务处理，提供 FastAPI HTTP 接口。
- Layout 检测服务可独立部署，主服务通过 HTTP 调用，便于拆分 GPU 推理资源。

## Pipeline

```text
PDF
  -> 页面渲染与文本抽取
  -> Layout 检测与阅读顺序恢复
  -> source_blocks 结构块生成
  -> 标题路径 / 条款 / 跨页关系处理
  -> 表格 / 图片 / 公式内容增强
  -> rag_units 检索单元生成
  -> JSON 输出
```

## Requirements

- Python 3.10+
- FastAPI / Uvicorn
- PyMuPDF
- PP-DocLayoutV2 Layout 模型
- 可选：CUDA GPU，用于加速版面检测
- 可选：DashScope API Key，用于 VLM / LLM 内容增强

## Installation

```bash
git clone https://github.com/JennieGao-njust/pdfTrans.git
cd pdfTrans

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Start Layout Service

Layout 服务默认监听 `8001` 端口，主服务会通过 HTTP 调用它。

```bash
cd layout
pip install -r requirements.txt
python3 main.py
```

启动后可以访问：

- `http://localhost:8001/docs`
- `http://localhost:8001/api/v1/health`

## Start Main Service

回到项目根目录：

```bash
cd ..
python3 main.py --host 0.0.0.0 --port 8000
```

启动后可以访问：

- `http://localhost:8000/docs`
- `http://localhost:8000/health`

常用环境变量：

```bash
LAYOUT_SERVICE_URL=http://localhost:8001
DEVICE=cuda
DASHSCOPE_API_KEY=your_dashscope_key
VLM_MODEL=qwen-vl-plus
LLM_MODEL=qwen-plus
OUTPUT_DIR=/tmp/pdfslice/output
TEMP_DIR=/tmp/pdfslice/temp
LOG_LEVEL=INFO
```

## API Usage

### Synchronous Processing

适合调试或处理小文件。

```bash
curl -X POST http://localhost:8000/api/v1/process \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "task_demo",
    "documents": [
      {
        "doc_id": "doc_demo",
        "file_path": "/absolute/path/to/document.pdf",
        "metadata": {
          "title": "示例文档"
        }
      }
    ],
    "config": {
      "chunk_strategy": "semantic_first",
      "max_tokens": {
        "title": 100,
        "text": 350,
        "table": 800,
        "fallback": 512
      },
      "enable_vlm": true,
      "enable_llm_summary": true,
      "output_format": "full"
    }
  }'
```

### Asynchronous Import

```bash
curl -X POST http://localhost:8000/api/v1/import \
  -H "Content-Type: application/json" \
  -d '{
    "task_id": "task_001",
    "documents": [
      {
        "doc_id": "doc_001",
        "file_path": "/absolute/path/to/document.pdf",
        "metadata": {
          "title": "采购合同",
          "category": "contract"
        }
      }
    ],
    "config": {
      "chunk_strategy": "semantic_first",
      "output_format": "full"
    }
  }'
```

查询任务结果：

```bash
curl http://localhost:8000/api/v1/results/task_001
```

## Output

顶层输出包含文档元数据、结构块、检索单元和被过滤的版面元素：

```json
{
  "doc_id": "doc_001",
  "metadata": {
    "title": "示例文档",
    "page_count": 10,
    "processed_at": "2026-04-18T10:00:00",
    "file_hash": "sha256:...",
    "page_hashes": ["page_0:..."]
  },
  "source_blocks": [],
  "rag_units": [],
  "discarded_blocks": [],
  "tables": [],
  "images": [],
  "formulas": []
}
```

### Rag Unit Example

下面是 `real_layout_result_fixed.json` 中的一个简化结果示例：

```json
{
  "unit_id": "real_layout_001_unit_abs_0003",
  "doc_id": "real_layout_001",
  "source_block_ids": ["real_layout_001_block_abs_0005"],
  "page_span": [1, 1],
  "block_types": ["abstract"],
  "source_text": "摘要-在线和离线手写中文文本识别（HTCR）已经研究了几十年。早期的方法采用基于过分割的策略，但存在速度低、精度不足、成本高...",
  "display_text": "摘要-在线和离线手写中文文本识别（HTCR）已经研究了几十年。早期的方法采用基于过分割的策略，但存在速度低、精度不足、成本高...",
  "embedding_text": "摘要-在线和离线手写中文文本识别（HTCR）已经研究了几十年。早期的方法采用基于过分割的策略，但存在速度低、精度不足、成本高...",
  "bbox_list": [
    {
      "page_num": 1,
      "bbox": [92.0, 301.0, 596.0, 665.0]
    }
  ],
  "token_count": 475,
  "char_count": 484,
  "prev_id": "real_layout_001_unit_tex_0002",
  "next_id": "real_layout_001_unit_tex_0004"
}
```

该测试文件的实际输出规模：

```text
source_blocks: 373
rag_units: 373
discarded_blocks: 14
```

## Output Fields

`source_blocks` 关注文档结构：

- `block_id`: 结构块 ID
- `type`: 块类型，例如 `text`、`title`、`table`、`image`
- `bbox`: PDF 页面坐标
- `index`: 阅读顺序
- `page_num`: 页码
- `section_path`: 所属标题路径
- `lines`: 行与 span 级内容
- `source_text`: 从该块抽取出的原始文本

`rag_units` 关注检索入库：

- `unit_id`: 检索单元 ID
- `source_block_ids`: 来源结构块
- `page_span`: 覆盖页码范围
- `block_types`: 内容类型标记
- `source_text`: 原始文本
- `display_text`: 展示文本
- `embedding_text`: 向量化文本
- `bbox_list`: 可用于高亮溯源的位置列表
- `prev_id` / `next_id`: 相邻检索单元关系

## Python Client

仓库提供了一个简单客户端示例：

```bash
python3 client_example.py
```

它会调用健康检查、读取服务配置，并演示同步与异步处理流程。

## Tests

```bash
pytest tests/ -v
```

如果需要使用真实 PDF 和 Layout 服务进行集成验证：

```bash
python3 test_integration.py
```

## Project Structure

```text
pdfTrans/
  main.py                 # 主服务入口
  client_example.py       # API 调用示例
  pdfslice/               # PDF RAG 切片主服务
    api/                  # FastAPI 路由
    adapters/             # Layout / LLM / VLM 适配器
    domain/               # 切片、合并、文本生成等核心逻辑
    pipeline/             # PDF 处理流水线
    schemas/              # 输入输出数据模型
    utils/                # 配置、日志、哈希、Token 工具
  layout/                 # PP-DocLayoutV2 版面检测服务
  tests/                  # 单元测试
  test/                   # 示例 PDF
```

## Acknowledgements

pdfTrans 的 PDF 解析流程、版面元素类型和部分中间结构设计参考了 [MinerU](https://github.com/opendatalab/MinerU)。感谢 MinerU 项目及其社区在 PDF 文档解析、版面分析、公式识别、表格识别等方向提供的开源实现与工程经验。

本项目在 MinerU 相关能力的基础上，面向 RAG 应用场景进一步封装了结构化输出、检索单元生成、API 服务和溯源字段。
