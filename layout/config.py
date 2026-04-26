"""
Layout Detection Service Configuration
"""

import os
from dataclasses import dataclass, field


@dataclass
class Settings:
    """Service configuration"""

    # Server
    host: str = "0.0.0.0"
    port: int = 8001

    # Model
    model_name: str = "opendatalab/PDF-Extract-Kit-1.0"
    model_subpath: str = "models/Layout/PP-DocLayoutV2"
    device: str = "cpu"  # Use CPU (CUDA driver too old)

    # Model path (direct path to downloaded model)
    model_path_override: str = "/home/gjn/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1___0/models/Layout/PP-DocLayoutV2"

    # Download
    # Options: "huggingface", "modelscope"
    model_source: str = field(
        default_factory=lambda: os.getenv("MINERU_MODEL_SOURCE", "modelscope")
    )

    # Cache
    cache_dir: str = field(
        default_factory=lambda: os.path.expanduser("~/.cache/modelscope/hub")
    )

    # Inference
    image_size: tuple = (800, 800)
    confidence_threshold: float = 0.5
    use_paddlex_filter: bool = True

    @property
    def model_path(self) -> str:
        """Full model path"""
        if self.model_path_override and os.path.exists(self.model_path_override):
            return self.model_path_override
        return f"{self.cache_dir}/{self.model_subpath.split('/')[-1]}"


# Global settings instance
settings = Settings()


# PP-DocLayoutV2 Labels (25 classes)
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

# Default class confidence thresholds
DEFAULT_CLASS_THRESHOLDS = [
    0.5,   # 0  abstract
    0.5,   # 1  algorithm
    0.5,   # 2  aside_text
    0.5,   # 3  chart
    0.5,   # 4  content
    0.4,   # 5  display_formula
    0.4,   # 6  doc_title
    0.5,   # 7  figure_title
    0.5,   # 8  footer
    0.5,   # 9  footer_image
    0.5,   # 10 footnote
    0.5,   # 11 formula_number
    0.5,   # 12 header
    0.5,   # 13 header_image
    0.5,   # 14 image
    0.4,   # 15 inline_formula
    0.5,   # 16 number
    0.4,   # 17 paragraph_title
    0.5,   # 18 reference
    0.5,   # 19 reference_content
    0.45,  # 20 seal
    0.5,   # 21 table
    0.4,   # 22 text
    0.4,   # 23 vertical_text
    0.5,   # 24 vision_footnote
]

# Default class order for reading-order decoding
DEFAULT_CLASS_ORDER = [
    4,   # 0  abstract
    2,   # 1  algorithm
    14,  # 2  aside_text
    1,   # 3  chart
    5,   # 4  content
    7,   # 5  display_formula
    8,   # 6  doc_title
    6,   # 7  figure_title
    11,  # 8  footer
    11,  # 9  footer
    9,   # 10 footnote
    13,  # 11 formula_number
    10,  # 12 header
    10,  # 13 header_image
    1,   # 14 image
    2,   # 15 inline_formula
    3,   # 16 number
    0,   # 17 paragraph_title
    2,   # 18 reference
    2,   # 19 reference_content
    12,  # 20 seal
    1,   # 21 table
    2,   # 22 text
    15,  # 23 vertical_text
    6,   # 24 vision_footnote
]
