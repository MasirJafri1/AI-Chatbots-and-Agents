# Architecture

This is a collection monorepo, not a shared application or framework. The isolation boundary is the agent directory.

```text
agents/
  <slug>/
    agent.json
    README.md
    requirements.txt
    .env.example
    app.py (or another documented entrypoint)
    tests/
scripts/agents.py
templates/agent/
.github/
```

Agents may use different frameworks, providers, databases and Python dependencies. Run from the agent directory; local imports must not depend on another agent. Do not add a root runtime requirements file or import every agent into a central application. A separate venv or container provides dependency isolation; it is not a security sandbox.

Each agent.json has name, description and entrypoint fields. The CLI discovers child directories automatically; no shared registry file is edited for each new project. The initial 11 agents were migrated without changing their application implementations. The existing root README list is a snapshot, not a registry.

The CI workflow selects changed agent paths. Shared tooling changes trigger checks for all agents. It performs static syntax and structure validation and, where tests exist, installs requirements in isolated jobs and runs offline unit tests. Historical agents without tests have an explicit grandfathered allowlist in the checker; new agents must add a test. Model/API integration is manual unless a secret-free test exists.

Agent folder names changed during the migration. Update bookmarks and local commands accordingly. The historical source and old paths remain in Git history.
