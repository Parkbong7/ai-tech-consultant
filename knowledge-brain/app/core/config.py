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
    port: int = int(os.getenv("PORT") or os.getenv("KNOWLEDGE_BRAIN_PORT", "8001"))
    data_dir: Path = Path(os.getenv("KNOWLEDGE_BRAIN_DATA_DIR", str(_REPO_ROOT / "data"))).resolve()
    index_archive_url: str = field(
        default_factory=lambda: os.getenv("KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL", "")
    )
    require_index: bool = field(
        default_factory=lambda: os.getenv("KNOWLEDGE_BRAIN_REQUIRE_INDEX", "false").lower() == "true"
    )
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "gemini"))
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", "") or os.getenv("GOOGLE_API_KEY", ""),
        repr=False,
    )
    gemini_model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL))
    embedding_provider: str = os.getenv("EMBEDDING_PROVIDER", "sentence-transformers")
    embedding_model_name: str = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")
    anthropic_api_key: str = field(
        default_factory=lambda: os.getenv("ANTHROPIC_API_KEY", ""),
        repr=False,
    )
    rag_min_relevance_score: float = float(os.getenv("RAG_MIN_RELEVANCE_SCORE", "0.25"))
    default_sitemap_url: str = os.getenv(
        "KNOWLEDGE_BRAIN_SITEMAP_URL",
        "https://support.brilliantdirectories.com/support/sitemap.xml",
    )
    crawler_user_agent: str = os.getenv(
        "KNOWLEDGE_BRAIN_USER_AGENT",
        "AITechConsultantBot/0.1 (+https://example.local/bot)",
    )
    respect_robots_txt: bool = os.getenv("KNOWLEDGE_BRAIN_RESPECT_ROBOTS", "true").lower() == "true"
    ingestion_timeout_seconds: float = float(os.getenv("INGESTION_TIMEOUT_SECONDS", "15.0"))
    ingestion_request_delay_seconds: float = float(
        os.getenv("INGESTION_REQUEST_DELAY_SECONDS", "0.5")
    )
    ingestion_max_concurrency: int = int(os.getenv("INGESTION_MAX_CONCURRENCY", "3"))
    ingestion_batch_size: int = int(os.getenv("INGESTION_BATCH_SIZE", "5"))
    full_ingestion_batch_size: int = int(os.getenv("FULL_INGESTION_BATCH_SIZE", "25"))
    article_url_pattern: str = os.getenv(
        "ARTICLE_URL_PATTERN",
        r"^https?://[^/]+/support/solutions/articles/\d+(?:-[a-z0-9-]+)?/?$",
    )
    ingestion_default_max_articles: int = int(os.getenv("INGESTION_DEFAULT_MAX_ARTICLES", "10"))
    ingestion_max_retries: int = int(os.getenv("INGESTION_MAX_RETRIES", "3"))
    ingestion_retry_base_delay_seconds: float = float(
        os.getenv("INGESTION_RETRY_BASE_DELAY_SECONDS", "0.5")
    )
    max_images_per_article: int = int(os.getenv("MAX_IMAGES_PER_ARTICLE", "10"))
    max_image_bytes: int = int(os.getenv("MAX_IMAGE_BYTES", str(5 * 1024 * 1024)))
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "800"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "150"))
    embedding_batch_size: int = int(os.getenv("EMBEDDING_BATCH_SIZE", "16"))
    chroma_collection_name: str = os.getenv("CHROMA_COLLECTION_NAME", "knowledge_chunks")
    retrieval_default_top_k: int = int(os.getenv("RETRIEVAL_DEFAULT_TOP_K", "5"))

    @property
    def raw_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def chunks_dir(self) -> Path:
        return self.processed_dir / "chunks"

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def vectordb_dir(self) -> Path:
        return self.data_dir / "vectordb"

    @property
    def sync_dir(self) -> Path:
        return self.data_dir / "sync"

    @property
    def feedback_file(self) -> Path:
        return self.sync_dir / "feedback.json"

    @property
    def default_sample_sitemap(self) -> Path:
        return self.data_dir / "samples" / "sitemap.xml"


settings = Settings()
