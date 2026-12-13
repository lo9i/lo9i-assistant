"""Approvals in plain words (core/tools/summary.py): a tool's own summary, or its arguments as readable lines."""

from typing import cast

import pytest
from langchain_core.tools import tool

from lo9i.core.agent_tasks.service import AgentTasks, CodingAgent
from lo9i.core.agent_tasks.tools import start_summary
from lo9i.core.tools.summary import first_sentence, generic, line, readable_tool, summarized, summary, summary_of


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
