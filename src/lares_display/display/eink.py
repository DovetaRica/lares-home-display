"""Reuse the existing ESP32 pull protocol; no controller is guessed here."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time

from .base import DisplaySink
from .preview import atomic_write, png_bytes

FRAME_FORMAT = "mono-msb-1white-v1"


class FramePublisher(DisplaySink):
    def __init__(self, output: Path, resolution=(800,480)):
        self.output, self.resolution = Path(output), tuple(resolution)
        if self.resolution[0] % 8:
            raise ValueError("Raw framebuffer width must be divisible by 8")
        self.manifest = None
        try:
            candidate = json.loads((self.output / "latest.json").read_text())
            if ((candidate["width"], candidate["height"]) == self.resolution
                    and candidate["format"] == FRAME_FORMAT
                    and candidate["bytes"] == self.resolution[0]*self.resolution[1]//8
                    and re.fullmatch(r"frame-[0-9a-f]{64}\.bin", candidate["file"])
                    and candidate["preview"] == f"preview-{candidate['sha256']}.png"):
                frame = (self.output / candidate["file"]).read_bytes()
                if len(frame) == self.resolution[0]*self.resolution[1]//8 and hashlib.sha256(frame).hexdigest() == candidate["sha256"]:
                    self.manifest = candidate
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def show(self, image, *, full=False):
        if image.mode != "1" or image.size != self.resolution:
            raise ValueError("Frame must match configured resolution and be mode 1")
        frame = image.tobytes()
        expected = self.resolution[0]*self.resolution[1]//8
        if len(frame) != expected:
            raise ValueError("Invalid packed framebuffer length")
        digest = hashlib.sha256(frame).hexdigest()
        file, preview = f"frame-{digest}.bin", f"preview-{digest}.png"
        atomic_write(self.output / file, frame)
        atomic_write(self.output / preview, png_bytes(image))
        manifest = {"width":image.width,"height":image.height,"bytes":len(frame),"format":FRAME_FORMAT,
                    "version":digest,"sha256":digest,"file":file,"preview":preview,
                    "generated_at":datetime.now(timezone.utc).isoformat(),
                    "refresh":{"full_requested":full,"generation":time.time_ns()}}
        atomic_write(self.output / "latest.json", (json.dumps(manifest,indent=2)+"\n").encode())
        self.manifest = manifest
        # Current and recent immutable files survive in-flight client downloads.
        keep = {file,preview}
        cutoff = time.time()-48*3600
        for path in self.output.iterdir():
            try:
                if path.name not in keep and re.fullmatch(r"(?:frame-[0-9a-f]{64}\.bin|preview-[0-9a-f]{64}\.png)",path.name) and path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                pass  # Retention cleanup must not invalidate an already committed frame.
        return manifest


class EinkDisplay(FramePublisher):
    """Only enable the hardware sink with a documented matching driver profile."""
    def __init__(self, output, resolution, hardware):
        if (not hardware.get("confirmed") or tuple(resolution) != (800,480)
                or tuple(hardware.get("resolution", [])) != tuple(resolution)
                or hardware.get("driver") != "GxEPD2_750_GDEY075T7"):
            raise ValueError("E-Ink hardware is unconfirmed or has a different resolution; preview/HTTP frames remain available")
        super().__init__(output,resolution)
