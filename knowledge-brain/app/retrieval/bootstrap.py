from __future__ import annotations

import logging
from pathlib import Path
import shutil
import tarfile
import tempfile

import httpx

from app.core.config import Settings

logger = logging.getLogger("knowledge_brain.bootstrap")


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
    """Restore pre-built ChromaDB index from KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL if local DB is absent.

    Returns True when a SQLite index is present after check/bootstrap, False otherwise.
    """
    vectordb_dir = Path(app_settings.vectordb_dir)
    sqlite_file = vectordb_dir / "chroma.sqlite3"
    if sqlite_file.exists() and sqlite_file.stat().st_size > 0:
        return True

    archive_url = (app_settings.index_archive_url or "").strip()
    if not archive_url:
        logger.warning(
            "ChromaDB index missing at %s and KNOWLEDGE_BRAIN_INDEX_ARCHIVE_URL is unset.",
            vectordb_dir,
        )
        return False

    logger.info("Downloading pre-built ChromaDB index archive from %s ...", archive_url)
    tmp_dir = Path(tempfile.mkdtemp(prefix="kb_index_"))
    archive_path = tmp_dir / "vectordb.tar.gz"
    extract_dir = tmp_dir / "extracted"
    try:
        with httpx.Client(follow_redirects=True, timeout=180.0) as client:
            with client.stream("GET", archive_url) as resp:
                resp.raise_for_status()
                with open(archive_path, "wb") as out_f:
                    for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                        out_f.write(chunk)

        _safe_extract_tar_gz(archive_path, extract_dir)
        extracted_sqlite = extract_dir / "chroma.sqlite3"
        if not extracted_sqlite.exists():
            nested_sqlite = next(extract_dir.glob("*/chroma.sqlite3"), None)
            source_root = nested_sqlite.parent if nested_sqlite else extract_dir
        else:
            source_root = extract_dir

        if not (source_root / "chroma.sqlite3").exists():
            raise RuntimeError("Downloaded archive does not contain chroma.sqlite3.")

        vectordb_dir.mkdir(parents=True, exist_ok=True)
        for item in source_root.iterdir():
            dest = vectordb_dir / item.name
            if dest.exists():
                if dest.is_dir():
                    shutil.rmtree(dest)
                else:
                    dest.unlink()
            shutil.move(str(item), str(dest))

        logger.info("Restored ChromaDB index into %s successfully.", vectordb_dir)
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("Failed to restore ChromaDB index from %s: %s", archive_url, exc)
        return False
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
