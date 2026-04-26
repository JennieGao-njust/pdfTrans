"""
PDF RAG 切片服务 - FastAPI 服务

提供 REST API 接口
"""

from __future__ import annotations

import asyncio
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from pdfslice.pipeline import PDFPipeline, BatchProcessor
from pdfslice.schemas import (
    DocumentInput,
    DocumentOutput,
    ImportRequest,
    ImportResponse,
    ProcessingConfig,
    ResultResponse,
    TaskStatus,
)
from pdfslice.utils import Config, get_logger, setup_logging

logger = get_logger(__name__)


# ============================================================================
# 任务管理
# ============================================================================


class TaskManager:
    """异步任务管理器"""

    def __init__(self):
        self.tasks: dict[str, dict[str, Any]] = {}
        self.results: dict[str, dict[str, Any]] = {}

    def create_task(self, task_id: str) -> None:
        """创建任务"""
        self.tasks[task_id] = {
            "status": TaskStatus.PENDING,
            "created_at": datetime.utcnow().isoformat(),
            "started_at": None,
            "completed_at": None,
            "error": None
        }

    def start_task(self, task_id: str) -> None:
        """开始任务"""
        if task_id in self.tasks:
            self.tasks[task_id]["status"] = TaskStatus.RUNNING
            self.tasks[task_id]["started_at"] = datetime.utcnow().isoformat()

    def complete_task(self, task_id: str, result: dict) -> None:
        """完成任务"""
        if task_id in self.tasks:
            self.tasks[task_id]["status"] = TaskStatus.COMPLETED
            self.tasks[task_id]["completed_at"] = datetime.utcnow().isoformat()
            self.results[task_id] = result

    def fail_task(self, task_id: str, error: str) -> None:
        """任务失败"""
        if task_id in self.tasks:
            self.tasks[task_id]["status"] = TaskStatus.FAILED
            self.tasks[task_id]["completed_at"] = datetime.utcnow().isoformat()
            self.tasks[task_id]["error"] = error

    def get_task_status(self, task_id: str) -> Optional[dict]:
        """获取任务状态"""
        return self.tasks.get(task_id)

    def get_task_result(self, task_id: str) -> Optional[dict]:
        """获取任务结果"""
        return self.results.get(task_id)


# 全局任务管理器
task_manager = TaskManager()

# 全局处理器
pipeline: Optional[PDFPipeline] = None


# ============================================================================
# 应用生命周期
# ============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    global pipeline

    # 启动时初始化
    setup_logging(Config.LOG_LEVEL)
    logger.info("PDF RAG 切片服务启动中...")

    # 初始化处理管道
    use_mock = os.getenv("USE_MOCK", "false").lower() == "true"
    pipeline = PDFPipeline(use_mock=use_mock)
    logger.info("处理管道初始化完成")

    yield

    # 关闭时清理
    logger.info("PDF RAG 切片服务关闭中...")


# ============================================================================
# FastAPI 应用
# ============================================================================


app = FastAPI(
    title="PDF RAG 切片服务",
    description="基于MinerU的PDF解析与RAG切片服务",
    version="1.0.0",
    lifespan=lifespan
)

# CORS配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================================
# 异步处理函数
# ============================================================================


async def process_documents_async(
    task_id: str,
    request: ImportRequest
) -> None:
    """异步处理文档"""
    global pipeline

    try:
        task_manager.start_task(task_id)
        logger.info(f"开始处理任务: {task_id}")

        # 处理文档
        results = []
        for doc_input in request.documents:
            result = pipeline.process_document(doc_input, request.config)

            # 根据output_format决定输出内容
            if request.config.output_format == "rag_units_only":
                output = {
                    "doc_id": result.doc_id,
                    "rag_units": [u.model_dump() for u in result.rag_units],
                    "metadata": result.metadata.model_dump()
                }
            else:
                output = result.model_dump()

            results.append(output)

        # 存储结果
        task_manager.complete_task(task_id, {
            "task_id": task_id,
            "results": results
        })
        logger.info(f"任务完成: {task_id}")

    except Exception as e:
        logger.error(f"任务处理失败: {task_id}", error=str(e))
        task_manager.fail_task(task_id, str(e))


# ============================================================================
# API 路由
# ============================================================================


@app.get("/")
async def root():
    """健康检查"""
    return {
        "status": "healthy",
        "service": "PDF RAG 切片服务",
        "version": "1.0.0"
    }


@app.get("/health")
async def health_check():
    """健康检查端点"""
    return {"status": "ok"}


@app.post("/api/v1/import", response_model=ImportResponse)
async def import_documents(
    request: ImportRequest,
    background_tasks: BackgroundTasks
):
    """导入文档

    接收文档列表，异步处理
    """
    task_id = request.task_id or str(uuid.uuid4())

    # 创建任务
    task_manager.create_task(task_id)

    # 添加后台任务
    background_tasks.add_task(
        process_documents_async,
        task_id,
        request
    )

    logger.info(f"创建处理任务: {task_id}", documents=len(request.documents))

    return ImportResponse(task_id=task_id, status="accepted")


@app.get("/api/v1/results/{task_id}", response_model=ResultResponse)
async def get_results(task_id: str):
    """获取处理结果

    查询任务状态和结果
    """
    task_info = task_manager.get_task_status(task_id)

    if not task_info:
        raise HTTPException(status_code=404, detail="任务不存在")

    status = task_info["status"]
    result = task_manager.get_task_result(task_id)
    error = task_info.get("error")

    return ResultResponse(
        task_id=task_id,
        status=status,
        result=result,
        error=error
    )


@app.get("/api/v1/tasks")
async def list_tasks():
    """列出所有任务"""
    tasks = []
    for task_id, info in task_manager.tasks.items():
        tasks.append({
            "task_id": task_id,
            "status": info["status"],
            "created_at": info["created_at"],
            "completed_at": info.get("completed_at")
        })
    return {"tasks": tasks}


@app.delete("/api/v1/tasks/{task_id}")
async def delete_task(task_id: str):
    """删除任务"""
    if task_id in task_manager.tasks:
        del task_manager.tasks[task_id]
        if task_id in task_manager.results:
            del task_manager.results[task_id]
        return {"message": "任务已删除"}
    raise HTTPException(status_code=404, detail="任务不存在")


# ============================================================================
# 同步处理接口 (用于测试)
# ============================================================================


@app.post("/api/v1/process")
async def process_sync(request: ImportRequest):
    """同步处理文档（用于测试）

    直接处理文档并返回结果
    """
    global pipeline

    try:
        results = []
        for doc_input in request.documents:
            result = pipeline.process_document(doc_input, request.config)

            if request.config.output_format == "rag_units_only":
                output = {
                    "doc_id": result.doc_id,
                    "rag_units": [u.model_dump() for u in result.rag_units],
                    "metadata": result.metadata.model_dump()
                }
            else:
                output = result.model_dump()

            results.append(output)

        return {
            "task_id": request.task_id or str(uuid.uuid4()),
            "status": "completed",
            "results": results
        }

    except Exception as e:
        logger.error(f"处理失败", error=str(e))
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================================
# 配置接口
# ============================================================================


@app.get("/api/v1/config")
async def get_config():
    """获取当前配置"""
    config = Config()
    return {
        "device": config.DEVICE,
        "max_workers": config.MAX_WORKERS,
        "tokenizer_type": config.TOKENIZER_TYPE,
        "output_dir": config.OUTPUT_DIR,
        "log_level": config.LOG_LEVEL
    }


# ============================================================================
# 异常处理
# ============================================================================


@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    logger.error(f"未处理的异常: {exc}")
    return JSONResponse(
        status_code=500,
        content={"detail": f"服务器内部错误: {str(exc)}"}
    )


# ============================================================================
# 启动入口
# ============================================================================


def create_app() -> FastAPI:
    """创建FastAPI应用"""
    return app


def run_server(
    host: str = "0.0.0.0",
    port: int = 8000,
    reload: bool = False
):
    """启动服务器"""
    uvicorn.run(
        "pdfslice.api:app",
        host=host,
        port=port,
        reload=reload
    )


if __name__ == "__main__":
    run_server()
