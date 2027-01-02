# Offline Voice Command & Intent Recognition Agent

Privacy-first voice command parser and simulated local tool router that runs offline using Python, Pydantic v2, an optional local Vosk model, and a deterministic text/synthetic-WAV fallback.

## Supported Intents

| Intent | Trigger Example | Extracted Fields |
| --- | --- | --- |
| `create_reminder` | `"Remind me to submit my assignment tomorrow at 5 PM."` | `title`, `date` (ISO), `time` (24h) |
| `create_calendar_event` | `"Schedule team sync on 2027-01-15 at 10:30 AM."` | `title`, `date` (ISO), `time`, `duration_minutes` |
| `create_note` | `"Create a note about project kickoff agenda."` | `title`, `content` |
| `add_list_item` | `"Add oat milk to grocery list."` | `list_name`, `item` |
| `search_notes` | `"Search notes for kickoff."` | `query` |
| `unsupported` | `"Send an email to Alice."` | `reason` (safely rejected) |

## Setup & Installation

```bash
cd agents/voice-command-assistant
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Optional Local Vosk Speech Model (Real Microphone / Speech WAVs)

No paid cloud keys are required. To transcribe live recorded 16kHz mono PCM `.wav` audio offline with [Vosk](https://alphacephei.com/vosk/models):

```bash
python -m pip install vosk
# Download and unpack a small model (approx. 40 MB RAM/disk) such as vosk-model-small-en-us-0.15
export VOSK_MODEL_PATH=./models/vosk-model-small-en-us-0.15
```

- **Minimum hardware:** Any CPU with ~200 MB free RAM for `vosk-model-small-en-us-0.15` (under 50 MB disk).

## Usage

### Generate synthetic sample WAV fixtures & run CLI

```bash
python app.py --generate-samples ./samples
python app.py --audio ./samples/reminder.wav --reference-date 2027-01-01 --json
```

### Direct text-input fallback

```bash
python app.py --text "Remind me to submit my assignment tomorrow at 5 PM." --reference-date 2027-01-01
python app.py --text "Remind me to call Priya."
python app.py --text "Send a real email right now."
```

## Offline Tests

```bash
python -m unittest discover -s tests -p "test_*.py" -v
```
