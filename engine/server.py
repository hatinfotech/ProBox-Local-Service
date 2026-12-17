import base64
import hmac
import io
import json
import os
import re
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from pydantic import BaseModel, Field
import uvicorn

MODEL = "BAAI/bge-m3"
REVISION = "5617a9f61b028005a4858fdac845db406aefb181"
DIMENSION = 1024
MAX_BATCH = 128
MAX_CHARS = 6000
VISUAL_MODEL = "sentence-transformers/clip-ViT-B-32"
VISUAL_REVISION = "327ab6726d33c0e22f920c83f2ff9e4bd38ca37f"
VISUAL_TEXT_MODEL = "sentence-transformers/clip-ViT-B-32-multilingual-v1"
VISUAL_TEXT_REVISION = "58edf8cada9e398793dca955574a48cbb7f18be2"
VISUAL_DIMENSION = 512
MAX_IMAGE_BYTES = 5 * 1024 * 1024


class Normalization(BaseModel):
    strip_promo: bool = False
    unify_units: bool = False


class EmbeddingRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=MAX_BATCH)
    encoding: Literal["base64", "float"] = "base64"
    input_type: Literal["query", "passage"] = "passage"
    normalize: Normalization = Field(default_factory=Normalization)


class ImageEmbeddingRequest(BaseModel):
    images: list[str] = Field(min_length=1, max_length=8)


def normalize(text, options):
    if options.strip_promo:
        text = re.sub(r"\([^()]*(?:khuyến mãi|khuyến mại|mua \d+|tặng)[^()]*\)", "", text, flags=re.I)
    if options.unify_units:
        from decimal import Decimal

        def quantity(match):
            number = Decimal(match[1].replace(",", "."))
            unit = match[2].lower()
            if unit in {"kg", "l", "lít"}:
                number *= 1000
            return format(number.normalize(), "f") + ("ml" if unit in {"l", "lít", "ml"} else "g")

        text = re.sub(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(kg|g|lít|ml|l)(?!\w)", quantity, text, flags=re.I)
    return " ".join(text.split())


def create_app(token, origins, load_model, load_visual=None, load_visual_text=None):
    lock = threading.Lock()
    visual_models = {}

    @asynccontextmanager
    async def lifespan(app):
        app.state.model = load_model()
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    def authorize(request):
        header = request.headers.get("authorization", "")
        if not hmac.compare_digest(header.encode("utf-8"), ("Bearer " + token).encode("utf-8")):
            raise HTTPException(401, "Invalid local token")
        if request.headers.get("origin") and request.headers["origin"] not in origins:
            raise HTTPException(403, "Origin not allowed")

    @app.get("/health")
    def health():
        return {"status": "ok", "model": MODEL, "dim": DIMENSION}

    @app.get("/v1/info")
    def info(request: Request):
        authorize(request)
        return {"model": MODEL, "dim": DIMENSION, "product_text_version": 2, "limits": {
            "max_texts_per_request": MAX_BATCH, "max_text_chars": MAX_CHARS,
        }, "visual": {"model": VISUAL_MODEL, "revision": VISUAL_REVISION, "dim": VISUAL_DIMENSION,
                      "available": load_visual is not None and load_visual_text is not None}}

    def visual_encode(kind, inputs, loader):
        if loader is None:
            raise HTTPException(503, "Visual model unavailable")
        if not lock.acquire(blocking=False):
            raise HTTPException(503, "Model is busy")
        try:
            if kind not in visual_models:
                visual_models[kind] = loader()
            vectors = visual_models[kind].encode(
                inputs, normalize_embeddings=True, show_progress_bar=False,
            ).astype("<f4", copy=False)
            if vectors.shape != (len(inputs), VISUAL_DIMENSION):
                raise RuntimeError("Unexpected visual embedding dimension")
            return {"model": VISUAL_MODEL, "revision": VISUAL_REVISION, "dim": VISUAL_DIMENSION,
                    "vectors": [base64.b64encode(row.tobytes()).decode("ascii") for row in vectors]}
        finally:
            lock.release()

    @app.post("/v1/embed-image")
    def embed_image(request: Request, body: ImageEmbeddingRequest):
        authorize(request)
        from PIL import Image, UnidentifiedImageError
        images = []
        for encoded in body.images:
            if len(encoded) > (MAX_IMAGE_BYTES + 2) // 3 * 4:
                raise HTTPException(422, "Image too large")
            try:
                raw = base64.b64decode(encoded, validate=True)
                if len(raw) > MAX_IMAGE_BYTES:
                    raise ValueError("Image too large")
                with Image.open(io.BytesIO(raw)) as image:
                    if image.width * image.height > 16_000_000:
                        raise ValueError("Image dimensions too large")
                    images.append(image.convert("RGB"))
            except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
                raise HTTPException(422, "Invalid image")
        return visual_encode("image", images, load_visual)

    @app.post("/v1/embed-visual-text")
    def embed_visual_text(request: Request, body: EmbeddingRequest):
        authorize(request)
        if len(body.texts) > 32 or any(not text.strip() or len(text) > 1000 for text in body.texts):
            raise HTTPException(422, "Invalid text length")
        return visual_encode("text", body.texts, load_visual_text)

    @app.post("/v1/embed")
    def embed(request: Request, body: EmbeddingRequest):
        authorize(request)
        if any(not text.strip() or len(text) > MAX_CHARS for text in body.texts):
            raise HTTPException(422, "Invalid text length")
        texts = [normalize(text, body.normalize) or text.strip() for text in body.texts]
        if not lock.acquire(blocking=False):
            raise HTTPException(503, "Model is busy")
        try:
            vectors = app.state.model.encode(
                texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False,
            ).astype("<f4", copy=False)
        finally:
            lock.release()
        return {
            "model": MODEL, "dim": DIMENSION, "count": len(texts), "encoding": body.encoding,
            "vectors": [base64.b64encode(row.tobytes()).decode("ascii") for row in vectors]
            if body.encoding == "base64" else vectors.tolist(),
        }

    return app


def load_bge_m3():
    import torch
    from sentence_transformers import SentenceTransformer

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    model = SentenceTransformer(
        MODEL, revision=REVISION, device="cpu", trust_remote_code=False,
    )
    model.max_seq_length = 512
    if model.get_embedding_dimension() != DIMENSION:
        raise RuntimeError("Unexpected BGE-M3 embedding dimension")
    return model


def load_clip_image():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(VISUAL_MODEL, revision=VISUAL_REVISION, device="cpu", trust_remote_code=False)


def load_clip_text():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(VISUAL_TEXT_MODEL, revision=VISUAL_TEXT_REVISION, device="cpu", trust_remote_code=False)


if __name__ == "__main__":
    uvicorn.run(
        create_app(os.environ["PROBOX_LOCAL_TOKEN"], json.loads(os.environ["PROBOX_LOCAL_ORIGINS"]),
                   load_bge_m3, load_clip_image, load_clip_text),
        host="127.0.0.1", port=3002, access_log=False,
    )
