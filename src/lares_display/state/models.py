from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(value: str | None, naive_timezone=timezone.utc) -> datetime | None:
    if not value:
        return None
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return result if result.tzinfo else result.replace(tzinfo=naive_timezone)
    except (ValueError, TypeError, AttributeError):
        return None


@dataclass
class OutdoorState:
    lux: float | None = None
    cct: float | None = None


@dataclass
class RoomState:
    label: str = "Room"
    occupied: bool | None = None
    temperature: float | None = None
    humidity: float | None = None
    lux: float | None = None
    cct: float | None = None
    target_lux: float | None = None
    target_cct: float | None = None
    light_brightness: float | None = None
    light_cct: float | None = None
    lighting_mode: str = "Unknown"
    curtain_position: float | None = None
    light_on: bool | None = None

    @property
    def light_is_on(self) -> bool | None:
        if self.light_on is not None:
            return self.light_on
        return None if self.light_brightness is None else self.light_brightness > 0


@dataclass
class LightingState:
    label: str
    brightness: float | None = None
    cct: float | None = None
    mode: str = "Unknown"


@dataclass
class WeatherState:
    condition: str = "Unknown"
    temperature: float | None = None


@dataclass
class ScheduleItem:
    title: str
    at: str
    priority: int = 2
    kind: str = "event"


@dataclass
class Message:
    key: str
    text: str
    priority: int = 2
    importance: int = 50
    expires_at: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def active(self, now: datetime) -> bool:
        expiry = parse_time(self.expires_at)
        return expiry is None or expiry > now


@dataclass
class HomeState:
    timestamp: str
    home_mode: str = "Unknown"
    occupancy: dict[str, bool | None] = field(default_factory=dict)
    outdoor: OutdoorState = field(default_factory=OutdoorState)
    rooms: dict[str, RoomState] = field(default_factory=dict)
    lighting: dict[str, LightingState] = field(default_factory=dict)
    curtains: dict[str, float | None] = field(default_factory=dict)
    weather: WeatherState = field(default_factory=WeatherState)
    schedule: list[ScheduleItem] = field(default_factory=list)
    system: dict[str, bool | None] = field(default_factory=dict)
    alerts: list[Message] = field(default_factory=list)
    insights: list[Message] = field(default_factory=list)
    maintenance: list[Message] = field(default_factory=list)
    battery_levels: list[Message] = field(default_factory=list)
    appliances: list[Message] = field(default_factory=list)
    stale: bool = False
    source: str = "ha"

    @property
    def occupied_count(self) -> int:
        return sum(value is True for value in self.occupancy.values())

    def age_seconds(self, now: datetime) -> float:
        return max(0, (now - (parse_time(self.timestamp) or now)).total_seconds())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "HomeState":
        return cls(
            timestamp=data["timestamp"], home_mode=data.get("home_mode", "Unknown"),
            occupancy=data.get("occupancy", {}), outdoor=OutdoorState(**data.get("outdoor", {})),
            rooms={k: RoomState(**v) for k, v in data.get("rooms", {}).items()},
            lighting={k: LightingState(**v) for k, v in data.get("lighting", {}).items()},
            curtains=data.get("curtains", {}), weather=WeatherState(**data.get("weather", {})),
            schedule=[ScheduleItem(**v) for v in data.get("schedule", [])],
            system=data.get("system", {}), alerts=[Message(**v) for v in data.get("alerts", [])],
            insights=[Message(**v) for v in data.get("insights", [])],
            maintenance=[Message(**v) for v in data.get("maintenance", [])],
            battery_levels=[Message(**v) for v in data.get("battery_levels", [])],
            appliances=[Message(**v) for v in data.get("appliances", [])],
            stale=data.get("stale", False), source=data.get("source", "ha"),
        )
