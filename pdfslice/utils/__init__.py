"""
PDF RAG 切片服务 - 工具基础设施

包含Token计数、哈希、ID生成、日志等工具
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Optional

# 加载 .env 文件
try:
    from dotenv import load_dotenv
    # 从项目根目录加载 .env
    env_path = Path(__file__).parent.parent.parent / ".env"
    if env_path.exists():
        load_dotenv(env_path)
except ImportError:
    pass  # python-dotenv 未安装，跳过

import structlog


# ============================================================================
# 配置
# ============================================================================


class Config:
    """全局配置"""

    # Layout 服务配置
    LAYOUT_SERVICE_URL: str = os.getenv(
        "LAYOUT_SERVICE_URL",
        "http://localhost:8001"
    )

    # 模型路径 (本地模型备用)
    MINERU_MODEL_DIR: str = os.getenv(
        "MINERU_MODEL_DIR",
        "/home/gjn/.cache/huggingface/hub"
    )

    # 设备
    DEVICE: str = os.getenv("DEVICE", "cuda")

    # 并发
    MAX_WORKERS: int = int(os.getenv("MAX_WORKERS", "4"))

    # Token计数器类型
    TOKENIZER_TYPE: str = os.getenv("TOKENIZER_TYPE", "tiktoken")
    TOKENIZER_MODEL: str = os.getenv("TOKENIZER_MODEL", "cl100k_base")

    # DashScope API 配置 (统一使用 DashScope)
    DASHSCOPE_API_KEY: str = os.getenv("DASHSCOPE_API_KEY", "")

    # VLM 模型 (qwen-vl-plus 性价比高, qwen-vl-max 效果更好)
    VLM_MODEL: str = os.getenv("VLM_MODEL", "qwen-vl-plus")

    # LLM 模型 (qwen-plus 性价比高, qwen-max 效果更好)
    LLM_MODEL: str = os.getenv("LLM_MODEL", "qwen-plus")

    # 存储路径
    OUTPUT_DIR: str = os.getenv("OUTPUT_DIR", "/tmp/pdfslice/output")
    TEMP_DIR: str = os.getenv("TEMP_DIR", "/tmp/pdfslice/temp")

    # 日志级别
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")


# ============================================================================
# 日志配置
# ============================================================================


def setup_logging(log_level: str = "INFO") -> None:
    """配置结构化日志"""

    # 配置structlog
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.dev.set_exc_info,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer() if os.getenv("LOG_FORMAT") == "json"
            else structlog.dev.ConsoleRenderer()
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, log_level.upper())
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """获取logger实例"""
    return structlog.get_logger(name)


# ============================================================================
# Token计数器
# ============================================================================


class TokenCounter:
    """Token计数器 - 抽象接口"""

    def __init__(self, tokenizer_type: str = "tiktoken", model: str = "cl100k_base"):
        self.tokenizer_type = tokenizer_type
        self.model = model
        self._tokenizer = None
        self._init_tokenizer()

    def _init_tokenizer(self) -> None:
        """初始化tokenizer"""
        if self.tokenizer_type == "tiktoken":
            try:
                import tiktoken
                self._tokenizer = tiktoken.get_encoding(self.model)
            except ImportError:
                # 降级为简单估算
                self._tokenizer = None
                self.tokenizer_type = "simple"
        elif self.tokenizer_type == " transformers":
            try:
                from transformers import AutoTokenizer
                self._tokenizer = AutoTokenizer.from_pretrained(self.model)
            except ImportError:
                self._tokenizer = None
                self.tokenizer_type = "simple"

    def count(self, text: str) -> int:
        """计算文本的token数量"""
        if not text:
            return 0

        if self._tokenizer is not None:
            try:
                if self.tokenizer_type == "tiktoken":
                    return len(self._tokenizer.encode(text))
                else:
                    return len(self._tokenizer.encode(text))
            except Exception:
                pass

        # 简单估算: 中文约1.5字符/token, 英文约4字符/token
        chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
        other_chars = len(text) - chinese_chars
        return int(chinese_chars / 1.5 + other_chars / 4)

    def truncate(self, text: str, max_tokens: int) -> str:
        """截断文本到指定token数量"""
        if self.count(text) <= max_tokens:
            return text

        # 二分查找截断点
        left, right = 0, len(text)
        while left < right:
            mid = (left + right + 1) // 2
            if self.count(text[:mid]) <= max_tokens:
                left = mid
            else:
                right = mid - 1

        return text[:left]


# ============================================================================
# 哈希工具
# ============================================================================


def compute_file_hash(file_path: str | Path, algorithm: str = "sha256") -> str:
    """计算文件哈希"""
    h = hashlib.new(algorithm)
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return f"{algorithm}:{h.hexdigest()}"


def compute_content_hash(content: str | bytes, algorithm: str = "sha256") -> str:
    """计算内容哈希"""
    if isinstance(content, str):
        content = content.encode("utf-8")
    h = hashlib.new(algorithm)
    h.update(content)
    return f"{algorithm}:{h.hexdigest()}"


def compute_dict_hash(data: dict[str, Any]) -> str:
    """计算字典内容的稳定哈希"""
    content = json.dumps(data, sort_keys=True, ensure_ascii=False)
    return compute_content_hash(content)


# ============================================================================
# ID生成器
# ============================================================================


def generate_task_id() -> str:
    """生成任务ID"""
    return str(uuid.uuid4())


def generate_doc_id(file_path: str) -> str:
    """生成文档ID"""
    # 基于文件路径和哈希
    content = f"{file_path}:{time.time()}"
    h = hashlib.md5(content.encode()).hexdigest()[:8]
    return f"doc_{h}"


def generate_block_id(doc_id: str, block_type: str, index: int) -> str:
    """生成块ID"""
    return f"{doc_id}_block_{block_type[:3]}_{index:04d}"


def generate_unit_id(doc_id: str, block_type: str, index: int) -> str:
    """生成检索单元ID"""
    return f"{doc_id}_unit_{block_type[:3]}_{index:04d}"


def generate_stable_chunk_id(
    doc_id: str,
    section_path: list[str],
    block_order: int,
    content_hash: str
) -> str:
    """生成稳定的chunk ID - 避免页码变化导致全量漂移"""
    section_key = "_".join(section_path) if section_path else "root"
    section_hash = hashlib.md5(section_key.encode()).hexdigest()[:8]
    content_short = content_hash.split(":")[-1][:8]
    return f"{doc_id}_{section_hash}_{block_order}_{content_short}"


# ============================================================================
# 文件工具
# ============================================================================


def ensure_dir(path: str | Path) -> Path:
    """确保目录存在"""
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def safe_filename(name: str) -> str:
    """生成安全的文件名"""
    # 移除或替换不安全字符
    safe_chars = []
    for c in name:
        if c.isalnum() or c in "._-":
            safe_chars.append(c)
        elif c == " ":
            safe_chars.append("_")
        else:
            safe_chars.append("_")
    return "".join(safe_chars)[:200]


# ============================================================================
# 重试工具
# ============================================================================


def retry_with_backoff(
    func,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: tuple = (Exception,),
):
    """带退避的重试装饰器"""
    import functools

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        last_exception = None
        for attempt in range(max_retries + 1):
            try:
                return func(*args, **kwargs)
            except exceptions as e:
                last_exception = e
                if attempt < max_retries:
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    time.sleep(delay)
        raise last_exception

    return wrapper


# ============================================================================
# 计时工具
# ============================================================================


class Timer:
    """计时上下文管理器"""

    def __init__(self, name: str = "", logger: Optional[Any] = None):
        self.name = name
        self.logger = logger
        self.start_time = None
        self.elapsed = None

    def __enter__(self):
        self.start_time = time.perf_counter()
        return self

    def __exit__(self, *args):
        self.elapsed = time.perf_counter() - self.start_time
        if self.logger:
            self.logger.info(f"{self.name} 耗时: {self.elapsed:.3f}s")


# ============================================================================
# 缓存工具
# ============================================================================


class LRUCache:
    """简单的LRU缓存"""

    def __init__(self, max_size: int = 1000):
        self.max_size = max_size
        self._cache: dict[str, Any] = {}
        self._order: list[str] = []

    def get(self, key: str) -> Optional[Any]:
        if key in self._cache:
            # 移到最后
            self._order.remove(key)
            self._order.append(key)
            return self._cache[key]
        return None

    def set(self, key: str, value: Any) -> None:
        if key in self._cache:
            self._order.remove(key)
        elif len(self._cache) >= self.max_size:
            # 移除最旧的
            oldest = self._order.pop(0)
            del self._cache[oldest]

        self._cache[key] = value
        self._order.append(key)

    def clear(self) -> None:
        self._cache.clear()
        self._order.clear()
