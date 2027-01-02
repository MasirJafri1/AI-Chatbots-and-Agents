import asyncio
import io
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, MagicMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from pypdf import PdfWriter
from PIL import Image

from app import server
from app.queue import workers
from app.utils.file import FileTooLargeError, save_upload_file

def make_pdf(*, encrypted=False):
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    if encrypted:
        writer.encrypt("test-password")
    stream = io.BytesIO()
    writer.write(stream)
    return stream.getvalue()


SYNTHETIC_PDF = make_pdf()
MALFORMED_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\nstartxref\n0\n%%EOF\n"


class DummyUploadFile:
    """Minimal UploadFile-like object to verify bounded chunk reads."""

    def __init__(self, filename: str, content_type: str, data: bytes, fail_after: int | None = None):
        self.filename = filename
        self.content_type = content_type
        self._data = data
        self._offset = 0
        self._fail_after = fail_after
        self.read_sizes: list[int] = []

    async def read(self, size: int = -1) -> bytes:
        self.read_sizes.append(size)
        if size < 0:
            raise AssertionError("Unbounded read() must not be called")
        if self._fail_after is not None and self._offset >= self._fail_after:
            raise OSError("Simulated stream failure")
        chunk = self._data[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk


class UploadPipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name).resolve()
        self.env_patch = patch.dict(
            os.environ,
            {
                "UPLOAD_DIR": str(self.upload_dir),
                "MAX_UPLOAD_SIZE_BYTES": "1024",
                "UPLOAD_CHUNK_SIZE": "64",
            },
        )
        self.env_patch.start()
        self.client = TestClient(server.app)

    def tearDown(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def _mock_db_and_queue(self):
        inserted_id = ObjectId()
        mock_collection = MagicMock()
        mock_collection.insert_one = AsyncMock(
            return_value=MagicMock(inserted_id=inserted_id)
        )
        mock_collection.update_one = AsyncMock(return_value=MagicMock(modified_count=1))
        mock_collection.delete_one = AsyncMock(return_value=MagicMock(deleted_count=1))
        mock_queue = MagicMock()
        mock_queue.fetch_job.return_value = None
        return inserted_id, mock_collection, mock_queue

    def test_health_endpoint(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "healthy"})

    def test_valid_pdf_upload_saves_with_server_filename_and_queues_job(self):
        inserted_id, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("candidate-resume.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"file_id": str(inserted_id)})

        saved_files = list(self.upload_dir.iterdir())
        self.assertEqual(len(saved_files), 1)
        saved_path = saved_files[0]
        self.assertRegex(saved_path.name, r"^[0-9a-f]{32}\.pdf$")
        self.assertNotEqual(saved_path.name, "candidate-resume.pdf")
        self.assertEqual(saved_path.read_bytes(), SYNTHETIC_PDF)

        mock_collection.insert_one.assert_awaited_once()
        mock_collection.update_one.assert_awaited_once()
        mock_queue.enqueue.assert_called_once_with(
            server.process_file,
            str(inserted_id),
            str(saved_path),
            job_id=f"resume-{inserted_id}",
            on_failure=ANY,
        )

    def test_path_traversal_filename_cannot_escape_upload_dir(self):
        inserted_id, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("../../etc/passwd.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        saved_files = list(self.upload_dir.iterdir())
        self.assertEqual(len(saved_files), 1)
        self.assertTrue(saved_files[0].resolve().is_relative_to(self.upload_dir.resolve()))
        self.assertRegex(saved_files[0].name, r"^[0-9a-f]{32}\.pdf$")

        inserted_doc = mock_collection.insert_one.await_args.kwargs["document"]
        self.assertEqual(inserted_doc["name"], "passwd.pdf")
        self.assertEqual(response.json(), {"file_id": str(inserted_id)})

    def test_rejects_non_pdf_extension(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.txt", b"plain text", "text/plain")},
            )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_rejects_disallowed_content_type_with_pdf_extension(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.pdf", SYNTHETIC_PDF, "text/plain")},
            )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_rejects_spoofed_pdf_magic_bytes(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("spoofed.pdf", b"#!/bin/sh\necho pwn\n", "application/pdf")},
            )

        self.assertEqual(response.status_code, 415)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_rejects_empty_file(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("empty.pdf", b"", "application/pdf")},
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_rejects_truncated_pdf_and_cleans_up_partial_file(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()
        truncated_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\n"

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("broken.pdf", truncated_pdf, "application/pdf")},
            )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_rejects_oversized_pdf_and_cleans_up_partial_file(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()
        oversized_pdf = b"%PDF-1.4\n" + (b"A" * 2048) + b"\n%%EOF\n"

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("huge.pdf", oversized_pdf, "application/pdf")},
            )

        self.assertEqual(response.status_code, 413)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.insert_one.assert_not_called()
        mock_queue.enqueue.assert_not_called()

    def test_cleans_up_saved_file_when_db_insert_fails(self):
        _, mock_collection, mock_queue = self._mock_db_and_queue()
        mock_collection.insert_one.side_effect = RuntimeError("Mongo unavailable")

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_queue.enqueue.assert_not_called()
        mock_collection.delete_one.assert_not_called()

    def test_cleans_up_saved_file_and_db_record_when_queue_fails(self):
        inserted_id, mock_collection, mock_queue = self._mock_db_and_queue()
        mock_queue.enqueue.side_effect = RuntimeError("Redis unavailable")

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.delete_one.assert_awaited_once_with({"_id": inserted_id})

    def test_queue_failure_still_returns_500_when_orphan_delete_fails(self):
        inserted_id, mock_collection, mock_queue = self._mock_db_and_queue()
        mock_queue.enqueue.side_effect = RuntimeError("Redis unavailable")
        mock_collection.delete_one.side_effect = RuntimeError("Mongo delete failed")

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 500)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        mock_collection.delete_one.assert_awaited_once_with({"_id": inserted_id})

    def test_preserves_saved_file_when_status_update_fails_after_enqueue(self):
        inserted_id, mock_collection, mock_queue = self._mock_db_and_queue()
        mock_collection.update_one.side_effect = RuntimeError("Mongo update failed")

        with (
            patch.object(server, "files_collection", mock_collection),
            patch.object(server, "q", mock_queue),
        ):
            response = self.client.post(
                "/upload",
                files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"file_id": str(inserted_id)})
        saved_files = list(self.upload_dir.iterdir())
        self.assertEqual(len(saved_files), 1)
        self.assertEqual(saved_files[0].read_bytes(), SYNTHETIC_PDF)
        mock_queue.enqueue.assert_called_once_with(
            server.process_file,
            str(inserted_id),
            str(saved_files[0]),
            job_id=f"resume-{inserted_id}",
            on_failure=ANY,
        )
        mock_collection.delete_one.assert_not_called()


    def test_rejects_header_and_trailer_only_pdf(self):
        _, collection, queue = self._mock_db_and_queue()
        with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
            response = self.client.post(
                "/upload", files={"file": ("fake.pdf", MALFORMED_PDF, "application/pdf")}
            )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        collection.insert_one.assert_not_called()
        queue.enqueue.assert_not_called()

    def test_rejects_encrypted_pdf(self):
        _, collection, queue = self._mock_db_and_queue()
        with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
            with patch.dict(os.environ, {"MAX_UPLOAD_SIZE_BYTES": "4096"}):
                response = self.client.post(
                    "/upload", files={"file": ("locked.pdf", make_pdf(encrypted=True), "application/pdf")}
                )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        queue.enqueue.assert_not_called()

    def test_oversized_content_length_rejected_before_parser(self):
        with patch.object(server, "save_upload_file", new_callable=AsyncMock) as save:
            response = self.client.post(
                "/upload", content=b"",
                headers={"Content-Length": str(1024 + server.MULTIPART_OVERHEAD_BYTES + 1),
                         "Content-Type": "multipart/form-data; boundary=invalid"},
            )
        self.assertEqual(response.status_code, 413)
        save.assert_not_awaited()
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    def test_acknowledgement_failure_preserves_stored_job_input(self):
        inserted_id, collection, queue = self._mock_db_and_queue()
        queue.enqueue.side_effect = RuntimeError("Lost acknowledgement")
        queue.fetch_job.return_value = MagicMock()
        with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
            response = self.client.post(
                "/upload", files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")}
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"file_id": str(inserted_id)})
        queue.fetch_job.assert_called_once_with(f"resume-{inserted_id}")
        collection.delete_one.assert_not_awaited()
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)
        self.assertEqual(collection.update_one.await_args.args[0], {"_id": inserted_id, "status": "saving"})

    def test_unknown_queue_outcome_preserves_input(self):
        _, collection, queue = self._mock_db_and_queue()
        queue.enqueue.side_effect = RuntimeError("Redis unavailable")
        queue.fetch_job.side_effect = RuntimeError("Redis still unavailable")
        with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
            response = self.client.post(
                "/upload", files={"file": ("resume.pdf", SYNTHETIC_PDF, "application/pdf")}
            )
        self.assertEqual(response.status_code, 503)
        collection.delete_one.assert_not_awaited()
        collection.update_one.assert_not_awaited()
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)


class BoundedStreamingUnitTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name).resolve()

    async def asyncTearDown(self):
        self.temp_dir.cleanup()

    async def test_streams_in_bounded_chunks_even_below_header_length(self):
        upload = DummyUploadFile("resume.pdf", "application/pdf", SYNTHETIC_PDF)
        saved_path, total_bytes, display_name = await save_upload_file(
            upload,
            upload_dir=self.upload_dir,
            max_size=1024,
            chunk_size=4,
        )

        self.assertEqual(display_name, "resume.pdf")
        self.assertEqual(total_bytes, len(SYNTHETIC_PDF))
        self.assertTrue(all(size == 4 for size in upload.read_sizes))
        self.assertEqual(saved_path.read_bytes(), SYNTHETIC_PDF)

    async def test_cleans_up_partial_file_on_stream_error(self):
        upload = DummyUploadFile(
            "resume.pdf", "application/pdf", SYNTHETIC_PDF, fail_after=16
        )
        with self.assertRaises(OSError):
            await save_upload_file(
                upload,
                upload_dir=self.upload_dir,
                max_size=1024,
                chunk_size=8,
            )

        self.assertEqual(list(self.upload_dir.iterdir()), [])

    async def test_stops_and_cleans_up_when_limit_exceeded(self):
        oversized = b"%PDF-1.7\n" + (b"x" * 200) + b"\n%%EOF\n"
        upload = DummyUploadFile("resume.pdf", "application/pdf", oversized)
        with self.assertRaises(FileTooLargeError):
            await save_upload_file(
                upload,
                upload_dir=self.upload_dir,
                max_size=64,
                chunk_size=16,
            )

        self.assertEqual(list(self.upload_dir.iterdir()), [])
        self.assertLessEqual(len(upload.read_sizes), 5)



    async def test_cancellation_removes_partial_file(self):
        upload = DummyUploadFile("resume.pdf", "application/pdf", SYNTHETIC_PDF)
        original_read = upload.read

        async def cancelled_read(size):
            if upload._offset >= 16:
                raise asyncio.CancelledError()
            return await original_read(size)

        upload.read = cancelled_read
        with self.assertRaises(asyncio.CancelledError):
            await save_upload_file(upload, upload_dir=self.upload_dir, max_size=1024, chunk_size=8)
        self.assertEqual(list(self.upload_dir.iterdir()), [])

    async def test_cancellation_during_db_insert_removes_file(self):
        collection = MagicMock()
        collection.insert_one = AsyncMock(side_effect=asyncio.CancelledError)
        collection.delete_one = AsyncMock()
        queue = MagicMock()
        upload = DummyUploadFile("resume.pdf", "application/pdf", SYNTHETIC_PDF)
        with patch.dict(os.environ, {"UPLOAD_DIR": str(self.upload_dir)}):
            with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
                with self.assertRaises(asyncio.CancelledError):
                    await server.upload_file(upload)
        self.assertEqual(list(self.upload_dir.iterdir()), [])
        queue.enqueue.assert_not_called()
        record_id = collection.insert_one.await_args.kwargs["document"]["_id"]
        collection.delete_one.assert_awaited_once_with({"_id": record_id, "status": "saving"})

    async def test_cancellation_after_enqueue_preserves_worker_input(self):
        collection = MagicMock()
        collection.insert_one = AsyncMock(return_value=MagicMock(inserted_id=ObjectId()))
        collection.update_one = AsyncMock(side_effect=asyncio.CancelledError)
        collection.delete_one = AsyncMock()
        queue = MagicMock()
        upload = DummyUploadFile("resume.pdf", "application/pdf", SYNTHETIC_PDF)
        with patch.dict(os.environ, {"UPLOAD_DIR": str(self.upload_dir)}):
            with patch.object(server, "files_collection", collection), patch.object(server, "q", queue):
                with self.assertRaises(asyncio.CancelledError):
                    await server.upload_file(upload)
        self.assertEqual(len(list(self.upload_dir.iterdir())), 1)
        queue.enqueue.assert_called_once()
        collection.delete_one.assert_not_awaited()

    async def test_chunked_request_is_rejected_before_multipart_parser(self):
        downstream = AsyncMock()
        middleware = server.UploadRequestLimit(downstream)
        async def oversized():
            yield b"a" * 65536
            yield b"b" * 1025
        with patch.dict(os.environ, {"MAX_UPLOAD_SIZE_BYTES": "1024"}):
            async with AsyncClient(transport=ASGITransport(app=middleware), base_url="http://test") as client:
                response = await client.post("/upload", content=oversized())
        self.assertEqual(response.status_code, 413)
        downstream.assert_not_awaited()

    async def test_chunked_request_at_limit_is_replayed_intact(self):
        from starlette.responses import JSONResponse

        async def downstream(scope, receive, send):
            data = bytearray()
            while True:
                message = await receive()
                data.extend(message["body"])
                if not message.get("more_body", False):
                    break
            await JSONResponse({"size": len(data), "intact": data == expected})(scope, receive, send)

        expected = b"a" * 65536 + b"b" * 1024

        async def chunks():
            yield expected[:65536]
            yield expected[65536:]

        with patch.dict(os.environ, {"MAX_UPLOAD_SIZE_BYTES": "1024"}):
            async with AsyncClient(transport=ASGITransport(app=server.UploadRequestLimit(downstream)),
                                   base_url="http://test") as client:
                response = await client.post("/upload", content=chunks())
        self.assertEqual(response.json(), {"size": len(expected), "intact": True})

    async def test_worker_saves_images_to_configured_upload_dir(self):
        file_id = str(ObjectId())
        pdf_path = self.upload_dir / "resume.pdf"
        pdf_path.write_bytes(SYNTHETIC_PDF)
        collection = MagicMock()
        collection.update_one = AsyncMock(return_value=SimpleNamespace(matched_count=1, modified_count=1))
        collection.find_one = AsyncMock(return_value={"attempts": 1})
        client = MagicMock()
        client.chat.completions.create.return_value.choices = [SimpleNamespace(message=SimpleNamespace(content="Synthetic review"))]
        with (
            patch.dict(os.environ, {"UPLOAD_DIR": str(self.upload_dir)}),
            patch.object(workers, "files_collection", collection),
            patch.object(workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]),
            patch.object(workers, "get_openai_client", return_value=client),
        ):
            await workers.process_file(file_id, str(pdf_path))
        self.assertEqual(len(list((self.upload_dir / "images" / file_id).glob("*/image-0.jpg"))), 1)
        client.chat.completions.create.assert_called_once()
