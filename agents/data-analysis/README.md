# Data analysis agent

CSV exploration with Chainlit and Gemini.

## Run locally

Python 3.11 is the repository development baseline (legacy dependency compatibility has not been fully verified).

```bash
cd agents/data-analysis
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env` and supply your own keys: `GOOGLE_API_KEY`.

```bash
chainlit run app.py
```

The agent prompts you to upload a CSV file in the Chainlit chat.

## Sample datasets

The `examples/` directory contains small, fully synthetic CSV files that can be used to try the agent without preparing a dataset:

| File | Records | Description |
| --- | ---: | --- |
| `examples/sales.csv` | 50 | Sales transactions with dates, regions, sales channels, product categories, quantities, prices, discounts, revenue, estimated costs, and profit. Useful for comparing sales across products, regions, and channels. |
| `examples/students.csv` | 40 | Synthetic student performance records with course, weekly study hours, attendance, completed assignments, quiz averages, exam scores, and grade bands. Useful for exploring relationships between study habits and performance. Student IDs are fictional identifiers; no real student information is included. |
| `examples/missing-values.csv` | 24 | Small operational dataset with deliberately blank values in categorical and numeric columns. Useful for checking how the agent reports missing data and how Pandas represents empty cells as `NaN`. |

### Upload and test a sample

1. Start the agent from `agents/data-analysis` with `chainlit run app.py` as shown above.
2. Open the Chainlit chat in your browser and choose the CSV upload control when the agent asks for a file.
3. Select one of the sample files from `agents/data-analysis/examples/` (for example, `sales.csv`).
4. Send the file and review the dataset summary, generated visualizations, and AI analysis. Repeat with `students.csv` to explore performance data or `missing-values.csv` to see the missing-value summary.

All sample records are artificially generated for demonstration and testing. They do not contain real personal information or downloaded private data.

## Validation

From the repository root: `python scripts/agents.py check data-analysis`. Existing app behavior and external provider availability need manual verification; use synthetic inputs and never commit secrets.
