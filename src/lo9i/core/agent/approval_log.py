"""The approvals asked of the owner and how each was answered (core/approval_log/), for Settings → System's
Approvals and the assistant's list_approvals."""

from lo9i.core.agent.base import ServiceBase
from lo9i.core.approval_log.records import Approval, Source, Status

__all__ = ["Approval", "ApprovalLogMixin", "ApprovalSource", "ApprovalStatus"]

ApprovalSource = Source
ApprovalStatus = Status


class ApprovalLogMixin(ServiceBase):
    async def list_approvals(self, limit: int = 50, status: Status | None = None) -> list[Approval]:
        """The newest first, only those with `status` when given."""
        return await self._storage.approvals.listed(limit, status or "")
