# Task Approval Agent

A human-in-the-loop LangGraph agent that plans a task, pauses for human
approval, and only then runs a simulated execution.

## How it works

- You submit a task.
- The agent analyzes it and generates a structured execution plan.
- The workflow pauses and shows you the plan.
- You approve, reject, or ask for changes.
- Approved plans go to a simulated execution stage.
- Rejected plans terminate the workflow.
- Revision requests return to planning, with a new plan to approve.
- The workflow generates a final report.

A plan can be revised three times and planning runs again after the third request. After the fourth revision request the workflow terminates instead of planning again.

Execution is always simulated. The agent never runs system commands, changes
external systems, sends emails, or makes financial transactions.

## Setup

Install the dependencies:

```bash
pip install -r requirements.txt
```

For live plans with Groq, copy .env.example to .env and set your key:

```bash
GROQ_API_KEY=your_groq_api_key_here
```

Without a key the agent uses the built-in mock planner, which generates a
deterministic plan offline. Tests always use the mock planner.

## Usage

Run a task:

```bash
python app.py "Write a short guide on caring for a horse"
```

Or run without arguments and type the task when asked:

```bash
python app.py
```

At the approval prompt, answer approve, reject, or revise. For revise, you
will be asked what should change, and a new plan is generated.

State is stored in task-approval-agent.db (SQLite). To resume a workflow
that is waiting for approval, use its thread id:

```bash
python app.py --resume task-20261230-230113
```

Use --thread to run a new task under a thread id of your choice:

```bash
python app.py --thread my-task-1 "Write a short guide on caring for a horse"
```

## Files

- app.py — command-line entry point.
- graph.py — the LangGraph workflow (state, nodes, routing, interruption).
- planner.py — plan generation (mock planner for offline use, Groq planner for live runs).
- tests/test_app.py — offline tests for all seven workflow branches.
- requirements.txt — runtime dependencies.
- .env.example — placeholder for GROQ_API_KEY.
- agent.json — agent metadata (name, description, entrypoint).

## Tests

The tests use the mock planner and an in-memory database, so they run
offline. They cover all seven required cases:

- task approval and simulated execution
- task rejection
- requesting changes to a plan
- resuming an interrupted workflow
- invalid user input
- exceeding the revision limit
- attempting execution without approval

Run them from this directory:

```bash
python ../../scripts/run_agent_tests.py
```