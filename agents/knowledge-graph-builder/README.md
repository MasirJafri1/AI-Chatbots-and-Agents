# Knowledge Graph Builder

Turn a short passage into a directed graph and inspect the source of each relationship. For example, map the tools mentioned in project notes before adding them to a dependency inventory.

## Run locally

From the repository root, with Python 3.11 or newer, run

```sh
cd agents/knowledge-graph-builder
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`.

## Try the sample

Leave **Offline rules** selected and click **Build graph** with this text.

> Atlas was created by Nova Labs. Atlas uses Ember. Ember is a database written in Rust. Nova Labs supports Ember.

Expect five entities and five relationships. Select Ember on the map or in **Inspect entity** to review incoming and outgoing links, including “Atlas uses Ember”. Drag nodes to rearrange the view. **Download graph JSON** saves a NetworkX directed multigraph with `nodes` and `edges`. To reload it, use `nx.node_link_graph(data, edges="edges")` on the parsed JSON.

![Sample graph and the four relationships involving Ember](docs/demo.png)

## Extraction and privacy

- Offline rules require no credentials. They handle simple English patterns such as “A uses B”, “A depends on B” and “B was created by A”. Complex sentences, abbreviations and pronouns may be missed or misread.
- For free-form text, set `OPENAI_API_KEY` in the server environment before launch. Optionally set `OPENAI_MODEL` to a Chat Completions model supporting JSON mode (default `gpt-4o-mini`). The app reads environment variables directly. Selecting OpenAI and clicking **Build graph** sends the passage to OpenAI and may incur charges. Use non-sensitive input and keep keys out of version control.
- Input is limited to 12,000 characters. Responses can contain up to 60 entities and 120 relationships. The app merges names that differ only in case or spacing and retains the first quote per distinct directed triple. Each link needs a verbatim quote supporting the direction of the claim. For example, both “Nova created Atlas” and “Atlas was created by Nova” support the same edge from Nova to Atlas. The validator checks for common English negations in the surrounding text, even when the quote omits them. These conservative rules can skip valid links in complex sentences and cannot verify every claim. Review the quotes before using the graph. The export includes those quotes.

## Offline tests

From this agent directory, run `python ../../scripts/run_agent_tests.py`. The suite mocks API responses and failures and checks extraction, validation, deduplication and JSON round trips.
