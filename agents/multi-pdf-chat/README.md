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

### Source citations

Upload and process PDFs before asking questions. Answers cite the retrieved PDF filename and 1-based page number; expand a source to see its supporting text. Each upload gets an in-memory session index with page metadata. Legacy `faiss_index` folders are not read or removed; reprocess your original PDFs to rebuild the index safely. Scanned pages without extractable text are not indexed.

Run the offline tests (synthetic PDFs, deterministic FAISS embeddings, mocked model):

```bash
python ../../scripts/run_agent_tests.py
```

Live Gemini and embedding-model access require the user's own configuration and are not part of the offline tests.
