"""Human-in-the-loop task approval workflow (LangGraph).

The workflow is: plan -> approve (human) -> execute (simulated) / terminate,
then report. The plan pauses at approve until a human answers with
approve, reject or revise. A revision returns to planning; after three
revisions the workflow terminates instead of planning again.
"""

import sqlite3
from functools import partial
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from planner import mock_plan

MAX_REVISIONS = 3


class ApprovalState(TypedDict):
    task: str
    plan: list[str]
    feedback: str
    decision: str
    revision_count: int
    status: str
    execution_log: list[str]
    report: str


def initial_state(task):
    return {
        "task": task,
        "plan": [],
        "feedback": "",
        "decision": "",
        "revision_count": 0,
        "status": "pending",
        "execution_log": [],
        "report": "",
    }


def plan_node(state, planner):
    plan = planner(state["task"], state["feedback"])
    return {"plan": plan, "status": "pending"}


def approve_node(state):
    answer = interrupt({
        "task": state["task"],
        "plan": state["plan"],
        "revision_count": state["revision_count"],
    })
    if isinstance(answer, dict):
        decision = str(answer.get("decision", "")).strip().lower()
        feedback = str(answer.get("feedback", "")).strip()
    else:
        decision = str(answer).strip().lower()
        feedback = ""
    update = {"decision": decision, "feedback": feedback}
    if decision == "revise":
        update["revision_count"] = state["revision_count"] + 1
    return update


def route_after_approval(state):
    decision = state["decision"]
    if decision == "approve":
        return "execute"
    if decision == "reject":
        return "terminate"
    if decision == "revise":
        if state["revision_count"] > MAX_REVISIONS:
            return "terminate"
        return "plan"
    return "approve"


def execute_node(state):
    log = ["Simulated execution of step: " + step for step in state["plan"]]
    return {"execution_log": log, "status": "executed"}


def terminate_node(state):
    if state["decision"] == "revise":
        return {"status": "revision_limit"}
    return {"status": "rejected"}


def report_node(state):
    lines = ["Task: " + state["task"], "Status: " + state["status"], "Plan:"]
    lines = lines + ["- " + step for step in state["plan"]]
    if state["execution_log"]:
        lines.append("Execution (simulated):")
        lines = lines + ["- " + entry for entry in state["execution_log"]]
    if state["feedback"]:
        lines.append("Feedback: " + state["feedback"])
    lines.append("Revisions: " + str(state["revision_count"]))
    return {"report": "\n".join(lines)}


def build_graph(planner=None, checkpointer=None):
    if planner is None:
        planner = mock_plan
    if checkpointer is None:
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        checkpointer = SqliteSaver(conn)
    graph = StateGraph(ApprovalState)
    graph.add_node("plan", partial(plan_node, planner=planner))
    graph.add_node("approve", approve_node)
    graph.add_node("execute", execute_node)
    graph.add_node("terminate", terminate_node)
    graph.add_node("report", report_node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "approve")
    graph.add_conditional_edges("approve", route_after_approval, {
        "execute": "execute",
        "terminate": "terminate",
        "plan": "plan",
        "approve": "approve",
    })
    graph.add_edge("execute", "report")
    graph.add_edge("terminate", "report")
    graph.add_edge("report", END)
    return graph.compile(checkpointer=checkpointer)