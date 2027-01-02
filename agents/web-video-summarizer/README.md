# Web and video summarizer

Summarize webpages and video transcripts.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/web-video-summarizer
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

No environment file is needed for this agent.

```bash
streamlit run app.py
```

Enter a Groq key in the app's password field and a supported public URL. No .env is required by the current implementation.

Website URLs are loaded through `secure_fetch.py`: only public http and https addresses are fetched, percent encoded hostnames are rejected, each connection is pinned to a validated address so DNS rebinding cannot swap in a private target after validation, TLS certificates are verified against the original hostname, redirects are revalidated with their bodies closed before the next hop, and downloads are time and size capped with textual content types only. Private, loopback and link local destinations are rejected.

## Validation

From the repository root: `python scripts/agents.py check web-video-summarizer`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
