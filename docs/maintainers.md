# Maintainer handbook

## Issue triage

Labels are maintained in [`.github/labels.json`](../.github/labels.json). The **Sync repository labels** workflow creates and updates these labels after a change is merged into main; it can also be run manually from the Actions tab. It does not delete or overwrite labels outside that file. Existing GitHub default labels are retained.

| Category | Labels |
| --- | --- |
| Starter tasks | good first issue, help wanted |
| Contribution type | bug, enhancement, documentation, new agent, testing, refactor, dependencies, security |
| Triage | needs triage, question, duplicate, invalid, wontfix |
| ECWoC 2027 | `woc-2027` |
| Winter of Code Social | `wocs` |
| Difficulty | `level 1`, `level 2`, `level 3` |

Keep labels simple. For each approved task, select a relevant issue-type label; add `good first issue` only when a beginner can reasonably complete the task. Use `help wanted` for work open to community contributors, and the native assignee field once assigned.

Shared event issues use `woc-2027` and `wocs` with one difficulty label. The label-sync workflow renames the provisional ECWoC difficulty labels and removes the redundant program label. Contributors comment `/claim` on an approved open issue; assignment and voluntary release (`/unclaim`) are serialized per issue. Only the current assignee can release their own assignment. Use a standalone `Closes #123` reference in PR descriptions. The metadata-only PR workflow copies both event labels and the issue difficulty unless a maintainer has already selected a PR level. Verify registration, eligibility, scope and one correct difficulty before merging. WOCS points depend on correct labels before merge and the organizer webhook. Do not promise points or assume cross-program eligibility. Disable event workflows after both programs end.

Issue forms add the relevant issue-type label. The issue-triage workflow adds `needs triage` only for issues opened by contributors other than the repository owner. Owner-created issues skip this label; duplicate and spam checks still apply. Remove `needs triage` after classification. Confirm scope before assigning an issue. Do not ask for sensitive vulnerability details in public issues; direct them to SECURITY.md.

Review proposals for distinct use cases, scope, licensing, dependency cost and reproducibility. Close duplicates with a link to the existing issue. Keep a backlog of independent agents and targeted bug fixes.

## Pull request policy

- One focused change, an associated issue when applicable, and a readable diff.
- CI must pass; review setup commands, secret handling, dependency isolation and tests.
- Human review before merge; CodeRabbit feedback is advisory.
- Squash merge coherent contributions after approval; delete merged branches when appropriate.
- Never run untrusted contributed code with organization credentials or on a privileged runner.

## GitHub settings (repository owner)

Create an active branch ruleset targeting the default branch in Settings > Rulesets. Require pull requests, one human approval (when another authorized maintainer is available), resolved conversations, and the CI check named `Agent CI` after it has run successfully. Block force pushes and deletion. Avoid enabling a mandatory approval that would lock out a sole maintainer; retain an intentional admin recovery path. Set Actions workflow token permissions read-only.

For AI review, use [CodeRabbit for public repositories](https://www.coderabbit.ai/oss). Install the GitHub App on this repository only via the [Marketplace listing](https://github.com/marketplace/coderabbitai). Check its free OSS plan and quotas; do not activate paid usage. The repository configuration is in `.coderabbit.yaml`. Set the configuration source to Default branch in CodeRabbit's settings if available. Automatic ready-for-review PR reviews are enabled where supported, incremental reviews are disabled to conserve quota, and the bot is not a required reviewer. Smaller public repositories (fewer than ten stars) require a manual `@coderabbitai review` request according to CodeRabbit's published guidance; do not automate that manual trigger to bypass the limit. Review again manually after substantive fixes.

## Daily operations

- New issues from contributors other than the repository owner enter needs triage. The issue-triage workflow labels potential duplicates and spam, without closing or blocking anyone. It compares up to 300 recent issue records; only a maintainer confirms a duplicate or rejects spam.
- On a genuine task, remove needs triage and any false-positive signals, apply the issue type and accepted label when scope is approved, and assign the contributor. Reserve rejected for an explicit maintainer decision; use duplicate for confirmed duplicates and link the original.
- Ready PRs are automatically requested from the CODEOWNERS owner (except the owner’s own PRs). Keep the current human approval and Agent CI rule. For your own maintenance PRs, use the documented PR-only admin bypass only after checks pass.
- A closed unmerged PR may be declined, withdrawn or superseded; do not count it as rejected without an explicit decision.

See [solo-maintainer dashboard and merge checklist](solo-maintainer.md), including the proposed mentor review-slot process.

## Existing technical debt

- Add real offline tests for the migrated demos, then remove their exemptions in scripts/agents.py.
- Audit unpinned requirements and current model IDs; document tested Python/dependency versions.
- Verify that legacy SQLite checkpoint artifacts contain no private content; remove from tracking (and address history if needed) after owner review. The sample student.db is retained for the SQL demo.
- Constrain model-generated SQL to read-only queries before real database use.
- Verify contributed material is compatible with the repository's MIT license and respect any third-party licensing and attribution requirements.
