from fastapi import FastAPI

app = FastAPI(title="Meeting-to-Scope Multi-Agent System", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "meeting-to-scope"}
