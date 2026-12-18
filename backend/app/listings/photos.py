"""Photo upload handling. Uploads are never trusted: the bytes are decoded with Pillow, the format is judged
from the content (not the file name), and the image is re-encoded. That strips EXIF data such as GPS location."""
import io
import os
import uuid

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError

from ..utils.errors import ApiError

Image.MAX_IMAGE_PIXELS = 25_000_000  # decompression-bomb guard
MAX_SIDE = 1600
FORMATS = {"JPEG": ".jpg", "PNG": ".png"}


def process_upload(storage):
    """Validate one uploaded file. Returns (bytes_to_save, extension)."""
    limit = current_app.config["MAX_PHOTO_BYTES"]
    raw = storage.stream.read(limit + 1)
    if len(raw) > limit:
        raise ApiError("photo_too_large", "Each photo must be 2 MB or smaller.", 413)
    if not raw:
        raise ApiError("invalid_photo", "One of the photos is empty.")
    try:
        img = Image.open(io.BytesIO(raw))
        fmt = img.format
        if fmt not in FORMATS:
            raise ApiError("invalid_photo", "Photos must be JPG or PNG images.")
        img.load()
    except ApiError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError):
        raise ApiError("invalid_photo", "One of the files is not a valid JPG or PNG image.")
    img = ImageOps.exif_transpose(img)
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    if fmt == "JPEG":
        img.convert("RGB").save(out, "JPEG", quality=85, optimize=True)  # no exif passed, so none is kept
    else:
        img.save(out, "PNG", optimize=True)
    return out.getvalue(), FORMATS[fmt]


def save(data, ext):
    name = uuid.uuid4().hex + ext  # random name: nothing the user typed reaches the file system
    folder = current_app.config["UPLOAD_DIR"]
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "wb") as f:
        f.write(data)
    return name


def delete_files(names):
    for n in names:
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_DIR"], n))
        except OSError:
            pass
