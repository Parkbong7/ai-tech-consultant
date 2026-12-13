import argparse
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from app.core.config import Settings, settings
from app.schemas.article import ProcessedArticle
from app.schemas.retrieval import (
    ArticleChunk,
    ArticleChunksDocument,
    ChunkImageMetadata,
    ChunkingSummary,
)

# Split on sentence-ending punctuation followed by whitespace and a likely sentence start.
_SENTENCE_BOUNDARY_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])")
_ABBREVIATIONS = ("e.g.", "i.e.", "etc.", "vs.", "mr.", "mrs.", "dr.", "prof.")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _compute_chunk_hash(text: str, title: str, headings: list[str]) -> str:
    payload = json.dumps({"title": title, "headings": headings, "text": text}, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def split_into_sentences(text: str) -> list[str]:
    """Split text into sentences without breaking URLs, version numbers, or common abbreviations."""
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []

    raw_parts = _SENTENCE_BOUNDARY_RE.split(normalized)
    merged: list[str] = []
    for part in raw_parts:
        clean_part = part.strip()
        if not clean_part:
            continue
        if merged and merged[-1].lower().endswith(_ABBREVIATIONS):
            merged[-1] = f"{merged[-1]} {clean_part}"
        else:
            merged.append(clean_part)
    return merged


def _split_long_sentence(sentence: str, max_chars: int) -> list[str]:
    if len(sentence) <= max_chars:
        return [sentence]
    words = sentence.split(" ")
    pieces: list[str] = []
    current: list[str] = []
    current_len = 0
    for word in words:
        addition = len(word) + (1 if current else 0)
        if current and current_len + addition > max_chars:
            pieces.append(" ".join(current))
            current = [word]
            current_len = len(word)
        else:
            current.append(word)
            current_len += addition
    if current:
        pieces.append(" ".join(current))
    return pieces


@dataclass(frozen=True)
class ChunkingConfig:
    chunk_size: int = settings.chunk_size
    chunk_overlap: int = settings.chunk_overlap

    def __post_init__(self) -> None:
        if self.chunk_size < 50:
            raise ValueError("chunk_size must be at least 50 characters.")
        if self.chunk_overlap < 0 or self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be >= 0 and strictly less than chunk_size.")


class ArticleChunker:
    """Splits ProcessedArticle records into sentence-preserving overlapping chunks."""

    def __init__(self, config: ChunkingConfig | None = None) -> None:
        self.config = config or ChunkingConfig()

    def chunk_text(self, text: str) -> list[str]:
        sentences: list[str] = []
        for sentence in split_into_sentences(text):
            sentences.extend(_split_long_sentence(sentence, self.config.chunk_size))

        if not sentences:
            return []

        chunks: list[str] = []
        idx = 0
        total = len(sentences)

        while idx < total:
            selected: list[str] = []
            selected_len = 0
            cursor = idx

            while cursor < total:
                candidate = sentences[cursor]
                addition = len(candidate) + (1 if selected else 0)
                if selected and selected_len + addition > self.config.chunk_size:
                    break
                selected.append(candidate)
                selected_len += addition
                cursor += 1

            chunks.append(" ".join(selected))
            if cursor >= total:
                break

            # Build overlap from trailing complete sentences up to chunk_overlap
            overlap_len = 0
            overlap_count = 0
            for prev_sentence in reversed(selected):
                add = len(prev_sentence) + (1 if overlap_count else 0)
                if overlap_len + add > self.config.chunk_overlap:
                    break
                overlap_len += add
                overlap_count += 1

            next_idx = cursor - overlap_count
            # Guarantee forward progress even if overlap equals full chunk
            idx = next_idx if next_idx > idx else cursor

        return chunks

    def chunk_article(self, article: ProcessedArticle) -> ArticleChunksDocument:
        heading_texts = [h.text for h in article.headings]
        image_meta = [
            ChunkImageMetadata(
                image_id=img.image_id,
                image_url=img.image_url,
                alt_text=img.alt_text,
                local_path=img.local_path,
                ocr_status=img.ocr_status,
                ocr_text=img.ocr_text,
            )
            for img in article.images
        ]

        ocr_sections = [
            f"Screenshot OCR ({img.image_url}): {img.ocr_text.strip()}"
            for img in article.images
            if img.ocr_status == "extracted" and img.ocr_text and img.ocr_text.strip()
        ]
        combined_text = article.main_text
        if ocr_sections:
            combined_text = f"{article.main_text.rstrip()}\n\n" + "\n".join(ocr_sections)

        raw_chunks = self.chunk_text(combined_text)
        chunks = [
            ArticleChunk(
                chunk_id=f"{article.article_id}:chunk:{i:04d}",
                article_id=article.article_id,
                title=article.title,
                source_url=article.source_url,
                headings=heading_texts,
                chunk_index=i,
                text=chunk_text,
                char_count=len(chunk_text),
                chunk_hash=_compute_chunk_hash(chunk_text, article.title, heading_texts),
                content_hash=article.content_hash,
                version=article.version,
                images=image_meta,
            )
            for i, chunk_text in enumerate(raw_chunks)
        ]

        return ArticleChunksDocument(
            article_id=article.article_id,
            title=article.title,
            source_url=article.source_url,
            chunk_size=self.config.chunk_size,
            chunk_overlap=self.config.chunk_overlap,
            chunk_count=len(chunks),
            generated_at=_utc_now(),
            chunks=chunks,
        )

    def chunk_processed_directory(
        self,
        processed_dir: Path,
        chunks_dir: Path,
    ) -> ChunkingSummary:
        chunks_dir.mkdir(parents=True, exist_ok=True)
        article_files = sorted(p for p in processed_dir.glob("*.json") if p.is_file())
        chunk_files: list[str] = []
        total_chunks = 0

        for article_file in article_files:
            article = ProcessedArticle.model_validate(
                json.loads(article_file.read_text(encoding="utf-8"))
            )
            doc = self.chunk_article(article)
            target = chunks_dir / f"{article.article_id}.json"
            target.write_text(doc.model_dump_json(indent=2), encoding="utf-8")
            chunk_files.append(str(target))
            total_chunks += doc.chunk_count

        return ChunkingSummary(
            articles_processed=len(article_files),
            total_chunks=total_chunks,
            output_dir=str(chunks_dir),
            chunk_files=chunk_files,
        )


def load_all_chunks(chunks_dir: Path) -> list[ArticleChunk]:
    """Load all persisted ArticleChunk records from data/processed/chunks/*.json."""
    if not chunks_dir.exists():
        return []
    chunks: list[ArticleChunk] = []
    for file_path in sorted(chunks_dir.glob("*.json")):
        doc = ArticleChunksDocument.model_validate(
            json.loads(file_path.read_text(encoding="utf-8"))
        )
        chunks.extend(doc.chunks)
    return chunks


def run_chunking(app_settings: Settings = settings, *, chunk_size: int | None = None, chunk_overlap: int | None = None) -> ChunkingSummary:
    config = ChunkingConfig(
        chunk_size=chunk_size or app_settings.chunk_size,
        chunk_overlap=chunk_overlap if chunk_overlap is not None else app_settings.chunk_overlap,
    )
    chunker = ArticleChunker(config)
    return chunker.chunk_processed_directory(app_settings.processed_dir, app_settings.chunks_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunk processed articles into data/processed/chunks/.")
    parser.add_argument("--chunk-size", type=int, default=settings.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=settings.chunk_overlap)
    args = parser.parse_args()
    summary = run_chunking(settings, chunk_size=args.chunk_size, chunk_overlap=args.chunk_overlap)
    print(summary.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
