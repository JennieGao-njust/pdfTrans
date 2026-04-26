"""
API Routes
"""

import io
from typing import List

from fastapi import APIRouter, File, HTTPException, UploadFile

from .schemas import (
    BatchDetectRequest,
    BatchDetectResponse,
    DetectRequest,
    DetectResponse,
    DetectionResult,
    ErrorResponse,
    HealthResponse,
    LabelInfo,
    LabelsResponse,
)
from services.layout_service import layout_service

router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["System"])
async def health_check():
    """Health check endpoint"""
    return HealthResponse(
        status="ok",
        model_loaded=layout_service._model is not None,
        device=layout_service.get_device(),
        gpu_available=layout_service.is_gpu_available(),
    )


@router.get("/labels", response_model=LabelsResponse, tags=["System"])
async def get_labels():
    """Get list of supported labels"""
    labels = layout_service.get_labels()
    return LabelsResponse(
        labels=[LabelInfo(**l) for l in labels],
        count=len(labels),
    )


@router.post(
    "/detect",
    response_model=DetectResponse,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    tags=["Detection"],
)
async def detect_layout(request: DetectRequest):
    """
    Detect layout in a single image (base64 input).

    Accepts base64 encoded image, returns detected layout elements.
    """
    try:
        image = layout_service.decode_base64_image(request.image_base64)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image data: {str(e)}")

    try:
        results, elapsed_ms = layout_service.detect(image)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Detection failed: {str(e)}")

    return DetectResponse(
        success=True,
        result=[DetectionResult(**r) for r in results],
        elapsed_ms=elapsed_ms,
    )


@router.post(
    "/detect/file",
    response_model=DetectResponse,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    tags=["Detection"],
)
async def detect_layout_file(file: UploadFile = File(...)):
    """
    Detect layout in a single image (file upload).

    Accepts image file upload, returns detected layout elements.
    """
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File must be an image")

    try:
        content = await file.read()
        from PIL import Image
        image = Image.open(io.BytesIO(content))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image file: {str(e)}")

    try:
        results, elapsed_ms = layout_service.detect(image)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Detection failed: {str(e)}")

    return DetectResponse(
        success=True,
        result=[DetectionResult(**r) for r in results],
        elapsed_ms=elapsed_ms,
    )


@router.post(
    "/detect/batch",
    response_model=BatchDetectResponse,
    responses={400: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    tags=["Detection"],
)
async def detect_layout_batch(request: BatchDetectRequest):
    """
    Detect layout in multiple images (base64 input).

    Accepts list of base64 encoded images, returns detected layout elements for each.
    """
    if len(request.images_base64) == 0:
        raise HTTPException(status_code=400, detail="No images provided")

    if len(request.images_base64) > 20:
        raise HTTPException(status_code=400, detail="Maximum 20 images per batch")

    images = []
    for i, img_base64 in enumerate(request.images_base64):
        try:
            image = layout_service.decode_base64_image(img_base64)
            images.append(image)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid image data at index {i}: {str(e)}"
            )

    try:
        results, elapsed_ms = layout_service.detect_batch(
            images,
            batch_size=request.batch_size
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Detection failed: {str(e)}")

    return BatchDetectResponse(
        success=True,
        results=[[DetectionResult(**r) for r in img_results] for img_results in results],
        elapsed_ms=elapsed_ms,
    )
