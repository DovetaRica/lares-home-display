from io import BytesIO
import os
from pathlib import Path
import tempfile

from .base import DisplaySink


def atomic_write(path: Path, data: bytes):
    """Retain the newspaper project's fsync + atomic replacement semantics."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def png_bytes(image):
    buffer = BytesIO(); image.save(buffer, format="PNG")
    return buffer.getvalue()


class PreviewDisplay(DisplaySink):
    def __init__(self, path, resolution=(800,480)):
        self.path, self.resolution = Path(path), tuple(resolution)

    def show(self, image, *, full=False):
        if image.mode != "1" or image.size != self.resolution:
            raise ValueError("Preview must match configured resolution and be mode 1")
        atomic_write(self.path, png_bytes(image))
        return {"path": str(self.path), "full": full}
