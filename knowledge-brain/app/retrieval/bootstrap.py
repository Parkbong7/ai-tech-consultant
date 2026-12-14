from __future__ import annotations

import logging
from pathlib import Path
import shutil
import sqlite3
import tarfile
import tempfile

import httpx

from app.core.config import Settings
from app.retrieval.retriever import clear_vector_store_cache

logger = logging.getLogger("knowledge_brain.bootstrap")


def _emit_log(message: str, *, level: int = logging.INFO) -> None:
    """Emit bootstrap messages cleanly to both logger and stdout so Render logs always capture them."""
    logger.log(level, message)
    print(f"[kb-bootstrap] {message}", flush=True)


def get_sqlite_chunk_count(sqlite_path: Path, collection_name: str | None = None) -> int:
    """Inspect ChromaDB's SQLite database read-only and return indexed embedding row count.

    Uses ChromaDB's actual schema (`embeddings.segment_id -> segments.id`, `segments.collection -> collections.id`).
    Returns 0 if the file is missing, unreadable, lacks tables, or contains zero embeddings.
    """
    if not sqlite_path.exists() or sqlite_path.stat().st_size == 0:
        return 0
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(f"{sqlite_path.resolve().as_uri()}?mode=ro", uri=True)
        if collection_name:
            row = conn.execute(
                "SELECT COUNT(*) FROM embeddings e "
                "JOIN segments s ON e.segment_id = s.id "
                "JOIN collections c ON s.collection = c.id "
                "WHERE c.name = ?",
                (collection_name,),
            ).fetchone()
        else:
            row = conn.execute("SELECT COUNT(*) FROM embeddings").fetchone()
        return int(row[0]) if row else 0
    except sqlite3.Error as exc:
        _emit_log(f"Unable to read ChromaDB SQLite chunk count at {sqlite_path}: {exc}", level=logging.WARNING)
        return 0
    finally:
        if conn is not None:
            conn.close()


def _safe_extract_tar_gz(archive_path: Path, target_dir: Path) -> None:
    """Extract tar.gz into target_dir while blocking path traversal and skipping .gitkeep."""
    target_resolved = target_dir.resolve()
    target_resolved.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, mode="r:gz") as tf:
        for member in tf.getmembers():
            name = member.name.lstrip("./")
            if not name or name == ".gitkeep" or name.endswith("/.gitkeep"):
                continue
            dest = (target_resolved / name).resolve()
            if dest != target_resolved and target_resolved not in dest.parents:
                raise ValueError(f"Blocked unsafe archive path entry: {member.name!r}")
            if member.isdir():
                dest.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                dest.parent.mkdir(parents=True, exist_ok=True)
                src_file = tf.extractfile(member)
                if src_file is None:
                    continue
                with src_file, open(dest, "wb") as out_f:
                    shutil.copyfileobj(src_file, out_f)


def ensure_vector_index_ready(app_settings: Settings) -> bool:
    """Restore pre-built ChromaDB index from KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL unless indexed chunks already exist.

    Returns True when the target collection contains > 0 indexed chunks after check/restore.
    """
    vectordb_dir = Path(app_settings.vectordb_dir)
    sqlite_file = vectordb_dir / "chroma.sqlite3"
    collection_name = app_settings.chroma_collection_name
    existing_chunks = get_sqlite_chunk_count(sqlite_file, collection_name)
    if existing_chunks > 0:
        _emit_log(
            f"ChromaDB index already ready at {vectordb_dir} ({existing_chunks} chunks in '{collection_name}')."
        )
        return True

    if sqlite_file.exists():
        _emit_log(
            f"Existing ChromaDB database at {sqlite_file} contains 0 chunks in '{collection_name}'; archive restoration required.",
            level=logging.WARNING,
        )

    archive_url = (app_settings.index_archive_url or "").strip()
    if not archive_url:
        _emit_log(
            f"ChromaDB index at {vectordb_dir} has 0 chunks and KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL is unset.",
            level=logging.WARNING,
        )
        return False

    _emit_log(f"Downloading pre-built ChromaDB index archive from {archive_url} ...")
    tmp_dir = Path(tempfile.mkdtemp(prefix="kb_index_"))
    archive_path = tmp_dir / "vectordb.tar.gz"
    extract_dir = tmp_dir / "extracted"
    try:
        with httpx.Client(follow_redirects=True, timeout=180.0) as client:
            with client.stream("GET", archive_url) as resp:
                resp.raise_for_status()
                downloaded_bytes = 0
                with open(archive_path, "wb") as out_f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        out_f.write(chunk)
                        downloaded_bytes += len(chunk)

        _emit_log(
            f"Downloaded {downloaded_bytes / (1024 * 1024):.2f} MB; extracting to temporary staging directory..."
        )
        _safe_extract_tar_gz(archive_path, extract_dir)
        extracted_sqlite = extract_dir / "chroma.sqlite3"
        if not extracted_sqlite.exists():
            nested_sqlite = next(extract_dir.glob("*/chroma.sqlite3"), None)
            source_root = nested_sqlite.parent if nested_sqlite else extract_dir
        else:
            source_root = extract_dir

        staged_sqlite = source_root / "chroma.sqlite3"
        if not staged_sqlite.exists():
            raise RuntimeError("Downloaded archive does not contain chroma.sqlite3.")

        staged_chunks = get_sqlite_chunk_count(staged_sqlite, collection_name)
        if staged_chunks <= 0:
            raise RuntimeError(
                f"Downloaded archive chroma.sqlite3 contains 0 chunks for collection '{collection_name}'."
            )

        clear_vector_store_cache()
        vectordb_dir.mkdir(parents=True, exist_ok=True)
        for existing_item in list(vectordb_dir.iterdir()):
            if existing_item.name == ".gitkeep":
                continue
            if existing_item.is_dir():
                shutil.rmtree(existing_item)
            else:
                existing_item.unlink()

        for item in source_root.iterdir():
            dest = vectordb_dir / item.name
            shutil.move(str(item), str(dest))

        clear_vector_store_cache()
        verified_chunks = get_sqlite_chunk_count(vectordb_dir / "chroma.sqlite3", collection_name)
        _emit_log(
            f"Restored ChromaDB index into {vectordb_dir} successfully ({verified_chunks} chunks in '{collection_name}')."
        )
        return verified_chunks > 0
    except Exception as exc:  # noqa: BLE001
        _emit_log(
            f"ERROR restoring ChromaDB index from {archive_url}: {type(exc).__name__}: {exc}",
            level=logging.ERROR,
        )
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
