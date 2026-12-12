import json
import mimetypes
from pathlib import Path
from urllib.parse import urlparse

from app.processing.parser import RawExtractedImage, compute_image_id
from app.schemas.article import ArticleImageReference

_SKIPPED_EXTENSIONS = frozenset({".svg", ".ico"})
_SKIPPED_NAME_FRAGMENTS = ("favicon", "spacer", "pixel", "1x1", "sprite", "badge")


def should_download_image(image_url: str) -> tuple[bool, str | None]:
    """Filter out non-article / decorative / unsupported images before downloading."""
    lower = image_url.lower()
    if lower.startswith("data:"):
        return False, "data_uri"

    parsed = urlparse(image_url)
    if parsed.scheme not in ("http", "https"):
        return False, "unsupported_scheme"

    path_lower = parsed.path.lower()
    for ext in _SKIPPED_EXTENSIONS:
        if path_lower.endswith(ext):
            return False, "icon_or_vector"

    filename = Path(path_lower).name
    if any(frag in filename for frag in _SKIPPED_NAME_FRAGMENTS):
        return False, "decorative_asset"

    return True, None


def infer_image_extension(image_url: str, content_type: str | None) -> str:
    if content_type:
        mime = content_type.split(";", 1)[0].strip().lower()
        guessed = mimetypes.guess_extension(mime)
        if guessed == ".jpe":
            return ".jpg"
        if guessed:
            return guessed
    suffix = Path(urlparse(image_url).path).suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp"}:
        return suffix
    return ".bin"


class ImageLinker:
    """Manages selective image persistence and article-to-image relationship manifests."""

    def __init__(self, images_dir: Path, data_dir: Path) -> None:
        self.images_dir = images_dir
        self.data_dir = data_dir

    def build_reference(
        self,
        *,
        article_id: str,
        source_url: str,
        extracted: RawExtractedImage,
    ) -> ArticleImageReference:
        return ArticleImageReference(
            image_id=compute_image_id(article_id, extracted.image_url),
            article_id=article_id,
            source_url=source_url,
            image_url=extracted.image_url,
            alt_text=extracted.alt_text,
            caption=extracted.caption,
        )

    def save_image_bytes(
        self,
        *,
        article_id: str,
        image_id: str,
        image_url: str,
        content_type: str | None,
        content: bytes,
    ) -> str:
        ext = infer_image_extension(image_url, content_type)
        target = self.images_dir / article_id / f"{image_id}{ext}"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        if target.is_relative_to(self.data_dir):
            return str(target.relative_to(self.data_dir)).replace("\\", "/")
        return str(target)

    def save_manifest(self, article_id: str, references: list[ArticleImageReference]) -> Path:
        manifest_path = self.images_dir / article_id / "manifest.json"
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps([ref.model_dump(mode="json") for ref in references], indent=2),
            encoding="utf-8",
        )
        return manifest_path
