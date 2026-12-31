# Study Flashcards

Turn short pasted study notes into a structured list of question/answer flashcards.

Unlike a general PDF chat or document summarizer, this agent focuses strictly on active-recall study cards: you paste a short passage, choose how many cards you want (1–10), and receive validated `question`/`answer` pairs in readable text, JSON, or CSV format.

## Supported Python version & dependencies

- **Python:** 3.11+
- **Dependencies:** Standard library only (no third-party runtime or test packages are required).
- **Entrypoint:** `app.py`

## Setup

From this agent's directory (`agents/study-flashcards`):

```bash
python -m venv .venv
```

Activate the virtual environment:

- **Linux / macOS:** `source .venv/bin/activate`
- **Windows (PowerShell):** `.venv\Scripts\Activate.ps1`

Install `requirements.txt` (kept intentionally empty/comment-only for standard-library isolation):

```bash
python -m pip install -r requirements.txt
```

## Configuration

Copy `.env.example` as a reference for placeholder values. This agent reads configuration directly from environment variables (it does **not** automatically load `.env` files, and it never commits or logs real secrets).

| Variable | Default | Description |
| --- | --- | --- |
| `FLASHCARD_PROVIDER` | `mock` | `mock` (offline deterministic, free) or `openai` (OpenAI-compatible Chat Completions API). |
| `OPENAI_API_KEY` | *(required for `openai`)* | API key for your OpenAI-compatible provider. Never commit real keys. |
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` | Base `http://` or `https://` URL for the provider (no embedded credentials). |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model name sent to the provider. |
| `OPENAI_TIMEOUT_SECONDS` | `30` | Request timeout in seconds (must be greater than zero). |

### External service costs

- **`mock` mode (default):** Completely offline and free; no network calls or API keys required.
- **`openai` mode:** Calls the configured Chat Completions endpoint using your own API key and may incur provider charges.

## Run commands

Run from `agents/study-flashcards`:

```bash
# Offline deterministic mode with inline notes (text output)
python app.py --notes "HTTP caching: Stores reusable copies of responses." --count 2 --mode mock

# Read from the bundled synthetic example file (JSON output)
python app.py --notes-file examples/sample_notes.txt --count 3 --mode mock --format json

# Read from the bundled synthetic example file (CSV output)
python app.py --notes-file examples/sample_notes.txt --count 3 --mode mock --format csv

# Read from piped stdin (bash / zsh)
cat examples/sample_notes.txt | python app.py --count 4 --mode mock

# Interactive mode (prompts to paste notes; press Enter on a blank line to finish)
python app.py --count 3
```

On Windows PowerShell, pipe stdin with `Get-Content`:

```powershell
Get-Content examples/sample_notes.txt | python app.py --count 4 --mode mock
```

To use a live OpenAI-compatible provider, set the variables in your shell and pass `--mode openai`:

```powershell
# PowerShell example (placeholder values)
$env:OPENAI_API_KEY = "your-api-key-here"
$env:OPENAI_MODEL = "gpt-4o-mini"
python app.py --notes-file examples/sample_notes.txt --count 3 --mode openai
```

```bash
# bash / zsh example (placeholder values)
export OPENAI_API_KEY="your-api-key-here"
export OPENAI_MODEL="gpt-4o-mini"
python app.py --notes-file examples/sample_notes.txt --count 3 --mode openai
```

## Synthetic example

Input (`examples/sample_notes.txt`):

```text
HTTP caching: Stores reusable copies of responses to reduce latency and server load.
DNS is the system that translates human-readable domain names into IP addresses.
TCP uses a three-way handshake (SYN, SYN-ACK, ACK) to establish a reliable connection.
Binary search reduces the search interval by half on each step and requires a sorted list.
```

Command:

```bash
python app.py --notes-file examples/sample_notes.txt --count 3 --mode mock --format text
```

Output:

```text
Card 1
Q: What is HTTP caching?
A: Stores reusable copies of responses to reduce latency and server load.

Card 2
Q: What is DNS?
A: DNS is the system that translates human-readable domain names into IP addresses.

Card 3
Q: According to your notes, what is the key point about "TCP uses a three-way handshake..."?
A: TCP uses a three-way handshake (SYN, SYN-ACK, ACK) to establish a reliable connection.
```

Structured JSON output is saved in `examples/sample_output.json`.

## Offline tests & repository validation

Run offline unit tests from `agents/study-flashcards`:

```bash
python ../../scripts/run_agent_tests.py
```

Or run `unittest` directly:

```bash
python -m unittest discover -s tests -v
```

Run the repository checker from the repository root:

```bash
python scripts/agents.py check study-flashcards
```

All automated tests run completely offline without API keys or live network requests.
