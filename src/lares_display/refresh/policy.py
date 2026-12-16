from dataclasses import dataclass
import hashlib
import json


def bucket(value, step):
    return round(value / step) if value is not None else None


def signature(state):
    """Ignore timestamps and minor numeric jitter; capture visible semantics."""
    value = {
        "mode": state.home_mode, "occupancy": state.occupancy, "stale": state.stale,
        "lux": bucket(state.outdoor.lux, 500), "cct": bucket(state.outdoor.cct, 250),
        "rooms": {key: [bucket(room.temperature, 1), bucket(room.humidity, 5), bucket(room.lux, 50),
                         bucket(room.light_brightness, 5), bucket(room.light_cct, 250),
                         room.lighting_mode, bucket(room.curtain_position, 10),
                         room.light_is_on,
                         None if room.curtain_position is None else room.curtain_position > 0]
                  for key, room in state.rooms.items()},
        "alerts": [(item.key, item.text, item.priority) for item in state.alerts],
        "insights": [(item.key, item.text, item.priority) for item in state.insights],
        "maintenance": [(item.key, item.text, item.priority) for item in state.maintenance],
        "battery_levels": [(item.key, item.text) for item in state.battery_levels],
        "appliances": [(item.key, item.text, item.evidence) for item in state.appliances],
        "schedule": [(item.title, item.at, item.priority) for item in state.schedule[:3]],
        "weather": [state.weather.condition, bucket(state.weather.temperature, 1)], "system": state.system,
    }
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class RefreshDecision:
    refresh: bool
    reason: str
    full: bool = False


class RefreshPolicy:
    def __init__(self, normal_seconds=600, debounce_seconds=30, minimum_seconds=180, full_refresh_interval=21600):
        self.normal, self.debounce, self.minimum, self.full_interval = normal_seconds, debounce_seconds, minimum_seconds, full_refresh_interval
        self.last_signature = None
        self.last_render = None
        self.last_full = None
        self.critical = set()
        self.pending_since = None

    def evaluate(self, state, clock: float, force=False):
        current = signature(state)
        critical = {(item.key, item.text) for item in state.alerts if item.priority == 0}
        full = self.last_full is None or clock - self.last_full >= self.full_interval
        if force or self.last_render is None:
            return RefreshDecision(True, "manual" if force else "initial", True)
        if critical - self.critical:
            return RefreshDecision(True, "P0", True)
        if current == self.last_signature:
            self.pending_since = None
        elif self.pending_since is None:
            self.pending_since = clock
        if clock - self.last_render < self.minimum:
            return RefreshDecision(False, "minimum_interval")
        if self.pending_since is not None and clock - self.pending_since >= self.debounce:
            return RefreshDecision(True, "state_change", full)
        if full:
            return RefreshDecision(True, "full_refresh_interval", True)
        if clock - self.last_render >= self.normal:
            return RefreshDecision(True, "periodic", False)
        return RefreshDecision(False, "debouncing" if self.pending_since is not None else "unchanged")

    def committed(self, state, clock, full):
        self.last_signature, self.last_render = signature(state), clock
        self.critical = {(item.key, item.text) for item in state.alerts if item.priority == 0}
        self.pending_since = None
        if full:
            self.last_full = clock
