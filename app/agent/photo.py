import base64
import io

from PIL import Image, ImageOps, UnidentifiedImageError

LONGEST_SIDE = 2000
SMALLEST_READABLE = 500  # shorter side in pixels, below which small print is lost
ENLARGE_TO = 1600


def is_small(photo_bytes):
    """True when fine print is probably unreadable, as in a web thumbnail."""
    with Image.open(io.BytesIO(photo_bytes)) as image:
        return min(image.size) < SMALLEST_READABLE


def prepare(photo_bytes):
    """Turn an upload into an upright, reasonably sized JPEG in base64.

    Raises ValueError when the file isn't a photo we can open.
    """
    try:
        image = Image.open(io.BytesIO(photo_bytes))
        image = ImageOps.exif_transpose(image)  # phones store the rotation separately
        if image.mode in ("RGBA", "LA", "P"):
            image = image.convert("RGBA")
            background = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(background, image)
        image = image.convert("RGB")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("This file could not be opened as a photo.") from error
    image.thumbnail((LONGEST_SIDE, LONGEST_SIDE))
    if max(image.size) < ENLARGE_TO:
        # Small print is easier for the model to read when it is enlarged first.
        scale = ENLARGE_TO / max(image.size)
        image = image.resize([round(side * scale) for side in image.size], Image.Resampling.LANCZOS)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return base64.b64encode(out.getvalue()).decode()
