"""
Run layout detection on a test image and save results
"""

import os
import sys
import json
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image, ImageDraw, ImageFont
import numpy as np

from config import settings, PP_DOCLAYOUT_V2_LABELS
from models.pp_doclayoutv2 import PPDocLayoutV2LayoutModel, download_model


# Color palette for visualization
COLORS = [
    "#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4", "#FFEAA7",
    "#DDA0DD", "#98D8C8", "#F7DC6F", "#BB8FCE", "#85C1E9",
    "#F8B500", "#00CED1", "#FF69B4", "#32CD32", "#FFD700",
    "#FF4500", "#9370DB", "#20B2AA", "#FF6347", "#7B68EE",
    "#3CB371", "#DC143C", "#00FA9A", "#FF1493", "#1E90FF",
]


def load_model():
    """Load the layout model"""
    # Use ModelScope cached model
    model_path = "/home/gjn/.cache/modelscope/hub/models/OpenDataLab/PDF-Extract-Kit-1___0/models/Layout/PP-DocLayoutV2"

    if not os.path.exists(model_path) or not os.path.exists(os.path.join(model_path, "config.json")):
        raise FileNotFoundError(f"Model not found at {model_path}")

    print(f"Loading model from {model_path}...")
    model = PPDocLayoutV2LayoutModel(
        weight=model_path,
        device="cpu",  # Use CPU due to old CUDA driver
        imgsz=settings.image_size,
        conf=settings.confidence_threshold,
        use_paddlex_filter_boxes=settings.use_paddlex_filter,
    )
    print(f"Model loaded on device: {model.device}")
    return model


def visualize_results(image: Image.Image, results: list, output_path: str):
    """Draw bounding boxes on image and save"""
    img_draw = image.copy().convert("RGB")
    draw = ImageDraw.Draw(img_draw)

    # Try to load a font, fallback to default
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 16)
    except:
        font = ImageFont.load_default()

    for i, result in enumerate(results):
        bbox = result["bbox"]
        label = result["label"]
        score = result["score"]
        color = COLORS[result["cls_id"] % len(COLORS)]

        # Draw bounding box
        x1, y1, x2, y2 = bbox
        draw.rectangle([x1, y1, x2, y2], outline=color, width=3)

        # Draw label background
        text = f"{label}: {score:.2f}"
        text_bbox = draw.textbbox((x1, y1 - 20), text, font=font)
        draw.rectangle(text_bbox, fill=color)

        # Draw label text
        draw.text((x1, y1 - 20), text, fill="white", font=font)

    img_draw.save(output_path)
    print(f"Saved visualization to {output_path}")


def main():
    # Paths
    input_image = "/home/gjn/project/pdfTrans/layout/image/1.jpg"
    result_dir = "/home/gjn/project/pdfTrans/layout/result"

    # Load image
    print(f"Loading image: {input_image}")
    image = Image.open(input_image)
    print(f"Image size: {image.size}")

    # Load model
    print("\nLoading model...")
    model = load_model()

    # Run inference
    print("\nRunning inference...")
    start_time = time.time()
    results = model.predict(image)
    elapsed_ms = (time.time() - start_time) * 1000
    print(f"Inference time: {elapsed_ms:.2f} ms")
    print(f"Detected {len(results)} layout elements")

    # Prepare results
    output_data = {
        "input_image": input_image,
        "image_size": list(image.size),
        "inference_time_ms": round(elapsed_ms, 2),
        "device": model.device,
        "detection_count": len(results),
        "detections": results,
        "timestamp": datetime.now().isoformat(),
    }

    # Save JSON results
    json_path = os.path.join(result_dir, "layout_result.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(output_data, f, ensure_ascii=False, indent=2)
    print(f"\nSaved JSON results to {json_path}")

    # Save visualization
    vis_path = os.path.join(result_dir, "layout_visualization.jpg")
    visualize_results(image, results, vis_path)

    # Print summary
    print("\n" + "="*60)
    print("DETECTION SUMMARY")
    print("="*60)
    for i, det in enumerate(results):
        print(f"{i+1}. [{det['label']}] score={det['score']:.3f} bbox={det['bbox']}")

    # Count by label
    print("\n" + "="*60)
    print("COUNT BY LABEL")
    print("="*60)
    label_counts = {}
    for det in results:
        label = det["label"]
        label_counts[label] = label_counts.get(label, 0) + 1
    for label, count in sorted(label_counts.items(), key=lambda x: -x[1]):
        print(f"  {label}: {count}")


if __name__ == "__main__":
    main()
