"""
API Schemas (Pydantic models)
"""

from typing import List, Optional

from pydantic import BaseModel, Field


class DetectionResult(BaseModel):
    """Single detection result"""

    cls_id: int = Field(..., description="Class ID (0-24)")
    label: str = Field(..., description="Class label name")
    score: float = Field(..., description="Confidence score (0.0-1.0)")
    bbox: List[int] = Field(..., description="Bounding box [xmin, ymin, xmax, ymax]")
    index: int = Field(..., description="Reading order index")


class DetectRequest(BaseModel):
    """Request for base64 image detection"""

    image_base64: str = Field(..., description="Base64 encoded image (with or without data URI prefix)")


class DetectResponse(BaseModel):
    """Response for single image detection"""

    success: bool = Field(default=True)
    result: List[DetectionResult] = Field(default_factory=list)
    elapsed_ms: float = Field(..., description="Processing time in milliseconds")


class BatchDetectRequest(BaseModel):
    """Request for batch detection"""

    images_base64: List[str] = Field(..., description="List of base64 encoded images")
    batch_size: int = Field(default=1, ge=1, le=8, description="Batch size for inference")


class BatchDetectResponse(BaseModel):
    """Response for batch detection"""

    success: bool = Field(default=True)
    results: List[List[DetectionResult]] = Field(default_factory=list)
    elapsed_ms: float = Field(..., description="Total processing time in milliseconds")


class LabelInfo(BaseModel):
    """Label information"""

    cls_id: int
    label: str
    description: str


class LabelsResponse(BaseModel):
    """Response for label list"""

    labels: List[LabelInfo]
    count: int


class HealthResponse(BaseModel):
    """Health check response"""

    status: str = "ok"
    model_loaded: bool
    device: str
    gpu_available: bool


class ErrorResponse(BaseModel):
    """Error response"""

    success: bool = False
    error: str
    detail: Optional[str] = None
