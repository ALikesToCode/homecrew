"""Verification documents on disk.

Files live in ``UPLOAD_DIR``, which is never served directly: they are read back
only through an authorised download route. The type is decided from the file's
first bytes, not from the name or the Content-Type the client sent.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from homecrew.errors import AppError

CHUNK = 64 * 1024

# (magic bytes, content type, extension)
SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", "application/pdf", ".pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
]


@dataclass(frozen=True)
class StoredFile:
    stored_name: str
    content_type: str
    size_bytes: int


def sniff(head: bytes) -> tuple[str, str] | None:
    for magic, content_type, ext in SIGNATURES:
        if head.startswith(magic):
            return content_type, ext
    return None


def save_document(source: BinaryIO, upload_dir: Path, max_bytes: int) -> StoredFile:
    upload_dir.mkdir(parents=True, exist_ok=True)
    head = source.read(CHUNK)
    if not head:
        raise AppError(422, "empty_file", "The file is empty")
    kind = sniff(head)
    if kind is None:
        raise AppError(415, "unsupported_file_type", "Upload a PDF, PNG or JPEG file")
    content_type, ext = kind

    stored_name = f"{uuid.uuid4().hex}{ext}"
    final_path = upload_dir / stored_name
    tmp_path = upload_dir / f".{stored_name}.part"
    size = 0
    try:
        fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            chunk = head
            while chunk:
                size += len(chunk)
                if size > max_bytes:
                    raise AppError(
                        413,
                        "file_too_large",
                        f"Files must be at most {max_bytes // (1024 * 1024)} MB",
                    )
                out.write(chunk)
                chunk = source.read(CHUNK)
        os.replace(tmp_path, final_path)
    finally:
        tmp_path.unlink(missing_ok=True)
    return StoredFile(stored_name=stored_name, content_type=content_type, size_bytes=size)


def document_path(upload_dir: Path, stored_name: str) -> Path:
    path = (upload_dir / stored_name).resolve()
    if path.parent != upload_dir.resolve():
        raise AppError(404, "not_found", "Document not found")
    return path


def clean_filename(name: str | None) -> str:
    base = os.path.basename(name or "document")
    cleaned = "".join(c for c in base if c.isalnum() or c in "._- ").strip()
    return cleaned[:255] or "document"
