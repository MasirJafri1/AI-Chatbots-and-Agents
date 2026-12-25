# Text to SQL

Natural-language SQLite demonstration.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/text-to-sql
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GOOGLE_API_KEY`.

```bash
streamlit run app.py
```

Use only the included disposable demo database. Model-generated SQL is not restricted to reads in the existing implementation; do not use a real database.

## Validation

From the repository root: `python scripts/agents.py check text-to-sql`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
