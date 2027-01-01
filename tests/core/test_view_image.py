"""The view_image tool: an image or a video's frames on disk reach the model as an image, and history keeps only the
result's text and a reference."""

import base64
import json
from io import BytesIO
from pathlib import Path
from typing import Any, cast

import av
import pytest
from PIL import Image

from lo9i.core import images, uploads, videos
from lo9i.core.agent import AssistantService
from lo9i.core.config import settings
from lo9i.core.conversation.display import shown
from lo9i.core.events import ToolFinished
from lo9i.core.sandbox import setting
from tests.conftest import collect

_SECONDS, _RATE = 4, 10


@pytest.fixture
def workspace(isolated_settings) -> Path:
    folder = Path(settings.workspace_dir)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _photo(path: Path, size: tuple[int, int] = (3000, 2000), color: str = "red", **options: Any) -> Path:
    Image.new("RGB", size, color).save(path, **options)
    return path


def _clip(path: Path, size: tuple[int, int] = (320, 180)) -> Path:
    """Its first half red, its second blue."""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=_RATE)
        stream.width, stream.height, stream.pix_fmt = *size, "yuv420p"
        for i in range(_SECONDS * _RATE):
            color = "red" if i < _SECONDS * _RATE / 2 else "blue"
            out.mux(stream.encode(av.VideoFrame.from_image(Image.new("RGB", size, color))))
        out.mux(stream.encode())
    return path


async def _viewed(service, script, **arguments: Any) -> tuple[str, list[dict[str, Any]], str]:
    """The tool's text, the content of the last message the model got after it, and the conversation."""
    script.call("view_image", **arguments).reply("I see it.")
    session = await service.session("u", "cli")
    events = await collect(service.send(session, "look at it"))
    [finished] = [e for e in events if isinstance(e, ToolFinished)]
    return finished.output, cast(list[dict[str, Any]], script.requests[-1][-1].content), session.thread_id


def _sent_image(content: list[dict[str, Any]]) -> Image.Image:

    [block] = [b for b in content if isinstance(b, dict) and b["type"] == "image"]
    image = Image.open(BytesIO(base64.b64decode(block["base64"])))
    assert Image.MIME[image.format or ""] == block["mime_type"]
    return image


def _is(pixel: Any, color: str) -> bool:
    red, _, blue = pixel[:3]
    return red > 180 and blue < 80 if color == "red" else blue > 180 and red < 80


async def test_the_model_gets_the_image_scaled_down_and_history_only_its_name(service, script, workspace):
    _photo(workspace / "cat.jpg")
    output, content, thread_id = await _viewed(service, script, path="cat.jpg")
    assert output == "cat.jpg: image, 3000x2000, scaled down to 1568x1045."
    assert _sent_image(content).size == (1568, 1045)
    messages = (await service._graph.aget_state({"configurable": {"thread_id": thread_id}})).values["messages"]
    assert "base64" not in json.dumps([m.model_dump(mode="json") for m in messages])
    [call] = [m for m in shown(messages) if m.role == "tool"]
    assert (call.text, call.detail, call.output) == ("view_image", "cat.jpg", output)
    [file] = await service.conversation_files("u", thread_id)
    assert (file.name, file.media_type, file.tool) == ("cat.jpg", "image/jpeg", "view_image")


async def test_where_results_take_no_images_it_comes_in_a_message_after_them(
    script, digests, summaries, titles, workspace, monkeypatch
):
    monkeypatch.setattr(settings, "provider", "copilot")
    _photo(workspace / "cat.png", (40, 30))
    async with AssistantService.open() as service:
        _, content, _ = await _viewed(service, script, path="cat.png")
    assert script.requests[-1][-1].type == "human" and script.requests[-1][-2].type == "tool"
    assert _sent_image(content).size == (40, 30)


@pytest.mark.parametrize(("name", "sent"), [("a.webp", "WEBP"), ("a.gif", "GIF"), ("a.heic", "JPEG"), ("a.bmp", "PNG")])
def test_each_format_goes_as_one_models_take(tmp_path, name, sent):
    data, media_type = images.fit_whole(_photo(tmp_path / name, (64, 48)).read_bytes())
    assert (Image.open(BytesIO(data)).format, media_type) == (sent, f"image/{sent.lower()}")


def test_a_photo_taken_sideways_is_sized_as_its_shown(tmp_path):
    exif = Image.Exif()
    exif[0x0112] = 6
    assert images.size(_photo(tmp_path / "a.jpg", (40, 20), exif=exif).read_bytes()) == (20, 40)


async def test_a_video_comes_as_one_sheet_of_its_frames_with_their_times(service, script, workspace):
    _clip(workspace / "clip.mov")
    output, content, _ = await _viewed(service, script, path=str(workspace / "clip.mov"), frames=4)
    assert output.startswith("clip.mov: video, 320x180, 0:04.0 long.")
    assert "0:00.0, 0:01.4, 0:02.7, 0:03.9" in output
    sheet = _sent_image(content).convert("RGB")
    width, height = sheet.size
    corners = [(width // 4, height // 4), (3 * width // 4, height // 4), (width // 4, 3 * height // 4)]
    assert [_is(sheet.getpixel(c), color) for c, color in zip(corners, ("red", "red", "blue"), strict=True)] == [
        True
    ] * 3


def test_part_of_a_video_and_the_frame_at_a_moment(tmp_path):
    clip = _clip(tmp_path / "clip.mp4")
    assert [round(f.at, 1) for f in videos.sample(clip, 3, 1, 2).frames] == [1.0, 1.5, 2.0]
    [frame] = videos.sample(clip, 1, 3).frames
    assert round(frame.at, 1) == 3.0 and _is(frame.image.getpixel((160, 90)), "blue")
    with pytest.raises(videos.VideoError, match=r"0:04\.0 long"):
        videos.sample(clip, 1, 60)


def test_a_sheet_stays_within_what_models_look_at(tmp_path):
    for size in ((1920, 1080), (1080, 1920)):
        frames = [videos.Frame(float(i), Image.new("RGB", size)) for i in range(9)]
        assert max(images.size(videos.contact_sheet(frames))) <= images.MAX_EDGE


async def test_what_cant_be_shown_says_why(service, script, workspace):
    (workspace / "notes.txt").write_text("hello")
    (workspace / "list.m3u8").write_text("#EXTM3U\n#EXTINF:1,\nhttp://127.0.0.1:1/a.ts\n")
    whole = _photo(workspace / "whole.png", (400, 400)).read_bytes()
    (workspace / "broken.png").write_bytes(whole[: len(whole) // 2])
    reasons = {
        "notes.txt": "it isn't an image",
        "list.m3u8": "it isn't an image",
        "broken.png": "the image is broken",
        "gone.png": "there's no such file",
        ".": "it isn't a file",
    }
    for path, reason in reasons.items():
        output, content, _ = await _viewed(service, script, path=path)
        assert output.startswith(f"Can't show {path}: {reason}")
        assert "base64" not in json.dumps(content)


async def test_with_the_sandbox_on_only_the_workspace_and_uploads_are_seen(service, script, workspace, tmp_path):
    await setting.enable(service._storage.store, True)
    _photo(workspace / "in.png", (20, 20))
    _photo(tmp_path / "out.png", (20, 20))
    sent = uploads.absolute(uploads.save("sent.png", (workspace / "in.png").read_bytes()))
    assert (await _viewed(service, script, path="/workspace/in.png"))[0].startswith("in.png: image")
    assert (await _viewed(service, script, path=str(sent)))[0].startswith("sent.png: image")
    assert "the sandbox is on" in (await _viewed(service, script, path=str(tmp_path / "out.png")))[0]
    assert "the sandbox is on" in (await _viewed(service, script, path="/workspace/../out.png"))[0]
