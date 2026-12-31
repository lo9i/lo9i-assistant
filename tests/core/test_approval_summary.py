"""Approvals in plain words (core/tools/summary.py): a tool's own summary, or its arguments as readable lines."""

from typing import cast

import pytest
from langchain_core.tools import tool

from lo9i.core.agent_tasks.service import AgentTasks, CodingAgent
from lo9i.core.agent_tasks.tools import restart_summary, start_summary
from lo9i.core.tools.summary import (
    details,
    first_sentence,
    generic,
    line,
    matched_part,
    readable_tool,
    summarized,
    summary,
    summary_of,
)


@tool
def _plain(name: str, count: int = 0) -> str:
    """A tool without a summary of its own."""
    return name


def test_a_tool_without_a_summary_reads_as_its_arguments_empty_ones_left_out():
    shown = summary_of(_plain, "schedule_job", {"name": "daily", "count": 0, "note": "", "tags": ["a", "b"]})
    assert shown == {
        "action": "tool",
        "subject": "schedule job",
        "lines": [
            {"name": "name", "value": "daily"},
            {"name": "count", "value": "0"},
            {"name": "tags", "value": "a, b"},
        ],
    }


def test_a_tool_with_a_summary_reads_as_it_says():
    summarized(lambda arguments: summary("send_message", [line("to", arguments["channel"])]))(_plain)
    try:
        assert summary_of(_plain, "x", {"channel": "telegram"}) == {
            "action": "send_message",
            "subject": "",
            "lines": [{"label": "to", "value": "telegram"}],
        }
    finally:
        _plain.metadata = {}


def test_what_a_call_is_for_comes_from_its_purpose_argument_before_the_lines():
    shown = summary_of(_plain, "run_it", {"name": "x", "purpose": "Checks the disk before the backup."})
    assert shown["purpose"] == "Checks the disk before the backup."
    assert shown["lines"] == [{"name": "name", "value": "x"}]
    assert "purpose" not in summary_of(_plain, "run_it", {"name": "x"})


def test_a_command_says_what_its_for_and_why_it_asks():
    from lo9i.core.tools.bash import bash

    shown = summary_of(bash, "bash", {"command": "sudo ls", "purpose": "Lists root's files."})
    assert shown["purpose"] == "Lists root's files."
    assert shown["lines"] == [{"label": "command", "value": "sudo ls"}]
    flagged = summary("bash", [line("command", "reboot", whole=True)], purpose="Applies the update.", flagged="sudo")
    assert flagged["flagged"] == "sudo" and flagged["purpose"] == "Applies the update."
    assert "matched" not in flagged


def test_the_part_that_made_it_ask_is_cut_to_a_line_and_keeps_its_place():
    assert matched_part("ls; sudo\n ls", 4, 12) == {"text": "sudo ls", "start": 4, "end": 12}
    long = matched_part("x" * 500, 0, 500)
    assert long is not None and len(long["text"]) == 80 and long["end"] == 500
    assert matched_part("ls", 0, 0) is None


def test_long_values_are_cut_to_a_line_but_a_command_shows_whole():
    long = "word " * 100
    [cut] = generic("t", {"text": long})["lines"]
    assert len(cut["value"]) == 200 and cut["value"].endswith("…") and "\n" not in cut["value"]
    command = "cat <<EOF\n" + long + "\nEOF"
    assert line("command", command, whole=True)["value"] == command


def test_a_label_the_apps_have_no_words_for_is_refused():
    with pytest.raises(ValueError):
        line("nonsense", "x")


def test_a_brief_reads_as_its_first_sentence_and_an_mcp_tool_as_tool_and_server():
    assert first_sentence("Fix the build. Then run the tests.\nMore.") == "Fix the build."
    assert first_sentence("Version 1.2 of the parser") == "Version 1.2 of the parser"
    assert readable_tool("mcp__calendar__add_event") == "add event (calendar)"


class _Tasks:
    def agents(self) -> list[CodingAgent]:
        return [CodingAgent(server="claude-code", name="Claude Code")]


def test_a_coding_task_reads_by_its_agent_folder_and_first_sentence():
    arguments = {
        "agent": "claude-code",
        "repository": "/Users/me/lo9i-assistant-extras",
        "task": "Fix the approval card. It shows raw JSON.",
        "title": "Approval card",
        "follow_up_of": "4c595d29",
    }
    assert start_summary(cast(AgentTasks, _Tasks()), arguments) == {
        "action": "start_task",
        "subject": "Claude Code",
        "lines": [
            {"label": "where", "value": "lo9i-assistant-extras"},
            {"label": "title", "value": "Approval card"},
            {"label": "continues", "value": "4c595d29"},
            {"label": "what", "value": "Fix the approval card."},
        ],
    }


def test_a_restart_reads_as_its_action_with_what_it_loads_when_said():
    assert restart_summary({}) == {"action": "restart_daemon", "subject": "", "lines": []}
    said = restart_summary({"purpose": "Load the approval task's changes"})
    assert said["purpose"] == "Load the approval task's changes"


def test_only_a_call_given_something_has_details():
    assert details({}) == "" and details({"note": None}) == ""
    assert details({"fact": "x"}) == '{\n  "fact": "x"\n}'
