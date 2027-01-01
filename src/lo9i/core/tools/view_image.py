"""Looking at an image or a video on this computer: bash gives the model only text. The image is saved as an upload,
scaled down, and the result's artifact refers to it, as the images MCP tools return: it reaches the model when it's
called (core/attachments.py), in a user message after the result where the provider takes none in results, and never
sits in the checkpoint; the apps show the result's text, and the image under Attachments."""

import asyncio
from pathlib import Path

from langchain_core.tools import tool
from langgraph.prebuilt import ToolRuntime

from lo9i.core import images, uploads, videos
from lo9i.core.attachments import Attachment, Block, reference
from lo9i.core.config import settings
from lo9i.core.context import Context, require_store
from lo9i.core.sandbox import container
from lo9i.core.sandbox import setting as sandbox_setting
from lo9i.core.tools.registry import register

_FRAMES = 9
_SUFFIXES = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}


class _CannotViewError(Exception):
    """Why the file can't be shown, for the model."""


@register("terminal", subagents=True, free_when_tainted=True)
@tool(response_format="content_and_artifact")
async def view_image(
    path: str, runtime: ToolRuntime[Context], frames: int = _FRAMES, start: float = 0, end: float | None = None
) -> tuple[str, list[Block]]:
    """Look at an image or video file on this computer: you see the picture itself. Use it for any image (jpg, png,
    gif, webp, heic) or video (mov, mp4, webm, mkv...) instead of bash, whose output is only text; no need to extract
    a video's frames yourself. A video comes as one contact sheet of evenly spaced frames, each with its time; to look
    closer, call it again with a shorter `start` to `end`, or with frames=1 for the one at `start`.

    Args:
        path: The file, absolute, from ~ or relative to the workspace directory.
        frames: Video only: how many frames, 1 to 16.
        start: Video only: where to start, in seconds.
        end: Video only: where to end, in seconds; its end when left out.
    """
    sandboxed = await sandbox_setting.enabled(require_store(runtime.store))
    try:
        return await asyncio.to_thread(_view, path, sandboxed, frames, start, end)
    except (_CannotViewError, videos.VideoError) as e:
        return f"Can't show {path}: {e}.", []
    except OSError as e:
        return f"Can't read {path}: {e.strerror or e}.", []


def _view(path: str, sandboxed: bool, frames: int, start: float, end: float | None) -> tuple[str, list[Block]]:
    file = _located(path, sandboxed)
    if not file.exists():
        raise _CannotViewError("there's no such file")
    if not file.is_file():
        raise _CannotViewError("it isn't a file")
    return _image(file) or _video(file, frames, start, end)


def _located(path: str, sandboxed: bool) -> Path:
    """Relative to the workspace, where bash starts. With the bash sandbox on, only what its commands could read, by
    the path they see it at, and the files of conversations."""
    workspace = Path(settings.workspace_dir).expanduser().resolve()
    if not sandboxed:
        return (workspace / Path(path).expanduser()).resolve()
    mounted = Path(container.MOUNTED)
    asked = Path(path).expanduser()
    inside = asked.relative_to(mounted) if asked.is_relative_to(mounted) else asked
    file = (workspace / inside).resolve()
    if not any(file.is_relative_to(root) for root in (workspace, uploads.absolute("").resolve())):
        raise _CannotViewError("the sandbox is on, so only files in the workspace can be read")
    return file


def _image(file: Path) -> tuple[str, list[Block]] | None:
    """None when it isn't an image."""
    if not images.is_image(file):
        return None
    original = file.read_bytes()
    try:
        data, media_type = images.fit_whole(original)
    except images.UnreadableImageError as e:
        raise _CannotViewError(f"the image is broken ({e})") from e
    (width, height), shown = images.size(original), images.size(data)
    scaled = f", scaled down to {shown[0]}x{shown[1]}" if max(shown) < max(width, height) else ""
    name = file.name if data == original else file.stem + _SUFFIXES[media_type]
    return f"{file.name}: image, {width}x{height}{scaled}.", [reference(Attachment(name, media_type, data))]


def _video(file: Path, frames: int, start: float, end: float | None) -> tuple[str, list[Block]]:
    try:
        video = videos.sample(file, frames, start, end)
    except videos.VideoError as e:
        raise _CannotViewError(f"it isn't an image, and {e}") from e
    sheet = Attachment(f"{file.stem} frames.jpg", "image/jpeg", videos.contact_sheet(video.frames))
    times = ", ".join(videos.timestamp(f.at) for f in video.frames)
    about = f"{file.name}: video, {video.width}x{video.height}, {videos.timestamp(video.duration)} long."
    return f"{about} The image has its frames at {times}, left to right, then down.", [reference(sheet)]
