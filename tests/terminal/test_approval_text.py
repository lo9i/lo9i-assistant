from lo9i_terminal import i18n
from lo9i_terminal.approval_text import approval_title, approval_why, call_lines, outside_note, summary_lines

_CALL = {
    "server": "billing",
    "tool": "create_invoice",
    "does": "Issue an invoice.",
    "arguments": [],
    "why": "asks_first",
}
_REQUEST = {"tool": "mcp__billing__create_invoice", "command": "{}", "reason": "asks", "call": _CALL}


def test_an_mcp_tools_call_reads_in_words() -> None:
    assert approval_title(_REQUEST) == "Approve create_invoice from billing?"
    assert approval_why(_REQUEST) == "billing asks before each use of this tool."
    assert call_lines(_CALL) == ["Issue an invoice.", "No arguments: it runs with its defaults."]
    given = {**_CALL, "arguments": [{"name": "customer", "about": "Its id or CUIT", "value": "acme"}]}
    assert call_lines(given) == ["Issue an invoice.", "• customer: acme (Its id or CUIT)"]


def test_it_reads_in_spanish_and_other_requests_keep_their_tool_and_reason() -> None:
    i18n.use("es")
    try:
        assert approval_title(_REQUEST) == "¿Aprobar create_invoice de billing?"
        assert approval_title({"tool": "bash", "reason": "recursive delete"}) == "¿Aprobar bash?"
        assert approval_why({"tool": "bash", "reason": "recursive delete"}) == "recursive delete"
    finally:
        i18n.use("en")


def test_a_call_with_a_summary_reads_in_words_with_the_outside_warning() -> None:
    summary = {"action": "bash", "subject": "", "lines": [{"label": "command", "value": "rm -r build"}]}
    request = {"tool": "bash", "command": "rm -r build", "reason": "read", "summary": summary, "outside": "web_extract"}
    assert approval_title(request) == "Run a command on this computer?"
    assert approval_why(request) == ""
    assert summary_lines(request) == ["• Command: rm -r build"]
    assert outside_note(request).startswith("⚠ This was written after reading output from web_extract.")
    assert outside_note({"tool": "bash"}) == ""


def test_a_flagged_command_says_what_its_for_and_why_it_asks_first() -> None:
    summary = {
        "action": "bash",
        "subject": "",
        "purpose": "Frees disk space before the backup.",
        "flagged": "recursive delete",
        "lines": [{"label": "command", "value": "rm -r build"}],
    }
    assert summary_lines({"tool": "bash", "summary": summary}) == [
        "What for: Frees disk space before the backup.",
        "Why it asks: recursive delete",
        "• Command: rm -r build",
    ]


def test_a_restart_says_what_it_does_and_what_its_for() -> None:
    summary = {"action": "restart_daemon", "subject": "", "purpose": "Load the approval fix", "lines": []}
    request = {"tool": "restart_daemon", "command": "", "reason": "read", "summary": summary, "tainted": True}
    i18n.use("es")
    try:
        assert approval_title(request) == "¿Reiniciar lo9i para cargar los cambios?"
        assert approval_why(request) == "Espera a que terminen las ejecuciones en curso, incluida esta respuesta."
        assert summary_lines(request) == ["Para qué: Load the approval fix"] and outside_note(request) == ""
    finally:
        i18n.use("en")
