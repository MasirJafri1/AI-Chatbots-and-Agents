import sqlite3
import unittest

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from graph import build_graph, initial_state
from planner import mock_plan


def make_app():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    return build_graph(planner=mock_plan, checkpointer=SqliteSaver(conn))


def pending_value(app, config):
    snapshot = app.get_state(config)
    for task in snapshot.tasks:
        if task.interrupts:
            return task.interrupts[0].value
    return None


def resume(app, config, decision, feedback="", fingerprint=None):
    payload = {"decision": decision, "feedback": feedback}
    if fingerprint is None:
        value = pending_value(app, config)
        if value is not None and value.get("plan_fingerprint"):
            payload["plan_fingerprint"] = value["plan_fingerprint"]
    elif fingerprint:
        payload["plan_fingerprint"] = fingerprint
    return app.invoke(Command(resume=payload), config)


class ApprovalTests(unittest.TestCase):
    def test_approval_and_simulated_execution(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t1"}}
        app.invoke(initial_state("Write a guide"), config)
        value = pending_value(app, config)
        self.assertIsNotNone(value)
        self.assertEqual(len(value["plan"]), 4)
        resume(app, config, "approve")
        final = app.get_state(config).values
        self.assertEqual(final["status"], "executed")
        self.assertEqual(len(final["execution_log"]), 4)
        self.assertIn("Write a guide", final["report"])

    def test_rejection(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t2"}}
        app.invoke(initial_state("Write a guide"), config)
        resume(app, config, "reject")
        final = app.get_state(config).values
        self.assertEqual(final["status"], "rejected")
        self.assertEqual(final["execution_log"], [])

    def test_requesting_changes(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t3"}}
        app.invoke(initial_state("Write a guide"), config)
        first = pending_value(app, config)["plan"]
        resume(app, config, "revise", "Make it shorter")
        second = pending_value(app, config)["plan"]
        self.assertNotEqual(first, second)
        self.assertEqual(app.get_state(config).values["revision_count"], 1)
        resume(app, config, "approve")
        final = app.get_state(config).values
        self.assertEqual(final["status"], "executed")

    def test_resuming_an_interrupted_workflow(self):
        conn = sqlite3.connect(":memory:", check_same_thread=False)
        checkpointer = SqliteSaver(conn)
        app1 = build_graph(planner=mock_plan, checkpointer=checkpointer)
        config = {"configurable": {"thread_id": "t4"}}
        app1.invoke(initial_state("Write a guide"), config)
        app2 = build_graph(planner=mock_plan, checkpointer=checkpointer)
        value = pending_value(app2, config)
        self.assertIsNotNone(value)
        self.assertEqual(value["task"], "Write a guide")
        resume(app2, config, "approve")
        final = app2.get_state(config).values
        self.assertEqual(final["status"], "executed")

    def test_invalid_user_input(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t5"}}
        app.invoke(initial_state("Write a guide"), config)
        resume(app, config, "maybe")
        value = pending_value(app, config)
        self.assertIsNotNone(value)
        self.assertEqual(app.get_state(config).values["execution_log"], [])
        resume(app, config, "approve")
        final = app.get_state(config).values
        self.assertEqual(final["status"], "executed")

    def test_exceeding_the_revision_limit(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t6"}}
        app.invoke(initial_state("Write a guide"), config)
        for _ in range(4):
            self.assertIsNotNone(pending_value(app, config))
            resume(app, config, "revise", "Try again")
        final = app.get_state(config).values
        self.assertEqual(final["status"], "revision_limit")
        self.assertEqual(final["execution_log"], [])

    def test_execution_without_approval(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t7"}}
        app.invoke(initial_state("Write a guide"), config)
        state = app.get_state(config).values
        self.assertEqual(state["execution_log"], [])
        self.assertNotEqual(state["status"], "executed")
        self.assertIsNotNone(pending_value(app, config))

    def test_stale_approval_does_not_execute(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t8"}}
        app.invoke(initial_state("Write a guide"), config)
        first = pending_value(app, config)
        stale = first["plan_fingerprint"]
        resume(app, config, "revise", "Make it shorter")
        second = pending_value(app, config)
        self.assertNotEqual(first["plan"], second["plan"])
        resume(app, config, "approve", fingerprint=stale)
        self.assertIsNotNone(pending_value(app, config))
        self.assertNotEqual(app.get_state(config).values["status"], "executed")
        resume(app, config, "approve")
        self.assertEqual(app.get_state(config).values["status"], "executed")

    def test_planning_failure_can_resume(self):
        calls = {"n": 0}

        def flaky_planner(task, feedback):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("Groq API unavailable")
            return mock_plan(task, feedback)

        conn = sqlite3.connect(":memory:", check_same_thread=False)
        app = build_graph(planner=flaky_planner, checkpointer=SqliteSaver(conn))
        config = {"configurable": {"thread_id": "t9"}}
        app.invoke(initial_state("Write a guide"), config)
        value = pending_value(app, config)
        self.assertTrue(value.get("planning_failed"))
        self.assertEqual(app.get_state(config).values["status"], "planning_failed")
        resume(app, config, "retry")
        self.assertIsNotNone(pending_value(app, config))
        self.assertEqual(app.get_state(config).values["revision_count"], 0)
        resume(app, config, "approve")
        self.assertEqual(app.get_state(config).values["status"], "executed")

    def test_approval_without_fingerprint_does_not_execute(self):
        app = make_app()
        config = {"configurable": {"thread_id": "t10"}}
        app.invoke(initial_state("Write a guide"), config)
        resume(app, config, "approve", fingerprint="")
        self.assertIsNotNone(pending_value(app, config))
        self.assertNotEqual(app.get_state(config).values["status"], "executed")
        resume(app, config, "approve")
        self.assertEqual(app.get_state(config).values["status"], "executed")

    def test_approval_during_planning_failure_does_not_execute(self):
        calls = {"n": 0}

        def flaky_planner(task, feedback):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("Groq API unavailable")
            return mock_plan(task, feedback)

        conn = sqlite3.connect(":memory:", check_same_thread=False)
        app = build_graph(planner=flaky_planner, checkpointer=SqliteSaver(conn))
        config = {"configurable": {"thread_id": "t11"}}
        app.invoke(initial_state("Write a guide"), config)
        value = pending_value(app, config)
        self.assertTrue(value.get("planning_failed"))
        resume(app, config, "approve", fingerprint="")
        self.assertEqual(app.get_state(config).values["status"], "planning_failed")
        self.assertTrue(pending_value(app, config).get("planning_failed"))
        resume(app, config, "retry")
        self.assertIsNotNone(pending_value(app, config))
        resume(app, config, "approve")
        self.assertEqual(app.get_state(config).values["status"], "executed")

    def test_retry_preserves_revision_feedback(self):
        seen = []
        calls = {"n": 0}

        def recording_planner(task, feedback):
            calls["n"] += 1
            seen.append(feedback)
            if calls["n"] == 2:
                raise RuntimeError("Groq API unavailable")
            return mock_plan(task, feedback)

        conn = sqlite3.connect(":memory:", check_same_thread=False)
        app = build_graph(planner=recording_planner, checkpointer=SqliteSaver(conn))
        config = {"configurable": {"thread_id": "t12"}}
        app.invoke(initial_state("Write a guide"), config)
        resume(app, config, "revise", "Make it shorter")
        value = pending_value(app, config)
        self.assertTrue(value.get("planning_failed"))
        self.assertEqual(app.get_state(config).values["revision_count"], 1)
        resume(app, config, "retry")
        self.assertEqual(app.get_state(config).values["feedback"], "Make it shorter")
        self.assertEqual(app.get_state(config).values["revision_count"], 1)
        self.assertEqual(seen[2], "Make it shorter")
        self.assertIsNotNone(pending_value(app, config))
        resume(app, config, "approve")
        self.assertEqual(app.get_state(config).values["status"], "executed")


if __name__ == "__main__":
    unittest.main()