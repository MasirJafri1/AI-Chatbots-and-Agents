# Resume ATS analyzer

Resume and job-description analysis.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/resume-ats
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GOOGLE_API_KEY`.

```bash
streamlit run app.py
```

Install Poppler on your operating system before starting. Use a fictional resume and job description.

## Validation

From the repository root: `python scripts/agents.py check resume-ats`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
