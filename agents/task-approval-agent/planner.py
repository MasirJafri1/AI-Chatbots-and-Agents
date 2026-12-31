"""Plan generation for the task approval agent.

Two planners: a deterministic mock for offline use and tests, and a Groq
(LLM) planner for live runs. The mock keeps every run reproducible without
an API key; the Groq planner asks the model for a numbered list of steps.
"""

import os
import re

from dotenv import load_dotenv

load_dotenv()


def mock_plan(task, feedback=""):
    task = (task or "").strip()
    steps = [
        "Analyze the task: " + task,
        "Prepare the inputs needed for: " + task,
        "Carry out the steps for: " + task,
        "Check the outcome of: " + task,
    ]
    if feedback:
        steps.insert(0, "Address the feedback: " + feedback.strip())
    return steps


def groq_plan(task, feedback=""):
    from langchain_core.messages import HumanMessage
    from langchain_groq import ChatGroq

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY is not set")
    llm = ChatGroq(model="llama-3.3-70b-versatile", api_key=api_key)
    prompt = "Break this task into a short numbered list of concrete steps.\nTask: " + task.strip()
    if feedback:
        prompt += "\nRevise the plan based on this feedback: " + feedback.strip()
    prompt += "\nReturn only the numbered list, one step per line."
    content = llm.invoke([HumanMessage(content=prompt)]).content
    steps = []
    for line in str(content).splitlines():
        line = line.strip()
        match = re.match(r"^(?:\d+[.)]|-)\s+(.+)$", line)
        if match:
            steps.append(match.group(1).strip())
    if not steps:
        steps = [str(content).strip()]
    return steps