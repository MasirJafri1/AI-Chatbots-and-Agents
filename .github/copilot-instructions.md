# AI Chatbots and Agents review instructions

Treat each directory under agents/ as an independently runnable Python project. Do not require installing other agents or introduce cross-agent imports. Prefer a scoped review of the changed agent.

Prioritize actionable correctness, security, privacy, dependency and reproducibility problems. Flag hardcoded credentials, logging secrets or PII, unsafe prompt-controlled file/command/SQL actions, unrestricted URL fetching, untrusted document processing, and external calls in offline tests. Check that requirements.txt, README.md, .env.example, and agent.json match the implementation. Check any new agent has meaningful tests that mock paid/network dependencies. Verify entrypoint and commands are accurate.

Do not request unrelated refactors or purely stylistic changes. Cite specific affected lines and explain impact with a concrete remediation. Distinguish blockers from suggestions. Do not mark AI feedback as human approval. Run the documented checks relevant to the changed project, not all dependencies. Never read or request actual keys.
