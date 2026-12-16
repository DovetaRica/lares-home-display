from dataclasses import replace
from datetime import datetime, timezone

from ..ha.mapper import EntityMapper, binary, number
from .models import HomeState, LightingState, Message, OutdoorState, RoomState, ScheduleItem, WeatherState, parse_time


class StateBuilder:
    def __init__(self, mapper: EntityMapper, local_timezone=timezone.utc):
        self.mapper, self.timezone = mapper, local_timezone

    def temperature(self, states, binding):
        raw = self.mapper.raw(states, binding)
        return self.celsius(self.mapper.value(states, binding), raw.get("attributes", {}).get("unit_of_measurement", "C"))

    @staticmethod
    def celsius(value, unit):
        value = number(value)
        if value is not None and str(unit).upper() in ("°F", "F", "FAHRENHEIT"):
            value = (value-32)*5/9
        return number(value, -80, 80)

    def build(self, states: dict[str, dict], now: datetime) -> HomeState:
        mapping, get = self.mapper.mapping, lambda b: self.mapper.value(states, b)
        entities = mapping.get("entities", {})
        state = HomeState(timestamp=now.isoformat(), system={"HA": True, "Server": True})
        state.home_mode = str(get(entities.get("home_mode")) or "Unknown")
        state.outdoor = OutdoorState(number(get(entities.get("outdoor_lux")), 0), number(get(entities.get("outdoor_cct")), 1000, 20000))
        for key, spec in mapping.get("rooms", {}).items():
            room = RoomState(label=str(spec.get("label", key))[:40])
            room.occupied = binary(get(spec.get("presence")))
            room.temperature = self.temperature(states, spec.get("temperature"))
            room.humidity = number(get(spec.get("humidity")), 0, 100)
            room.lux = number(get(spec.get("lux")), 0)
            room.cct = number(get(spec.get("cct")), 1000, 20000)
            room.target_lux = number(get(spec.get("target_lux")), 0)
            room.target_cct = number(get(spec.get("target_cct")), 1000, 20000)
            light = self.mapper.raw(states, spec.get("light"))
            attrs, on = light.get("attributes", {}), binary(light.get("state"))
            room.light_on = on
            if on is None:
                attrs = {}
            raw_brightness = number(attrs.get("brightness"), 0, 255)
            room.light_brightness = 0 if on is False else (round(raw_brightness * 100 / 255, 1) if on and raw_brightness is not None else None)
            room.light_cct = number(attrs.get("color_temp_kelvin"), 1000, 20000)
            if room.light_cct is None:
                mireds = number(attrs.get("color_temp"), 50, 1000)
                room.light_cct = round(1000000 / mireds) if mireds else None
            room.lighting_mode = str(get(spec.get("lighting_mode")) or ("On" if on else "Off" if on is False else "Unknown"))
            curtain = self.mapper.raw(states, spec.get("curtain"))
            room.curtain_position = number(curtain.get("attributes", {}).get("current_position"), 0, 100) if curtain.get("state") not in (None,"unknown","unavailable") else None
            state.rooms[key], state.occupancy[key], state.curtains[key] = room, room.occupied, room.curtain_position
            state.lighting[key] = LightingState(room.label, room.light_brightness, room.light_cct, room.lighting_mode)
        weather = self.mapper.raw(states, entities.get("weather"))
        if get(entities.get("weather")) is None:
            weather = {}
        state.weather = WeatherState(str(get(entities.get("weather")) or "Unknown"), self.celsius(weather.get("attributes", {}).get("temperature"), weather.get("attributes", {}).get("temperature_unit", "C")))
        for name, binding in mapping.get("system", {}).items():
            state.system[name] = binary(get(binding))
        for spec in mapping.get("maintenance", []):
            value = number(get(spec), 0, 100)
            threshold = float(spec["below"])
            if value is None:
                continue
            label = str(spec["label"])[:40]
            reading = f"{'电量' if spec['kind'] == 'battery' else '剩余'} {value:g}%"
            message = Message(
                "maintenance:" + spec["key"], f"{label}  {reading}",
                1 if value < threshold else 2, 90,
                evidence={"kind": spec["kind"], "percent": value, "below": threshold},
            )
            if spec["kind"] == "battery":
                state.battery_levels.append(message)
            if value < threshold:
                state.maintenance.append(message)
        for spec in mapping.get("appliances", []):
            status = spec["active_states"].get(str(get(spec)))
            if status is None:
                continue
            remaining = number(get(spec.get("remaining")), 0)
            unit = self.mapper.raw(states, spec.get("remaining")).get("attributes", {}).get("unit_of_measurement")
            factor = {"h": 60, "min": 1, "s": 1/60}.get(unit)
            minutes = number(remaining*factor, 0) if remaining is not None and factor else None
            state.appliances.append(Message(
                "appliance:" + spec["key"], f"{spec['label']}  {status}", 2, 98,
                evidence={"progress": number(get(spec.get("progress")), 0, 100),
                          "remaining_minutes": round(minutes, 3) if minutes is not None else None},
            ))
        for spec in mapping.get("alerts", []):
            raw = self.mapper.raw(states, spec)
            if raw.get("state") not in spec.get("active_states", ["on"]):
                continue
            changed = parse_time(raw.get("last_changed"))
            delay = float(spec.get("after_seconds", 0))
            if delay and (changed is None or (now - changed).total_seconds() < delay):
                continue
            priority = int(spec.get("priority", 1))
            if priority not in range(4):
                raise ValueError("Alert priorities must be P0-P3")
            state.alerts.append(Message(str(spec.get("key", "alert")), str(spec["text"])[:240], priority, 100))
        for spec in mapping.get("schedule", []):
            raw = self.mapper.raw(states, spec)
            if raw.get("state") in (None,"unknown","unavailable"):
                continue
            attrs = raw.get("attributes", {})
            at = parse_time(attrs.get(spec.get("time_attribute", "start_time")), self.timezone)
            if at and at >= now:
                state.schedule.append(ScheduleItem(str(attrs.get(spec.get("title_attribute", "message")) or spec.get("title", "Event"))[:140], at.isoformat(), int(spec.get("priority", 2)), spec.get("kind", "event")))
        sunset = parse_time(get(entities.get("sunset")))
        if sunset and sunset >= now:
            state.schedule.append(ScheduleItem("Sunset", sunset.isoformat(), kind="sunset"))
        state.schedule.sort(key=lambda item: parse_time(item.at))
        return state

    @staticmethod
    def offline(previous: HomeState | None, now: datetime) -> HomeState:
        if previous is None:
            return HomeState(timestamp=now.isoformat(), stale=True, system={"HA": False, "Server": True}, source="empty")
        return replace(previous, stale=True, system={**previous.system, "HA": False})
