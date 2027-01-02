# AI Personal Information Redaction Assistant

Detects and redacts sensitive personal information locally before you share text or documents.

> [!NOTE]
> Automatic redaction may miss some sensitive information depending on phrasing and formatting. Always review detected items before exporting.

## Features

- **100% Local Processing**: Unredacted text is never sent to external AI services, and sensitive values are not written to application logs.
- **Supported Information Types**:
  - Person names (`[PERSON]`) via local spaCy NER (`en_core_web_sm` when installed) with a local contextual fallback
  - Email addresses (`[EMAIL]`)
  - Phone numbers (`[PHONE]`)
  - IPv4 and IPv6 addresses (`[IP_ADDRESS]`)
  - Common identification numbers (`[ID_NUMBER]`, including SSN, PAN, Aadhaar, and labeled IDs)
- **Interactive Review**: Highlight detected spans, toggle categories, enable/disable individual detections, customize replacement labels, and download `redacted.txt`.

## Setup

```bash
cd agents/pii-redaction-assistant
python -m venv .venv
source .venv/bin/activate  # PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
# Optional: download the local spaCy English NER model
python -m spacy download en_core_web_sm
```

## Run

```bash
streamlit run app.py
```

## Example

Input:
```text
Contact Rahul at rahul@example.com for project updates.
```

Output:
```text
Contact [PERSON] at [EMAIL] for project updates.
```

## Offline Tests

```bash
python ../../scripts/run_agent_tests.py
```
