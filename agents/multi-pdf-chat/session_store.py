"""Session-isolated in-memory FAISS index management for MultiPDF Chat."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, replace
import os
import threading
import time
from typing import Callable, Iterable
import uuid

DEFAULT_INDEX_TTL_SECONDS = 1800.0
DEFAULT_MAX_SESSIONS = 64


class MissingSessionIndexError(LookupError):
    """Raised when a session queries before an active index exists."""


@dataclass(frozen=True)
class DocumentCollection:
    """Metadata and in-memory vector store bound to a single session."""

    session_id: str
    collection_id: str
    vector_store: object
    filenames: tuple[str, ...]
    chunk_count: int
    created_at: float
    last_accessed_at: float


class SessionIndexStore:
    """Thread-safe, in-memory store keeping FAISS indexes isolated per session.

    Indexes are never read from or deserialized off disk so untrusted pickle
    artifacts cannot be loaded across sessions.
    """

    def __init__(
        self,
        *,
        ttl_seconds: float = DEFAULT_INDEX_TTL_SECONDS,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if ttl_seconds <= 0:
            raise ValueError("ttl_seconds must be positive")
        if max_sessions < 1:
            raise ValueError("max_sessions must be at least 1")
        self._ttl_seconds = float(ttl_seconds)
        self._max_sessions = int(max_sessions)
        self._clock = clock
        self._lock = threading.RLock()
        self._collections: OrderedDict[str, DocumentCollection] = OrderedDict()

    @staticmethod
    def new_session_id() -> str:
        return uuid.uuid4().hex

    @staticmethod
    def _validate_session_id(session_id: str) -> str:
        if not isinstance(session_id, str) or not session_id.strip():
            raise ValueError("session_id must be a non-empty string")
        return session_id.strip()

    @staticmethod
    def _validate_vector_store(vector_store: object) -> None:
        if isinstance(vector_store, (str, bytes, bytearray, os.PathLike)):
            raise TypeError(
                "Serialized index paths are not allowed; provide an in-memory vector store."
            )
        if not callable(getattr(vector_store, "similarity_search", None)):
            raise TypeError(
                "vector_store must be an in-memory vector store with similarity_search()."
            )

    def cleanup_expired(self, now: float | None = None) -> int:
        """Remove all collections whose idle time has reached ttl_seconds."""
        current = self._clock() if now is None else float(now)
        with self._lock:
            expired = [
                sid
                for sid, collection in self._collections.items()
                if (current - collection.last_accessed_at) >= self._ttl_seconds
            ]
            for sid in expired:
                self._collections.pop(sid, None)
            return len(expired)

    def set_collection(
        self,
        session_id: str,
        vector_store: object,
        *,
        filenames: Iterable[str] = (),
        chunk_count: int = 0,
    ) -> DocumentCollection:
        """Bind a new in-memory vector store to session_id, replacing any prior one."""
        sid = self._validate_session_id(session_id)
        self._validate_vector_store(vector_store)
        now = float(self._clock())
        clean_names = tuple(dict.fromkeys(str(name) for name in filenames if name))
        count = max(0, int(chunk_count))

        with self._lock:
            self.cleanup_expired(now)
            # Drop the previous collection for this session before inserting the new one.
            self._collections.pop(sid, None)
            while len(self._collections) >= self._max_sessions:
                self._collections.popitem(last=False)

            collection = DocumentCollection(
                session_id=sid,
                collection_id=uuid.uuid4().hex,
                vector_store=vector_store,
                filenames=clean_names,
                chunk_count=count,
                created_at=now,
                last_accessed_at=now,
            )
            self._collections[sid] = collection
            return collection

    def get_collection(
        self,
        session_id: str,
        *,
        expected_collection_id: str | None = None,
    ) -> DocumentCollection | None:
        """Return the active collection for session_id or None if absent/expired."""
        sid = self._validate_session_id(session_id)
        now = float(self._clock())
        with self._lock:
            self.cleanup_expired(now)
            collection = self._collections.get(sid)
            if collection is None:
                return None
            if (
                expected_collection_id is not None
                and collection.collection_id != expected_collection_id
            ):
                return None
            updated = replace(collection, last_accessed_at=now)
            self._collections[sid] = updated
            self._collections.move_to_end(sid)
            return updated

    def require_collection(
        self,
        session_id: str,
        *,
        expected_collection_id: str | None = None,
    ) -> DocumentCollection:
        """Return the active collection or raise MissingSessionIndexError."""
        collection = self.get_collection(
            session_id, expected_collection_id=expected_collection_id
        )
        if collection is None:
            raise MissingSessionIndexError(
                "No active document index for this session. Upload and process PDFs first."
            )
        return collection

    def clear_session(self, session_id: str) -> bool:
        """Remove the active collection for session_id without affecting other sessions."""
        sid = self._validate_session_id(session_id)
        with self._lock:
            self.cleanup_expired()
            return self._collections.pop(sid, None) is not None

    def has_collection(self, session_id: str) -> bool:
        sid = self._validate_session_id(session_id)
        with self._lock:
            self.cleanup_expired()
            return sid in self._collections

    def active_session_count(self) -> int:
        with self._lock:
            self.cleanup_expired()
            return len(self._collections)

    def search(
        self,
        session_id: str,
        query: str,
        *,
        k: int = 4,
        expected_collection_id: str | None = None,
    ):
        collection = self.require_collection(
            session_id, expected_collection_id=expected_collection_id
        )
        return collection.vector_store.similarity_search(query, k=k)


_DEFAULT_STORE = SessionIndexStore()


def get_default_store() -> SessionIndexStore:
    """Return the process-wide in-memory SessionIndexStore."""
    return _DEFAULT_STORE
