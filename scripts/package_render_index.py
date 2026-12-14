"""Package local ChromaDB vector index into dist/knowledge-brain-vectordb.tar.gz for Render bootstrap."""

from __future__ import annotations

import hashlib
from pathlib import Path
import tarfile

REPO_ROOT = Path(__file__).resolve().parents[1]
VECTORDB_DIR = REPO_ROOT / "data" / "vectordb"
DEFAULT_OUTPUT = REPO_ROOT / "dist" / "knowledge-brain-vectordb.tar.gz"


def build_vectordb_archive(
    vectordb_dir: Path = VECTORDB_DIR,
    output_path: Path = DEFAULT_OUTPUT,
) -> tuple[Path, int, str]:
    sqlite_file = vectordb_dir / "chroma.sqlite3"
    if not sqlite_file.exists():
        raise FileNotFoundError(f"ChromaDB index not found at {sqlite_file}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    file_count = 0
    with tarfile.open(output_path, mode="w:gz") as tf:
        for item in sorted(vectordb_dir.rglob("*")):
            if item.is_file() and item.name != ".gitkeep":
                tf.add(item, arcname=str(item.relative_to(vectordb_dir)).replace("\\", "/"))
                file_count += 1

    digest = hashlib.sha256(output_path.read_bytes()).hexdigest()
    return output_path, file_count, digest


def main() -> None:
    archive_path, file_count, sha256 = build_vectordb_archive()
    size_mb = archive_path.stat().st_size / (1024 * 1024)
    print(f"Created {archive_path} ({size_mb:.2f} MB, {file_count} files)")
    print(f"SHA-256: {sha256}")
    print("\nUpload to GitHub Releases once (matches render.yaml KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL):")
    print(
        f'gh release create kb-index-v1 "{archive_path}" '
        '--repo Parkbong7/ai-tech-consultant '
        '--title "Knowledge Brain Vector Index (9,729 chunks)" '
        '--notes "Pre-built all-MiniLM-L6-v2 ChromaDB index for Render free-tier deployment."'
    )


if __name__ == "__main__":
    main()
