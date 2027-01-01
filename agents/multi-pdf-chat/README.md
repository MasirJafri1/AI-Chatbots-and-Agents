# MultiPDF chat

Document Q&A with LangChain and FAISS.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/multi-pdf-chat
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GOOGLE_API_KEY`.

```bash
streamlit run app.py
```

Upload non-sensitive sample PDFs.

## Validation

From the repository root: `python scripts/agents.py check multi-pdf-chat`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.

### Session-isolated indexes and source citations

Upload and process PDFs before asking questions. Each browser session receives a unique `session_id`, and each processed document set is stored in an in-memory `SessionIndexStore` under its own `collection_id`:

- Queries only access the active collection belonging to the current session and are blocked until PDFs have been processed.
- Re-uploading or clicking **Submit and Process** replaces and removes that session's previous index without affecting other sessions.
- Clicking **Clear Documents** removes the current session's active index and resets the uploader.
- Idle session indexes expire automatically after 30 minutes (with bounded LRU eviction) to avoid retaining stale collections in memory.
- Legacy `faiss_index` folders on disk are never read or deserialized; reprocess your original PDFs to rebuild the index safely.

Answers cite the retrieved PDF filename and 1-based page number; expand a source to see its supporting text. Scanned pages without extractable text are not indexed.

Run the offline tests (synthetic PDFs, deterministic FAISS embeddings, mocked model):

```bash
python ../../scripts/run_agent_tests.py
```

Live Gemini and embedding-model access require the user's own configuration and are not part of the offline tests.
