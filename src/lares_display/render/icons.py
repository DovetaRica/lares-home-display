import math


def draw_icon(draw, name, box, ink=0, paper=255):
    """Small vector-like primitives, scaled before 1-bit rasterization."""
    x, y, right, bottom = box
    size = min(right - x, bottom - y)
    def points(values):
        return [(x + a * size / 100, y + b * size / 100) for a, b in values]
    def line(values):
        draw.line(points(values), fill=ink, width=max(3, round(size / 14)), joint="curve")
    def ellipse(values):
        draw.ellipse(points(values), fill=paper, outline=ink, width=max(3, round(size / 14)))
    if name == "sun":
        ellipse([(28,28),(72,72)])
        for angle in range(0, 360, 45):
            a = math.radians(angle)
            line([(50+33*math.cos(a),50+33*math.sin(a)),(50+47*math.cos(a),50+47*math.sin(a))])
    elif name in ("cloud", "rain"):
        ellipse([(8,42),(52,78)]); ellipse([(26,20),(72,70)]); ellipse([(55,39),(94,78)])
        draw.rectangle(points([(26,50),(77,72)]), fill=paper)
        line([(22,78),(79,78)])
        if name == "rain":
            for a in (25,50,75): line([(a,86),(a-5,99)])
    elif name == "warning":
        line([(50,7),(95,88),(5,88),(50,7)])
        line([(50,33),(50,61)]); ellipse([(47,71),(53,77)])
    elif name == "home":
        line([(5,48),(50,10),(95,48)]); line([(18,43),(18,88),(82,88),(82,43)])
        line([(42,88),(42,61),(61,61),(61,88)])
    elif name == "light":
        ellipse([(23,10),(77,66)]); line([(35,68),(65,68)]); line([(35,80),(65,80)])
    elif name == "person":
        ellipse([(35,8),(65,38)]); line([(20,88),(20,62),(40,47),(60,47),(80,62),(80,88)])
