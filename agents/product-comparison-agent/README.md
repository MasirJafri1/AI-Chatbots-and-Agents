# Product Specification Comparison Agent

Compares two to five products using only the specifications you supply.

## How it works
- Input: `Field: value` lines (parsed offline), or free-form text with optional Groq extraction. An extracted value is kept only if a quoted phrase from your text contains it and names that field. This is a heuristic, so check the table.
- RAM/storage are normalized to GB (1 TB = 1000 GB) and weight to kg.
- A field is ranked only when every product has it in the same unit. Wh is never compared with mAh, and currencies are not converted.
- Processor and graphics are shown but not ranked (no benchmark data).
- Score: weighted ratio to the best value over comparable fields (price and weight: lower is better).
- Ambiguous numbers such as `€999,99` or `€1.299` are treated as unreadable.
- Export as Markdown or JSON.

## Setup (Python 3.11)
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```
No key is needed for `Field: value` input. For AI extraction, copy `.env.example` to `.env` and set `GROQ_API_KEY`; your text is then sent to Groq, subject to its limits and pricing.

## Example
Paste the synthetic files in `samples/`. With the `portability` priority, `ultralight` ranks highest; with `gaming`, `gamer` does.

## Tests
```bash
python -m unittest discover -s tests -v
```
