"""The approvals asked of the owner and how each was answered (core/approval_log/), for Settings → System's
Approvals."""

from typing import Annotated

from fastapi import FastAPI, Query

from lo9i.core.agent import Approval, ApprovalStatus, AssistantService

_MAX = 500


def add_approval_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/approvals")
    async def approvals(
        limit: Annotated[int, Query(ge=1, le=_MAX)] = 50, status: ApprovalStatus | None = None
    ) -> list[Approval]:
        """The newest first, only those with `status` when given. An `approvals` event says one was asked or
        answered."""
        return await service.list_approvals(limit, status)
