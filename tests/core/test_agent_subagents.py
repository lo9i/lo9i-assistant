"""The subagents a coding agent sends off itself, found in its task's steps: shown beside the conversation as lo9i's own
background subagents are."""

from lo9i.core.agent_tasks.agent_subagents import found
from lo9i.core.agent_tasks.beside import TaskSession, TaskStep, TaskTurn
from lo9i.core.agent_tasks.records import Status

_SESSION = TaskSession("s1", "claude-code", "Claude Code", "Fix lint", "/repo", "running", "t0", thread_id="th")


def _turn(status: Status, steps: list[TaskStep], finished_at: str = "") -> TaskTurn:
    return TaskTurn("task1", "fix lint", False, status, "t0", finished_at, steps=steps)


def test_an_agent_call_is_a_subagent_with_its_own_steps_counted():
    steps = [
        TaskStep("tool", tool="Bash", detail="ls", id="b1", at="t1"),
        TaskStep("tool", tool="Agent", detail="Fix lint group 2\nmore", id="a1", at="t2"),
        TaskStep("text", text="looking", within="a1"),
        TaskStep("tool", tool="Read", detail="x.py", id="r1", within="a1", at="t3"),
        TaskStep("result", text="ok", tool="Read", id="r1", within="a1"),
        TaskStep("tool", tool="Edit", detail="x.py", id="e1", within="a1", at="t4"),
    ]
    [subagent] = found(_SESSION, [_turn("running", steps)])
    assert (subagent.id, subagent.title, subagent.status, subagent.steps, subagent.step) == (
        "a1",
        "Fix lint group 2",
        "running",
        2,
        "Edit: x.py",
    )
    assert (subagent.thread_id, subagent.session_id, subagent.task_id, subagent.started_at) == (
        "th",
        "s1",
        "task1",
        "t2",
    )


def test_answered_it_is_done_or_failed_and_left_unanswered_where_its_task_ended():
    steps = [
        TaskStep("tool", tool="Agent", detail="one", id="a1", at="t1"),
        TaskStep("result", text="fixed", tool="Agent", id="a1", at="t5"),
        TaskStep("tool", tool="Task", detail="two", id="a2", at="t2"),
        TaskStep("result", text="Error: boom", tool="Task", id="a2", at="t6"),
        TaskStep("tool", tool="Agent", detail="three", id="a3", at="t3"),
    ]
    subagents = found(_SESSION, [_turn("stopped", steps, finished_at="t9")])
    assert [(s.status, s.ended_at) for s in subagents] == [("done", "t5"), ("failed", "t6"), ("stopped", "t9")]


def test_any_call_whose_steps_another_agent_took_counts_and_plain_calls_dont():
    steps = [
        TaskStep("tool", tool="Bash", detail="ls", id="b1"),
        TaskStep("tool", tool="delegate", detail="review", id="d1"),
        TaskStep("tool", tool="Read", id="r1", within="d1"),
    ]
    assert [s.id for s in found(_SESSION, [_turn("running", steps)])] == ["d1"]
