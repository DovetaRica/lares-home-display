from datetime import timezone
import math
import logging
import time

from PIL import Image, ImageDraw

from ..layout.blocks import blocks_for, lighting_readout
from ..layout.engine import LayoutEngine
from ..state.models import parse_time
from .icons import draw_icon
from .typography import Typography

log = logging.getLogger(__name__)


def wrap(draw, text, font, width, limit):
    """Measured character wrapping works for both Latin and CJK text."""
    lines, current = [], ""
    for char in str(text):
        if char == "\n" or (current and draw.textlength(current + char, font=font) > width):
            lines.append(current.rstrip()); current = "" if char == "\n" else char.lstrip()
        else:
            current += char
    if current:
        lines.append(current.rstrip())
    if len(lines) > limit:
        lines = lines[:limit]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=font) > width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines or [""]


class RenderContext:
    def __init__(self, image, typography, compact=False, dense=False):
        self.image, self.draw, self.type = image, ImageDraw.Draw(image), typography
        self.dense = dense
        self.inset, self.title_top = (12,9) if compact else (16,13)
        self.body_offset = max(32 if compact else 40, self.title_top + typography.sizes["section"] + (7 if compact else 9))
        self.row_gap = 4 if compact else 6
        self.row_pitch = typography.sizes["body"] + self.row_gap
        self.primary_gap = 8 if compact else 10

    def text(self, xy, value, width, level="body", bold=False, ink=0, lines=1):
        font = self.type.font(level, bold)
        step = self.type.sizes[level] + 4
        for index, line in enumerate(wrap(self.draw, value, font, width, lines)):
            self.draw.text((xy[0], xy[1] + index * step), line, font=font, fill=ink, anchor="lt")

    def draw_card(self, card, box):
        x, y, right, bottom = box
        dark = card.kind == "alert" and card.data.get("critical", 0) > 0
        ink, paper = (255,0) if dark else (0,255)
        if self.dense and not dark:
            self.draw.line((x,y,right-1,y), fill=ink, width=2 if card.dock_bottom else 1)
        else:
            self.draw.rectangle((x,y,right-1,bottom-1), fill=paper, outline=ink if dark else 0, width=2)
            self.draw.rectangle((x,y,right-1,y+3), fill=0)
        left, top, width = x + self.inset, y + self.title_top, right - x - 2*self.inset
        title = card.title
        columns = 2 if right-x >= 600 else 1
        if card.kind == "maintenance":
            extra = max(0, card.data["total"] - 2*columns)
            if not card.data.get("fallback"):
                title = f"设备维护 / {card.data['total']}项" + (f" / 另{extra}项" if extra else "")
            if self.dense and columns == 2 and card.data["total"] <= 2:
                label_width = 140
                item_width = (width-label_width)//2
                self.text((left,y+12),title,label_width-12,"section",True,ink)
                for index,line in enumerate(card.data["items"]):
                    self.text((left+label_width+index*item_width,y+10),line,item_width-12,ink=ink)
                return
        self.text((left,top),title,width,"section",True,ink)
        body_y = y + self.body_offset
        if card.kind == "home":
            self.text((left,body_y-3),card.primary,width//2,"title",True,ink)
            for index, line in enumerate(card.lines):
                self.text((x+(right-x)//2,body_y+index*self.row_pitch),line,width//2-12,"body",ink=ink)
        elif card.kind == "outdoor":
            self.text((left,body_y),card.primary,width-60,"primary",True,ink)
            weather = card.lines[-1].lower() if card.lines else ""
            icon = "cloud" if "cloud" in weather else "rain" if "rain" in weather or "pouring" in weather else "sun" if weather.startswith("sunny") else None
            if icon:
                draw_icon(self.draw,icon,(right-60,body_y,right-18,body_y+42))
            self.text((left,body_y+self.type.sizes["primary"]+self.primary_gap)," · ".join(card.lines),width,"body",ink=ink)
        elif card.kind == "lighting":
            for index, room in enumerate(card.data["rooms"]):
                row_y = body_y + index*self.row_pitch
                self.text((left,row_y),room.label,width*0.42,"body",ink=ink)
                value,trailing = lighting_readout(room)
                self.text((left+width*.44,row_y),value,width*.33,"body",ink=ink)
                self.text((right-72,row_y),trailing,56,"body",ink=ink)
        elif card.kind == "maintenance":
            half = (right-x)//columns
            rows = (min(len(card.data["items"]),2*columns)+columns-1)//columns
            for index, line in enumerate(card.data["items"][:2*columns]):
                column, row = divmod(index, rows)
                self.text((left+column*half,body_y+row*self.row_pitch), line, half-2*self.inset, ink=ink)
        elif card.kind == "environment":
            half = (right-x)//2
            for column,(key,label,unit,precision) in enumerate((
                    ("temperature","平均温度","°C",1),("humidity","平均湿度","%",0))):
                col_x, col_width = left+column*half, half-2*self.inset
                value = card.data[key]
                reading = "—" if value is None else f"{value:.{precision}f} {unit}"
                self.text((col_x,body_y),label,col_width,"section",ink=ink)
                self.text((col_x,body_y+self.type.sizes["section"]+10),reading,col_width,"title",True,ink)
        elif card.kind == "appliances":
            items = card.data["items"]
            rows = (len(items)+columns-1)//columns
            half = (right-x)//columns
            pitch = self.type.sizes["body"]+self.type.sizes["section"]+12
            for index,item in enumerate(items):
                column,row = divmod(index,rows)
                col_x,row_y = left+column*half,body_y+row*pitch
                self.text((col_x,row_y),item.text,half-2*self.inset,ink=ink)
                progress,remaining = item.evidence.get("progress"),item.evidence.get("remaining_minutes")
                details = [f"完成 {progress:.0f}%"] if progress is not None else []
                if remaining is not None and remaining > 0:
                    details.append(f"剩余 {math.ceil(remaining)} 分钟")
                self.text((col_x,row_y+self.type.sizes["body"]+4)," / ".join(details),half-2*self.inset,"section",ink=ink)
        else:
            if card.primary:
                self.text((left,body_y),card.primary,width,"primary",True,ink)
                body_y += self.type.sizes["primary"]+8
            for line in card.lines:
                if body_y + self.type.sizes["body"] > bottom-8:
                    break
                limit = 1
                pieces = wrap(self.draw,line,self.type.font("body"),width,limit)
                self.text((left,body_y),line,width,"body",ink=ink,lines=limit)
                body_y += len(pieces)*(self.type.sizes["body"]+4)


class Renderer:
    def __init__(self, config, typography=None, timezone=timezone.utc):
        self.config, self.timezone = config, timezone
        self.typography = typography or Typography(**config.get("typography", {}))
        self.compact = config.get("compact",config.get("width",800) == 800)
        self.dense = config.get("layout") == "dense"
        self.engine = LayoutEngine(config.get("width",800),config.get("height",480),
                                   config.get("margin",16),config.get("gap",8),
                                   header=max(44 if self.compact else 64,max(self.typography.sizes["primary"],self.typography.sizes["body"])+(18 if self.compact else 26)),
                                   footer=max(24 if self.compact else 28,self.typography.sizes["section"]+8),
                                   adaptive=self.dense)
        self.last_layout = None

    def sized_blocks(self, state, now, context):
        """Measure vertical requirements from the shared typography before selection."""
        cards = blocks_for(state,now,self.timezone,self.compact,self.dense)
        sizes = self.typography.sizes
        for card in cards:
            if card.kind == "home":
                body_height = max(sizes["title"], max(0,len(card.lines)*context.row_pitch-context.row_gap))
            elif card.kind == "lighting":
                body_height = max(0,len(card.data["rooms"])*context.row_pitch-context.row_gap)
            elif card.kind == "outdoor":
                body_height = sizes["primary"]+context.primary_gap+sizes["body"]
            elif card.kind == "environment":
                body_height = sizes["section"] + 10 + sizes["title"]
            elif card.kind == "appliances":
                rows = (len(card.data["items"])+card.span-1)//card.span
                body_height = rows*(sizes["body"]+sizes["section"]+12)-10
            elif card.kind == "maintenance" and self.dense:
                rows = (min(card.data["total"], 4)+1)//2
                body_height = rows*context.row_pitch - context.row_gap
            else:
                body_height = max(0,len(card.lines)*(sizes["body"]+4)-4)
                if card.primary:
                    body_height += sizes["primary"]+8
            minimum = context.body_offset+body_height+8
            if self.dense and card.kind == "maintenance" and card.data["total"] <= 2:
                minimum = max(sizes["body"],sizes["section"])+20
            card.minimum_height = minimum if self.compact else max(card.minimum_height, minimum)
            card.preferred_height = max(round(card.preferred_height*.70) if self.compact else card.preferred_height,card.minimum_height)
            if self.dense:
                card.preferred_height = card.minimum_height + (28 if card.kind == "environment" else 0)
        return cards

    def render(self, state, now):
        start = time.perf_counter()
        local = now.astimezone(self.timezone)
        image = Image.new("L",(self.engine.width,self.engine.height),255)
        context = RenderContext(image,self.typography,self.compact,self.dense)
        margin, width = self.engine.margin, self.engine.width
        context.text((margin,margin-4),"LARES" if self.dense else "LARES / HOME",(width-2*margin)//2-12,"primary",True)
        label = local.strftime("%m/%d   %H:%M") if self.dense else local.strftime("%a %b %d   %H:%M").upper()
        font = self.typography.font("body")
        if context.draw.textlength(label,font=font) > (width-2*margin)//2-12:
            label = local.strftime("%b %d %H:%M").upper()
        context.text((width-margin-context.draw.textlength(label,font=font),margin),label,(width-2*margin)//2-12,"body")
        self.last_layout = self.engine.choose(self.sized_blocks(state,now,context),now)
        for placement in self.last_layout.placements:
            placement.block.render(context,placement.bounds)
        y = self.engine.height-margin-self.typography.sizes["section"]
        age = int(state.age_seconds(now)//60)
        status = ("DEMO / " if state.source == "demo" else "") + (f"OFFLINE / DATA {age}m OLD" if state.stale else "SIMULATED HOME" if state.source == "demo" else "")
        if state.source == "empty":
            status = "OFFLINE / NO VALID DATA"
        if self.dense:
            status = "离线 / 暂无有效数据" if state.source == "empty" else f"离线 / 数据已 {age} 分钟" if state.stale else "模拟数据" if state.source == "demo" else ""
        context.text((margin,y),status,(width-2*margin)*.64-12,"section",True)
        stamp = parse_time(state.timestamp)
        update = f"Last data {stamp.astimezone(self.timezone):%H:%M}" if stamp and state.source != "empty" else "No valid data yet"
        if self.dense:
            update = f"数据 {stamp.astimezone(self.timezone):%H:%M}" if stamp and state.source != "empty" else "暂无有效数据"
        context.text((margin+(width-2*margin)*.64,y),update,(width-2*margin)*.36,"section")
        result = image.point(lambda value: 255 if value >= 160 else 0,mode="1")
        log.debug("Rendered %dx%d 1-bit in %.1f ms",*result.size,(time.perf_counter()-start)*1000)
        return result
