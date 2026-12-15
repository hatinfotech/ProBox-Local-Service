import base64
import hmac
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
MAX_CHARS = 1000


class Normalization(BaseModel):
    strip_promo: bool = False
    unify_units: bool = False


class EmbeddingRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=MAX_BATCH)
    encoding: Literal["base64", "float"] = "base64"
    input_type: Literal["query", "passage"] = "passage"
    normalize: Normalization = Field(default_factory=Normalization)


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


def create_app(token, origins, load_model):
    lock = threading.Lock()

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
        return {"model": MODEL, "dim": DIMENSION, "limits": {
            "max_texts_per_request": MAX_BATCH, "max_text_chars": MAX_CHARS,
        }}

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
        model_kwargs={"use_safetensors": True},
    )
    model.max_seq_length = 128
    if model.get_embedding_dimension() != DIMENSION:
        raise RuntimeError("Unexpected BGE-M3 embedding dimension")
    return model


if __name__ == "__main__":
    uvicorn.run(
        create_app(os.environ["PROBOX_LOCAL_TOKEN"], json.loads(os.environ["PROBOX_LOCAL_ORIGINS"]), load_bge_m3),
        host="127.0.0.1", port=3002, access_log=False,
    )
