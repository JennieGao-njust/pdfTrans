"""
PP-DocLayoutV2 Layout Detection Service

A standalone FastAPI service for document layout detection.
"""

import os
import sys

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from contextlib import asynccontextmanager

import torch
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.routes import router
from config import settings
from services.layout_service import layout_service


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan events"""
    # Startup: preload model
    print(f"Starting Layout Detection Service on {settings.host}:{settings.port}")
    print(f"Device: {settings.device}")
    print(f"GPU available: {torch.cuda.is_available()}")

    # Preload model
    print("Preloading model...")
    _ = layout_service.model
    print("Model loaded successfully!")

    yield

    # Shutdown
    print("Shutting down...")


app = FastAPI(
    title="PP-DocLayoutV2 Layout Detection Service",
    description="""
A standalone service for document layout detection using PP-DocLayoutV2 model.

## Features

- **25 layout categories**: text, title, table, image, formula, etc.
- **Reading order**: Correct order for multi-column and complex layouts
- **Batch processing**: Process multiple images at once

## Endpoints

- `POST /detect` - Detect layout in a single image (base64)
- `POST /detect/file` - Detect layout in a single image (file upload)
- `POST /detect/batch` - Detect layout in multiple images
- `GET /labels` - Get list of supported labels
- `GET /health` - Health check
    """,
    version="1.0.0",
    lifespan=lifespan,
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routes
app.include_router(router, prefix="/api/v1")


@app.get("/", tags=["Root"])
async def root():
    """Root endpoint"""
    return {
        "service": "PP-DocLayoutV2 Layout Detection",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/v1/health",
    }


if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )
