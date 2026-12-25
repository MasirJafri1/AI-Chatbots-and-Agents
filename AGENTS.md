# Repository guidance

Each agent lives under agents/<slug>/ and is independently runnable. Follow CONTRIBUTING.md and docs/architecture.md. Do not install all agents or introduce cross-agent imports. Keep changes focused. Use placeholder-only environment examples, synthetic fixtures and offline tests. Do not auto-start a model/provider service. Run python scripts/agents.py check <slug> from the repository root and the agent's offline tests from its own directory. Report exactly what was and was not tested.
