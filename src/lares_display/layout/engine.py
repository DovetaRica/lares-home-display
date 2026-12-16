from dataclasses import dataclass, field
from datetime import datetime
import logging

from .blocks import Block

log = logging.getLogger(__name__)


@dataclass
class Placement:
    block: Block
    bounds: tuple[int, int, int, int]


@dataclass
class Layout:
    placements: list[Placement]
    dropped: list[str] = field(default_factory=list)


class LayoutEngine:
    def __init__(self, width=960, height=640, margin=24, gap=12, header=64, footer=28, adaptive=False):
        self.width, self.height, self.margin, self.gap = width, height, margin, gap
        self.adaptive = adaptive
        self.top, self.bottom = margin + header, height - margin - footer
        if width < 640 or height < 480 or self.bottom <= self.top:
            raise ValueError("Display geometry is too small for this typography")

    @staticmethod
    def rows(cards):
        result = []
        for card in cards:
            if card.span == 1 and result and len(result[-1]) == 1 and result[-1][0].span == 1:
                result[-1].append(card)
            else:
                result.append([card])
        return result

    def required_height(self, cards):
        rows = self.rows(cards)
        return sum(max(card.minimum_height for card in row) for row in rows) + max(0, len(rows) - 1) * self.gap

    def choose(self, candidates: list[Block], now: datetime) -> Layout:
        active = sorted((card for card in candidates if card.active(now)),
                        key=lambda card: (card.priority, -card.importance, card.key))
        selected, dropped = [], []
        for card in active:
            if card.priority not in range(4) or card.span not in (1, 2) or card.minimum_height <= 0 or card.preferred_height < card.minimum_height:
                raise ValueError("Invalid block sizing/priority contract")
        # Reserve low-frequency information below the changing main content.
        # Critical alerts get their space first, even if the bottom band must go.
        critical = [card for card in active if card.priority == 0]
        docked = [card for card in active if card.dock_bottom and card.priority != 0]
        ordered = critical + docked + [card for card in active if card not in critical and card not in docked]
        bottom = []
        for card in ordered:
            flowing = selected + [card]
            if self.adaptive and not card.dock_bottom and card.span == 1:
                # A short supporting section can share an earlier open column,
                # rather than being lost below a full-width room table.
                for row in self.rows(selected):
                    if len(row) == 1 and row[0].span == 1:
                        flowing = selected.copy()
                        flowing.insert(selected.index(row[0])+1,card)
                        break
            trial = selected + bottom + [card] if card in docked else flowing + bottom
            if self.required_height(trial) <= self.bottom - self.top:
                if card in docked:
                    bottom.append(card)
                else:
                    selected = flowing
            elif card.priority == 0:
                raise ValueError("P0 block cannot fit; use a compact aggregate AlertCard")
            else:
                dropped.append(card.key)
        selected += bottom
        rows = self.rows(selected)
        heights = [max(card.minimum_height for card in row) for row in rows]
        extra = self.bottom - self.top - self.required_height(selected)
        # Grow important rows first, never beyond their preferred size.
        for index, row in enumerate(rows):
            growth = min(extra, max(card.preferred_height for card in row) - heights[index])
            heights[index] += growth
            extra -= growth
        placements, y = [], self.top
        inner = self.width - 2 * self.margin
        half = (inner - self.gap) // 2
        for index, (row, height) in enumerate(zip(rows, heights)):
            if row[0].dock_bottom:
                y = self.bottom - sum(heights[index:]) - (len(rows)-index-1)*self.gap
            for column, card in enumerate(row):
                x = self.margin + column * (half + self.gap)
                width = inner if len(row) == 1 else half
                placements.append(Placement(card, (x, y, x + width, y + height)))
            y += height + self.gap
        log.debug("Layout selected=%s dropped=%s", [card.key for card in selected], dropped)
        return Layout(placements, dropped)
