import asyncio
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import chat, health, ingestion, knowledge, learning, retrieval
from app.core.config import settings
from app.providers.factory import get_embedding_provider
from app.retrieval.bootstrap import ensure_vector_index_ready
from app.retrieval.retriever import clear_vector_store_cache, get_vector_store


@asynccontextmanager
async def lifespan(_app: FastAPI):
    warmup_task: asyncio.Task[None] | None = None
    skip_warmup = os.getenv("KNOWLEDGE_BRAIN_SKIP_WARMUP", "0") == "1"

    # Complete index restoration & cache reset BEFORE accepting requests so an empty DB is never pinned.
    if not skip_warmup and (settings.index_archive_url or settings.embedding_provider != "mock"):
        restored = await asyncio.to_thread(ensure_vector_index_ready, settings)
        clear_vector_store_cache()
        store = await asyncio.to_thread(get_vector_store, settings)
        chunk_count = await asyncio.to_thread(store.count)
        print(
            f"[kb-startup] ChromaDB ready={restored} count={chunk_count} collection='{settings.chroma_collection_name}'",
            flush=True,
        )

    if not skip_warmup and settings.embedding_provider != "mock":
        def _warm_up_embeddings() -> None:
            provider = get_embedding_provider(settings)
            embed = getattr(provider, "embed_query", None)
            if callable(embed):
                embed("warmup query")

        warmup_task = asyncio.create_task(asyncio.to_thread(_warm_up_embeddings))
    try:
        yield
    finally:
        if warmup_task is not None and not warmup_task.done():
            warmup_task.cancel()


app = FastAPI(title="Knowledge Brain API", version="0.1.0", lifespan=lifespan)

_cors_origins = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]
_cors_origin_regex = os.getenv("CORS_ALLOW_ORIGIN_REGEX", "").strip() or None
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_origin_regex=_cors_origin_regex,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(knowledge.router)
app.include_router(ingestion.router)
app.include_router(retrieval.router)
app.include_router(chat.router)
app.include_router(learning.router)
