from datetime import datetime, timedelta

from ..state.models import HomeState, Message, parse_time


def daylight_drop(current: HomeState, baseline: HomeState | None, now: datetime, options: dict) -> list[Message]:
    if baseline is None or current.outdoor.lux is None or baseline.outdoor.lux is None:
        return []
    before, after = baseline.outdoor.lux, current.outdoor.lux
    if before <= 0 or before < options.get("daylight_min_lux", 100) or after / before >= 1 - options.get("daylight_drop_fraction", .30):
        return []
    return [Message("daylight_drop", "Natural light is falling quickly.", 1, 90,
                    (now + timedelta(minutes=20)).isoformat(), {"lux_before": before, "lux_now": after})]


def lighting_compensation(current: HomeState, baseline: HomeState | None, now: datetime, options: dict) -> list[Message]:
    if baseline is None or not daylight_drop(current, baseline, now, options):
        return []
    result = []
    for key, room in current.rooms.items():
        old = baseline.rooms.get(key)
        if (not old or room.occupied is not True or room.lux is None or room.target_lux is None
                or room.light_brightness is None or old.light_brightness is None):
            continue
        delta = room.light_brightness - old.light_brightness
        if room.lux < room.target_lux and delta >= options.get("compensation_min_percent", 8):
            result.append(Message("compensation:" + key,
                                  f"{room.label} light rose {delta:.0f} points as daylight fell.", 1, 85,
                                  (now + timedelta(minutes=20)).isoformat(), {"brightness_delta": round(delta, 1), "lux": room.lux, "target_lux": room.target_lux}))
    return result


def occupied_temperature(current: HomeState, baseline: HomeState | None, now: datetime, options: dict) -> list[Message]:
    result = []
    for key, room in current.rooms.items():
        if room.occupied is True and room.temperature is not None and not options.get("temperature_low", 16) <= room.temperature <= options.get("temperature_high", 28):
            result.append(Message("temperature:" + key, f"{room.label} is occupied and unusually {'warm' if room.temperature > options.get('temperature_high',28) else 'cool'} ({room.temperature:.0f} C).", 1, 95,
                                  (now + timedelta(minutes=10)).isoformat(), {"temperature": room.temperature}))
    return result


def approaching_event(current: HomeState, baseline: HomeState | None, now: datetime, options: dict) -> list[Message]:
    return [Message("event:" + item.kind + ":" + item.at, f"Coming up: {item.title}.", 1, 80, item.at)
            for item in current.schedule if item.priority <= 1 and parse_time(item.at)
            and 0 <= (parse_time(item.at) - now).total_seconds() <= options.get("event_notice_minutes", 30) * 60]
