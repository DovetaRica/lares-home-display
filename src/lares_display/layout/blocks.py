from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from ..ha.mapper import number
from ..state.models import HomeState, parse_time


@dataclass
class Block:
    key: str
    title: str
    priority: int
    preferred_height: int
    minimum_height: int
    importance: int = 50
    expires_at: str | None = None
    span: int = 1
    kind: str = "text"
    primary: str = ""
    lines: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    dock_bottom: bool = False

    def active(self, now: datetime):
        return self.expires_at is None or (parse_time(self.expires_at) or now) > now

    def render(self, context, bounds):
        context.draw_card(self, bounds)


def metric(value, unit, precision=0):
    return "Unknown" if value is None else f"{value:,.{precision}f} {unit}".strip()


def home_status_card(state):
    occupied = [room.label for room in state.rooms.values() if room.occupied is True]
    unknown = sum(value is None for value in state.occupancy.values())
    lines = [f"{state.occupied_count} rooms occupied", " / ".join(occupied) or "No confirmed presence"]
    if unknown:
        lines[0] += f" / {unknown} unknown"
    return Block("home", "HOME", 2, 112, 100, 100, span=2, kind="home", primary=state.home_mode, lines=lines)


def outdoor_light_card(state):
    if state.outdoor.lux is None and state.outdoor.cct is None:
        return None
    lines = [metric(state.outdoor.cct,"K")] if state.outdoor.cct is not None else []
    if state.weather.condition != "Unknown":
        weather = state.weather.condition.replace("-", " ").title()
        if state.weather.temperature is not None:
            weather += f" · {state.weather.temperature:.1f} C"
        lines.append(weather)
    return Block("outdoor", "NATURAL LIGHT", 2, 160, 140, 85, kind="outdoor",
                 primary=metric(state.outdoor.lux,"lux") if state.outdoor.lux is not None else lines.pop(0),lines=lines)


def lighting_readout(room):
    """Facts about the light, independent of optional automation mode labels."""
    if room.light_is_on is None:
        return "", ""
    if room.light_is_on is False:
        return "Off", ""
    value = f"{room.light_cct:,.0f} K" if room.light_cct is not None else "On"
    brightness = f"{room.light_brightness:.0f}%" if room.light_brightness is not None else ""
    return value, brightness


def lighting_card(state, max_items=3, only_on=False):
    rooms = sorted((room for room in state.rooms.values() if room.light_is_on is True or (not only_on and room.light_is_on is False)),
                   key=lambda room: (room.occupied is not True,room.light_is_on is not True,-(room.light_brightness or 0)))
    if not rooms:
        return None
    extra = max(0,len(rooms)-max_items)
    return Block("lighting", "LIGHTING" + (f" / +{extra}" if extra else ""), 2, 160, 140, 90, kind="lighting", data={"rooms": rooms[:max_items], "extra":extra})


def schedule_card(state, now, timezone, max_items=3):
    items = [item for item in state.schedule if parse_time(item.at) and parse_time(item.at) >= now and parse_time(item.at).astimezone(timezone).date() == now.astimezone(timezone).date()]
    if not items:
        return None
    items.sort(key=lambda item:(item.priority,parse_time(item.at)))
    priority = min(item.priority for item in items)
    extra = max(0,len(items)-max_items)
    return Block("schedule", "TODAY" + (f" / +{extra}" if extra else ""), priority, 144, 124, 70,
                 lines=[f"{parse_time(item.at).astimezone(timezone):%H:%M}  {item.title}" for item in items[:max_items]],data={"extra":extra})


def whole_home_card(state):
    temperatures = [room for room in state.rooms.values() if room.temperature is not None]
    humidities = [room for room in state.rooms.values() if room.humidity is not None]
    if not temperatures and not humidities:
        return None
    lines = []
    if temperatures:
        coldest = min(temperatures,key=lambda room:room.temperature)
        hottest = max(temperatures,key=lambda room:room.temperature)
        lines.append(f"Temp {coldest.temperature:.1f}–{hottest.temperature:.1f} C · {hottest.label} max")
    if humidities:
        driest = min(humidities,key=lambda room:room.humidity)
        dampest = max(humidities,key=lambda room:room.humidity)
        lines.append(f"RH {driest.humidity:.0f}–{dampest.humidity:.0f}% · {dampest.label} max")
    title = f"WHOLE HOME / T{len(temperatures)}/{len(state.rooms)} RH{len(humidities)}/{len(state.rooms)}"
    return Block("climate",title,2,160,140,65,lines=lines,
                 data={"temperature_rooms":len(temperatures),"humidity_rooms":len(humidities),"total_rooms":len(state.rooms)})


def room_comfort_card(state,max_items=3):
    rooms = sorted((room for room in state.rooms.values() if room.temperature is not None or room.humidity is not None),
                   key=lambda room:(room.occupied is not True,-(room.temperature if room.temperature is not None else -80)))
    if not rooms:
        return None
    lines = []
    for room in rooms[:max_items]:
        readings = []
        if room.temperature is not None:
            readings.append(f"{room.temperature:.1f} C")
        if room.humidity is not None:
            readings.append(f"{room.humidity:.0f}% RH")
        lines.append(f"{room.label}  " + " · ".join(readings))
    return Block("room_comfort","ROOM COMFORT",2,160,140,55,lines=lines,
                 data={"rooms":rooms[:max_items]})


def home_check_card(state):
    lights = [room for room in state.rooms.values() if room.light_is_on is not None]
    curtains = [room for room in state.rooms.values() if room.curtain_position is not None]
    if not lights and not curtains:
        return None
    lit = [room for room in lights if room.light_is_on is True]
    empty_lit = [room for room in lit if room.occupied is False]
    opened = sorted((room for room in curtains if room.curtain_position > 0),key=lambda room:-room.curtain_position)
    lines = []
    if lights:
        selected = empty_lit or lit
        names = " / ".join(room.label for room in selected[:2])
        prefix = "Empty-room lights" if empty_lit else "Lit zones"
        lines.append(f"{prefix}: {names or 'none'} · {len(selected)}/{len(lights)}")
    if curtains:
        detail = f"{opened[0].label} {opened[0].curtain_position:.0f}%" if opened else "closed"
        lines.append(f"Curtains: {detail} · {len(opened)}/{len(curtains)} open")
    return Block("home_check",f"HOME CHECK / L{len(lights)} C{len(curtains)}",1 if empty_lit else 2,
                 160,140,75 if empty_lit else 60,lines=lines,
                 data={"lit_rooms":len(lit),"empty_lit_rooms":len(empty_lit),"open_curtain_rooms":len(opened),
                       "light_rooms":len(lights),"curtain_rooms":len(curtains)})


def alert_card(state, now):
    messages = sorted((item for item in state.alerts if item.active(now)), key=lambda item: (item.priority, -item.importance))
    if not messages:
        return None
    critical = sum(item.priority == 0 for item in messages)
    title = f"ACT NOW / {critical} CRITICAL" if critical else "ATTENTION"
    lines = [item.text for item in messages[:3]]
    if len(messages) > 3:
        lines.append(f"+ {len(messages) - 3} more alerts · review Home Assistant")
    minimum = 48 + len(lines) * 28
    return Block("alerts", title, messages[0].priority, minimum + 16, minimum, 100,
                 span=2, kind="alert", lines=lines, data={"critical": critical, "total": len(messages)})


def insight_card(state, now):
    messages = sorted((item for item in state.insights if item.active(now)), key=lambda item: (item.priority, -item.importance))
    if not messages:
        return None
    selected = messages[:2]
    return Block("insights", "LARES / WHY", selected[0].priority, 112, 100, selected[0].importance,
                 span=2, lines=[item.text for item in selected], data={"interpretation": True})


def weather_card(state, include_with_lux=False):
    if state.weather.condition == "Unknown" or (state.outdoor.lux is not None and not include_with_lux):
        return None
    return Block("weather", "WEATHER", 2, 144, 124, 55, primary=state.weather.condition.replace("-", " ").title(),
                 lines=[metric(state.weather.temperature, "C")] if state.weather.temperature is not None else [])


def system_card(state, max_items=3):
    values = [(key,value) for key,value in state.system.items() if value is False]
    if not values:
        return None
    extra = max(0,len(values)-max_items)
    return Block("system", "SYSTEM / OFFLINE" + (f" / +{extra}" if extra else ""), 1, 124, 124, 95,
                 lines=[f"{key.upper()}  OFFLINE" for key, value in values[:max_items]])


def maintenance_card(state, now, max_items=2):
    valid = lambda item: item.active(now) and number(item.evidence.get("percent"), 0, 100) is not None
    messages = sorted((item for item in state.maintenance if valid(item)),
                      key=lambda item: (item.evidence["percent"], item.key))
    fallback = not messages
    if fallback:
        messages = sorted((item for item in state.battery_levels if valid(item)),
                          key=lambda item: (item.evidence["percent"], item.key))[:2]
    if not messages:
        return None
    extra = max(0, len(messages) - max_items)
    title = "电量最低" if fallback else f"设备维护 / {len(messages)}项" + (f" / 另{extra}项" if extra else "")
    return Block("maintenance", title, 2 if fallback else 1, 84, 84, 30,
                 kind="maintenance",
                 lines=[item.text for item in messages[:max_items]],
                 data={"total": len(messages), "extra": extra, "fallback": fallback,
                       "items": [item.text for item in messages]})


def environment_card(state):
    temperatures = [number(room.temperature, -80, 80) for room in state.rooms.values()]
    humidities = [number(room.humidity, 0, 100) for room in state.rooms.values()]
    temperatures = [value for value in temperatures if value is not None]
    humidities = [value for value in humidities if value is not None]
    if not temperatures and not humidities:
        return None
    return Block("climate", "全家环境", 2, 128, 100, 100, span=2, kind="environment",
                 data={"temperature": sum(temperatures)/len(temperatures) if temperatures else None,
                       "humidity": sum(humidities)/len(humidities) if humidities else None})


def appliances_card(state, now):
    if state.stale:
        return None
    items = [item for item in state.appliances if item.active(now)]
    if not items:
        return None
    extra = max(0, len(items)-7)
    return Block("appliances", "正在运行" + (f" / 另{extra}台" if extra else ""),
                 2, 140, 84, 98, span=2 if len(items)>1 else 1, kind="appliances",
                 data={"items": items[:7]})


def dense_blocks(state, now, timezone):
    check = home_check_card(state)
    if check:
        check.title = "照明与窗帘"
        check.priority, check.importance = 2, 60
        check.lines = []
        if check.data["light_rooms"]:
            check.lines.append(f"开灯 {check.data['lit_rooms']}/{check.data['light_rooms']}区")
        if check.data["curtain_rooms"]:
            check.lines.append(f"窗帘 {check.data['open_curtain_rooms']}/{check.data['curtain_rooms']}区打开")
    today = schedule_card(state, now, timezone, 2)
    if today:
        today.title = "今日安排"
        today.lines = [line.replace("Sunset", "日落") for line in today.lines]
        upcoming = [parse_time(item.at) for item in state.schedule if parse_time(item.at)]
        if any(at.astimezone(timezone).date() == now.astimezone(timezone).date() and
               0 <= (at-now).total_seconds() <= 1800 for at in upcoming):
            today.priority, today.importance = 1, 92
    weather = weather_card(state, include_with_lux=True)
    if weather:
        conditions = {"sunny": "晴", "clear-night": "晴夜", "cloudy": "阴", "partlycloudy": "多云", "rainy": "雨", "pouring": "大雨"}
        line = conditions.get(state.weather.condition, state.weather.condition)
        if state.weather.temperature is not None:
            line += f"  {state.weather.temperature:.1f}°C"
        if today and len(today.lines) < 2:
            today.lines.append(line)
            today.title = "今日 / 室外"
            weather = None
        else:
            weather.title, weather.primary, weather.lines = "室外", "", [line]
    lighting = lighting_card(state, 2, only_on=True)
    if lighting:
        lighting.title = "灯光实况"
        lighting.importance = 85
    maintenance = maintenance_card(state, now)
    if maintenance:
        maintenance.span, maintenance.dock_bottom = 2, True
    return [card for card in (alert_card(state, now), maintenance, environment_card(state),
            appliances_card(state, now), check, today, lighting, weather, system_card(state, 2)) if card]


def blocks_for(state: HomeState, now: datetime, timezone, compact=False, dense=False) -> list[Block]:
    if dense:
        return dense_blocks(state, now, timezone)
    limit = 2 if compact else 3
    candidates = [alert_card(state, now), maintenance_card(state, now), appliances_card(state, now), insight_card(state, now), home_status_card(state),
                  outdoor_light_card(state), lighting_card(state,limit), schedule_card(state, now, timezone,limit),
                  whole_home_card(state), home_check_card(state), room_comfort_card(state,limit),
                  weather_card(state), system_card(state,limit)]
    return [card for card in candidates if card is not None]
