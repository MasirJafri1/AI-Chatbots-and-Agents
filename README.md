# AI Chatbots and Agents

A collection of independent AI agents and chatbots for learning, experimentation and practical use cases. Each project owns its dependencies, configuration and execution instructions. You do **not** need to install or run the other agents.

## Choose a project

Open the [agents directory](agents/) or list the available projects locally:

```bash
python scripts/agents.py list
```

- [GitHub repository chat](agents/github-chat/) — Repository Q&A using Embedchain and Groq
- [MultiPDF chat](agents/multi-pdf-chat/) — Document Q&A with LangChain and FAISS
- [Research paper chat](agents/research-paper-chat/) — arXiv search using Agno and Groq
- [Data analysis agent](agents/data-analysis/) — CSV exploration with Chainlit and Gemini
- [Web and video summarizer](agents/web-video-summarizer/) — Summarize webpages and video transcripts
- [LangGraph chatbot](agents/langgraph-chatbot/) — Stateful conversations with SQLite checkpoints
- [Multilingual invoice extractor](agents/invoice-extractor/) — Vision-based invoice extraction
- [News reporter](agents/news-reporter/) — CrewAI researcher and writer workflow
- [Resume ATS analyzer](agents/resume-ats/) — Resume and job-description analysis
- [Resume reviewer API](agents/resume-reviewer/) — FastAPI, MongoDB and Redis background resume reviews
- [Text to SQL](agents/text-to-sql/) — Natural-language SQLite demonstration

The list above describes the initial migrated collection; the directory and CLI discover all new agents automatically. Additions need no root README edit.

## Get started

Fork this repository if you plan to contribute. Clone your fork (or clone upstream just to experiment):

```bash
git clone https://github.com/MasirJafri1/AI-Chatbots-and-Agents.git
cd AI-Chatbots-and-Agents
cd agents/github-chat
python -m venv .venv
```

Activate the environment:
- macOS/Linux: `source .venv/bin/activate`
- Windows PowerShell: `.venv\Scripts\Activate.ps1`

```bash
python -m pip install -r requirements.txt
```

Copy `.env.example` to `.env`, supply your own credentials, and follow the agent's README. Do not commit secrets. Python 3.11 is the default development baseline; individual projects can document additional requirements. Existing demos have not all been tested against current provider APIs.

### Only download one agent

Git still tracks the repository, but sparse checkout restricts your working tree to selected paths:

```bash
git clone --filter=blob:none --sparse https://github.com/MasirJafri1/AI-Chatbots-and-Agents.git
cd AI-Chatbots-and-Agents
git sparse-checkout set agents/github-chat
```

For contributing in sparse mode, include tooling and the template:

```bash
git sparse-checkout set agents/github-chat scripts templates .github
```

## Contributing

Start with [CONTRIBUTING.md](CONTRIBUTING.md). To scaffold a new independent project:

```bash
python scripts/agents.py new my-agent --name "My Agent" --description "What it does"
python scripts/agents.py check my-agent
```

See [architecture](docs/architecture.md), [maintainer guide](docs/maintainers.md), [security policy](SECURITY.md) and [code of conduct](CODE_OF_CONDUCT.md).

## Related project

[Customer Support Agent](https://github.com/MasirJafri1/Customer-Support-Agent) is a separate multi-agent application.

Maintained by [Masir Jafri](https://github.com/MasirJafri1).
