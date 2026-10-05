"""轻量 BGE 服务 — 本地 CPU 推理容器

两个角色（由 BGE_MODE 环境变量决定）：
- embed:  POST /v1/embeddings  OpenAI 兼容格式，供 ai 的 EmbeddingClient 调用
- rerank: POST /v1/score       vLLM 风格 text_1/text_2 格式，供 RerankerClient 调用

模型从 BGE_MODEL_NAME 指定的 HuggingFace 仓库加载（容器内默认走 hf-mirror.com 镜像），
首次启动自动下载并缓存在 /root/.cache/huggingface（compose 卷持久化）。
"""

import math
import os

from fastapi import FastAPI
from pydantic import BaseModel

BGE_MODE = os.environ.get("BGE_MODE", "embed")
BGE_MODEL_NAME = os.environ.get("BGE_MODEL_NAME", "BAAI/bge-m3")

app = FastAPI(title="bge-service", docs_url=None, redoc_url=None)

if BGE_MODE == "embed":
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(BGE_MODEL_NAME, device="cpu")
else:
    from sentence_transformers import CrossEncoder

    model = CrossEncoder(BGE_MODEL_NAME, device="cpu")


@app.get("/health")
def health():
    return {"status": "ok", "mode": BGE_MODE, "model": BGE_MODEL_NAME}


class EmbeddingsRequest(BaseModel):
    model: str = ""
    input: str | list[str]


@app.post("/v1/embeddings")
def embeddings(req: EmbeddingsRequest):
    """OpenAI 兼容：{"model", "input": str|list[str]} → {"data": [{"index", "embedding"}]}"""
    texts = req.input if isinstance(req.input, list) else [req.input]
    vectors = model.encode(texts, normalize_embeddings=True).tolist()
    return {
        "object": "list",
        "data": [
            {"object": "embedding", "index": i, "embedding": vec}
            for i, vec in enumerate(vectors)
        ],
        "model": BGE_MODEL_NAME,
        "usage": {"prompt_tokens": 0, "total_tokens": 0},
    }


class ScoreRequest(BaseModel):
    model: str = ""
    text_1: str
    text_2: list[str]


@app.post("/v1/score")
def score(req: ScoreRequest):
    """vLLM 风格：{"text_1": query, "text_2": [candidates]} → {"data": [{"index", "score"}]}

    分数经 sigmoid 映射到 0~1（越接近 1 越相关）。
    """
    pairs = [[req.text_1, candidate] for candidate in req.text_2]
    logits = model.predict(pairs).tolist()
    return {
        "data": [
            {"index": i, "score": 1.0 / (1.0 + math.exp(-logit))}
            for i, logit in enumerate(logits)
        ]
    }
