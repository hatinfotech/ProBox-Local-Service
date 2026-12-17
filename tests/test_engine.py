import base64
import io
import sys
import unittest
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from server import create_app, DIMENSION, VISUAL_DIMENSION


class FakeModel:
    def __init__(self, dimension):
        self.dimension = dimension

    def encode(self, inputs, **kwargs):
        vectors = np.zeros((len(inputs), self.dimension), dtype=np.float32)
        vectors[:, 0] = 1
        return vectors


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(
            "test-token", ["http://localhost:4200"],
            lambda: FakeModel(DIMENSION), lambda: FakeModel(VISUAL_DIMENSION),
            lambda: FakeModel(VISUAL_DIMENSION),
        ), base_url="http://127.0.0.1")
        self.client.__enter__()
        self.headers = {"Authorization": "Bearer test-token"}

    def tearDown(self):
        self.client.__exit__(None, None, None)

    def test_authorization_and_info(self):
        self.assertEqual(self.client.get("/v1/info").status_code, 401)
        self.assertEqual(self.client.get("/v1/info", headers={
            **self.headers, "Origin": "https://example.org",
        }).status_code, 403)
        info = self.client.get("/v1/info", headers=self.headers).json()
        self.assertEqual(info["product_text_version"], 2)
        self.assertEqual(info["visual"]["dim"], VISUAL_DIMENSION)

    def test_text_and_image_vectors(self):
        result = self.client.post("/v1/embed", headers=self.headers, json={"texts": ["Keo 1 kg"]})
        self.assertEqual(len(base64.b64decode(result.json()["vectors"][0])), DIMENSION * 4)
        image = io.BytesIO()
        Image.new("RGB", (8, 8), "red").save(image, format="PNG")
        for endpoint, body in [
            ("/v1/embed-image", {"images": [base64.b64encode(image.getvalue()).decode()]}),
            ("/v1/embed-visual-text", {"texts": ["Keo 1 kg"]}),
        ]:
            result = self.client.post(endpoint, headers=self.headers, json=body)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(len(base64.b64decode(result.json()["vectors"][0])), VISUAL_DIMENSION * 4)

    def test_invalid_inputs(self):
        for endpoint, body in [
            ("/v1/embed-image", {"images": ["invalid"]}),
            ("/v1/embed-visual-text", {"texts": [" "]}),
            ("/v1/embed", {"texts": [" "]}),
        ]:
            self.assertEqual(self.client.post(endpoint, headers=self.headers, json=body).status_code, 422)


if __name__ == "__main__":
    unittest.main()
