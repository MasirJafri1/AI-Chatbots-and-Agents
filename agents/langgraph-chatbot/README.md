# LangGraph chatbot

Stateful conversations with SQLite checkpoints.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/langgraph-chatbot
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GROQ_API_KEY`.

```bash
streamlit run streamlit_frontend.py
```

Use a test conversation. SQLite checkpoint files are local state; do not commit new ones.

## Validation

From the repository root: `python scripts/agents.py check langgraph-chatbot`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
