import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import ConnectionFailure

from app import server


class GetFileByIdTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(server.app)

    def test_invalid_object_id_returns_400_without_querying_db(self):
        mock_collection = MagicMock()
        mock_collection.find_one = AsyncMock()

        with patch.object(server, "files_collection", mock_collection):
            response = self.client.get("/not-a-valid-id")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json(), {"detail": "Invalid file ID."})
        mock_collection.find_one.assert_not_called()

    def test_nonexistent_object_id_returns_404(self):
        file_id = ObjectId()
        mock_collection = MagicMock()
        mock_collection.find_one = AsyncMock(return_value=None)

        with patch.object(server, "files_collection", mock_collection):
            response = self.client.get(f"/{file_id}")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "File not found."})
        mock_collection.find_one.assert_awaited_once_with({"_id": file_id})

    def test_returns_completed_file_record(self):
        file_id = ObjectId()
        mock_collection = MagicMock()
        mock_collection.find_one = AsyncMock(
            return_value={
                "_id": file_id,
                "name": "resume.pdf",
                "status": "completed",
                "stage": "completed",
                "result": "Clear structure and quantified impact.",
                "error": None,
                "attempts": 1,
            }
        )

        with patch.object(server, "files_collection", mock_collection):
            response = self.client.get(f"/{file_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "_id": str(file_id),
                "name": "resume.pdf",
                "status": "completed",
                "stage": "completed",
                "result": "Clear structure and quantified impact.",
                "error": None,
                "attempts": 1,
            },
        )

    def test_returns_file_when_review_result_not_yet_available(self):
        file_id = ObjectId()
        mock_collection = MagicMock()
        mock_collection.find_one = AsyncMock(
            return_value={
                "_id": file_id,
                "name": "resume.pdf",
                "status": "processing",
                "stage": "processing",
                "result": None,
                "error": None,
                "attempts": 1,
            }
        )

        with patch.object(server, "files_collection", mock_collection):
            response = self.client.get(f"/{file_id}")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "_id": str(file_id),
                "name": "resume.pdf",
                "status": "processing",
                "stage": "processing",
                "result": None,
                "error": None,
                "attempts": 1,
            },
        )

    def test_database_connection_error_returns_503_without_internal_details(self):
        file_id = ObjectId()
        mock_collection = MagicMock()
        mock_collection.find_one = AsyncMock(
            side_effect=ConnectionFailure("mongodb://admin:admin@mongo:27017 refused")
        )

        with patch.object(server, "files_collection", mock_collection):
            response = self.client.get(f"/{file_id}")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"detail": "Database service unavailable."})
        self.assertNotIn("mongo:27017", response.text)
        self.assertNotIn("admin", response.text)
