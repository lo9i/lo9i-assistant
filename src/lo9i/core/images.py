"""Images as the model gets them: no larger than models look at, and small enough that several fit in a request.

Models scale an image down to about 1568 pixels on its long edge (Anthropic) or 2048 (OpenAI) anyway, so a
full-size screenshot costs megabytes of request for nothing, and some APIs refuse a request past a few megabytes
(GitHub Copilot answers 413). The file on disk stays as it was sent. Fitting is deterministic, so an earlier image
is sent the same on every call and the prompt cache keeps hitting. One in a format models don't take (an iPhone's HEIC,
a TIFF) is sent as a JPEG or a PNG.
"""

from io import BytesIO
from pathlib import Path

from PIL import ExifTags, Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

register_heif_opener()

MAX_EDGE = 1568
MAX_BYTES = 500_000
_JPEG_QUALITY = 85
# The formats every model takes, as Pillow names them. MPO is a JPEG with more pictures after it, as iPhones write.
_MODEL_TYPES = {
    "JPEG": "image/jpeg",
    "MPO": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
}
# Photos, which a PNG would only make larger.
_PHOTOS = frozenset({"JPEG", "MPO", "HEIF"})
# EXIF orientations of a photo turned a quarter.
_SIDEWAYS = frozenset({5, 6, 7, 8})


class UnreadableImageError(Exception):
    """Not an image, or a broken one."""


def fit(data: bytes, media_type: str) -> tuple[bytes, str]:
    """The image and its media type, scaled down to `MAX_EDGE` and, when still over `MAX_BYTES`, as a JPEG.
    One within both in a format models take, or one Pillow can't read (an SVG, a broken file), is returned as it is."""
    try:
        return _fitted(data)
    except (OSError, ValueError, Image.DecompressionBombError):
        return data, media_type


def fit_whole(data: bytes) -> tuple[bytes, str]:
    """As `fit`, its type told from its content, but one that can't be read to its end raises UnreadableImageError: a
    broken image makes an API refuse every request of the conversation that holds it."""
    try:
        size(data, whole=True)
        return _fitted(data)
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as e:
        raise UnreadableImageError(str(e)) from e


def is_image(path: Path) -> bool:
    """Whether Pillow knows its format, by its first bytes."""
    try:
        with Image.open(path):
            return True
    except UnidentifiedImageError:
        return False
    except Image.DecompressionBombError:
        return True


def size(data: bytes, whole: bool = False) -> tuple[int, int]:
    """Its width and height in pixels, as it's shown (a photo taken sideways says so in its EXIF data); `whole`
    decodes all of it too, which fails for a broken one."""
    with Image.open(BytesIO(data)) as image:
        if whole:
            image.load()
        width, height = image.size
        return (height, width) if image.getexif().get(ExifTags.Base.Orientation, 1) in _SIDEWAYS else (width, height)


def as_jpeg(image: Image.Image) -> bytes:
    return _encoded(_opaque(image), "JPEG", quality=_JPEG_QUALITY)


def _fitted(data: bytes) -> tuple[bytes, str]:
    image = Image.open(BytesIO(data))
    taken = _MODEL_TYPES.get(image.format or "")
    if taken and max(image.size) <= MAX_EDGE and len(data) <= MAX_BYTES:
        return data, taken
    is_photo = image.format in _PHOTOS
    # A photo's orientation is in its EXIF data, which the encoded copy doesn't keep.
    image = ImageOps.exif_transpose(image)
    image.thumbnail((MAX_EDGE, MAX_EDGE))
    if not is_photo and len(png := _encoded(image, "PNG")) <= MAX_BYTES:
        return png, "image/png"
    return as_jpeg(image), "image/jpeg"


def _encoded(image: Image.Image, format: str, **options: int) -> bytes:
    out = BytesIO()
    image.save(out, format, **options)
    return out.getvalue()


def _opaque(image: Image.Image) -> Image.Image:
    """JPEG has no transparency: transparent parts become white, as an image viewer shows them."""
    if image.mode not in ("RGBA", "LA", "PA") and "transparency" not in image.info:
        return image.convert("RGB")
    rgba = image.convert("RGBA")
    white = Image.new("RGB", rgba.size, "white")
    white.paste(rgba, mask=rgba.getchannel("A"))
    return white
