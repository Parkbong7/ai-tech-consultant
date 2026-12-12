from fastapi import FastAPI

from app.api.routes import chat, health, ingestion, knowledge, learning, retrieval

app = FastAPI(title="Knowledge Brain API", version="0.1.0")

app.include_router(health.router)
app.include_router(knowledge.router)
app.include_router(ingestion.router)
app.include_router(retrieval.router)
app.include_router(chat.router)
app.include_router(learning.router)
