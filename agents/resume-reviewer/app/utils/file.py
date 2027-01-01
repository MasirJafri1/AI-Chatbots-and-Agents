import asyncio
import os
import re
import uuid
from pathlib import Path, PurePosixPath
from typing import Optional

import aiofiles
from fastapi import UploadFile
from pypdf import PdfReader

DEFAULT_UPLOAD_DIR = "/mnt/uploads"
DEFAULT_MAX_UPLOAD_SIZE_BYTES = 10 * 1024 * 1024  # 10 MiB
DEFAULT_CHUNK_SIZE = 64 * 1024  # 64 KiB
PDF_TAIL_WINDOW = 1024
ALLOWED_PDF_CONTENT_TYPES = frozenset({"application/pdf", "application/x-pdf"})
PDF_HEADER_RE = re.compile(rb"^%PDF-(?:1\.[0-7]|2\.0)")


class UploadValidationError(Exception):
    """Base exception for upload validation and storage failures."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class EmptyUploadError(UploadValidationError):
    def __init__(self, detail: str = "Uploaded file is empty."):
        super().__init__(400, detail)


class UnsupportedFileTypeError(UploadValidationError):
    def __init__(self, detail: str = "Only PDF files are supported."):
        super().__init__(415, detail)


class InvalidPdfError(UploadValidationError):
    def __init__(self, detail: str = "Uploaded file is not a valid PDF document."):
        super().__init__(400, detail)


class FileTooLargeError(UploadValidationError):
    def __init__(self, max_size: int):
        super().__init__(
            413,
            f"Uploaded file exceeds the maximum allowed size of {max_size} bytes.",
        )


class UnsafePathError(UploadValidationError):
    def __init__(self, detail: str = "Invalid storage path."):
        super().__init__(400, detail)


def _read_positive_int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


def get_upload_dir() -> Path:
    return Path(os.getenv("UPLOAD_DIR", DEFAULT_UPLOAD_DIR)).resolve()


def get_max_upload_size() -> int:
    return _read_positive_int_env(
        "MAX_UPLOAD_SIZE_BYTES", DEFAULT_MAX_UPLOAD_SIZE_BYTES
    )


def get_chunk_size() -> int:
    return _read_positive_int_env("UPLOAD_CHUNK_SIZE", DEFAULT_CHUNK_SIZE)


def sanitize_display_filename(filename: Optional[str]) -> str:
    if not filename or not filename.strip():
        raise InvalidPdfError("Filename is required.")
    normalized = filename.replace("\\", "/")
    basename = PurePosixPath(normalized).name
    cleaned = "".join(ch for ch in basename if ord(ch) >= 32 and ch != "\x7f").strip()
    if not cleaned or cleaned in {".", ".."}:
        raise InvalidPdfError("Filename is invalid.")
    if PurePosixPath(cleaned).suffix.lower() != ".pdf":
        raise UnsupportedFileTypeError("Only .pdf files are supported.")
    return cleaned


def validate_pdf_metadata(
    filename: Optional[str], content_type: Optional[str]
) -> str:
    display_name = sanitize_display_filename(filename)
    if content_type:
        media_type = content_type.split(";", 1)[0].strip().lower()
        if media_type and media_type not in ALLOWED_PDF_CONTENT_TYPES:
            raise UnsupportedFileTypeError(
                f"Unsupported content type '{media_type}'. Expected application/pdf."
            )
    return display_name


def generate_storage_path(upload_dir: Path, extension: str = ".pdf") -> Path:
    resolved_dir = upload_dir.resolve()
    filename = f"{uuid.uuid4().hex}{extension}"
    target_path = (resolved_dir / filename).resolve()
    if not target_path.is_relative_to(resolved_dir):
        raise UnsafePathError("Resolved storage path escapes upload directory.")
    return target_path


def cleanup_file(path: Optional[Path | str]) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass


async def save_upload_file(
    upload_file: UploadFile,
    *,
    upload_dir: Optional[Path | str] = None,
    max_size: Optional[int] = None,
    chunk_size: Optional[int] = None,
) -> tuple[Path, int, str]:
    """Validate and stream an uploaded PDF to a server-controlled path."""
    display_name = validate_pdf_metadata(
        upload_file.filename, upload_file.content_type
    )
    resolved_dir = (
        Path(upload_dir).resolve() if upload_dir is not None else get_upload_dir()
    )
    limit = max_size if max_size is not None else get_max_upload_size()
    read_size = chunk_size if chunk_size is not None else get_chunk_size()
    if limit <= 0 or read_size <= 0:
        raise ValueError("max_size and chunk_size must be positive integers.")

    resolved_dir.mkdir(parents=True, exist_ok=True)
    target_path = generate_storage_path(resolved_dir, ".pdf")

    total_bytes = 0
    header_buf = bytearray()
    header_validated = False
    tail = b""

    created = False
    try:
        # A bounded synchronous write avoids an outstanding executor write
        # racing with cancellation cleanup. Reads remain asynchronous.
        with target_path.open("xb") as out_file:
            created = True
            while True:
                chunk = await upload_file.read(read_size)
                if not chunk:
                    break

                total_bytes += len(chunk)
                if total_bytes > limit:
                    raise FileTooLargeError(limit)

                if not header_validated:
                    header_buf.extend(chunk)
                    if len(header_buf) >= 8:
                        if not PDF_HEADER_RE.match(bytes(header_buf[:8])):
                            raise UnsupportedFileTypeError(
                                "File content does not match a valid PDF header."
                            )
                        header_validated = True

                out_file.write(chunk)
                tail = (tail + chunk)[-PDF_TAIL_WINDOW:]

        if total_bytes == 0:
            raise EmptyUploadError()

        if not header_validated and not PDF_HEADER_RE.match(bytes(header_buf)):
            raise UnsupportedFileTypeError(
                "File content does not match a valid PDF header."
            )

        if b"%%EOF" not in tail:
            raise InvalidPdfError(
                "Uploaded PDF is incomplete or missing %%EOF marker."
            )

        # Header/trailer checks alone cannot establish that the xref, catalog,
        # and page tree are parseable. Do not queue encrypted or empty PDFs.
        try:
            with target_path.open("rb") as pdf:
                reader = PdfReader(pdf, strict=True)
                if reader.is_encrypted or not len(reader.pages):
                    raise InvalidPdfError()
        except InvalidPdfError:
            raise
        except Exception as exc:
            raise InvalidPdfError() from exc

        return target_path, total_bytes, display_name
    except (Exception, asyncio.CancelledError):
        if created:
            cleanup_file(target_path)
        raise


async def save_to_disk(file: bytes, path: str):
    target_path = Path(path).resolve()
    upload_dir = get_upload_dir()
    if not target_path.is_relative_to(upload_dir):
        raise UnsafePathError("Resolved storage path escapes upload directory.")
    target_path.parent.mkdir(parents=True, exist_ok=True)
    async with aiofiles.open(target_path, "wb") as out_file:
        await out_file.write(file)
    return True

