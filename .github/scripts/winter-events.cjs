// Trusted metadata-only automation. Never execute contributor code.
const PROGRAMS = ["woc-2027", "wocs"];
const LEVELS = ["level 1", "level 2", "level 3"];
const names = item => (item.labels || []).map(l => typeof l === "string" ? l : l.name);
const equalLogin = (a, b) => String(a || "").toLowerCase() === String(b || "").toLowerCase();
const blocked = item => names(item).some(l => ["needs triage", "possible spam", "possible duplicate", "duplicate", "invalid", "rejected", "wontfix"].includes(l));
const eligible = item => !item.pull_request && PROGRAMS.some(l => names(item).includes(l)) && !blocked(item);
function linkedNumbers(body) {
  const clean = String(body || "").replace(/<!--[^]*?-->/g, "").replace(/^\s*```[^]*?^\s*```/gm, "");
  const result = new Set();
  for (const line of clean.split("\n")) {
    const m = line.match(/^\s*(?:[-*]\s+)?(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?|related issue:)\s+#(\d+)\b/i);
    if (m) result.add(Number(m[1]));
    // Reject ambiguous multiple issue references rather than picking a level.
    if (m) for (const ref of line.matchAll(/#(\d+)\b/g)) result.add(Number(ref[1]));
  }
  return [...result].filter(n => Number.isSafeInteger(n) && n > 0);
}
async function claim({github, context, core}) {
  const {issue, comment} = context.payload;
  const command = String(comment?.body || "").trim();
  if (!issue || issue.pull_request || !comment || comment.user?.type === "Bot" ||
      !["/claim", "/unclaim"].includes(command)) return;
  const {owner, repo} = context.repo;
  const issue_number = issue.number;
  const login = comment.user.login;
  const params = {owner, repo, issue_number};
  const reply = body => github.rest.issues.createComment({...params, body});
  const {data: fresh} = await github.rest.issues.get(params);
  if (command === "/unclaim") {
    if (fresh.state !== "open" || fresh.locked) {
      await reply("This issue cannot be released automatically. Please contact a maintainer.");
      return;
    }
    if (!fresh.assignees?.some(a => equalLogin(a.login, login))) {
      await reply("You are not assigned to this issue. Only your own assignment can be released.");
      return;
    }
    const {data: released} = await github.rest.issues.removeAssignees({...params, assignees:[login]});
    if (released.assignees?.some(a => equalLogin(a.login, login))) {
      await reply("GitHub could not release your assignment. Please contact a maintainer.");
      return;
    }
    await reply(released.assignees?.length
      ? "Your assignment has been released. Other assignees remain unchanged."
      : "Your assignment has been released. This issue is now available for another contributor.");
    core.notice("Assignment released.");
    return;
  }
  if (fresh.state !== "open" || fresh.locked || !eligible(fresh)) {
    await reply("This issue is not available for automatic claiming. Please contact a maintainer.");
    return;
  }
  if (fresh.assignees?.length) {
    if (fresh.assignees.some(a => equalLogin(a.login, login))) {
      await reply("You are already assigned to this issue.");
    } else {
      await reply("This issue is already assigned. Please choose another available issue.");
    }
    return;
  }
  // Re-read immediately before assignment; the workflow serializes claims by issue.
  const {data: current} = await github.rest.issues.get(params);
  if (current.state !== "open" || current.locked || !eligible(current) || current.assignees?.length) {
    await reply("This issue is no longer available. Please choose another issue.");
    return;
  }
  const {data: assigned} = await github.rest.issues.addAssignees({...params, assignees:[login]});
  if (!assigned.assignees?.some(a => equalLogin(a.login, login))) {
    await reply("GitHub could not assign you automatically. Please contact a maintainer.");
    return;
  }
  if (assigned.assignees.length > 1) {
    // A manual assignment may have raced the bot. Preserve the other assignee.
    await github.rest.issues.removeAssignees({...params, assignees:[login]});
    await reply("Another assignment occurred at the same time. Please choose another issue.");
    return;
  }
  await reply("Assigned to @" + login + "! Please read CONTRIBUTING.md and link your PR using Closes #" + issue_number + ".");
  core.notice("Claim assigned.");
}
async function labelPR({github, context, core, number}) {
  const {owner, repo} = context.repo;
  const pull_number = number || context.payload.pull_request?.number;
  if (!pull_number) return;
  const {data: pr} = await github.rest.pulls.get({owner, repo, pull_number});
  if (pr.state !== "open" || pr.base.ref !== "main" || pr.user?.type === "Bot") return;
  const refs = linkedNumbers(pr.body);
  if (refs.length !== 1) {
    core.notice("No single explicit local issue reference; review event labels manually.");
    return;
  }
  let issue;
  try {
    ({data: issue} = await github.rest.issues.get({owner, repo, issue_number:refs[0]}));
  } catch (error) {
    if (error.status === 404) return;
    throw error;
  }
  if (issue.state !== "open" || !eligible(issue)) return;
  if (issue.assignees?.length && !issue.assignees.some(a => equalLogin(a.login, pr.user.login))) {
    core.warning("PR author is not assigned to the referenced issue; review labels manually.");
    return;
  }
  const issueLevels = names(issue).filter(l => LEVELS.includes(l));
  const prLevels = names(pr).filter(l => LEVELS.includes(l));
  if (issueLevels.length !== 1 || prLevels.length > 1) {
    core.warning("Expected exactly one issue level and at most one PR level; review labels manually.");
    return;
  }
  if (!issue.assignees?.length) core.warning("Issue is unassigned; verify eligibility before merging.");
  // Existing PR difficulty is a maintainer override and is never changed automatically.
  const desired = [...PROGRAMS, ...(prLevels.length ? [] : issueLevels)];
  const missing = desired.filter(l => !names(pr).includes(l));
  if (missing.length) await github.rest.issues.addLabels({owner, repo, issue_number:pull_number, labels:missing});
  core.notice("Event PR labels checked; maintainers must verify participant eligibility before merge.");
}
module.exports = {claim, labelPR, linkedNumbers, eligible};
