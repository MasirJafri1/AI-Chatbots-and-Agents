const {test} = require("node:test");
const assert = require("node:assert/strict");
const {claim,labelPR,linkedNumbers} = require("./winter-events.cjs");
const labels = (...list) => list.map(name => ({name}));
const baseIssue = () => ({number:7,state:"open",labels:labels("woc-2027","wocs","level 2"),assignees:[]});
const core = {notice(){},warning(){}};
function fixture(issue=baseIssue(),pr={number:9,state:"open",base:{ref:"main"},user:{login:"alice"},body:"Closes #7",labels:[]}) {
  let comments=[], applied=[], assigns=[];
  const github={rest:{
    issues:{
      get:async()=>({data:issue}),
      createComment:async({body})=>{comments.push(body)},
      addAssignees:async({assignees})=>{assigns.push(...assignees);issue.assignees.push(...assignees.map(login=>({login})));return {data:issue}},
      removeAssignees:async({assignees})=>{issue.assignees=issue.assignees.filter(x=>!assignees.includes(x.login))},
      addLabels:async({labels})=>{applied.push(...labels)}
    },
    pulls:{get:async()=>({data:pr})}
  }};
  const context={repo:{owner:"owner",repo:"repo"},payload:{issue,comment:{body:"/claim",user:{login:"alice",type:"User"}},pull_request:{number:9}}};
  return {github,context,comments,applied,assigns,core,issue,pr};
}
test("explicit issue reference parsing",()=> {
  assert.deepEqual(linkedNumbers("Closes #7\nRelated issue: #7"),[7]);
  assert.deepEqual(linkedNumbers("Closes #7 and #8"),[7,8]);
  assert.deepEqual(linkedNumbers("See #7\n<!--\nCloses #8\n-->"),[]);
  assert.deepEqual(linkedNumbers("Closes another/repo#7"),[]);
  assert.deepEqual(linkedNumbers("```\nCloses #8\n```"),[]);
});
test("claim assigns an eligible unassigned issue",async()=> {
  const x=fixture();await claim(x);assert.deepEqual(x.assigns,["alice"]);
});
test("a second claimant cannot get an assigned issue",async()=> {
  const x=fixture();await claim(x);x.context.payload.comment.user.login="bob";await claim(x);
  assert.deepEqual(x.assigns,["alice"]);assert.match(x.comments.at(-1),/already assigned/);
});
test("claim rejects closed, unapproved and triage issues",async()=> {
  for(const issue of [{...baseIssue(),state:"closed"},{...baseIssue(),labels:[]},{...baseIssue(),labels:labels("wocs","needs triage")}]) {
    const x=fixture(issue);await claim(x);assert.equal(x.assigns.length,0);
  }
});
test("PR copies both program labels and the issue level",async()=> {
  const x=fixture();await labelPR(x);assert.deepEqual(x.applied,["woc-2027","wocs","level 2"]);
});
test("PR does not override a maintainer level",async()=> {
  const x=fixture();x.pr.labels=labels("level 3");await labelPR(x);assert.deepEqual(x.applied,["woc-2027","wocs"]);
});
test("PR with wrong assignee, multiple issues, no level or unrelated issue stays unlabeled",async()=> {
  const cases=[fixture({...baseIssue(),assignees:[{login:"bob"}]}),fixture({...baseIssue(),labels:labels("wocs")}),fixture({...baseIssue(),labels:labels("bug")}),fixture()];
  cases[3].pr.body="Closes #7 and #8";
  for(const x of cases){await labelPR(x);assert.deepEqual(x.applied,[])}
});
test("closed PR is never retroactively labeled",async()=> {
  const x=fixture();x.pr.state="closed";await labelPR(x);assert.deepEqual(x.applied,[]);
});
