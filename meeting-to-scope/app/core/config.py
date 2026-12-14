import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

_REPO_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_REPO_ROOT / ".env")
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Settings:
    port: int = int(os.getenv("PORT") or os.getenv("MEETING_TO_SCOPE_PORT", "8003"))
    knowledge_brain_api_url: str = field(
        default_factory=lambda: os.getenv("KNOWLEDGE_BRAIN_API_URL", "http://127.0.0.1:8001").rstrip("/")
    )
    knowledge_brain_timeout_seconds: float = float(
        os.getenv("KNOWLEDGE_BRAIN_TIMEOUT_SECONDS", "30.0")
    )
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "gemini"))
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", ""),
        repr=False,
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)
    )
    anthropic_api_key: str = field(
        default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""),
        repr=False,
    )
    proposal_store_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv(
                "MEETING_TO_SCOPE_PROPOSAL_DIR",
                str(_REPO_ROOT / "data" / "sync" / "meeting_proposals"),
            )
        )
    )


settings = Settings()
