import asyncio
from datetime import datetime, timedelta, timezone
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
from bson import ObjectId
from fastapi.testclient import TestClient
from openai import APITimeoutError, AuthenticationError, RateLimitError
from PIL import Image

from app import server
from app.db.collections.files import (
    JOB_STATUS_COMPLETED,
    JOB_STATUS_FAILED,
    JOB_STATUS_PROCESSING,
    JOB_STATUS_QUEUED,
    JOB_STATUS_SAVING,
    TERMINAL_JOB_STATUSES,
    VALID_JOB_STATUSES,
    allowed_source_statuses,
    is_valid_transition,
)
from app.queue import workers


def _matches_condition(doc: dict, key: str, condition) -> bool:
    if key == "$or":
        return any(_matches_filter(doc, sub) for sub in condition)
    value = doc.get(key)
    if isinstance(condition, dict):
        for op, expected in condition.items():
            if op == "$in":
                if value not in expected:
                    return False
            elif op == "$lt":
                if value is None or not (value < expected):
                    return False
            elif op == "$lte":
                if value is None or not (value <= expected):
                    return False
            elif op == "$gte":
                if value is None or not (value >= expected):
                    return False
            elif op == "$exists":
                exists = key in doc
                if exists != expected:
                    return False
            else:
                raise ValueError(f"Unsupported operator in test fake: {op}")
        return True
    return value == condition


def _matches_filter(doc: dict, query: dict) -> bool:
    return all(_matches_condition(doc, k, v) for k, v in query.items())


class InMemoryFilesCollection:
    """Minimal async MongoDB collection fake supporting conditional updates."""

    def __init__(self):
        self.docs: dict[ObjectId, dict] = {}

    async def insert_one(self, document: dict):
        doc = dict(document)
        doc_id = doc.setdefault("_id", ObjectId())
        self.docs[doc_id] = doc
        return SimpleNamespace(inserted_id=doc_id)

    async def find_one(self, query: dict):
        for doc in self.docs.values():
            if _matches_filter(doc, query):
                return dict(doc)
        return None

    async def update_one(self, query: dict, update: dict):
        for doc in self.docs.values():
            if _matches_filter(doc, query):
                for k, v in update.get("$set", {}).items():
                    doc[k] = v
                for k, v in update.get("$inc", {}).items():
                    doc[k] = doc.get(k, 0) + v
                return SimpleNamespace(matched_count=1, modified_count=1)
        return SimpleNamespace(matched_count=0, modified_count=0)

    async def update_many(self, query: dict, update: dict):
        count = 0
        for doc in self.docs.values():
            if _matches_filter(doc, query):
                doc.update(update.get("$set", {}))
                count += 1
        return SimpleNamespace(matched_count=count, modified_count=count)

    async def delete_one(self, query: dict):
        for doc_id, doc in list(self.docs.items()):
            if _matches_filter(doc, query):
                del self.docs[doc_id]
                return SimpleNamespace(deleted_count=1)
        return SimpleNamespace(deleted_count=0)


class JobLifecycleStateMachineTests(unittest.TestCase):
    def test_valid_and_terminal_statuses(self):
        self.assertEqual(
            VALID_JOB_STATUSES,
            {"saving", "queued", "processing", "completed", "failed"},
        )
        self.assertEqual(TERMINAL_JOB_STATUSES, {"completed", "failed"})

    def test_allowed_transitions_and_terminal_immutability(self):
        self.assertTrue(is_valid_transition(JOB_STATUS_SAVING, JOB_STATUS_QUEUED))
        self.assertTrue(is_valid_transition(JOB_STATUS_QUEUED, JOB_STATUS_PROCESSING))
        self.assertTrue(is_valid_transition(JOB_STATUS_PROCESSING, JOB_STATUS_COMPLETED))
        self.assertTrue(is_valid_transition(JOB_STATUS_PROCESSING, JOB_STATUS_FAILED))

        for terminal in TERMINAL_JOB_STATUSES:
            for target in VALID_JOB_STATUSES:
                self.assertFalse(is_valid_transition(terminal, target))

        self.assertFalse(is_valid_transition(JOB_STATUS_SAVING, JOB_STATUS_COMPLETED))
        self.assertFalse(is_valid_transition("unknown", JOB_STATUS_QUEUED))
        self.assertEqual(allowed_source_statuses(JOB_STATUS_COMPLETED), [JOB_STATUS_PROCESSING])
        self.assertEqual(
            allowed_source_statuses(JOB_STATUS_FAILED),
            [JOB_STATUS_PROCESSING, JOB_STATUS_QUEUED, JOB_STATUS_SAVING],
        )


class JobLifecycleIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.upload_dir = Path(self.temp_dir.name).resolve()
        self.env_patch = patch.dict(
            os.environ,
            {
                "UPLOAD_DIR": str(self.upload_dir),
                "MAX_JOB_ATTEMPTS": "3",
                "JOB_RETRY_BACKOFF_SECONDS": "0",
            },
        )
        self.env_patch.start()
        self.collection = InMemoryFilesCollection()
        self.client = TestClient(server.app)

    async def asyncTearDown(self):
        self.env_patch.stop()
        self.temp_dir.cleanup()

    def _create_pdf_file(self, name: str = "resume.pdf") -> Path:
        path = self.upload_dir / name
        path.write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n")
        return path

    async def _seed_job(self, status: str = JOB_STATUS_QUEUED, attempts: int = 0) -> ObjectId:
        res = await self.collection.insert_one(
            {
                "_id": ObjectId(),
                "name": "resume.pdf",
                "status": status,
                "stage": status,
                "result": None,
                "error": None,
                "attempts": attempts,
            }
        )
        return res.inserted_id

    async def test_successful_job_reaches_completed_and_api_reports_status(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        ai_client = MagicMock()
        ai_client.chat.completions.create.return_value.choices = [
            SimpleNamespace(message=SimpleNamespace(content="Strong resume overall."))
        ]

        with (
            patch.object(server, "files_collection", self.collection),
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))
            response = self.client.get(f"/{job_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "_id": str(job_id),
                "name": "resume.pdf",
                "status": JOB_STATUS_COMPLETED,
                "stage": "completed",
                "result": "Strong resume overall.",
                "error": None,
                "attempts": 1,
            },
        )

    async def test_get_file_invalid_id_and_missing_record(self):
        with patch.object(server, "files_collection", self.collection):
            bad_res = self.client.get("/not-a-valid-object-id")
            missing_res = self.client.get(f"/{ObjectId()}")

        self.assertEqual(bad_res.status_code, 400)
        self.assertEqual(missing_res.status_code, 404)

    async def test_duplicate_or_terminal_job_is_not_reprocessed_or_overwritten(self):
        completed_id = await self._seed_job(JOB_STATUS_COMPLETED, attempts=1)
        self.collection.docs[completed_id]["result"] = "Existing review"
        failed_id = await self._seed_job(JOB_STATUS_FAILED, attempts=3)
        self.collection.docs[failed_id]["error"] = "Earlier failure"
        processing_id = await self._seed_job(JOB_STATUS_PROCESSING, attempts=1)
        pdf_path = self._create_pdf_file()

        convert_mock = MagicMock()
        ai_mock = MagicMock()

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(workers, "convert_from_path", convert_mock),
            patch.object(workers, "get_openai_client", ai_mock),
        ):
            await workers.process_file(str(completed_id), str(pdf_path))
            await workers.process_file(str(failed_id), str(pdf_path))
            await workers.process_file(str(processing_id), str(pdf_path))

        convert_mock.assert_not_called()
        ai_mock.assert_not_called()
        self.assertEqual(self.collection.docs[completed_id]["status"], JOB_STATUS_COMPLETED)
        self.assertEqual(self.collection.docs[completed_id]["result"], "Existing review")
        self.assertEqual(self.collection.docs[failed_id]["status"], JOB_STATUS_FAILED)
        self.assertEqual(self.collection.docs[failed_id]["error"], "Earlier failure")
        self.assertEqual(self.collection.docs[processing_id]["status"], JOB_STATUS_PROCESSING)

    async def test_pdf_conversion_failure_marks_job_failed(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()
        ai_mock = MagicMock()

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers,
                "convert_from_path",
                side_effect=RuntimeError("Poppler failed on /tmp/secret/resume.pdf"),
            ),
            patch.object(workers, "get_openai_client", ai_mock),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["error"], "Failed to convert PDF to images.")
        self.assertEqual(doc["attempts"], 1)
        ai_mock.assert_not_called()

    async def test_missing_pdf_file_marks_job_failed_without_retry(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        missing_path = self.upload_dir / "does-not-exist.pdf"

        with patch.object(workers, "files_collection", self.collection):
            await workers.process_file(str(job_id), str(missing_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["error"], "Resume PDF file could not be found.")
        self.assertEqual(doc["attempts"], 1)

    async def test_recoverable_ai_timeout_retries_and_succeeds(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        ai_client = MagicMock()
        ai_client.chat.completions.create.side_effect = [
            APITimeoutError(request=request),
            SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="Recovered review."))]
            ),
        ]

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_COMPLETED)
        self.assertEqual(doc["result"], "Recovered review.")
        self.assertEqual(doc["attempts"], 2)
        self.assertEqual(ai_client.chat.completions.create.call_count, 2)

    async def test_recoverable_ai_error_stops_after_max_attempts(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        response = httpx.Response(429, request=request)
        ai_client = MagicMock()
        ai_client.chat.completions.create.side_effect = RateLimitError(
            "Rate limited sk-or-secret-token", response=response, body=None
        )

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["attempts"], 3)
        self.assertEqual(ai_client.chat.completions.create.call_count, 3)
        self.assertNotIn("sk-or-secret-token", doc["error"])

    async def test_permanent_ai_auth_error_not_retried(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        response = httpx.Response(401, request=request)
        ai_client = MagicMock()
        ai_client.chat.completions.create.side_effect = AuthenticationError(
            "Invalid key sk-secret-123", response=response, body=None
        )

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["attempts"], 1)
        self.assertEqual(ai_client.chat.completions.create.call_count, 1)
        self.assertEqual(doc["error"], "AI review request was rejected by the provider.")

    async def test_unexpected_empty_ai_response_marks_failed(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        ai_client = MagicMock()
        ai_client.chat.completions.create.return_value = SimpleNamespace(choices=[])

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["attempts"], 1)
        self.assertEqual(doc["error"], "AI provider returned an unexpected response.")

    async def test_cancellation_during_processing_marks_job_failed(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED)
        pdf_path = self._create_pdf_file()

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", side_effect=asyncio.CancelledError()
            ),
        ):
            with self.assertRaises(asyncio.CancelledError):
                await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["error"], "Processing was cancelled.")

    async def test_exhausted_queued_job_is_marked_failed_without_running(self):
        job_id = await self._seed_job(JOB_STATUS_QUEUED, attempts=3)
        pdf_path = self._create_pdf_file()
        convert_mock = MagicMock()

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(workers, "convert_from_path", convert_mock),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        convert_mock.assert_not_called()
        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["error"], "Maximum processing attempts exceeded.")

    def test_sanitize_error_message_redacts_secrets_urls_and_paths(self):
        sanitized = workers.sanitize_error_message(
            "Failed at /mnt/uploads/secret.pdf calling https://openrouter.ai/api/v1 with Bearer tok123 and sk-abc123"
        )
        self.assertNotIn("/mnt/uploads/secret.pdf", sanitized)
        self.assertNotIn("https://openrouter.ai", sanitized)
        self.assertNotIn("tok123", sanitized)
        self.assertNotIn("sk-abc123", sanitized)

    def test_get_openai_client_disables_sdk_retries(self):
        with (
            patch.dict(os.environ, {"OPENROUTER_API_KEY": "test-key"}),
            patch.object(workers, "OpenAI") as openai_cls,
        ):
            workers.get_openai_client()

        openai_cls.assert_called_once()
        self.assertEqual(openai_cls.call_args.kwargs["max_retries"], 0)

    async def test_stale_processing_job_is_reclaimed_and_respects_remaining_attempt_budget(self):
        job_id = await self._seed_job(JOB_STATUS_PROCESSING, attempts=1)
        self.collection.docs[job_id]["processing_started_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=600)
        )
        pdf_path = self._create_pdf_file()

        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        ai_client = MagicMock()
        ai_client.chat.completions.create.side_effect = APITimeoutError(request=request)

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(
                workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]
            ),
            patch.object(workers, "get_openai_client", return_value=ai_client),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["attempts"], 3)
        self.assertEqual(ai_client.chat.completions.create.call_count, 2)

    async def test_exhausted_stale_processing_job_is_marked_failed_without_running(self):
        job_id = await self._seed_job(JOB_STATUS_PROCESSING, attempts=3)
        self.collection.docs[job_id]["processing_started_at"] = (
            datetime.now(timezone.utc) - timedelta(seconds=600)
        )
        pdf_path = self._create_pdf_file()
        convert_mock = MagicMock()

        with (
            patch.object(workers, "files_collection", self.collection),
            patch.object(workers, "convert_from_path", convert_mock),
        ):
            await workers.process_file(str(job_id), str(pdf_path))

        convert_mock.assert_not_called()
        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["error"], "Maximum processing attempts exceeded.")

    async def test_rq_failure_callback_marks_processing_job_failed(self):
        job_id = await self._seed_job(JOB_STATUS_PROCESSING, attempts=1)
        self.collection.docs[job_id]["processing_started_at"] = datetime.now(timezone.utc) - timedelta(seconds=600)
        fake_job = SimpleNamespace(args=(str(job_id), "/tmp/resume.pdf"))

        with patch.object(workers, "files_collection", self.collection):
            workers.handle_job_failure(
                fake_job,
                None,
                RuntimeError,
                RuntimeError("Worker killed during processing"),
                None,
            )
            await asyncio.sleep(0)

        doc = self.collection.docs[job_id]
        self.assertEqual(doc["status"], JOB_STATUS_FAILED)
        self.assertEqual(doc["stage"], "failed")

    async def test_reconciler_fails_only_expired_leases(self):
        stale = await self._seed_job(JOB_STATUS_PROCESSING, attempts=1)
        fresh = await self._seed_job(JOB_STATUS_PROCESSING, attempts=1)
        self.collection.docs[stale]["processing_started_at"] = datetime.now(timezone.utc) - timedelta(seconds=600)
        self.collection.docs[fresh]["processing_started_at"] = datetime.now(timezone.utc)
        with patch.object(workers, "files_collection", self.collection):
            await workers.reconcile_stale_jobs()
            workers.handle_job_failure(SimpleNamespace(args=(str(fresh),)), None, RuntimeError, RuntimeError(), None)
            await asyncio.sleep(0)
        self.assertEqual(self.collection.docs[stale]["status"], JOB_STATUS_FAILED)
        self.assertEqual(self.collection.docs[fresh]["status"], JOB_STATUS_PROCESSING)

    async def test_reclaimed_worker_cannot_complete_or_retry_new_claim(self):
        for provider_fails in (False, True):
            with self.subTest(provider_fails=provider_fails):
                job_id = await self._seed_job(JOB_STATUS_QUEUED)
                pdf_path = self._create_pdf_file()
                ai_client = MagicMock()

                def reclaim(**kwargs):
                    doc = self.collection.docs[job_id]
                    self.assertTrue(doc["claim_token"])
                    doc.update(claim_token="new-worker", stage="new-stage", attempts=2)
                    if provider_fails:
                        raise TimeoutError()
                    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="stale result"))])

                ai_client.chat.completions.create.side_effect = reclaim
                with (
                    patch.object(workers, "files_collection", self.collection),
                    patch.object(workers, "convert_from_path", return_value=[Image.new("RGB", (10, 10))]),
                    patch.object(workers, "get_openai_client", return_value=ai_client),
                ):
                    await workers.process_file(str(job_id), str(pdf_path))
                    await workers._mark_failed(job_id, "old-worker", "stale failure")
                    with self.assertRaises(workers._LostClaim):
                        await workers._update_stage(job_id, "old-worker", "stale-stage")
                doc = self.collection.docs[job_id]
                self.assertEqual(doc["status"], JOB_STATUS_PROCESSING)
                self.assertEqual(doc["stage"], "new-stage")
                self.assertEqual(doc["attempts"], 2)
                self.assertIsNone(doc["result"])
                self.assertIsNone(doc["error"])
                self.assertEqual(ai_client.chat.completions.create.call_count, 1)
