# Winter events solo-maintainer playbook

## Set up the central project board (owner action)

Use GitHub Projects, not a separate spreadsheet. On your GitHub profile, open Projects and create a Board project **AI Chatbots & Agents — Winter of Code**. Link this repository from its Projects tab. Use a private project if you prefer to keep triage decisions internal; repository issues and PRs remain public.

Configure Status options: Triage, Ready, In progress, In review, Done, Declined. Add views:

- Intake: open issues, grouped by Status, with type labels and assignees visible.
- PR review: open pull requests; show Status, review/assignee information where available.
- Completed: merged PRs and completed issues.
- Declined: label rejected or status Declined. Closed without merge may also mean withdrawn or superseded.
- All work: a table view with no state filter for full history.

Under project Workflows, enable Auto-add for this repository using `is:open` to include new open issues and PRs; GitHub Free allows one auto-add workflow. Import existing issues and PRs manually through Add items. Set Item added to Triage and Pull request merged to Done. Disable broad Item closed -> Done if it would confuse rejected/withdrawn items with accepted work; update closed issues and unmerged PR status based on actual disposition. Don't enable Auto-close issue when moving Status unless you intentionally want that side effect.

The repository's **Maintainer report** Actions workflow gives an automatic daily summary and has Run workflow for on-demand checks. It counts native issue and PR states and displays the latest 30 items in each view; Projects retains the full managed history. Use GitHub's Issues and Pull requests for complete records. No external credentials are needed for the report.

## Issue decisions

1. Review needs triage daily; check possible duplicate and possible spam. These are conservative signals, not facts. Inspect the issue and search older items as needed.
2. If duplicate, link the canonical issue, apply duplicate, and close as not planned if appropriate. If spam, reject or report it only after confirming. If legitimate, remove false-positive labels.
3. If accepted, add accepted plus the relevant type and difficulty if appropriate; assign the chosen contributor and specify acceptance criteria. Do not assign multiple people to the same task unless intentionally collaborating.
4. If declined, explain briefly and respectfully, label rejected, and close as not planned. Never use rejection labels for a user who withdraws voluntarily.
5. Apply `woc-2027` and `wocs` to eligible shared issues, along with exactly one of `level 1`, `level 2` or `level 3`. Contributors can request assignment with `/claim` or release their own assignment with `/unclaim`. Verify registration and contribution dates before merging; do not promise points for merely opening an issue.

## Winter event maintainer checklist

- [ ] Verify approved shared issues carry `woc-2027`, `wocs` and one difficulty label; use `good first issue` for beginner-friendly tasks.
- [ ] Verify event PR labels and participant eligibility before merge.
- [ ] Check that a new contributor can follow CONTRIBUTING.md on a fresh machine.
- [ ] Coordinate review windows with assigned mentors before contributions open.

## Mentor PR review coordination

Proposed review windows (IST; confirm with mentors before publishing):

| Window | Proposed time | Owner |
| --- | --- | --- |
| Midday triage and PR review | 12:30–13:00 | Masir / mentor (to confirm) |
| Evening PR review | 20:00–20:30 | Masir / mentor (to confirm) |

Collect mentor GitHub handles, time zones, availability, and preferred review focus. Agree on review coverage and backup before announcing slots. In GitHub Projects, move PRs to In review and request the available mentor's review; link the related issue. Mentors who lack repository review permissions can comment; only grant the minimum access needed, and do not grant admin access. Masir retains final merge control. Review slots are proposed, not confirmed appointments.

## Accepting new agents

Accept new agents when the use case is distinct, the approach is reproducible, and the contribution adds real behavior instead of duplicating a tutorial or scaffold. Framework and LLM provider choice is flexible. Each agent is isolated; don't require a shared runtime. Reject copied code without compatible permissions and attribution, hardcoded secrets, opaque model weights, and unreviewed destructive tools.

For a new agent or runtime change, require:

- A linked, accepted issue or explicit maintainer approval of scope.
- A self-contained agent folder, accurate manifest, exact documented setup and entrypoint, and placeholder-only env example.
- A meaningful implementation with offline tests using fake/mocked providers. Test at least the normal flow and an important failure path where applicable.
- A representative synthetic sample input and expected/observed output. For UI agents, a screenshot or short screen recording showing the app actually working. For APIs, provide a curl command and response example. Screenshots alone are not proof of correctness.
- Provider cost, system dependencies and any live-service limitations documented.
- Agent CI passing, AI review considered, and human approval.

The required CI gate installs only affected agents' dependencies when tests exist, checks installed dependency consistency, and fails if no test runs or all tests are skipped. New agents must replace the example scaffold test. Runtime-code or dependency changes to a legacy agent also require offline tests. Unmodified legacy agents without tests retain syntax-only validation, not runtime verification.

## Verify a PR without deploying it

1. Read the diff and dependency list first. Review any workflow changes; never run untrusted PR code with your personal secrets or on your normal workstation.
2. Inspect the Agent CI job logs: verify the actual test cases and results. A passing check means those tests passed, not that every provider integration works.
3. Compare the PR's demo evidence to the implementation and check acceptance criteria.
4. For a manual interactive test, use an isolated disposable VM/container or Codespace with no sensitive files or credentials initially. Follow the author's documented setup from the selected agent folder. Use synthetic inputs and mocked/test provider mode when available.
5. Only after inspecting the code, if live-provider testing is needed, use a temporary least-privilege test key with strict budget/rate limits in an isolated environment. Revoke the key after testing. Never share it in PR logs or use it in a fork-triggered workflow. If no live test is feasible, record that limitation rather than claiming production readiness.

No central deployment is required. Apps using Streamlit, Chainlit, FastAPI, CLI, or other interfaces may have different launch commands. Contributors must demonstrate their own agent; you only run selected high-risk or uncertain PRs. Do not deploy every unreviewed PR against shared services.

## Review checklist

- CodeRabbit feedback is reviewed for substance; ignore hallucinated findings with explanation.
- Request changes for a real blocker (broken code, missing tests, security issues, duplicate scope).
- Approve if accepted scope, CI and evidence are satisfactory; squash merge and let GitHub close linked issues.
- Mark explicitly declined PRs rejected with a reason; distinguish from closed/withdrawn PRs.
- Use CODEOWNERS notifications and GitHub's review-requested filter for the PR inbox.
