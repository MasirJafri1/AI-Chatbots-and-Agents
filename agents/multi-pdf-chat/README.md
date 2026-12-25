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
