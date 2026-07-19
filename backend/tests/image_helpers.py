"""Generates real image bytes for tests - no fixture files checked into the
repo, and no extra dependency (piexif etc.) beyond Pillow itself."""

import io

from PIL import ExifTags, Image
from PIL.TiffImagePlugin import IFDRational


def make_jpeg(width: int = 800, height: int = 600, color: str = "red") -> bytes:
    image = Image.new("RGB", (width, height), color=color)
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return buf.getvalue()


def make_jpeg_with_gps_and_orientation(width: int = 3000, height: int = 2000) -> bytes:
    """A landscape image tagged as needing a 90-degree rotation
    (Orientation=6) plus GPS coordinates - exercises both auto-orient and
    EXIF/GPS stripping in one fixture."""
    image = Image.new("RGB", (width, height), color="blue")

    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    exif[ExifTags.IFD.GPSInfo] = {
        ExifTags.GPS.GPSLatitudeRef: "N",
        ExifTags.GPS.GPSLatitude: (IFDRational(37, 1), IFDRational(46, 1), IFDRational(0, 1)),
        ExifTags.GPS.GPSLongitudeRef: "W",
        ExifTags.GPS.GPSLongitude: (IFDRational(122, 1), IFDRational(25, 1), IFDRational(0, 1)),
    }

    buf = io.BytesIO()
    image.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()
