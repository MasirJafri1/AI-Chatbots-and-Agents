import inspect
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from langchain_community.vectorstores import FAISS
from langchain_core.embeddings import Embeddings

import app
from session_store import MissingSessionIndexError, SessionIndexStore
from tests.test_citations import FakeModel, NamedPDF


class KeywordEmbeddings(Embeddings):
    """Deterministic embeddings separating distinct session topics."""

    KEYWORDS = ("alpha", "beta", "gamma", "delta", "deadline", "budget")

    @classmethod
    def vector(cls, text):
        lower = text.lower()
        return [float(word in lower) for word in cls.KEYWORDS] + [0.1]

    def embed_documents(self, texts):
        return [self.vector(text) for text in texts]

    def embed_query(self, text):
        return self.vector(text)


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += float(seconds)


class SessionIsolationTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.store = SessionIndexStore(ttl_seconds=60.0, max_sessions=4, clock=self.clock)
        self.embeddings = KeywordEmbeddings()

    def test_create_new_document_collection(self):
        session_id = SessionIndexStore.new_session_id()
        collection = app.index_documents_for_session(
            session_id,
            [NamedPDF("alpha-plan.pdf", ["Alpha deadline is 12 May"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        self.assertEqual(collection.session_id, session_id)
        self.assertTrue(collection.collection_id)
        self.assertEqual(collection.filenames, ("alpha-plan.pdf",))
        self.assertEqual(collection.chunk_count, 1)
        self.assertTrue(self.store.has_collection(session_id))

        model = FakeModel('{"answer":"12 May","citations":["S1"]}')
        answer, sources = app.answer_session_question(
            session_id, "alpha deadline", store=self.store, model=model
        )
        self.assertEqual(answer, "12 May")
        self.assertEqual(sources, [("alpha-plan.pdf", 1, "Alpha deadline is 12 May")])

    def test_query_before_document_processing_is_blocked(self):
        session_id = SessionIndexStore.new_session_id()
        model = FakeModel('{"answer":"Should not run","citations":["S1"]}')
        with self.assertRaises(MissingSessionIndexError):
            app.answer_session_question(
                session_id, "alpha", store=self.store, model=model
            )
        self.assertIsNone(model.prompt)

    def test_replace_existing_document_collection_invalidates_old_docs(self):
        session_id = SessionIndexStore.new_session_id()
        first = app.index_documents_for_session(
            session_id,
            [NamedPDF("alpha.pdf", ["Alpha secret budget 100"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        second = app.index_documents_for_session(
            session_id,
            [NamedPDF("beta.pdf", ["Beta updated budget 250"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        self.assertNotEqual(first.collection_id, second.collection_id)
        self.assertEqual(self.store.active_session_count(), 1)

        docs = self.store.search(session_id, "alpha budget", k=4)
        self.assertTrue(docs)
        self.assertTrue(all(d.metadata["filename"] == "beta.pdf" for d in docs))
        self.assertTrue(all("Alpha secret" not in d.page_content for d in docs))

        # A stale collection_id from before replacement is rejected.
        self.assertIsNone(
            self.store.get_collection(session_id, expected_collection_id=first.collection_id)
        )

    def test_failed_replacement_clears_previous_collection(self):
        session_id = SessionIndexStore.new_session_id()
        app.index_documents_for_session(
            session_id,
            [NamedPDF("alpha.pdf", ["Alpha budget 100"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        with self.assertRaises(ValueError):
            app.index_documents_for_session(
                session_id,
                [NamedPDF("empty.pdf", [""])],
                store=self.store,
                embeddings=self.embeddings,
            )
        self.assertFalse(self.store.has_collection(session_id))

    def test_two_independent_sessions_remain_isolated(self):
        session_a = SessionIndexStore.new_session_id()
        session_b = SessionIndexStore.new_session_id()

        app.index_documents_for_session(
            session_a,
            [NamedPDF("session-a.pdf", ["Alpha secret belongs only to session A"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        app.index_documents_for_session(
            session_b,
            [NamedPDF("session-b.pdf", ["Beta secret belongs only to session B"])],
            store=self.store,
            embeddings=self.embeddings,
        )

        # Querying session A for session B's topic still only retrieves session A's documents.
        docs_a = self.store.search(session_a, "beta secret", k=4)
        docs_b = self.store.search(session_b, "alpha secret", k=4)
        self.assertEqual([d.metadata["filename"] for d in docs_a], ["session-a.pdf"])
        self.assertEqual([d.metadata["filename"] for d in docs_b], ["session-b.pdf"])

        # Replacing session A's collection does not affect session B.
        app.index_documents_for_session(
            session_a,
            [NamedPDF("session-a-v2.pdf", ["Gamma replacement for session A"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        docs_b_after = self.store.search(session_b, "beta secret", k=4)
        self.assertEqual([d.metadata["filename"] for d in docs_b_after], ["session-b.pdf"])

        # Clearing session A does not affect session B.
        self.assertTrue(app.clear_session_documents(session_a, store=self.store))
        self.assertFalse(self.store.has_collection(session_a))
        self.assertTrue(self.store.has_collection(session_b))

    def test_clear_session_document_index(self):
        session_id = SessionIndexStore.new_session_id()
        state = {"session_id": session_id}
        collection = app.index_documents_for_session(
            session_id,
            [NamedPDF("alpha.pdf", ["Alpha budget 50"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        state["collection_id"] = collection.collection_id

        self.assertTrue(
            app.clear_session_documents(session_id, store=self.store, session_state=state)
        )
        self.assertNotIn("collection_id", state)
        self.assertFalse(self.store.has_collection(session_id))
        self.assertFalse(
            app.clear_session_documents(session_id, store=self.store, session_state=state)
        )
        with self.assertRaises(MissingSessionIndexError):
            app.answer_session_question(session_id, "alpha", store=self.store)

    def test_expired_indexes_are_removed_and_blocked(self):
        session_id = SessionIndexStore.new_session_id()
        app.index_documents_for_session(
            session_id,
            [NamedPDF("alpha.pdf", ["Alpha expires soon"])],
            store=self.store,
            embeddings=self.embeddings,
        )
        self.clock.advance(59.0)
        self.assertIsNotNone(self.store.get_collection(session_id))

        # Sliding TTL refreshed on access; advance full TTL to expire it.
        self.clock.advance(60.0)
        self.assertFalse(self.store.has_collection(session_id))
        self.assertEqual(self.store.active_session_count(), 0)
        with self.assertRaises(MissingSessionIndexError):
            app.answer_session_question(session_id, "alpha", store=self.store)

    def test_max_sessions_evicts_least_recently_used(self):
        store = SessionIndexStore(ttl_seconds=300.0, max_sessions=2, clock=self.clock)
        s1, s2, s3 = "session-1", "session-2", "session-3"
        for sid, label in ((s1, "alpha"), (s2, "beta")):
            app.index_documents_for_session(
                sid,
                [NamedPDF(f"{sid}.pdf", [f"{label} doc"])],
                store=store,
                embeddings=self.embeddings,
            )
        # Touch s1 so s2 becomes least recently used.
        self.assertIsNotNone(store.get_collection(s1))
        app.index_documents_for_session(
            s3,
            [NamedPDF("session-3.pdf", ["gamma doc"])],
            store=store,
            embeddings=self.embeddings,
        )
        self.assertTrue(store.has_collection(s1))
        self.assertFalse(store.has_collection(s2))
        self.assertTrue(store.has_collection(s3))

    def test_untrusted_serialized_indexes_are_not_loaded(self):
        # Neither app nor session_store may call FAISS.load_local or allow_dangerous_deserialization.
        for mod in (app, __import__("session_store")):
            source = inspect.getsource(mod)
            self.assertNotIn("load_local", source)
            self.assertNotIn("allow_dangerous_deserialization", source)

        # Paths/strings cannot be registered as an index.
        with self.assertRaises(TypeError):
            self.store.set_collection("s1", "faiss_index")
        with self.assertRaises(TypeError):
            self.store.set_collection("s1", Path("faiss_index"))

        # Even if a legacy faiss_index directory exists in cwd, querying stays blocked.
        with tempfile.TemporaryDirectory() as tmpdir:
            legacy_dir = Path(tmpdir) / "faiss_index"
            legacy_dir.mkdir()
            (legacy_dir / "index.pkl").write_bytes(b"untrusted-pickle-payload")
            old_cwd = os.getcwd()
            try:
                os.chdir(tmpdir)
                with patch.object(FAISS, "load_local", side_effect=AssertionError("Must not load disk index")):
                    state = {"session_id": "fresh-session", "pdf_index": str(legacy_dir)}
                    resolved = app.resolve_session_vector_store(
                        "fresh-session", store=self.store, session_state=state
                    )
                    self.assertIsNone(resolved)
            finally:
                os.chdir(old_cwd)

    def test_streamlit_two_sessions_isolated_and_clear_button(self):
        from streamlit.testing.v1 import AppTest

        shared_store = SessionIndexStore(ttl_seconds=300.0, clock=self.clock)
        app_path = str(Path(app.__file__).resolve())

        with patch("session_store.get_default_store", return_value=shared_store):
            at_a = AppTest.from_file(app_path).run()
            at_b = AppTest.from_file(app_path).run()

            sid_a = at_a.session_state["session_id"]
            sid_b = at_b.session_state["session_id"]
            self.assertNotEqual(sid_a, sid_b)

            col_a = app.index_documents_for_session(
                sid_a,
                [NamedPDF("a.pdf", ["Alpha deadline 10 June"])],
                store=shared_store,
                embeddings=self.embeddings,
            )
            at_a.session_state["collection_id"] = col_a.collection_id

            col_b = app.index_documents_for_session(
                sid_b,
                [NamedPDF("b.pdf", ["Beta deadline 20 July"])],
                store=shared_store,
                embeddings=self.embeddings,
            )
            at_b.session_state["collection_id"] = col_b.collection_id

            model_a = FakeModel('{"answer":"10 June","citations":["S1"]}')
            with patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=model_a):
                at_a.text_input[0].set_value("deadline").run()
            self.assertFalse(at_a.exception)
            self.assertEqual(at_a.expander[0].label, "a.pdf, page 1")
            self.assertNotIn("Beta deadline", model_a.prompt)

            model_b = FakeModel('{"answer":"20 July","citations":["S1"]}')
            with patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=model_b):
                at_b.text_input[0].set_value("deadline").run()
            self.assertFalse(at_b.exception)
            self.assertEqual(at_b.expander[0].label, "b.pdf, page 1")
            self.assertNotIn("Alpha deadline", model_b.prompt)

            # Clear documents in session A via the sidebar button.
            clear_btn = next(b for b in at_a.button if b.label == "Clear Documents")
            clear_btn.click().run()
            self.assertFalse(at_a.exception)
            self.assertFalse(shared_store.has_collection(sid_a))
            self.assertTrue(shared_store.has_collection(sid_b))

            # Session A can no longer query, while session B still works.
            at_a.text_input[0].set_value("deadline").run()
            self.assertTrue(
                any("Upload and process PDFs first" in info.value for info in at_a.info)
            )


    def test_streamlit_expired_index_and_legacy_session_key_are_inaccessible(self):
        from streamlit.testing.v1 import AppTest

        shared_store = SessionIndexStore(ttl_seconds=60.0, clock=self.clock)
        app_path = str(Path(app.__file__).resolve())
        model = FakeModel('{"answer":"Should not run","citations":["S1"]}')

        with patch("session_store.get_default_store", return_value=shared_store):
            at = AppTest.from_file(app_path).run()
            sid = at.session_state["session_id"]
            col = app.index_documents_for_session(
                sid,
                [NamedPDF("expiring.pdf", ["Alpha deadline 10 June"])],
                store=shared_store,
                embeddings=self.embeddings,
            )
            at.session_state["collection_id"] = col.collection_id
            # Even if a legacy pdf_index key is present in session_state, it must be ignored.
            at.session_state["pdf_index"] = col.vector_store

            self.clock.advance(61.0)
            with patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=model):
                at.text_input[0].set_value("deadline").run()

        self.assertFalse(at.exception)
        self.assertIsNone(model.prompt)
        self.assertNotIn("collection_id", at.session_state)
        self.assertTrue(
            any("Upload and process PDFs first" in info.value for info in at.info)
        )


if __name__ == "__main__":
    unittest.main()
