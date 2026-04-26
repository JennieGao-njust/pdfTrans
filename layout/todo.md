# PP-DocLayoutV2 本地部署 - 任务清单

> 创建日期: 2026-04-18
> 更新日期: 2026-04-18
> 状态: ✅ 代码完成，待测试

---

## 需求确认结果


| 需求项    | 决策                            |
| ------ | ----------------------------- |
| 部署原因   | 独立微服务                         |
| 部署形式   | FastAPI 服务                    |
| 推理设备   | GPU (CUDA)                    |
| 阅读顺序   | 需要完整版                         |
| 服务端口   | 8001                          |
| 模型来源   | 自动下载 (HuggingFace/ModelScope) |
| Docker | 不需要                           |


---

## 阶段 1: 项目初始化 ✅

- 创建目录结构
- 编写 `requirements.txt`
- 编写配置管理模块 (`config.py`)
- 设置日志系统

---

## 阶段 2: 核心代码迁移 ✅

- 提取 `PPDocLayoutV2LayoutModel` 相关代码
  - `PPDocLayoutV2Config` (配置类)
  - `PPDocLayoutV2ForObjectDetection` (模型类)
  - `PPDocLayoutV2LayoutModel` (推理封装)
  - `PPDocLayoutV2ReadingOrder` (阅读顺序头)
  - 相关辅助类和函数
- 移除 MinerU 内部依赖
  - `normalize_to_int_bbox` → 自实现
  - `PP_DOCLAYOUT_V2_LABELS` → 本地定义
- 单元测试 (`tests/test_layout.py`)

---

## 阶段 3: FastAPI 服务 ✅

- API 路由设计
  - `POST /detect` 单图检测 (Base64)
  - `POST /detect/file` 单图检测 (文件上传)
  - `POST /detect/batch` 批量检测
  - `GET /health` 健康检查
  - `GET /labels` 获取标签列表
- 请求/响应模型 (Pydantic schemas)
- 错误处理
- 日志记录

---

## 阶段 4: 模型加载与推理 ✅

- 模型自动下载 (HuggingFace/ModelScope)
- 模型缓存机制
- GPU 内存管理
- 批处理优化

---

## 阶段 5: 主服务集成 (待完成)

- 修改 `pdfslice/adapters/__init__.py`
  - 添加 `RemoteLayoutAdapter`
  - 配置切换 (本地/远程)
- 集成测试

---

## 目录结构

```
layout/
├── spec.md                 # 规格文档
├── todo.md                 # 本文件
├── README.md               # 使用说明
├── requirements.txt        # 依赖
├── config.py               # 配置
├── main.py                 # FastAPI 入口
├── __init__.py
├── models/
│   ├── __init__.py
│   └── pp_doclayoutv2.py   # 模型实现 (1400+ 行)
├── api/
│   ├── __init__.py
│   ├── schemas.py          # Pydantic 模型
│   └── routes.py           # API 路由
├── services/
│   ├── __init__.py
│   └── layout_service.py   # 业务逻辑
└── tests/
    ├── __init__.py
    └── test_layout.py      # 测试用例
```

---

## 启动方式

```bash
cd /home/gjn/project/pdfTrans/layout

# 安装依赖
pip install -r requirements.txt

# 启动服务
python main.py

# 或指定 ModelScope 镜像下载
export MINERU_MODEL_SOURCE=modelscope
python main.py
```

---

## 下一步

1. **测试服务**: 启动服务验证模型下载和推理
2. **集成主服务**: 添加 `RemoteLayoutAdapter`
3. **性能调优**: 根据实际负载调整批处理参数

