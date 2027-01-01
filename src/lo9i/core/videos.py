"""Frames of a video for the model, which takes images but no video: evenly spaced, as one contact sheet with each
frame's time on it. One image instead of one per frame, since some models say they take a single image per request
(Copilot's `max_prompt_images`), and it costs the tokens of one.

Decoded with PyAV, which carries ffmpeg's libraries, so it works where the ffmpeg command isn't installed.
"""

import math
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import av
import av.container
import av.video
from av.error import FFmpegError
from PIL import Image, ImageDraw, ImageFont

from lo9i.core import images

MAX_FRAMES = 16
# The containers videos come in. Others ffmpeg reads aren't videos on disk: playlists that open other files or
# addresses (HLS, concat), or any text file taken as ANSI art.
_CONTAINERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts,mpeg,mpegvideo,flv,asf,ogg"
_OPTIONS = {"format_whitelist": _CONTAINERS, "protocol_whitelist": "file"}
# Times are floats: a frame this close before the one asked for is it.
_TOLERANCE = 0.001
_GAP = 4


class VideoError(Exception):
    """The file isn't a video, or can't be decoded. The text says why."""


@dataclass
class Frame:
    # Seconds from the start.
    at: float
    image: Image.Image


@dataclass
class Sampled:
    duration: float
    width: int
    height: int
    frames: list[Frame]


def sample(path: Path, count: int, start: float = 0, end: float | None = None) -> Sampled:
    """`count` frames evenly spaced from `start` to `end` (the video's own by default), both included; one frame is
    the one at `start`. Fewer when the video has fewer. Raises VideoError."""
    try:
        with closing(av.open(str(path), options=_OPTIONS)) as container:
            return _sample(container, max(1, min(count, MAX_FRAMES)), max(0.0, start), end)
    except FFmpegError as e:
        raise VideoError(f"it can't be read as a video ({e.strerror})") from e


def contact_sheet(frames: list[Frame]) -> bytes:
    """The frames in rows, left to right, each with its time, as a JPEG within what models look at."""
    width, height = frames[0].image.size
    columns, scale = _layout(len(frames), width, height)
    tile = (max(1, int(width * scale)), max(1, int(height * scale)))
    rows = math.ceil(len(frames) / columns)
    sheet = Image.new("RGB", (_span(tile[0], columns), _span(tile[1], rows)), "black")
    for i, frame in enumerate(frames):
        row, column = divmod(i, columns)
        where = (column * (tile[0] + _GAP), row * (tile[1] + _GAP))
        sheet.paste(_labeled(frame, tile), where)
    return images.as_jpeg(sheet)


def timestamp(seconds: float) -> str:
    """As 1:05.2, the time a frame is shown with."""
    tenths = round(seconds * 10)
    return f"{tenths // 600}:{tenths % 600 // 10:02d}.{tenths % 10}"


def _sample(container: av.container.InputContainer, count: int, start: float, end: float | None) -> Sampled:
    if not container.streams.video:
        raise VideoError("it has no video in it")
    stream = container.streams.video[0]
    stream.thread_type = "AUTO"
    known = container.duration
    duration = known / av.time_base if known else _measured(container, stream)
    last = duration if end is None else min(end, duration)
    if start > last:
        raise VideoError(f"nothing between {start:g}s and {last:g}s: it's {timestamp(duration)} long")
    # One without its duration (a browser's recording) has no index to seek by either: it's read through.
    frames = list(_frames(container, stream, _times(count, start, last), seeks=bool(known)))
    if not frames:
        raise VideoError("no frame of it could be decoded")
    width, height = stream.width, stream.height
    if _turned(frames[0], width, height):
        width, height = height, width
    return Sampled(duration, width, height, frames)


def _turned(frame: Frame, width: int, height: int) -> bool:
    """Whether the frame is shown a quarter turn from how the video is stored."""
    return (frame.image.width > frame.image.height) != (width > height)


def _measured(container: av.container.InputContainer, stream: av.video.VideoStream) -> float:
    """Its duration by its packets' times, without decoding them."""
    times = [float(p.pts * p.time_base) for p in container.demux(stream) if p.pts is not None and p.time_base]
    container.seek(0)
    return max(times, default=0.0) - _origin(container)


def _origin(container: av.container.InputContainer) -> float:
    return (container.start_time or 0) / av.time_base


def _times(count: int, start: float, end: float) -> list[float]:
    if count == 1:
        return [start]
    return [start + i * (end - start) / (count - 1) for i in range(count)]


def _frames(
    container: av.container.InputContainer, stream: av.video.VideoStream, times: list[float], seeks: bool
) -> Iterator[Frame]:
    """The frame at each time, each once."""
    origin, shown = _origin(container), -1.0
    decoded = container.decode(stream)
    for time in times:
        if seeks:
            container.seek(int((origin + time) * av.time_base))
            decoded = container.decode(stream)
        frame = _first_from(decoded, origin + time)
        if frame is None or (at := max(0.0, (frame.time or 0) - origin)) <= shown:
            continue
        shown = at
        yield Frame(at, _upright(frame))


def _first_from(decoded: Iterator[av.VideoFrame], time: float) -> av.VideoFrame | None:
    """The first frame at `time` or later; the last one when the video ends before."""
    last = None
    for last in decoded:
        if (last.time or 0) >= time - _TOLERANCE:
            break
    return last


def _upright(frame: av.VideoFrame) -> Image.Image:
    """Scaled down as it's converted, so several frames of a 4K video don't fill the memory, and turned as a player
    shows it: a phone records sideways and says so."""
    scale = min(1.0, images.MAX_EDGE / max(frame.width, frame.height))
    image = frame.to_image(width=max(1, int(frame.width * scale)), height=max(1, int(frame.height * scale)))
    return image.rotate(frame.rotation, expand=True) if frame.rotation else image


def _layout(count: int, width: int, height: int) -> tuple[int, float]:
    """The columns that leave the frames largest within `images.MAX_EDGE`, the squarest sheet of those, and their
    scale."""

    def _scale(columns: int) -> float:
        rows = math.ceil(count / columns)
        across = (images.MAX_EDGE - _GAP * (columns - 1)) / (columns * width)
        return min(1.0, across, (images.MAX_EDGE - _GAP * (rows - 1)) / (rows * height))

    def _uneven(columns: int) -> int:
        return abs(columns * width - math.ceil(count / columns) * height)

    columns = max(range(1, count + 1), key=lambda n: (_scale(n), -_uneven(n)))
    return columns, _scale(columns)


def _span(edge: int, tiles: int) -> int:
    return edge * tiles + _GAP * (tiles - 1)


def _labeled(frame: Frame, tile: tuple[int, int]) -> Image.Image:
    image = frame.image.convert("RGB").resize(tile)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(max(12, min(tile) // 16))
    text = timestamp(frame.at)
    box = draw.textbbox((4, 4), text, font=font)
    draw.rectangle((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), fill="black")
    draw.text((4, 4), text, fill="white", font=font)
    return image
