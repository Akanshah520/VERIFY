import base64
import io

from PIL import Image, ImageOps, UnidentifiedImageError

LONGEST_SIDE = 2000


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
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)
    return base64.b64encode(out.getvalue()).decode()
