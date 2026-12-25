# Maintainer handbook

## Issue triage

Labels are maintained in [`.github/labels.json`](../.github/labels.json). The **Sync repository labels** workflow creates and updates these labels after a change is merged into main; it can also be run manually from the Actions tab. It does not delete or overwrite labels outside that file. Existing GitHub default labels are retained.

| Category | Labels |
| --- | --- |
| Issue type | bug, enhancement, documentation, new agent, testing, refactor, dependencies, security, performance, infrastructure, ui/ux |
| Difficulty | difficulty: beginner, difficulty: intermediate, difficulty: advanced, good first issue |
| Priority | priority: high, priority: medium, priority: low |
| Workflow | needs triage, needs verification, approved, assigned, in progress, needs review, blocked |
| Program | ecwoc (apply only according to official program rules) |

Issue forms add the relevant issue-type label and `needs triage`. Maintainers classify priority and difficulty after checking scope; remove `needs triage` when the issue is reviewed. Only assign after scope is approved; confirm assignment in the issue and move the status as work progresses. Use GitHub's assignee field alongside these status labels. Do not promise ECWOC points unless the program rules specify them. Do not ask for sensitive vulnerability details in public issues; direct them to SECURITY.md.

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
- Verify contributed material is compatible with the repository's MIT license and respect any third-party licensing and attribution requirements.
