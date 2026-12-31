"""Turns an uploaded photo into what actually gets stored: a
reasonably-sized display image and a thumbnail, correctly oriented, with
EXIF (including GPS) stripped. Deliberately doesn't keep the original
upload around - phone photos are routinely 10-20MB, and there's no product
reason to retain that once a normalized copy exists.
"""

import io
from dataclasses import dataclass
from typing import Optional

from PIL import Image, ImageOps

MAX_DISPLAY_DIMENSION = 2048
THUMBNAIL_DIMENSION = 400

# Content-type -> Pillow format name. Deliberately a fixed allowlist rather
# than trusting/sniffing the upload - anything else is rejected outright.
ALLOWED_CONTENT_TYPES = {
    "image/jpeg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}


class InvalidImageError(ValueError):
    pass


@dataclass
class ProcessedImage:
    display_bytes: bytes
    thumbnail_bytes: bytes
    content_type: str
    width: int
    height: int


def _save(image: Image.Image, fmt: str) -> bytes:
    buf = io.BytesIO()
    save_kwargs = {"quality": 85, "optimize": True} if fmt == "JPEG" else {}
    # No `exif=`/`icc_profile=` kwarg here is what actually strips metadata -
    # Pillow only embeds EXIF/ICC in the output if explicitly told to via
    # those kwargs, regardless of what `image.info` carries from the source.
    image.save(buf, format=fmt, **save_kwargs)
    return buf.getvalue()


def process_upload(data: bytes, content_type: Optional[str]) -> ProcessedImage:
    fmt = ALLOWED_CONTENT_TYPES.get(content_type or "")
    if fmt is None:
        raise InvalidImageError(
            f"Unsupported image type: {content_type or 'unknown'}. "
            f"Allowed: {', '.join(ALLOWED_CONTENT_TYPES)}"
        )

    try:
        # Only these decoders ever see an upload, whatever its content type says.
        image = Image.open(io.BytesIO(data), formats=list(ALLOWED_CONTENT_TYPES.values()))
        image.load()  # decode fully now, so a truncated/corrupt upload fails here
    except Exception as exc:
        raise InvalidImageError("File is not a valid image") from exc

    image = ImageOps.exif_transpose(image)  # bakes in the correct orientation

    if fmt == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")

    display = image.copy()
    display.thumbnail((MAX_DISPLAY_DIMENSION, MAX_DISPLAY_DIMENSION))

    thumbnail = image.copy()
    thumbnail.thumbnail((THUMBNAIL_DIMENSION, THUMBNAIL_DIMENSION))

    return ProcessedImage(
        display_bytes=_save(display, fmt),
        thumbnail_bytes=_save(thumbnail, fmt),
        content_type=content_type,
        width=display.width,
        height=display.height,
    )
