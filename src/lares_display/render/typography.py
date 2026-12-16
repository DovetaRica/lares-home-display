from pathlib import Path

from PIL import ImageFont


class Typography:
    """One family, two weights, four shared sizes."""
    def __init__(self, regular=None, bold=None, sizes=None):
        self.sizes = {"title": 42, "primary": 30, "body": 22, "section": 18, **(sizes or {})}
        self.paths = {"regular": regular, "bold": bold or regular}
        for path in self.paths.values():
            if path and not Path(path).is_file():
                raise FileNotFoundError("Configured font path does not exist; set LARES_FONT_REGULAR/BOLD")
        self.cache = {}

    def font(self, level="body", bold=False):
        key = (level, bold)
        if key not in self.cache:
            size, path = self.sizes[level], self.paths["bold" if bold else "regular"]
            self.cache[key] = ImageFont.truetype(str(path), size) if path else ImageFont.load_default(size=size)
        return self.cache[key]
