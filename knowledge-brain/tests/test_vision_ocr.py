import asyncio
from datetime import datetime, timezone
import io
import json
from pathlib import Path

import httpx
from PIL import Image, ImageDraw, ImageFont

from app.core.config import Settings
from app.ingestion.article_pipeline import ArticleScrapeConfig, ArticleScrapingPipeline
from app.processing.chunker import ArticleChunker, ChunkingConfig, load_all_chunks
from app.processing.vision_processor import VisionProcessor
from app.providers.embeddings.mock import MockEmbeddingProvider
from app.retrieval.indexer import EmbeddingCheckpointStore, VectorIndexer
from app.retrieval.retriever import SemanticRetriever
from app.retrieval.vector_store import ChromaVectorStore
from app.schemas.article import ProcessedArticle
from app.schemas.ingestion import DiscoveredUrlsDocument, SitemapEntry


def _make_text_screenshot_png(lines: list[str]) -> bytes:
    img = Image.new("RGB", (720, 180), color="white")
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=24)
    except TypeError:
        font = ImageFont.load_default()
    y = 30
    for line in lines:
        draw.text((24, y), line, fill="black", font=font)
        y += 45
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_vision_processor_extracts_pixel_text_and_handles_edge_cases(tmp_path: Path) -> None:
    processor = VisionProcessor()
    assert processor.is_ocr_available() is True

    # 1. Image containing readable UI text
    png_bytes = _make_text_screenshot_png(["Developer Hub 301 Redirect Manager", "Click Save Changes"])
    shot_path = tmp_path / "redirect_screen.png"
    shot_path.write_bytes(png_bytes)

    extracted = asyncio.run(
        processor.interpret(
            image_id="img-ui-1",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/redirect_screen.png",
            local_path=shot_path,
            content_type="image/png",
            alt_text="Redirect screen",
        )
    )
    assert extracted.ocr_status == "extracted"
    assert extracted.extracted_text is not None
    normalized = extracted.extracted_text.lower()
    assert "redirect" in normalized
    assert "save" in normalized
    assert extracted.ocr_engine == "rapidocr-onnxruntime"

    # 2. Blank image -> no_text_detected
    blank_buf = io.BytesIO()
    Image.new("RGB", (120, 60), color="white").save(blank_buf, format="PNG")
    blank_res = asyncio.run(
        processor.interpret(
            image_id="img-blank",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/blank.png",
            image_bytes=blank_buf.getvalue(),
            content_type="image/png",
        )
    )
    assert blank_res.ocr_status == "no_text_detected"
    assert blank_res.extracted_text is None

    # 3. Corrupt image bytes -> corrupt_image
    corrupt_res = asyncio.run(
        processor.interpret(
            image_id="img-bad",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/bad.png",
            image_bytes=b"not-a-valid-png-payload",
            content_type="image/png",
        )
    )
    assert corrupt_res.ocr_status == "corrupt_image"
    assert corrupt_res.extracted_text is None

    # 4. Unsupported image format -> unsupported_format
    svg_res = asyncio.run(
        processor.interpret(
            image_id="img-svg",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/icon.svg",
            image_bytes=b"<svg></svg>",
            content_type="image/svg+xml",
        )
    )
    assert svg_res.ocr_status == "unsupported_format"
    assert svg_res.extracted_text is None

    # 5. Missing file -> file_missing
    missing_res = asyncio.run(
        processor.interpret(
            image_id="img-miss",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/missing.png",
            local_path=tmp_path / "does_not_exist.png",
            content_type="image/png",
        )
    )
    assert missing_res.ocr_status == "file_missing"
    assert missing_res.extracted_text is None

    # 6. Metadata-only (no pixel data) -> never marked 'extracted'
    meta_res = asyncio.run(
        processor.interpret(
            image_id="img-meta",
            article_id="art-301",
            source_url="https://docs.example.test/301-redirects",
            image_url="https://cdn.example.test/meta.png",
            alt_text="Admin DNS settings screenshot",
            caption="Domain Manager tab",
        )
    )
    assert meta_res.ocr_status == "metadata_only"
    assert meta_res.extracted_text is None
    assert "Admin DNS settings screenshot" in meta_res.summary


def test_ingestion_pipeline_binds_ocr_text_into_searchable_chunks_with_citations(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    discovered_path = data_dir / "sync" / "discovered_urls.json"
    discovered_path.parent.mkdir(parents=True, exist_ok=True)

    article_url = "https://docs.example.test/support/solutions/articles/1001-webhook-token"
    image_url = "https://docs.example.test/assets/webhook-token-panel.png"
    png_bytes = _make_text_screenshot_png(["Secret Webhook Header: X-BD-Verify-99"])

    discovered_doc = DiscoveredUrlsDocument(
        root_sitemap_url="https://docs.example.test/support/sitemap.xml",
        discovered_at=datetime.now(timezone.utc),
        user_agent="TestBot/1.0",
        total_urls=1,
        urls=[
            SitemapEntry(
                url=article_url,
                source_sitemap="https://docs.example.test/sitemap.xml",
            )
        ],
    )
    discovered_path.write_text(discovered_doc.model_dump_json(indent=2), encoding="utf-8")

    html = f"""
    <html>
      <head><title>Webhook Setup</title></head>
      <body>
        <article>
          <h1>Webhook Setup</h1>
          <p>Follow the steps shown in the screenshot below to configure webhooks.</p>
          <img src="{image_url}" alt="Webhook panel screenshot" />
        </article>
      </body>
    </html>
    """

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        if str(request.url) == article_url:
            return httpx.Response(200, text=html)
        if str(request.url) == image_url:
            return httpx.Response(200, content=png_bytes, headers={"Content-Type": "image/png"})
        return httpx.Response(404)

    test_settings = Settings(
        data_dir=data_dir,
        embedding_provider="mock",
        chroma_collection_name="test_ocr_chunks",
    )
    pipeline = ArticleScrapingPipeline(
        test_settings,
        config=ArticleScrapeConfig(
            discovered_urls_path=discovered_path,
            max_articles=1,
            batch_size=1,
            max_concurrency=1,
            url_filter=None,
            request_delay_seconds=0.0,
            retry_base_delay_seconds=0.0,
            download_images=True,
            enable_image_ocr=True,
        ),
        transport=httpx.MockTransport(handler),
    )
    scrape_res = asyncio.run(pipeline.run())
    assert scrape_res.succeeded_count == 1

    processed_files = list(test_settings.processed_dir.glob("*.json"))
    assert len(processed_files) == 1
    article = ProcessedArticle.model_validate(
        json.loads(processed_files[0].read_text(encoding="utf-8"))
    )
    assert len(article.images) == 1
    assert article.images[0].ocr_status == "extracted"
    assert article.images[0].ocr_text is not None
    assert "Verify-99" in article.images[0].ocr_text

    # Chunk, index, and retrieve using ChromaVectorStore -> OCR text is searchable with citations
    chunker = ArticleChunker(ChunkingConfig(chunk_size=500, chunk_overlap=100))
    chunker.chunk_processed_directory(test_settings.processed_dir, test_settings.chunks_dir)
    chunks = load_all_chunks(test_settings.chunks_dir)
    assert any("X-BD-Verify-99" in chunk.text for chunk in chunks)
    assert chunks[0].images[0].image_url == image_url
    assert chunks[0].images[0].ocr_status == "extracted"

    store = ChromaVectorStore(test_settings.vectordb_dir, collection_name="test_ocr_chunks")
    embedder = MockEmbeddingProvider(dimension=384)
    VectorIndexer(
        embedding_provider=embedder,
        vector_store=store,
        checkpoint_store=EmbeddingCheckpointStore(test_settings.sync_dir),
    ).index_chunks(chunks)

    retriever = SemanticRetriever(embedding_provider=embedder, vector_store=store)
    search_res = retriever.search("X-BD-Verify-99 webhook screenshot", top_k=3)
    assert search_res.total_results >= 1
    hit = search_res.results[0]
    assert hit.source_url == article_url
    assert hit.images[0].image_url == image_url
    assert "X-BD-Verify-99" in hit.text
