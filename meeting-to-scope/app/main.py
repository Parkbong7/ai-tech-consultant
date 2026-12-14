from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import get_knowledge_client, router
from app.core.config import settings
from app.storage.proposal_store import ProposalStore


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ProposalStore(settings.proposal_store_dir).ensure_seed_proposals()
    yield
    await get_knowledge_client().aclose()


app = FastAPI(title="Meeting-to-Scope Multi-Agent System", version="0.1.0", lifespan=lifespan)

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

app.include_router(router)
