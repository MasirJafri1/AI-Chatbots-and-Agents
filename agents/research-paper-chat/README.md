# Research paper chat

arXiv search using Agno and Groq.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/research-paper-chat
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GROQ_API_KEY`.

```bash
streamlit run app.py
```

Enter a research query.

## Validation

From the repository root: `python scripts/agents.py check research-paper-chat`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
