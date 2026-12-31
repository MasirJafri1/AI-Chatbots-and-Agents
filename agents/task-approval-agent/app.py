"""Command-line entry point for the task approval agent.

Run a task through the human-in-the-loop workflow: the agent plans, you
approve, reject or ask for changes, and approved plans run a simulated
execution. State is stored in a local SQLite file, so a workflow can be
resumed later with --resume.
"""

import argparse
import os
import sqlite3
from datetime import datetime

from dotenv import load_dotenv
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from graph import build_graph, initial_state, plan_fingerprint
from planner import groq_plan, mock_plan

load_dotenv()

DB_PATH = "task-approval-agent.db"


def choose_planner():
    if os.getenv("GROQ_API_KEY"):
        return groq_plan
    print("No GROQ_API_KEY found, using the offline mock planner.")
    return mock_plan


def build_app():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    return build_graph(planner=choose_planner(), checkpointer=SqliteSaver(conn))


def show_plan(value):
    print("\nTask: " + value["task"])
    print("Plan (revision " + str(value["revision_count"]) + "):")
    for number, step in enumerate(value["plan"], 1):
        print("  " + str(number) + ". " + step)
    return plan_fingerprint(value["plan"])


def ask_decision():
    decision = input("Approve, reject or revise? (approve/reject/revise): ").strip().lower()
    while decision not in ("approve", "reject", "revise"):
        print("Please answer approve, reject or revise.")
        decision = input("Approve, reject or revise? (approve/reject/revise): ").strip().lower()
    feedback = ""
    if decision == "revise":
        feedback = input("What should change? ").strip()
    return decision, feedback


def prompt_and_resume(app, config, value):
    if value.get("planning_failed"):
        print("\nPlanning failed: " + value.get("error", ""))
        decision = input("Retry planning or reject? (retry/reject): ").strip().lower()
        while decision not in ("retry", "reject"):
            decision = input("Retry planning or reject? (retry/reject): ").strip().lower()
        return app.invoke(Command(resume={"decision": decision, "feedback": ""}), config)
    shown = show_plan(value)
    decision, feedback = ask_decision()
    return app.invoke(Command(resume={
        "decision": decision,
        "feedback": feedback,
        "plan_fingerprint": shown,
    }), config)


def get_pending_interrupt(app, config):
    snapshot = app.get_state(config)
    for task in snapshot.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None


def drive(app, config):
    value = get_pending_interrupt(app, config)
    while value is not None:
        prompt_and_resume(app, config, value)
        value = get_pending_interrupt(app, config)
    finish(app.get_state(config).values)


def finish(result):
    print("\n" + result["report"])
    print("Status: " + result["status"])


def run_new(task, thread_id):
    app = build_app()
    config = {"configurable": {"thread_id": thread_id}}
    app.invoke(initial_state(task), config)
    drive(app, config)


def run_resume(thread_id):
    app = build_app()
    config = {"configurable": {"thread_id": thread_id}}
    if get_pending_interrupt(app, config) is None and app.get_state(config).values.get("status") != "planning_failed":
        print("No pending approval for thread: " + thread_id)
        return
    drive(app, config)


def main():
    parser = argparse.ArgumentParser(description="Human-in-the-loop task approval agent.")
    parser.add_argument("task", nargs="?", help="The task to plan and approve.")
    parser.add_argument("--thread", help="Thread id for this run (default: a new timestamp id).")
    parser.add_argument("--resume", help="Resume a thread that is waiting for approval.")
    args = parser.parse_args()
    if args.resume:
        run_resume(args.resume)
        return
    task = args.task
    if not task:
        task = input("Task: ").strip()
    if not task:
        print("A task is required.")
        return
    thread_id = args.thread or datetime.now().strftime("task-%Y%m%d-%H%M%S")
    print("Thread: " + thread_id)
    run_new(task, thread_id)


if __name__ == "__main__":
    main()