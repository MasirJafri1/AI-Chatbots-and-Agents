# Contributing

Welcome! This repository is an independent-agent collection, including contributions from open-source programs such as ECWOC if accepted by the program. Follow applicable event rules; no points or acceptance are guaranteed.

## 1. Pick a task

Search existing issues and pull requests first. For a new agent, open a proposal explaining its use case, approach, dependencies, and why it differs from existing agents. Ask a maintainer to confirm scope before starting substantial work. For assigned event issues, follow event assignment rules; do not claim multiple issues unless permitted.

## 2. Prepare your workspace

Fork, clone your fork, create a branch from current main, and keep your fork up to date:

```bash
git remote add upstream https://github.com/MasirJafri1/AI-Chatbots-and-Agents.git
git fetch upstream
git switch -c feat/my-agent upstream/main
```

Python 3.11 is the default. Each agent gets its own virtual environment. No repository-wide requirements installation is needed.

## 3. Add an agent

```bash
python scripts/agents.py new my-agent --name "My Agent" --description "A useful agent"
cd agents/my-agent
python -m venv .venv
```

Activate using `source .venv/bin/activate` (Linux/macOS) or `.venv\Scripts\Activate.ps1` (PowerShell). Install `python -m pip install -r requirements.txt`. Replace the scaffold implementation and sample test; document your actual run command, model/service dependencies, configuration variables and example use. Set the `entrypoint` in agent.json to your real Python entrypoint. Keep filenames and slug lowercase where practical. Additional files/configuration are welcome inside your agent.

For an existing agent, edit its own directory; do not modify unrelated agents or their dependencies without a justified shared change.

## 4. Test

From the repository root:

```bash
python scripts/agents.py check my-agent
```

From the agent directory after activating its own environment:

```bash
python ../../scripts/run_agent_tests.py
```

Add meaningful offline tests for new logic. Mock LLMs, APIs and databases. Tests must not require private credentials, paid calls, or other agents. Test actual startup locally with your own keys when necessary; describe what you verified in the PR. Static checks are not proof that an LLM service works. New agents and changes to existing agent runtime code must include runnable offline tests. The unchanged sample test from the scaffold is not accepted. Include realistic synthetic input/output evidence and note any live-provider checks you could not perform. Never use real personal data in a demo.

## 5. Submit

Commit a focused change (e.g. `feat: add document classifier`), push your branch, and open a PR against main. Link the related issue (use `Closes #123` when applicable). Include test output, setup instructions, sample inputs, and screenshots when UI changes.

No secrets, virtual environments, model weights, personal data, caches, or generated application state. Use synthetic test data. Do not copy third-party code without compatible rights and attribution. Explain AI-generated work and personally verify it; bulk low-quality or duplicate submissions may be rejected. One issue/agent per PR unless agreed otherwise.

CodeRabbit reviews are suggestions, not approval. Maintainers make the final decision. Address feedback before requesting re-review.
