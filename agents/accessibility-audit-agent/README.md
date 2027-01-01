# AI Web Accessibility Audit Agent

Audits supplied HTML statically using BeautifulSoup (`html.parser`) to surface common accessibility issues deterministically, with optional AI-generated explanations and suggested fixes via any OpenAI-compatible chat completions endpoint.

> **Disclaimer:** This tool performs limited static HTML checks and does **not** certify WCAG conformance or legal accessibility compliance. Manual assistive-technology and keyboard testing is always required.

## Features

- **Input modes:** Paste HTML or upload `.html`/`.htm` files in Streamlit, or pass `--file`/`--stdin` via CLI.
- **Safety:** Parses HTML strictly as untrusted data (no JS execution, 2 MiB input cap).
- **Deterministic checks:**
  - Missing document language (`<html lang="...">`)
  - Missing or whitespace-only image `alt` text (`<img>`)
  - Missing form control labels (`<input>`, `<select>`, `<textarea>`)
  - Incorrect heading hierarchy (skipped levels, empty headings, multiple `<h1>`)
  - Empty buttons and links (`<button>`, `<input type="button|submit|reset">`, `<a>`)
  - Duplicate HTML element `id` attributes
  - Basic color contrast checks (inline `style` and simple `<style>` rules with hex/RGB/named colors against 4.5:1 normal / 3.0:1 large thresholds)
- **Strict separation:** Confirmed deterministic findings and advisory AI suggestions are stored and rendered in separate sections.
- **Downloadable reports:** Export Markdown (`.md`) or JSON (`.json`).
- **Transparent scope:** Every report explicitly lists unsupported checks (external CSS cascade, JS-rendered DOM, focus order/traps, screen-reader behavior, alt-text quality, gradients/images contrast, complex ARIA widgets).

## Setup

```bash
cd agents/accessibility-audit-agent
python -m venv .venv
source .venv/bin/activate  # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp .env.example .env       # Optional: only needed for AI suggestions
```

## Configuration (Optional)

| Variable | Description | Default |
| --- | --- | --- |
| `LLM_API_KEY` | API key for your OpenAI-compatible provider (e.g. Groq, OpenAI) | *(unset — AI skipped)* |
| `LLM_BASE_URL` | Base URL ending in `/v1` | `https://api.groq.com/openai/v1` |
| `LLM_MODEL` | Chat model identifier | `llama-3.3-70b-versatile` |

## Usage

### Streamlit UI

```bash
streamlit run app.py
```

### CLI

```bash
# Audit synthetic inaccessible example and print Markdown report
python app.py --file examples/inaccessible.html --format md

# Export JSON report
python app.py --file examples/inaccessible.html --format json --output report.json

# Include optional AI explanations/fixes (requires LLM_API_KEY)
python app.py --file examples/inaccessible.html --format md --with-ai
```

## Synthetic Examples

- `examples/accessible.html` — passes all supported deterministic checks (0 findings).
- `examples/inaccessible.html` — triggers every supported rule category for demo and testing.

## Testing

From the repository root:

```bash
python scripts/agents.py check accessibility-audit-agent
```

From `agents/accessibility-audit-agent/`:

```bash
python ../../scripts/run_agent_tests.py
```

All tests run completely offline using mocked LLM transport functions and synthetic HTML fixtures.
