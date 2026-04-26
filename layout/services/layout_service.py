"""
Layout Detection Service
"""

import base64
import io
import time
from typing import List, Optional, Tuple

import numpy as np
import torch
from PIL import Image

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import settings, PP_DOCLAYOUT_V2_LABELS
from models.pp_doclayoutv2 import PPDocLayoutV2LayoutModel, download_model


class LayoutService:
    """Layout detection service"""

    _instance: Optional["LayoutService"] = None
    _model: Optional[PPDocLayoutV2LayoutModel] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @property
    def model(self) -> PPDocLayoutV2LayoutModel:
        """Lazy load model"""
        if self._model is None:
            self._load_model()
        return self._model

    def _load_model(self):
        """Load model with automatic download"""
        model_path = settings.model_path

        # Check if model exists, download if not
        if not os.path.exists(model_path) or not os.path.exists(os.path.join(model_path, "config.json")):
            print(f"Model not found at {model_path}, downloading...")
            model_path = download_model(
                model_source=settings.model_source,
                cache_dir=settings.cache_dir,
            )

        print(f"Loading model from {model_path}...")
        self._model = PPDocLayoutV2LayoutModel(
            weight=model_path,
            device=settings.device,
            imgsz=settings.image_size,
            conf=settings.confidence_threshold,
            use_paddlex_filter_boxes=settings.use_paddlex_filter,
        )
        print(f"Model loaded on device: {self._model.device}")

    @staticmethod
    def decode_base64_image(image_base64: str) -> Image.Image:
        """Decode base64 image to PIL Image"""
        # Remove data URI prefix if present
        if image_base64.startswith("data:"):
            image_base64 = image_base64.split(",", 1)[1]

        image_bytes = base64.b64decode(image_base64)
        return Image.open(io.BytesIO(image_bytes))

    def detect(self, image: Image.Image | np.ndarray) -> Tuple[List[dict], float]:
        """
        Detect layout in a single image.

        Returns:
            Tuple of (results, elapsed_ms)
        """
        start_time = time.time()

        results = self.model.predict(image)

        elapsed_ms = (time.time() - start_time) * 1000
        return results, elapsed_ms

    def detect_batch(
        self,
        images: List[Image.Image | np.ndarray],
        batch_size: int = 1
    ) -> Tuple[List[List[dict]], float]:
        """
        Detect layout in multiple images.

        Returns:
            Tuple of (results_list, elapsed_ms)
        """
        start_time = time.time()

        results = self.model.batch_predict(images, batch_size=batch_size)

        elapsed_ms = (time.time() - start_time) * 1000
        return results, elapsed_ms

    @staticmethod
    def is_gpu_available() -> bool:
        """Check if GPU is available"""
        return torch.cuda.is_available()

    @staticmethod
    def get_device() -> str:
        """Get current device"""
        if torch.cuda.is_available():
            return f"cuda:{torch.cuda.current_device()}"
        return "cpu"

    @staticmethod
    def get_labels() -> List[dict]:
        """Get list of supported labels"""
        return [
            {
                "cls_id": i,
                "label": label,
                "description": _get_label_description(label)
            }
            for i, label in enumerate(PP_DOCLAYOUT_V2_LABELS)
        ]


def _get_label_description(label: str) -> str:
    """Get description for a label"""
    descriptions = {
        "abstract": "论文摘要",
        "algorithm": "算法块",
        "aside_text": "页边注文本",
        "chart": "图表",
        "content": "目录块",
        "display_formula": "独立公式",
        "doc_title": "文章标题",
        "figure_title": "图表标题",
        "footer": "页脚文本",
        "footer_image": "页脚图片",
        "footnote": "页脚注释",
        "formula_number": "公式编号",
        "header": "页眉文本",
        "header_image": "页眉图片",
        "image": "图片",
        "inline_formula": "行内公式",
        "number": "页码",
        "paragraph_title": "段落标题",
        "reference": "参考文献",
        "reference_content": "参考文献内容",
        "seal": "印章",
        "table": "表格",
        "text": "一般文本",
        "vertical_text": "竖排文本",
        "vision_footnote": "图表脚注",
    }
    return descriptions.get(label, "")


# Global service instance
layout_service = LayoutService()
