"""Hybrid index: dense (bge-small-en-v1.5 in a persistent ChromaDB) + lexical (BM25), fused by Reciprocal Rank Fusion."""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Okapi

from app.core.settings import get_settings
from app.services.research.ingest import load_chunks

QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
RRF_K = 60


@lru_cache
def embedder():
    import torch
    from sentence_transformers import SentenceTransformer

    torch.manual_seed(42)
    return SentenceTransformer(get_settings().embedding_model, device="cpu")


def embed(texts: list[str], query: bool = False) -> np.ndarray:
    if query:
        texts = [QUERY_PREFIX + t for t in texts]
    return embedder().encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)


@lru_cache
def chroma_collection():
    import chromadb

    client = chromadb.PersistentClient(path=get_settings().chroma_dir,
                                       settings=chromadb.Settings(anonymized_telemetry=False))
    return client.get_or_create_collection("corpus", metadata={"hnsw:space": "cosine"})


def _meta(c: dict) -> dict:
    m = {"doc_id": c["doc_id"], "page": c["page"], "corpus": c["corpus"], "doc_type": c["doc_type"],
         "primary": c["primary"] if c["primary"] is not None else -1}
    for code in c["funds"]:
        m[f"fund_{code}"] = True
    return m


def build_index() -> int:
    import chromadb

    chunks = load_chunks()
    client = chromadb.PersistentClient(path=get_settings().chroma_dir,
                                       settings=chromadb.Settings(anonymized_telemetry=False))
    try:
        client.delete_collection("corpus")
    except Exception:  # noqa: BLE001 - collection may not exist on first run
        pass
    col = client.create_collection("corpus", metadata={"hnsw:space": "cosine"})
    B = 256
    for i in range(0, len(chunks), B):
        part = chunks[i:i + B]
        col.add(ids=[c["id"] for c in part], embeddings=embed([c["text"] for c in part]).tolist(),
                metadatas=[_meta(c) for c in part], documents=[c["text"] for c in part])
    chroma_collection.cache_clear()
    return len(chunks)


_TOK = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")


def tokenize(t: str) -> list[str]:
    return _TOK.findall(t.lower().replace(",", ""))


@lru_cache
def bm25_all():
    chunks = load_chunks()
    return BM25Okapi([tokenize(c["text"]) for c in chunks]), chunks


def search(query: str, corpus: str = "funds", fund_code: int | None = None, k: int | None = None) -> list[dict]:
    k = k or get_settings().retrieval_top_k
    bm, chunks = bm25_all()
    allowed = [i for i, c in enumerate(chunks) if c["corpus"] == corpus and (fund_code is None or fund_code in c["funds"])]
    if not allowed:
        return []
    scores = bm.get_scores(tokenize(query))
    lex = sorted(allowed, key=lambda i: -scores[i])[:50]
    where = {"corpus": corpus} if fund_code is None else {"$and": [{"corpus": corpus}, {f"fund_{fund_code}": True}]}
    try:
        res = chroma_collection().query(query_embeddings=embed([query], query=True).tolist(), n_results=min(50, len(allowed)),
                                        where=where)
        dense_ids = res["ids"][0]
    except Exception:  # noqa: BLE001 - index not built: lexical only
        dense_ids = []
    id_to_idx = {c["id"]: i for i, c in enumerate(chunks)}
    fused: dict[int, float] = {}
    for r, i in enumerate(lex):
        fused[i] = fused.get(i, 0) + 1 / (RRF_K + r + 1)
    for r, cid in enumerate(dense_ids):
        i = id_to_idx.get(cid)
        if i is not None:
            fused[i] = fused.get(i, 0) + 1 / (RRF_K + r + 1)
    top = sorted(fused, key=lambda i: -fused[i])[:k]
    out = []
    for i in top:
        c = dict(chunks[i])
        c["rrf"] = round(fused[i], 5)
        c["bm25"] = round(float(scores[i]), 3)
        out.append(c)
    return out
