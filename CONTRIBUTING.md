# Contributing

Welcome! This repository is an independent-agent collection, participating in Elite Coders Winter of Code 2027 (ECWoC) and Winter of Code Social (WOCS). Follow applicable event rules; no points or acceptance are guaranteed.

## 1. Pick a task

Browse [shared winter event issues](https://github.com/MasirJafri1/AI-Chatbots-and-Agents/issues?q=is%3Aissue+is%3Aopen+label%3Awoc-2027), especially those marked `good first issue`, and search existing issues and pull requests first. Do not start event work before the official contribution period begins and you receive assignment or approval. Comment exactly `/claim` on an open, approved event issue to request automatic assignment. Wait for the bot to confirm; if the issue is assigned, choose another one. If the bot cannot assign you, ask a maintainer. If you no longer intend to work on your assigned issue, comment exactly `/unclaim` to release your own assignment. Close any abandoned PR separately so other contributors can start cleanly. Registration and event eligibility must be verified separately. For a new agent, open a proposal explaining its use case, approach, dependencies, and why it differs from existing agents. Ask a maintainer to confirm scope before starting substantial work. For assigned event issues, follow event assignment rules; do not claim multiple issues unless permitted.

## 2. Prepare your workspace

Install Git and Python 3.11. Click **Fork** on GitHub, then clone your fork (replace `YOUR_USERNAME` with your GitHub username). Run the following from your terminal:

```bash
git clone https://github.com/YOUR_USERNAME/AI-Chatbots-and-Agents.git
cd AI-Chatbots-and-Agents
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

For an existing agent, browse `agents/`, choose the relevant folder, and use that agent's README to follow its exact setup and run command. For example, from the repository root:

```bash
cd agents/github-chat
python -m venv .venv
```

Activate the environment: Linux/macOS: `source .venv/bin/activate`; Windows PowerShell: `.venv\Scripts\Activate.ps1`. Then run `python -m pip install -r requirements.txt`. Copy `.env.example` to `.env` only if required (`cp .env.example .env` on Linux/macOS, `Copy-Item .env.example .env` on PowerShell); populate your own keys and follow the local README to launch. Never commit `.env`.

Do not modify unrelated agents or dependencies without a justified shared change.

## 4. Test

From the repository root:

```bash
python scripts/agents.py check my-agent
```

From the agent directory after activating its own environment:

```bash
python ../../scripts/run_agent_tests.py
```

See the [beginner-friendly offline testing guide](docs/testing.md) for test placement, `unittest`, mocking external services, running the test runner, and interpreting results.\n\nAdd meaningful offline tests for new logic. Mock LLMs, APIs and databases. Tests must not require private credentials, paid calls, or other agents. Test actual startup locally with your own keys when necessary; describe what you verified in the PR. Static checks are not proof that an LLM service works. New agents and changes to existing agent runtime code must include runnable offline tests. The unchanged sample test from the scaffold is not accepted. Include realistic synthetic input/output evidence and note any live-provider checks you could not perform. Never use real personal data in a demo.

## 5. Submit

Commit a focused change (e.g. `feat: add document classifier`), push your branch (`git push -u origin feat/my-agent`), and open a PR against upstream `main`. Link the related issue (use `Closes #123` when applicable). Include test output, setup instructions, sample inputs, and screenshots when UI changes. Add a standalone line such as `Closes #123` to the PR description. Eligible event PRs receive `woc-2027`, `wocs` and one shared difficulty label (`level 1`, `level 2`, or `level 3`). Maintainers verify eligibility and final difficulty before merging; labels are not a guarantee of points.

No secrets, virtual environments, model weights, personal data, caches, or generated application state. Use synthetic test data. Do not copy third-party code without compatible rights and attribution. Explain AI-generated work and personally verify it; bulk low-quality or duplicate submissions may be rejected. One issue/agent per PR unless agreed otherwise.

CodeRabbit reviews are suggestions, not approval. Maintainers make the final decision. Address feedback before requesting re-review.
