// Deterministic, conservative triage. Issue content is untrusted data.
const STOP = new Set("a an the to of on in and or for with from by is are was be it this that i my we you can want add new agent bug docs test issue report please feature improvement".split(" "));
const normalize = s => String(s || "").toLowerCase()
  .replace(/^\s*\[[^\]]+\]\s*/, "").replace(/[^\p{L}\p{N}]+/gu, " ").trim();
const tokens = s => new Set(normalize(s).split(/\s+/).filter(w => w.length > 2 && !STOP.has(w)));
function overlap(a, b) {
  let common = 0;
  for (const word of a) if (b.has(word)) common++;
  return {common, score: common / Math.max(1, new Set([...a, ...b]).size)};
}
function rankDuplicates(issue, candidates) {
  const title = tokens(issue.title), body = tokens(String(issue.body || "").slice(0, 8000));
  return candidates.filter(other => other.number !== issue.number && !other.pull_request)
    .map(other => {
      const otherTitle = tokens(other.title);
      const titleMatch = overlap(title, otherTitle);
      const bodyMatch = overlap(body, tokens(String(other.body || "").slice(0, 8000)));
      const exact = title.size >= 2 && normalize(issue.title) === normalize(other.title);
      const likely = exact || (titleMatch.common >= 3 && titleMatch.score >= 0.7)
        || (titleMatch.common >= 2 && titleMatch.score >= 0.5 && bodyMatch.common >= 5 && bodyMatch.score >= 0.6);
      return {number: other.number, score: exact ? 1 : 0.75 * titleMatch.score + 0.25 * bodyMatch.score, likely};
    }).filter(other => other.likely)
    .sort((a,b) => b.score-a.score || a.number-b.number).slice(0,3);
}
function spamSignal(issue) {
  // Do not infer intent from age, language, account reputation or use of AI.
  const body = String(issue.body || "").replace(/^### .*$/gm, "").replace(/_No response_/g, "");
  const text = [issue.title, body].join(" ");
  const urls = text.match(/https?:\/\/\S+/gi) || [];
  const words = tokens(text.replace(/https?:\/\/\S+/gi, ""));
  const marketing = /\b(?:buy now|guaranteed profits|promo code|casino bonus|cheap followers|limited time offer)\b/i.test(text);
  return (urls.length >= 2 && marketing) || (urls.length >= 3 && words.size < 12);
}
async function triage({github, context, core}) {
  const issue = context.payload.issue;
  if (!issue || issue.pull_request) return;
  const {owner, repo} = context.repo;
  const ownerCreated = issue.user?.login?.toLowerCase() === owner.toLowerCase();
  if (ownerCreated && (issue.labels || []).some(label => label.name === "needs triage")) {
    try {
      await github.rest.issues.removeLabel({owner, repo, issue_number:issue.number, name:"needs triage"});
    } catch (error) {
      if (error.status !== 404) throw error;
    }
  }
  const candidates = [];
  for (let page = 1; page <= 3; page++) {
    const {data} = await github.rest.issues.listForRepo({owner, repo, state:"all", sort:"created", direction:"desc", per_page:100, page});
    candidates.push(...data);
    if (data.length < 100) break;
  }
  const matches = rankDuplicates(issue, candidates);
  const labels = ownerCreated ? [] : ["needs triage"];
  if (matches.length) labels.push("possible duplicate");
  if (spamSignal(issue)) labels.push("possible spam");
  const available = await github.paginate(github.rest.issues.listLabelsForRepo, {owner, repo, per_page:100});
  const existing = new Set(available.map(label => label.name));
  const availableLabels = labels.filter(label => existing.has(label));
  if (availableLabels.length) {
    await github.rest.issues.addLabels({owner, repo, issue_number:issue.number, labels:availableLabels});
  }
  if (matches.length) {
    const marker = "<!-- maintainer-triage-duplicates -->";
    const comments = await github.paginate(github.rest.issues.listComments,{owner,repo,issue_number:issue.number,per_page:100});
    const body = marker + "\nThanks for opening this issue! These earlier issues may be related: " +
      matches.map(item => "#" + item.number).join(", ") +
      ". This is an automated similarity suggestion, not a decision. Please clarify how your proposal differs if relevant. A maintainer will review it.";
    const previous = comments.find(c => c.user?.login === "github-actions[bot]" && String(c.body).startsWith(marker));
    if (previous) await github.rest.issues.updateComment({owner,repo,comment_id:previous.id,body});
    else await github.rest.issues.createComment({owner,repo,issue_number:issue.number,body});
  }
  core.notice("Issue triage completed; automated signals are not decisions.");
}
module.exports = {triage, rankDuplicates, spamSignal};
