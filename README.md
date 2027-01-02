# 🤖 AI Chatbots and Agents Repository

A comprehensive collection of production-ready AI agents and chatbots built with cutting-edge LLM technologies including Google Gemini, Groq, LangChain, CrewAI, LangGraph, and Embedchain.

[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/downloads/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.0+-red.svg)](https://streamlit.io/)
[![LangChain](https://img.shields.io/badge/LangChain-Latest-green.svg)](https://www.langchain.com/)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📋 Table of Contents

- [Overview](#overview)
- [Agents & Chatbots Directory](#agents--chatbots-directory)
- [Related Projects](#related-projects)
- [Getting Started](#getting-started)
- [Installation](#installation)
- [Configuration](#configuration)
- [Usage Examples](#usage-examples)
- [Project Structure](#project-structure)
- [Contributing](#contributing)
- [Author & Project Maintainer](#author--project-maintainer)
- [License](#license)

---

<details open>
<summary><h2>Overview</h2></summary>

This repository showcases various AI agents and chatbots designed to solve real-world problems across different domains including content generation, document analysis, data extraction, conversational AI, code repository exploration, and academic research. Each project is self-contained with its own dependencies and can be run independently. Existing demos use different providers and frameworks; compatibility with every current model and dependency version is not guaranteed.

### Key Features
- 🚀 Production-ready implementations
- 🎨 User-friendly Streamlit interfaces
- 🔧 Modular and extensible architecture
- 📚 Multiple LLM providers (Gemini, Groq)
- 💾 Persistent storage and state management
- 🌐 Multi-modal capabilities (text, images, PDFs)
- 🔍 RAG-based document and code retrieval
- 📖 Academic research paper integration

</details>

---

<details open>
<summary><h2>Agents & Chatbots Directory</h2></summary>

| Agent/Chatbot Name | Use Case | Description | Technologies | Folder Link |
|-------------------|----------|-------------|--------------|-------------|
| **Chat with GitHub Agent** | Code Repository Q&A | RAG-based agent that enables conversational interaction with GitHub repositories. Uses embeddings to understand repository structure, code, documentation, and issues. Allows developers to query codebases, understand architecture, find specific implementations, and get context-aware answers about any public GitHub repository. | Embedchain, Groq (GPT-OSS-120B), HuggingFace Embeddings, Chroma VectorDB, Streamlit | [`agents/github-chat/`](./agents/github-chat/) |
| **Chat with Research Paper** | Academic Research Assistant | AI-powered research assistant that searches and retrieves information from arXiv research papers. Enables researchers and students to query academic literature, get paper summaries, understand complex concepts, and explore research topics through natural language queries. Automatically fetches relevant papers from arXiv database. | Agno, Groq (GPT-OSS-120B), ArxivTools, Streamlit | [`agents/research-paper-chat/`](./agents/research-paper-chat/) |
| **Data Analysis Agent** | Data Science & Analytics | AI-powered data analysis agent that performs comprehensive exploratory data analysis on CSV files. Automatically generates multiple visualizations including correlation heatmaps, pairplots, violin plots, histograms, box plots, and count plots. Uses Gemini 2.0 Flash vision model to analyze visualizations and provide intelligent insights. Features streaming responses, robust error handling with retry logic, and automatic encoding detection. | Chainlit, Gemini 2.0 Flash, Pandas, Matplotlib, Seaborn | [`agents/data-analysis/`](./agents/data-analysis/) |
| **News Reporter AI Agent** | Automated Content Generation | Multi-agent system with researcher and writer agents that collaborate to generate comprehensive tech news articles. Uses web search for current information and produces markdown formatted reports. | CrewAI, Gemini 2.0 Flash, SERP API | [`agents/news-reporter/`](./agents/news-reporter/) |
| **Resume ATS Analyzer** | Recruitment & HR Tech | AI-powered Applicant Tracking System that analyzes resumes against job descriptions, provides match percentages, identifies missing keywords, and offers professional evaluation. Processes PDFs as images using vision-capable LLMs. | Gemini 2.0 Flash (Vision), Streamlit, pdf2image | [`agents/resume-ats/`](./agents/resume-ats/) |
| **Text to SQL LLM App** | Database Query Interface | Natural language to SQL converter that allows non-technical users to query databases using plain English. Demonstrates prompt engineering for code generation with strict output formatting. | Gemini 2.0 Flash, SQLite, Streamlit | [`agents/text-to-sql/`](./agents/text-to-sql/) |
| **MultiPDF Chat Bot** | Document Q&A & Research | RAG-based chatbot that enables conversational interaction with multiple PDF documents. Uses vector embeddings for semantic search and retrieves relevant context for accurate answers. | LangChain, Gemini 2.0 Flash, FAISS, HuggingFace Embeddings | [`agents/multi-pdf-chat/`](./agents/multi-pdf-chat/) |
| **Multilanguage Invoice Extractor** | Document Processing & Automation | Vision-based AI that extracts information from invoices in any language. Supports multilingual text recognition and structured data extraction without requiring OCR. | Gemini 2.0 Flash (Vision), Streamlit, PIL | [`agents/invoice-extractor/`](./agents/invoice-extractor/) |
| **YT & Web Summarizer** | Content Curation & Analysis | Universal content summarization tool that generates concise summaries from YouTube videos (via transcripts) and web articles. Configurable summary length with consistent formatting. | LangChain, Groq (Llama-3.3-70b), YouTube Transcript API, Streamlit | [`agents/web-video-summarizer/`](./agents/web-video-summarizer/) |
| **LangGraph Chatbot** | Conversational AI & Customer Support | Stateful chatbot with persistent conversation memory, multi-thread management, and SQLite-based checkpointing. Supports conversation history, thread switching, and streaming responses. | LangGraph, Groq (Llama-3.3-70b), SQLite, Streamlit | [`agents/langgraph-chatbot/`](./agents/langgraph-chatbot/) |
| **Resume Reviewer Agent** | Resume Analysis & Career Development | Production-grade resume review API that provides professional three-paragraph feedback on resumes. Features async job processing with Redis Queue, MongoDB persistence, Docker containerization, and vision-based PDF analysis using Gemini 2.5 Flash through OpenRouter. Analyzes resume strengths, weaknesses, and provides actionable recommendations for improvement. | FastAPI, OpenRouter (Gemini 2.5 Flash), MongoDB, Redis Queue, Docker, pdf2image | [`agents/resume-reviewer/`](./agents/resume-reviewer/) |

</details>

---

<details open>
<summary><h2>Related Projects</h2></summary>

### 🔗 Customer Support Agent (Separate Repository)

A production-grade, enterprise-level AI-powered customer support automation system with advanced multi-agent workflow orchestration.

**Repository:** [Customer-Support-Agent](https://github.com/MasirJafri1/Customer-Support-Agent)

#### Key Features:
- **Multi-Agent Workflow** - 8-stage intelligent pipeline (Validation → Categorization → Sentiment Analysis → Priority Assignment → Response Generation → Action Suggestions → Re-evaluation → Escalation)
- **Dual Frontend Architecture** - Separate React portals for customers and employees
- **RESTful API Backend** - FastAPI with complete CRUD operations
- **Real-time Analytics Dashboard** - Comprehensive metrics, trends, and complaint tracking
- **Automated Email Responses** - Context-aware, policy-compliant responses with human escalation
- **Persistent Storage** - SQLite database with SQLAlchemy ORM

#### Technology Stack:
- **Backend:** Python, FastAPI, LangChain, LangGraph, Groq, SQLAlchemy, SQLite, Pydantic
- **Frontend:** React, Axios
- **AI/ML:** Multi-agent system with 8 specialized agents for different tasks

#### Why Separate Repository?
This project is a complete, production-ready customer support solution with complex architecture including multiple frontends, backend APIs, database management, and email integration. It's structured as an enterprise application rather than a standalone agent/chatbot demo.

**[View Customer Support Agent →](https://github.com/MasirJafri1/Customer-Support-Agent)**

</details>

---

<details open>
<summary><h2>Getting Started</h2></summary>

### Prerequisites
- Python 3.11 (recommended baseline; see the individual agent's README for compatibility)
- pip (Python package installer)
- Git

### Required API Keys
Obtain only the API keys required by the agent you choose. See its local README and `.env.example` for the exact configuration.

1. **Google AI Studio** (for Gemini)
   - Visit: https://makersuite.google.com/app/apikey
   - Create API key and save as `GOOGLE_API_KEY`

2. **Groq** (for Llama models and GPT-OSS)
   - Visit: https://console.groq.com/
   - Create API key and save as `GROQ_API_KEY`

3. **GitHub Token** (for GitHub Agent only)
   - Visit: https://github.com/settings/tokens
   - Generate a token with the minimum permissions needed for the repositories you want to access
   - Save as `GITHUB_TOKEN`

4. **HuggingFace** (for embeddings - GitHub Agent only)
   - Visit: https://huggingface.co/settings/tokens
   - Create API token and save as `HUGGINGFACE_API_KEY`

5. **SERPER** (for web search - News Agent only)
   - Visit: https://serper.dev/
   - Create API key and save as `SERPER_API_KEY`

</details>

---

<details open>
<summary><h2>Installation</h2></summary>

### Clone the Repository
```bash
git clone https://github.com/MasirJafri1/AI-Chatbots-and-Agents.git
cd AI-Chatbots-and-Agents
```

### Working with Only One Agent (Optional)

You can use sparse checkout to keep just the selected agent in your working tree:

```bash
git clone --filter=blob:none --sparse https://github.com/MasirJafri1/AI-Chatbots-and-Agents.git
cd AI-Chatbots-and-Agents
git sparse-checkout set agents/github-chat
```

Contributors can also include `scripts`, `templates`, and `.github` in their sparse checkout. You do not need to install the other agents' dependencies.

### Install Dependencies for a Specific Agent

Each agent/chatbot has its own `requirements.txt` file. Navigate to the desired folder and install dependencies:

```bash
# Example: Installing dependencies for GitHub Agent
cd agents/github-chat
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Each agent also includes an `agent.json` manifest, a setup README and an `.env.example`; new agents include offline tests.

### System Dependencies

For **Resume ATS Analyzer** (pdf2image), install Poppler:

**Ubuntu/Debian:**
```bash
sudo apt-get install poppler-utils
```

**macOS:**
```bash
brew install poppler
```

**Windows:**
Download and install from: https://github.com/oschwartz10612/poppler-windows/releases/tag/v25.11.0-0

</details>

---

<details open>
<summary><h2>Configuration</h2></summary>

### Environment Variables Setup

Copy the chosen agent's `.env.example` to `.env` and supply only its required API keys:

```bash
# Example .env file for GitHub Agent
GITHUB_TOKEN=your_github_token_here
GROQ_API_KEY=your_groq_api_key_here
HUGGINGFACE_API_KEY=your_huggingface_api_key_here
```

⚠️ **Security Note:** Never commit your `.env` file to version control. The root `.gitignore` excludes local environment files and virtual environments.

</details>

---

<details open>
<summary><h2>Usage Examples</h2></summary>

Each agent can be run independently. Activate its virtual environment, install its requirements, and configure its keys first. Here are examples (run each from the repository root):

#### 1. Chat with GitHub Agent
```bash
cd agents/github-chat
streamlit run app.py
# Enter repository in format: owner/repo (e.g., MasirJafri1/AI-Chatbots-and-Agents)
```

#### 2. Chat with Research Paper
```bash
cd agents/research-paper-chat
streamlit run app.py
# Enter research topic or specific paper query
```

#### 3. Data Analysis Agent
```bash
cd agents/data-analysis
chainlit run app.py
```

#### 4. MultiPDF Chat Bot
```bash
cd agents/multi-pdf-chat
streamlit run app.py
```

#### 5. Resume ATS Analyzer
```bash
cd agents/resume-ats
streamlit run app.py
```

#### 6. Text to SQL App
```bash
cd agents/text-to-sql
streamlit run app.py
```

#### 7. News Reporter Agent (CrewAI)
```bash
cd agents/news-reporter
python crew.py  # Modify the topic in crew.py before running
```

#### 8. LangGraph Chatbot
```bash
cd agents/langgraph-chatbot
streamlit run streamlit_frontend.py
```

#### 9. YT & Web Summarizer
```bash
cd agents/web-video-summarizer
streamlit run app.py
```

#### 10. Invoice Extractor
```bash
cd agents/invoice-extractor
streamlit run app.py
```

#### 11. Resume Reviewer Agent
```bash
cd agents/resume-reviewer
# Using Docker Compose (recommended)
docker compose -f docker-compose.prod.yaml up
# API will be available at http://localhost:8000
# Upload resume via POST /upload endpoint
```

</details>

---

<details open>
<summary><h2>Project Structure</h2></summary>

```
AI-Chatbots-and-Agents/
├── agents/
│   ├── github-chat/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── research-paper-chat/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── data-analysis/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── multi-pdf-chat/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── web-video-summarizer/
│   │   ├── app.py
│   │   └── requirements.txt
│   ├── langgraph-chatbot/
│   │   ├── streamlit_frontend.py
│   │   ├── langgraph_backend/
│   │   │   ├── __init__.py
│   │   │   └── chatbot.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── invoice-extractor/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── news-reporter/
│   │   ├── agents.py
│   │   ├── tasks.py
│   │   ├── tools.py
│   │   ├── crew.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── resume-ats/
│   │   ├── app.py
│   │   ├── requirements.txt
│   │   └── .gitignore
│   ├── text-to-sql/
│   │   ├── app.py
│   │   ├── sql.py
│   │   ├── student.db
│   │   ├── requirements.txt
│   │   └── .gitignore
│   └── resume-reviewer/
│       ├── app/
│       │   ├── main.py
│       │   ├── server.py
│       │   ├── db/
│       │   ├── queue/
│       │   └── utils/
│       ├── Dockerfile
│       ├── docker-compose.prod.yaml
│       ├── requirements.txt
│       └── .gitignore
├── templates/agent/
├── scripts/agents.py
├── docs/
├── .github/
├── CONTRIBUTING.md
├── CODE_OF_CONDUCT.md
├── SECURITY.md
├── AGENTS.md
├── LICENSE
└── README.md
```

</details>

---

<details open>
<summary><h2>Contributing</h2></summary>

Contributions are welcome! Here's how you can contribute:

1. **Fork the repository**
2. **Create a feature branch**
   ```bash
   git checkout -b feature/AmazingAgent
   ```
3. **Commit your changes**
   ```bash
   git commit -m 'Add some AmazingAgent'
   ```
4. **Push to the branch**
   ```bash
   git push origin feature/AmazingAgent
   ```
5. **Open a Pull Request**

### Adding a New Agent

When adding a new agent, first check existing issues and propose your idea to the maintainer. Then generate the standard project structure from the repository root:

```bash
python scripts/agents.py new my-agent --name "My Agent" --description "What it does"
python scripts/agents.py check my-agent
```

1. Implement your agent inside `agents/my-agent/`.
2. Include only its own dependencies in `requirements.txt`, placeholder credentials in `.env.example`, and its local setup instructions in `README.md`.
3. Add meaningful offline unit tests under `tests/` and verify your agent.
4. Submit a focused pull request linked to the relevant issue. GitHub Actions validates changed agents; maintainer review is required before merging.

New agents are discovered automatically using `python scripts/agents.py list`; editing the root table is not required. The table above describes the original collection; see [all agents](./agents/) for the growing directory.

Read the complete [Contribution Guidelines](CONTRIBUTING.md), [Code of Conduct](CODE_OF_CONDUCT.md), [Security Policy](SECURITY.md), and [Architecture Guide](docs/architecture.md) before contributing.

</details>

---

## Author & Project Maintainer

**Masir Jafri**

[![GitHub](https://img.shields.io/badge/GitHub-MasirJafri1-181717?logo=github)](https://github.com/MasirJafri1)
[![LinkedIn](https://img.shields.io/badge/LinkedIn-masirjafri-0A66C2?logo=linkedin)](https://www.linkedin.com/in/masirjafri)
[![Email](https://img.shields.io/badge/Email-masirjafri1%40gmail.com-EA4335?logo=gmail)](mailto:masirjafri1@gmail.com)

- GitHub: [@MasirJafri1](https://github.com/MasirJafri1)
- LinkedIn: [Masir Jafri](https://www.linkedin.com/in/masirjafri)
- Email: [masirjafri1@gmail.com](mailto:masirjafri1@gmail.com)
- Hashnode: [@MasirJafri](https://masirjafri.hashnode.dev)

---

<details open>
<summary><h2>Acknowledgments</h2></summary>

- Google AI for Gemini API
- Groq for fast LLM inference
- LangChain community for excellent documentation
- CrewAI for multi-agent framework
- Embedchain for RAG framework
- Agno for research paper integration
- arXiv for open academic research
- Streamlit for amazing UI framework
- Open source community for various libraries and tools

</details>

---

## Repository Stats

- **Original Collection**: 11 agents + 1 linked project
- **Agent Directory**: [Browse all agents](./agents/)
- **Created**: October 2025
- **Language**: Python
- **Stars**: [![GitHub stars](https://img.shields.io/github/stars/MasirJafri1/AI-Chatbots-and-Agents)](https://github.com/MasirJafri1/AI-Chatbots-and-Agents/stargazers)

---

## Quick Links

- [Report Bug](https://github.com/MasirJafri1/AI-Chatbots-and-Agents/issues)
- [Request Feature](https://github.com/MasirJafri1/AI-Chatbots-and-Agents/issues)
- [GitHub Profile](https://github.com/MasirJafri1)
- [Customer Support Agent Repository](https://github.com/MasirJafri1/Customer-Support-Agent)

---

## License

This repository is licensed under the [MIT License](LICENSE). Each third-party dependency remains subject to its own license.

---

## Star History

If you find this repository helpful, please consider giving it a star! ⭐

---

**Made By MasirJafri**


### Check an Agent Environment

Run the dependency-free diagnostic command from the repository root before starting an agent:

```bash
python scripts/agents.py doctor github-chat
```

The command reports the Python version, agent manifest and setup files, whether an agent virtual environment (`.venv` or `venv`) exists, and whether variables listed in the agent's `.env.example` are configured. Variable presence is checked in the current process environment and the agent's local `.env` file; secret values are never displayed. Missing items include suggested next steps. The command does not install packages, start services, or run models.
