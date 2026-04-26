"""
Tests for Layout Detection Service
"""

import base64
import io
import os
import sys

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import PP_DOCLAYOUT_V2_LABELS, settings


class TestConfig:
    """Test configuration"""

    def test_labels_count(self):
        """Test that we have 25 labels"""
        assert len(PP_DOCLAYOUT_V2_LABELS) == 25

    def test_labels_content(self):
        """Test label content"""
        assert PP_DOCLAYOUT_V2_LABELS[0] == "abstract"
        assert PP_DOCLAYOUT_V2_LABELS[5] == "display_formula"
        assert PP_DOCLAYOUT_V2_LABELS[21] == "table"
        assert PP_DOCLAYOUT_V2_LABELS[22] == "text"

    def test_settings_defaults(self):
        """Test default settings"""
        assert settings.port == 8001
        assert settings.device == "cuda"
        assert settings.confidence_threshold == 0.5


class TestUtils:
    """Test utility functions"""

    @staticmethod
    def create_test_image(width: int = 800, height: int = 1000) -> Image.Image:
        """Create a test image with some text-like regions"""
        img = Image.new("RGB", (width, height), color="white")
        return img

    def test_create_test_image(self):
        """Test image creation"""
        img = self.create_test_image()
        assert img.size == (800, 1000)
        assert img.mode == "RGB"


class TestModelLoading:
    """Test model loading (requires GPU and model download)"""

    @pytest.fixture(scope="class")
    def model(self):
        """Load model once for all tests"""
        pytest.importorskip("torch")
        pytest.importorskip("transformers")

        from models.pp_doclayoutv2 import PPDocLayoutV2LayoutModel

        # Skip if model not downloaded
        model_path = settings.model_path
        if not os.path.exists(model_path):
            pytest.skip(f"Model not found at {model_path}")

        return PPDocLayoutV2LayoutModel(
            weight=model_path,
            device="cpu",  # Use CPU for testing
        )

    def test_model_loaded(self, model):
        """Test that model is loaded"""
        assert model is not None
        assert model.model is not None

    def test_predict_single(self, model):
        """Test single image prediction"""
        img = TestUtils.create_test_image()
        results = model.predict(img)

        assert isinstance(results, list)
        # Result structure
        if len(results) > 0:
            result = results[0]
            assert "cls_id" in result
            assert "label" in result
            assert "score" in result
            assert "bbox" in result
            assert "index" in result

    def test_predict_batch(self, model):
        """Test batch prediction"""
        images = [TestUtils.create_test_image() for _ in range(2)]
        results = model.batch_predict(images, batch_size=1)

        assert len(results) == 2
        assert all(isinstance(r, list) for r in results)


class TestAPI:
    """Test API endpoints (requires running server)"""

    @pytest.fixture
    def test_image_base64(self):
        """Create base64 encoded test image"""
        img = TestUtils.create_test_image()
        buffer = io.BytesIO()
        img.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def test_decode_base64(self, test_image_base64):
        """Test base64 decoding"""
        from services.layout_service import LayoutService

        img = LayoutService.decode_base64_image(test_image_base64)
        assert isinstance(img, Image.Image)
        assert img.size == (800, 1000)

    def test_decode_base64_with_prefix(self, test_image_base64):
        """Test base64 decoding with data URI prefix"""
        from services.layout_service import LayoutService

        prefixed = f"data:image/png;base64,{test_image_base64}"
        img = LayoutService.decode_base64_image(prefixed)
        assert isinstance(img, Image.Image)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
