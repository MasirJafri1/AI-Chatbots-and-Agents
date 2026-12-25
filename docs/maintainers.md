# Maintainer handbook

## Issue triage

Suggested labels: good first issue, help wanted, new agent, bug, enhancement, documentation, testing, security, needs verification, blocked, and ecwoc (only if authorized by program rules). Use difficulty labels if the event specifies them; do not make unsupported points promises. Confirm assignments in the issue and avoid allocating the same implementation to multiple people.

Review proposals for distinct use cases, scope, licensing, dependency cost and reproducibility. Close duplicates with a link to the existing issue. Keep a backlog of independent agents and targeted bug fixes.

## Pull request policy

- One focused change, an associated issue when applicable, and a readable diff.
- CI must pass; review setup commands, secret handling, dependency isolation and tests.
- Human review before merge; Copilot feedback is advisory.
- Squash merge coherent contributions after approval; delete merged branches when appropriate.
- Never run untrusted contributed code with organization credentials or on a privileged runner.

## GitHub settings (repository owner)

Create an active branch ruleset targeting the default branch in Settings > Rulesets. Require pull requests, one human approval (when another authorized maintainer is available), resolved conversations, and the CI check named `Agent CI` after it has run successfully. Block force pushes and deletion. Avoid enabling a mandatory approval that would lock out a sole maintainer; retain an intentional admin recovery path. Set Actions workflow token permissions read-only.

For Copilot, select Automatically request Copilot code review in a branch ruleset if your GitHub plan and repository support it. Optionally enable reviewing new pushes; leave draft reviews off to control review usage. Confirm custom review instructions are enabled in Settings > Copilot > Code review. Native support and contributor eligibility depend on the plan. See [GitHub documentation](https://docs.github.com/en/copilot/how-tos/copilot-on-github/set-up-copilot/configure-code-review). Manually request a Copilot review where automatic coverage is not available.

## Existing technical debt

- Add real offline tests for the migrated demos, then remove their exemptions in scripts/agents.py.
- Audit unpinned requirements and current model IDs; document tested Python/dependency versions.
- Verify that legacy SQLite checkpoint artifacts contain no private content; remove from tracking (and address history if needed) after owner review. The sample student.db is retained for the SQL demo.
- Constrain model-generated SQL to read-only queries before real database use.
- Confirm the intended repository license; GitHub visibility alone is not an open-source license. Add the owner-approved LICENSE and update project documentation before accepting external code.
