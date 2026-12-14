"""The record of every approval lo9i asks the owner for, and how it was answered (`approvals` in lo9i.db): a tool's
call in a conversation, a scheduled job's run or a background subagent (core/tools/approval.py), a coding task started
or stopped, a paired device's request to run code here (core/mcp/owner_approval.py), and the calls approved without
asking because the user approved their tool for the session. Each request and each answer is also a line in the
daemon's log. The apps list it (`GET /approvals`, Settings → System's Approvals) and the assistant reads it with
`list_approvals`, so it can say where a request came from."""
