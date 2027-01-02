# News reporter

CrewAI researcher and writer workflow.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/news-reporter
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GOOGLE_API_KEY`, `SERPER_API_KEY`.

```bash
python crew.py --topic "Latest developments in renewable energy"
python crew.py --help
```

`--topic` is required and cannot be empty. Configure the Gemini credential as required by your CrewAI version, and inspect the generated article.

## Validation

From the repository root: `python scripts/agents.py check news-reporter`. Offline tests, from this directory: `python ../../scripts/run_agent_tests.py`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.