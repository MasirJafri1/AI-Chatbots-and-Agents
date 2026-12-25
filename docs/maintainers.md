# Maintainer handbook

## Issue triage

Labels are maintained in [`.github/labels.json`](../.github/labels.json). The **Sync repository labels** workflow creates and updates these labels after a change is merged into main; it can also be run manually from the Actions tab. It does not delete or overwrite labels outside that file. Existing GitHub default labels are retained.

| Category | Labels |
| --- | --- |
| Starter tasks | good first issue, help wanted |
| Contribution type | bug, enhancement, documentation, new agent, testing, refactor, dependencies, security |
| Triage | needs triage, question, duplicate, invalid, wontfix |
| ECWoC 2027 | ECWoC27, ECWoC27-L1, ECWoC27-L2, ECWoC27-L3 |

Keep labels simple. For each approved task, select a relevant issue-type label; add `good first issue` only when a beginner can reasonably complete the task. Use `help wanted` for work open to community contributors, and the native assignee field once assigned.

The proposed year-specific ECWoC labels follow a naming pattern observed in the previous edition, not a verified 2027 scoring contract. Confirm the exact event labels and scoring rules with the official organizers before using them for tracking or assigning points. Do not automatically label contributions as ECWoC-eligible: confirm program acceptance, timing and scope first. Once confirmed, use the official event label and a single difficulty label per eligible task or PR as required by the event.

Issue forms add the relevant issue-type label and `needs triage` automatically. Remove `needs triage` after classification. Confirm scope before assigning an issue. Do not ask for sensitive vulnerability details in public issues; direct them to SECURITY.md.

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
