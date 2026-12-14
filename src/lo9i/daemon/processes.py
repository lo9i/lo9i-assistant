"""lo9i's processes (core/processes/), for Settings → System's Processes: the tree, and ending one of them."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from lo9i.core.agent import AssistantService, DaemonProcessError, Ended, NotOursError, ProcessTree
from lo9i.core.i18n import message


class KillRequest(BaseModel):
    """When the process started, as the tree gave it: a pid another process took since is refused."""

    started_at: float


def add_process_routes(app: FastAPI, service: AssistantService) -> None:
    @app.get("/system/processes")
    async def processes() -> ProcessTree:
        """The daemon and every process it started, and the coding agents' workers and theirs, in the tree's order."""
        return await service.processes()

    @app.post("/system/processes/{pid}/kill")
    async def kill_process(pid: int, body: KillRequest) -> Ended:
        """SIGTERM, then SIGKILL for it and what it started after a few seconds. 403: the daemon itself; 404: not
        one of lo9i's processes now."""
        try:
            return await service.end_process(pid, body.started_at)
        except DaemonProcessError as e:
            raise HTTPException(403, message(e)) from e
        except NotOursError as e:
            raise HTTPException(404, message(e)) from e
