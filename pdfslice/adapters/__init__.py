"""
PDF RAG 切片服务 - 外部适配器层

架构说明:
- Layout 服务 (HTTP): 版面分析 + 阅读顺序 (独立部署的服务)
- OCR: 从 PDF 直接提取 (PyMuPDF)，不需要独立 OCR 模型
- VLM (API): 公式识别、表格识别、图片描述统一走 VLM 服务

依赖:
- Layout 服务: HTTP API at http://localhost:8001
- VLM 需要: 配置 VLM_API_BASE, VLM_API_KEY, VLM_MODEL
"""

from __future__ import annotations

import base64
import io
import os
import re
from typing import Protocol

import numpy as np
from PIL import Image

# Layout 服务通过 HTTP API 调用，不需要本地模型导入

from pdfslice.utils import get_logger

logger = get_logger(__name__)


# ============================================================================
# 协议定义 - 依赖注入接口
# ============================================================================


class LayoutDetector(Protocol):
    """Layout检测器协议"""

    def predict(self, image: Image.Image | np.ndarray) -> list[dict]:
        """预测页面布局

        返回格式:
        [
            {
                "cls_id": int,
                "label": str,
                "score": float,
                "bbox": [xmin, ymin, xmax, ymax],
                "index": int  # 阅读顺序
            },
            ...
        ]
        """
        ...

    def batch_predict(
        self,
        images: list[Image.Image | np.ndarray],
        batch_size: int = 1
    ) -> list[list[dict]]:
        """批量预测"""
        ...


class VLMClient(Protocol):
    """VLM客户端协议 - 统一处理公式、表格、图片"""

    def describe_image(
        self,
        image: Image.Image | np.ndarray,
        context: str = ""
    ) -> dict:
        """描述图片，返回 description 和 caption"""
        ...

    def recognize_formula(
        self,
        image: Image.Image | np.ndarray
    ) -> dict:
        """识别公式，返回 latex 和 description"""
        ...

    def recognize_table(
        self,
        image: Image.Image | np.ndarray,
        context: str = ""
    ) -> dict:
        """识别表格，返回 markdown, description, keywords"""
        ...


class LLMClient(Protocol):
    """LLM客户端协议"""

    def generate(
        self,
        prompt: str,
        max_tokens: int = 512
    ) -> str:
        """生成文本"""
        ...


# ============================================================================
# Layout 服务 HTTP 适配器
# ============================================================================


class LayoutServiceAdapter:
    """Layout 服务 HTTP API 适配器

    调用独立部署的 layout 服务 (PP-DocLayoutV2)
    """

    def __init__(
        self,
        service_url: str = "http://localhost:8001",
        timeout: int = 60
    ):
        self.service_url = service_url.rstrip("/")
        self.timeout = timeout
        self._healthy = None

    def _check_health(self) -> bool:
        """检查服务健康状态"""
        import requests

        try:
            response = requests.get(
                f"{self.service_url}/api/v1/health",
                timeout=5
            )
            if response.status_code == 200:
                data = response.json()
                self._healthy = data.get("model_loaded", False)
                return self._healthy
        except Exception as e:
            logger.warning(f"Layout 服务健康检查失败: {e}")
            self._healthy = False
        return False

    def _image_to_base64(self, image: Image.Image | np.ndarray) -> str:
        """图像转 base64"""
        if isinstance(image, np.ndarray):
            image = Image.fromarray(image)

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def predict(self, image: Image.Image | np.ndarray) -> list[dict]:
        """预测页面布局

        Returns:
            [
                {
                    "cls_id": int,
                    "label": str,
                    "score": float,
                    "bbox": [xmin, ymin, xmax, ymax],
                    "index": int  # 阅读顺序
                },
                ...
            ]
        """
        import requests

        # 转换图像
        img_base64 = self._image_to_base64(image)

        # 调用 API
        try:
            response = requests.post(
                f"{self.service_url}/api/v1/detect",
                json={"image_base64": img_base64},
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()

            if data.get("success"):
                # 转换结果格式
                results = []
                for item in data.get("result", []):
                    results.append({
                        "cls_id": item.get("cls_id"),
                        "label": item.get("label"),
                        "score": item.get("score"),
                        "bbox": item.get("bbox"),
                        "index": item.get("index")
                    })
                return results
            else:
                logger.error(f"Layout 检测失败: {data}")
                return []

        except requests.exceptions.RequestException as e:
            logger.error(f"Layout 服务调用失败: {e}")
            # 返回一个默认的文本块，避免处理中断
            h, w = image.shape[:2] if hasattr(image, 'shape') else (1000, 800)
            return [{
                "cls_id": 22,
                "label": "text",
                "score": 0.95,
                "bbox": [50, 50, w - 50, h - 50],
                "index": 0
            }]

    def batch_predict(
        self,
        images: list[Image.Image | np.ndarray],
        batch_size: int = 1
    ) -> list[list[dict]]:
        """批量预测"""
        import requests

        # 转换所有图像
        images_base64 = [self._image_to_base64(img) for img in images]

        # 调用批量 API
        try:
            response = requests.post(
                f"{self.service_url}/api/v1/detect/batch",
                json={"images_base64": images_base64, "batch_size": batch_size},
                timeout=self.timeout * len(images)
            )
            response.raise_for_status()
            data = response.json()

            if data.get("success"):
                # 转换结果格式
                all_results = []
                for img_results in data.get("results", []):
                    results = []
                    for item in img_results:
                        results.append({
                            "cls_id": item.get("cls_id"),
                            "label": item.get("label"),
                            "score": item.get("score"),
                            "bbox": item.get("bbox"),
                            "index": item.get("index")
                        })
                    all_results.append(results)
                return all_results
            else:
                logger.error(f"批量 Layout 检测失败: {data}")
                # 返回默认结果
                return [self.predict(img) for img in images]

        except requests.exceptions.RequestException as e:
            logger.error(f"Layout 服务批量调用失败: {e}")
            # 降级为逐个处理
            return [self.predict(img) for img in images]


# ============================================================================
# MinerU Layout 适配器 (备用 - 直接加载本地模型)
# ============================================================================


class MinerULayoutAdapter:
    """MinerU Layout检测适配器 (PP-DocLayoutV2) - 直接加载本地模型

    注意: 推荐使用 LayoutServiceAdapter 通过 HTTP API 调用独立服务
    此类仅作为备选方案，需要完整安装 MinerU 及模型权重
    """

    def __init__(
        self,
        model_dir: str,
        device: str = "cuda"
    ):
        self.model_dir = model_dir
        self.device = device
        self._model = None

    def _load_model(self):
        if self._model is None:
            try:
                from mineru.model.layout.pp_doclayoutv2 import PPDocLayoutV2LayoutModel
            except ImportError:
                raise RuntimeError(
                    "MinerU未安装，无法使用本地Layout模型。\n"
                    "请使用 LayoutServiceAdapter 调用 layout 服务。\n"
                )

            weight = os.path.join(self.model_dir, "Layout", "PP-DocLayoutV2")
            self._model = PPDocLayoutV2LayoutModel(weight=weight, device=self.device)
            logger.info(f"Layout模型已加载: {weight}")
        return self._model

    def predict(self, image: Image.Image | np.ndarray) -> list[dict]:
        """预测页面布局"""
        model = self._load_model()
        if isinstance(image, Image.Image):
            image = np.array(image)

        result = model.predict(image)
        return result

    def batch_predict(
        self,
        images: list[Image.Image | np.ndarray],
        batch_size: int = 1
    ) -> list[list[dict]]:
        """批量预测"""
        model = self._load_model()

        np_images = []
        for img in images:
            if isinstance(img, Image.Image):
                np_images.append(np.array(img))
            else:
                np_images.append(img)

        results = model.batch_predict(np_images, batch_size=batch_size)
        return results


# ============================================================================
# VLM 适配器 (DashScope / OpenAI 兼容接口)
# ============================================================================


class DashScopeVLMAdapter:
    """DashScope VLM 适配器 (Qwen-VL)

    支持:
    - qwen-vl-plus: 性价比高
    - qwen-vl-max: 效果更好

    统一处理:
    - 图片描述
    - 公式识别 (返回 LaTeX + 描述)
    - 表格识别 (返回 Markdown + 描述 + 关键词)
    """

    def __init__(
        self,
        api_key: str,
        model: str = "qwen-vl-plus",
        timeout: int = 120
    ):
        # DashScope OpenAI 兼容接口
        self.api_base = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _image_to_base64(self, image: Image.Image | np.ndarray) -> str:
        """图像转 base64"""
        if isinstance(image, np.ndarray):
            image = Image.fromarray(image)

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def _call_api(self, prompt: str, image: Image.Image | np.ndarray) -> str:
        """调用 VLM API"""
        import requests

        img_base64 = self._image_to_base64(image)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{img_base64}"
                            }
                        }
                    ]
                }
            ],
            "max_tokens": 2000
        }

        try:
            response = requests.post(
                f"{self.api_base}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"VLM调用失败: {e}")
            return ""

    def describe_image(
        self,
        image: Image.Image | np.ndarray,
        context: str = ""
    ) -> dict:
        """描述文档图片

        根据 spec.md 要求，需要返回:
        - image_description_text: 图片内容描述
        - image_caption_text: 图片标题（如果有）

        Returns:
            {
                "description": str,  # 图片描述
                "caption": str,      # 图片标题（如有）
                "keywords": list,    # 关键词
            }
        """
        prompt = f"""这是文档中的一张图片。请分析并输出以下信息：

1. 图片类型：照片/图表/示意图/流程图/其他
2. 主要内容：简要描述图片的核心内容
3. 文字信息：图片中包含的任何文字

{f'上下文信息：{context}' if context else ''}

请按以下格式输出：
类型: [图片类型]
内容: [主要内容描述，不超过100字]
文字: [图片中的文字，如无则填"无"]

只输出上述内容，不要额外解释。"""

        result = self._call_api(prompt, image)

        # 解析结果
        description = ""
        caption = ""
        img_type = ""

        lines = result.split("\n")
        for line in lines:
            if line.startswith("类型:"):
                img_type = line.replace("类型:", "").strip()
            elif line.startswith("内容:"):
                description = line.replace("内容:", "").strip()

        return {
            "description": description,
            "caption": caption,
            "type": img_type,
            "raw_response": result
        }

    def recognize_formula(
        self,
        image: Image.Image | np.ndarray
    ) -> dict:
        """识别数学公式

        根据 spec.md 要求，需要返回:
        - latex: LaTeX 代码
        - formula_description_text: 公式含义描述

        Returns:
            {
                "latex": str,           # LaTeX 代码
                "description": str,     # 公式含义描述
                "formula_number": str,  # 公式编号（如有）
            }
        """
        prompt = """这是一个数学公式图片。请完成以下任务：

1. 识别公式并输出 LaTeX 代码
2. 用一句话解释这个公式的含义

请严格按以下格式输出：
```latex
[LaTeX 代码]
```
含义: [公式的数学含义或用途，不超过50字]

注意：
- LaTeX 代码要能直接编译
- 分数用 \\frac{}{}, 求和用 \\sum, 积分用 \\int
- 如果是向量，用 \\vec{} 或 \\mathbf{}"""

        result = self._call_api(prompt, image)

        # 解析 LaTeX
        latex = ""
        description = ""

        # 提取 LaTeX 代码块
        latex_match = re.search(r'```latex\s*(.*?)\s*```', result, re.DOTALL)
        if latex_match:
            latex = latex_match.group(1).strip()

        # 提取含义
        desc_match = re.search(r'含义[：:]\s*(.+?)(?:\n|$)', result)
        if desc_match:
            description = desc_match.group(1).strip()

        return {
            "latex": latex,
            "description": description,
            "raw_response": result
        }

    def recognize_table(
        self,
        image: Image.Image | np.ndarray,
        context: str = ""
    ) -> dict:
        """识别表格

        根据 spec.md 要求，需要返回:
        - table_body_markdown: Markdown 格式表格
        - table_summary_text: 表格摘要
        - table_keywords: 关键词列表

        Returns:
            {
                "markdown": str,      # Markdown 表格
                "description": str,   # 表格摘要
                "keywords": list,     # 关键词
            }
        """
        prompt = f"""这是一个表格图片。请完成以下任务：

1. 识别表格内容，转换为 Markdown 格式
2. 总结表格的主要内容
3. 提取 3-5 个关键词

{f'上下文信息：{context}' if context else ''}

请严格按以下格式输出：
```markdown
[表格的 Markdown 代码]
```
摘要: [表格内容摘要，不超过50字]
关键词: [关键词1, 关键词2, 关键词3]

注意：
- Markdown 表格要完整，包含表头
- 使用 | 分隔列，|---| 分隔表头和内容"""

        result = self._call_api(prompt, image)

        # 解析结果
        markdown = ""
        description = ""
        keywords = []

        # 提取 Markdown 代码块
        md_match = re.search(r'```markdown\s*(.*?)\s*```', result, re.DOTALL)
        if md_match:
            markdown = md_match.group(1).strip()

        # 提取摘要
        desc_match = re.search(r'摘要[：:]\s*(.+?)(?:\n|$)', result)
        if desc_match:
            description = desc_match.group(1).strip()

        # 提取关键词
        kw_match = re.search(r'关键词[：:]\s*(.+?)(?:\n|$)', result)
        if kw_match:
            keywords = [k.strip() for k in kw_match.group(1).split(",") if k.strip()]

        return {
            "markdown": markdown,
            "description": description,
            "keywords": keywords,
            "raw_response": result
        }


# ============================================================================
# LLM 适配器 (DashScope / OpenAI 兼容接口)
# ============================================================================


class DashScopeLLMAdapter:
    """DashScope LLM 适配器 (Qwen)"""

    def __init__(
        self,
        api_key: str,
        model: str = "qwen-plus",
        timeout: int = 60
    ):
        self.api_base = "https://dashscope.aliyuncs.com/compatible-mode/v1"
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def generate(
        self,
        prompt: str,
        max_tokens: int = 512,
        temperature: float = 0.7
    ) -> str:
        """生成文本"""
        import requests

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": temperature
        }

        try:
            response = requests.post(
                f"{self.api_base}/chat/completions",
                headers=headers,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()
            data = response.json()
            return data["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"LLM调用失败: {e}")
            return ""

    def generate_summary(self, text: str) -> str:
        """生成摘要"""
        prompt = f"""请为以下文本生成一个简短的摘要（不超过100字）：

{text}

摘要："""
        return self.generate(prompt, max_tokens=150)

    def generate_keywords(self, text: str) -> list[str]:
        """生成关键词"""
        prompt = f"""请从以下文本中提取3-5个关键词：

{text}

关键词（用逗号分隔）："""
        result = self.generate(prompt, max_tokens=100)
        return [k.strip() for k in result.split(",") if k.strip()]


# ============================================================================
# Mock 适配器（用于测试）
# ============================================================================


class MockLayoutAdapter:
    """Mock Layout适配器"""

    def predict(self, image) -> list[dict]:
        h, w = image.shape[:2] if hasattr(image, 'shape') else (1000, 800)
        return [
            {
                "cls_id": 22,
                "label": "text",
                "score": 0.95,
                "bbox": [50, 50, w - 50, h - 50],
                "index": 0
            }
        ]

    def batch_predict(self, images, batch_size=1):
        return [self.predict(img) for img in images]


class MockVLMAdapter:
    """Mock VLM适配器"""

    def describe_image(self, image, context=""):
        return {
            "description": "这是一个文档图片的描述。",
            "caption": "",
            "type": "示意图",
            "raw_response": ""
        }

    def recognize_formula(self, image):
        return {
            "latex": "E = mc^2",
            "description": "爱因斯坦质能方程，表示质量和能量的等价关系。",
            "raw_response": ""
        }

    def recognize_table(self, image, context=""):
        return {
            "markdown": "| 项目 | 数量 |\n|------|------|\n| A | 100 |",
            "description": "项目数量统计表。",
            "keywords": ["项目", "数量", "统计"],
            "raw_response": ""
        }


class MockLLMAdapter:
    """Mock LLM适配器"""

    def generate(self, prompt, max_tokens=512):
        return "这是一个模拟的LLM响应。"

    def generate_summary(self, text):
        return "这是一个摘要。"

    def generate_keywords(self, text):
        return ["关键词1", "关键词2"]


# ============================================================================
# 适配器工厂
# ============================================================================


class AdapterFactory:
    """适配器工厂"""

    @staticmethod
    def create_layout_adapter(
        model_dir: str = "",
        device: str = "cuda",
        use_mock: bool = False,
        service_url: str = "http://localhost:8001"
    ) -> LayoutDetector:
        """创建 Layout 检测器

        优先级:
        1. Mock 模式 (use_mock=True)
        2. HTTP API 调用 layout 服务 (推荐)
        3. 本地模型 (需要 MinerU 安装)
        """
        if use_mock:
            logger.warning("使用Mock Layout适配器")
            return MockLayoutAdapter()

        # 优先使用 HTTP API 调用 layout 服务
        try:
            adapter = LayoutServiceAdapter(service_url=service_url)
            if adapter._check_health():
                logger.info(f"使用 Layout 服务: {service_url}")
                return adapter
            else:
                logger.warning(f"Layout 服务不可用: {service_url}")
        except Exception as e:
            logger.warning(f"无法连接 Layout 服务: {e}")

        # 降级到本地模型
        if model_dir:
            try:
                logger.info("尝试使用本地 Layout 模型")
                return MinerULayoutAdapter(model_dir, device)
            except Exception as e:
                logger.warning(f"本地 Layout 模型加载失败: {e}")

        # 最终降级到 Mock
        logger.warning("降级使用 Mock Layout 适配器")
        return MockLayoutAdapter()

    @staticmethod
    def create_vlm_adapter(
        api_key: str,
        model: str = "qwen-vl-plus",
        use_mock: bool = False
    ) -> VLMClient:
        """创建 VLM 客户端 (DashScope)"""
        if use_mock:
            logger.warning("使用Mock VLM适配器")
            return MockVLMAdapter()
        return DashScopeVLMAdapter(api_key, model)

    @staticmethod
    def create_llm_adapter(
        api_key: str,
        model: str = "qwen-plus",
        use_mock: bool = False
    ) -> LLMClient:
        """创建 LLM 客户端 (DashScope)"""
        if use_mock:
            logger.warning("使用Mock LLM适配器")
            return MockLLMAdapter()
        return DashScopeLLMAdapter(api_key, model)
