import io

import pytest
from PIL import ExifTags, Image

from app.imaging import (
    MAX_DISPLAY_DIMENSION,
    THUMBNAIL_DIMENSION,
    InvalidImageError,
    process_upload,
)
from tests.image_helpers import make_jpeg, make_jpeg_with_gps_and_orientation


def test_rejects_unsupported_content_type():
    with pytest.raises(InvalidImageError):
        process_upload(make_jpeg(), "application/pdf")


def test_rejects_garbage_bytes_claiming_to_be_an_image():
    with pytest.raises(InvalidImageError):
        process_upload(b"this is not an image", "image/jpeg")


def test_produces_display_and_thumbnail_within_size_caps():
    data = make_jpeg(width=800, height=600)
    result = process_upload(data, "image/jpeg")

    display = Image.open(io.BytesIO(result.display_bytes))
    assert max(display.size) <= MAX_DISPLAY_DIMENSION

    thumb = Image.open(io.BytesIO(result.thumbnail_bytes))
    assert max(thumb.size) <= THUMBNAIL_DIMENSION

    assert result.width, result.height == display.size
    assert result.content_type == "image/jpeg"


def test_caps_oversized_images_down_to_max_dimension():
    data = make_jpeg(width=4000, height=3000)
    result = process_upload(data, "image/jpeg")
    assert max(result.width, result.height) == MAX_DISPLAY_DIMENSION


def test_auto_orients_and_strips_exif_and_gps():
    data = make_jpeg_with_gps_and_orientation(width=3000, height=2000)

    # Confirm the fixture actually has what we think it has before testing
    # that processing removes it.
    source = Image.open(io.BytesIO(data))
    source_exif = source.getexif()
    assert source_exif.get(ExifTags.Base.Orientation) == 6
    assert source_exif.get_ifd(ExifTags.IFD.GPSInfo)

    result = process_upload(data, "image/jpeg")

    # Orientation 6 is a 90-degree rotation - a correctly auto-oriented
    # landscape source should come out portrait.
    assert result.width < result.height

    output = Image.open(io.BytesIO(result.display_bytes))
    output_exif = output.getexif()
    assert output_exif.get(ExifTags.Base.Orientation) is None
    assert output_exif.get_ifd(ExifTags.IFD.GPSInfo) == {}

    thumb = Image.open(io.BytesIO(result.thumbnail_bytes))
    thumb_exif = thumb.getexif()
    assert thumb_exif.get_ifd(ExifTags.IFD.GPSInfo) == {}


def test_normalizes_large_photo_to_a_smaller_file():
    """Not a strict guarantee for every possible input, but true for the
    common case (a large, uncompressed-ish source) - the whole point of
    normalizing on upload."""
    data = make_jpeg(width=4000, height=3000)
    result = process_upload(data, "image/jpeg")
    assert len(result.display_bytes) < len(data)


@pytest.mark.parametrize("content_type", ["image/png", "image/webp"])
def test_supports_png_and_webp(content_type):
    fmt = {"image/png": "PNG", "image/webp": "WEBP"}[content_type]
    image = Image.new("RGB", (500, 400), color="green")
    buf = io.BytesIO()
    image.save(buf, format=fmt)

    result = process_upload(buf.getvalue(), content_type)
    assert result.content_type == content_type
    # Round-trips through the same format without error.
    Image.open(io.BytesIO(result.display_bytes)).load()


def test_rejects_other_formats_labelled_as_an_allowed_type():
    buf = io.BytesIO()
    Image.new("RGB", (4, 4)).save(buf, format="TIFF")
    with pytest.raises(InvalidImageError):
        process_upload(buf.getvalue(), "image/jpeg")
