# Flowchart Generator

Turn a written process into Mermaid flowchart source you can edit, download and render.

**Input:** a plain-language process description, for example

> A user enters login credentials. If the credentials are valid, redirect to the dashboard. Otherwise, display an error.

**Output:** valid `flowchart TD` source, with one node per step, `Yes`/`No` branches for decisions, and a back edge for loops.

## How it works

`flowchart.py` is the whole generator and it uses only the standard library:

- `split_clauses` splits the description into sentences and clauses.
- `classify` marks each clause as an action, a decision (`if`, `when`, `unless`, `whether`, `in case`) or a loop (`while`, `until`, `repeat`, `for each`, `as long as`).
- An `otherwise` / `else` / `on error` sentence is folded into the decision before it instead of becoming a step of its own.
- `render` lays out the nodes and edges, and `validate_mermaid` re-parses the result before anything is shown.

`generate_with_model` is the optional model path: it sends the description to a model client, then runs the same validator on the response. A response that is not valid diagram source raises `DiagramError` and never reaches the renderer.

Labels are stripped of `<`, `>`, quotes, backticks and backslashes, and the preview renders the diagram with Mermaid's `securityLevel: 'strict'`, so a description cannot inject markup or script.

## Requirements

- Python 3.11
- `requirements.txt`: Streamlit (UI only). The generator and the tests need nothing outside the standard library.

## Setup and run

```bash
cd agents/flowchart-generator
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

Open the page, paste a process description, press **Generate**. Edit the Mermaid source in the box if you want; the preview and the download update from the edited text. **Download flowchart.mmd** saves the source.

## Optional model path

The offline generator needs no credentials. To use a model instead, set:

| Variable | Meaning |
| --- | --- |
| `FLOWCHART_MODEL_URL` | An HTTP endpoint that accepts `{"prompt": "..."}` and returns `{"text": "..."}` |
| `FLOWCHART_MODEL_KEY` | Bearer token for that endpoint |

Then switch on "Use the configured model" in the app. Costs depend entirely on the provider you point it at; nothing here calls a paid service by default.

## Tests

From this directory:

```bash
python ../../scripts/run_agent_tests.py
```

16 offline tests, no network and no API key: sequential processes, decisions with an `otherwise` branch, loops with a back edge, unsafe characters in labels, an empty description, the validator rejecting a missing header, an undefined node, script markup and unknown syntax, a valid and an invalid model response, the prompt carrying the description, and export.

## Limits

The generator is rule-based, so it follows the cues in the text rather than understanding it. A description with no clear step markers produces a straight-line flowchart; if the result is wrong, edit the Mermaid source in the app, or point the model path at a stronger model.
