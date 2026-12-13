"""Offline open-source pixel-level OCR processor for Knowledge Brain screenshots/images.

Uses `rapidocr-onnxruntime` (local ONNX models, zero paid APIs or Gemini dependency) paired
with Pillow validation to extract readable text from locally downloaded article images.
Metadata-only fallbacks are explicitly marked `metadata_only` / `unavailable` and never
reported as `extracted`.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from functools import lru_cache
import importlib.util
import io
from pathlib import Path
from typing import Literal

SUPPORTED_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"})
SUPPORTED_MIME_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/webp",
        "image/bmp",
        "image/tiff",
    }
)

OcrStatus = Literal[
    "extracted",
    "no_text_detected",
    "metadata_only",
    "unsupported_format",
    "corrupt_image",
    "file_missing",
    "ocr_error",
    "unavailable",
]


def detect_available_ocr_engine() -> str | None:
    """Detect whether a free local OCR backend is installed on this host."""
    if importlib.util.find_spec("rapidocr_onnxruntime") is not None:
        return "rapidocr-onnxruntime"
    return None


@lru_cache(maxsize=1)
def _get_rapidocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


@dataclass(frozen=True)
class VisualExtraction:
    image_id: str
    article_id: str
    source_url: str
    image_url: str
    summary: str
    ocr_status: OcrStatus = "unavailable"
    extracted_text: str | None = None
    ocr_engine: str = "none"


def _is_supported_format(
    *,
    image_url: str,
    local_path: Path | None,
    content_type: str | None,
) -> bool:
    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        if mime.startswith("image/") and mime not in SUPPORTED_MIME_TYPES:
            return False
    for candidate in (local_path.name if local_path else "", image_url.split("?", 1)[0]):
        suffix = Path(candidate).suffix.lower()
        if suffix and suffix not in SUPPORTED_IMAGE_EXTENSIONS:
            return False
    return True


def _verify_and_normalize_image_bytes(image_bytes: bytes) -> bytes:
    from PIL import Image, UnidentifiedImageError

    if not image_bytes:
        raise ValueError("Empty image payload.")
    try:
        with Image.open(io.BytesIO(image_bytes)) as verify_img:
            verify_img.verify()
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            out = io.BytesIO()
            rgb.save(out, format="PNG")
            return out.getvalue()
    except (UnidentifiedImageError, OSError) as exc:
        raise ValueError(f"Corrupt or unreadable image data: {exc}") from exc


def _run_rapidocr_sync(png_bytes: bytes) -> str:
    engine = _get_rapidocr_engine()
    result, _elapsed = engine(png_bytes)
    if not result:
        return ""
    lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
    return " ".join(lines).strip()


class VisionProcessor:
    """Extracts pixel-level text from local images/screenshots and binds results to parent articles."""

    @staticmethod
    def is_ocr_available() -> bool:
        return detect_available_ocr_engine() is not None

    def interpret_sync(
        self,
        *,
        image_id: str,
        article_id: str,
        source_url: str,
        image_url: str,
        local_path: Path | str | None = None,
        image_bytes: bytes | None = None,
        content_type: str | None = None,
        alt_text: str = "",
        caption: str | None = None,
    ) -> VisualExtraction:
        path_obj = Path(local_path) if local_path is not None else None
        fallback_parts = [part.strip() for part in (alt_text, caption or "") if part and part.strip()]
        metadata_summary = " | ".join(fallback_parts)

        if not _is_supported_format(
            image_url=image_url,
            local_path=path_obj,
            content_type=content_type,
        ):
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or "Unsupported image format for OCR.",
                ocr_status="unsupported_format",
                extracted_text=None,
                ocr_engine="none",
            )

        raw_bytes = image_bytes
        if raw_bytes is None and path_obj is not None:
            if not path_obj.exists() or not path_obj.is_file():
                return VisualExtraction(
                    image_id=image_id,
                    article_id=article_id,
                    source_url=source_url,
                    image_url=image_url,
                    summary=metadata_summary or f"Image file missing: {path_obj}",
                    ocr_status="file_missing",
                    extracted_text=None,
                    ocr_engine="none",
                )
            raw_bytes = path_obj.read_bytes()

        if raw_bytes is None:
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or "HTML metadata only (no local image bytes provided).",
                ocr_status="metadata_only" if metadata_summary else "unavailable",
                extracted_text=None,
                ocr_engine="none",
            )

        engine_name = detect_available_ocr_engine()
        if engine_name is None:
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or "No offline OCR engine installed.",
                ocr_status="metadata_only" if metadata_summary else "unavailable",
                extracted_text=None,
                ocr_engine="none",
            )

        try:
            normalized_png = _verify_and_normalize_image_bytes(raw_bytes)
        except ValueError as exc:
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or str(exc),
                ocr_status="corrupt_image",
                extracted_text=None,
                ocr_engine=engine_name,
            )

        try:
            extracted_text = _run_rapidocr_sync(normalized_png)
        except Exception as exc:  # noqa: BLE001 - isolate OCR errors cleanly
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or f"OCR runtime error: {exc}",
                ocr_status="ocr_error",
                extracted_text=None,
                ocr_engine=engine_name,
            )

        if not extracted_text:
            return VisualExtraction(
                image_id=image_id,
                article_id=article_id,
                source_url=source_url,
                image_url=image_url,
                summary=metadata_summary or "No readable text detected in screenshot.",
                ocr_status="no_text_detected",
                extracted_text=None,
                ocr_engine=engine_name,
            )

        summary = f"{metadata_summary} | OCR: {extracted_text}" if metadata_summary else extracted_text
        return VisualExtraction(
            image_id=image_id,
            article_id=article_id,
            source_url=source_url,
            image_url=image_url,
            summary=summary,
            ocr_status="extracted",
            extracted_text=extracted_text,
            ocr_engine=engine_name,
        )

    async def interpret(
        self,
        *,
        image_id: str,
        article_id: str,
        source_url: str,
        image_url: str,
        local_path: Path | str | None = None,
        image_bytes: bytes | None = None,
        content_type: str | None = None,
        alt_text: str = "",
        caption: str | None = None,
    ) -> VisualExtraction:
        return await asyncio.to_thread(
            self.interpret_sync,
            image_id=image_id,
            article_id=article_id,
            source_url=source_url,
            image_url=image_url,
            local_path=local_path,
            image_bytes=image_bytes,
            content_type=content_type,
            alt_text=alt_text,
            caption=caption,
        )
