from datetime import timedelta, timezone

import pytest

from lares_display.demo import demo_state
from lares_display.ha.mapper import EntityMapper
from lares_display.layout.blocks import dense_blocks, maintenance_card
from lares_display.refresh.policy import RefreshPolicy
from lares_display.render.renderer import Renderer
from lares_display.state.builder import StateBuilder
from lares_display.state.models import HomeState, Message, ScheduleItem, RoomState


def binding(kind, below):
    return {"maintenance": [{"key": "test", "label": "Test device", "kind": kind,
                            "entity": "sensor.example_remaining", "below": below}]}


@pytest.mark.parametrize("kind,threshold", [("battery", 20), ("filter", 10)])
def test_strict_threshold_and_recovery(now, kind, threshold):
    builder = StateBuilder(EntityMapper(binding(kind, threshold)))
    for value, expected in [(threshold, False), (threshold-.1, True), (0, True), (100, False)]:
        state = builder.build({"sensor.example_remaining": {"state": str(value)}}, now)
        assert bool(state.maintenance) is expected
        if expected:
            assert state.maintenance[0].priority == 1
            assert state.maintenance[0].evidence["percent"] == value
            assert HomeState.from_dict(state.to_dict()) == state


@pytest.mark.parametrize("value", [None, "unknown", "unavailable", "nan", "inf", "-1", "101"])
def test_missing_invalid_readings_are_not_low_or_zero(now, value):
    builder = StateBuilder(EntityMapper(binding("battery", 20)))
    state = builder.build({} if value is None else {"sensor.example_remaining": {"state": value}}, now)
    assert state.maintenance == [] and state.battery_levels == []
    assert maintenance_card(state, now) is None
    offline = StateBuilder.offline(state, now+timedelta(minutes=10))
    assert offline.maintenance == state.maintenance and offline.stale


@pytest.mark.parametrize("bad", ["bad", None, {}, [{"kind": "battery"}],
    [{"key": "bad", "label": "Bad", "kind": "filter", "below": True, "entity": "sensor.test"}]])
def test_maintenance_config_rejects_malformed_rules(bad):
    with pytest.raises(ValueError):
        EntityMapper({"maintenance": bad})


def test_known_device_without_entity_is_explicitly_unmapped(now):
    mapping = binding("battery", 20)
    spec = mapping["maintenance"][0]
    spec.pop("entity")
    spec["value"] = None
    mapper = EntityMapper(mapping)
    state = StateBuilder(mapper).build({}, now)
    assert mapper.entity_ids == set()
    assert state.maintenance == [] and state.battery_levels == []


def test_alert_priority_overflow_and_dense_layout(now, config):
    state = demo_state(now)
    state.maintenance = [Message(f"battery:{i}", f"Device {i} battery {i}%", 1,
                                evidence={"percent": i}) for i in range(8)]
    card = maintenance_card(state, now)
    assert card.data["total"] == 8 and card.data["extra"] == 6
    assert "另6项" in card.title and len(card.lines) == 2
    state.alerts.append(Message("water", "Water detected", 0))
    renderer = Renderer({**config["display"], "layout": "dense", "gap": 6})
    image = renderer.render(state, now)
    keys = [p.block.key for p in renderer.last_layout.placements]
    assert keys[0] == "alerts" and "maintenance" in keys
    assert image.mode == "1" and image.size == (800, 480) and len(image.tobytes()) == 48000
    for p in renderer.last_layout.placements:
        assert 0 <= p.bounds[0] < p.bounds[2] <= 800
        assert 0 <= p.bounds[1] < p.bounds[3] <= 440


def test_dense_merges_room_readings_and_hides_idle_lights(now, config):
    state = demo_state(now)
    for room in state.rooms.values():
        room.light_on = False
    cards = {card.key: card for card in dense_blocks(state, now, timezone.utc)}
    assert not {"home", "room_comfort", "lighting"} & cards.keys()
    assert cards["climate"].kind == "environment"
    assert cards["climate"].data["temperature"] == pytest.approx((23.2+22.5+21.8)/3)
    state.insights = [Message("temperature:study", "Study is occupied and unusually cool (10 C).", 1)]
    state.rooms["study"].temperature = 10
    assert "insights" not in {c.key for c in dense_blocks(state, now, timezone.utc)}


def test_full_width_maintenance_uses_both_columns(now, config, monkeypatch):
    from lares_display.render.renderer import RenderContext
    values = []
    original = RenderContext.text
    def capture(self, xy, value, *args, **kwargs):
        values.append((xy, value))
        return original(self, xy, value, *args, **kwargs)
    monkeypatch.setattr(RenderContext, "text", capture)
    state = demo_state(now)
    state.maintenance = [Message(str(i), f"Device {i} battery {i}%", 1,
                                evidence={"percent": i}) for i in range(4)]
    Renderer({**config["display"], "layout": "dense", "gap": 6}).render(state, now)
    positions = [xy for xy, value in values if value.startswith("Device ")]
    assert len(positions) == 4 and len({xy[0] for xy in positions}) == 2
    assert not any("另2项" in value for _, value in values)


def test_maintenance_changes_are_debounced_and_clear(now):
    state = demo_state(now)
    policy = RefreshPolicy(normal_seconds=600, minimum_seconds=60)
    policy.committed(state, 0, True)
    state.maintenance.append(Message("battery", "Battery 5%", 1))
    assert not policy.evaluate(state, 100).refresh
    assert policy.evaluate(state, 130).reason == "state_change"
    policy.committed(state, 130, False)
    state.maintenance.clear()
    assert not policy.evaluate(state, 200).refresh
    assert policy.evaluate(state, 230).reason == "state_change"


def test_lowest_two_batteries_ignore_filters_missing_and_clear_on_alert(now):
    specs = [
        {"key": key, "label": key, "kind": kind, "below": 20 if kind == "battery" else 10,
         "entity": "sensor."+key}
        for key, kind in [("a", "battery"), ("b", "battery"), ("c", "battery"),
                          ("missing", "battery"), ("filter", "filter")]
    ]
    builder = StateBuilder(EntityMapper({"maintenance": specs}))
    states = {"sensor."+k: {"state": str(v)} for k, v in [("a", 35), ("b", 20), ("c", 90), ("filter", 10)]}
    state = builder.build(states, now)
    card = maintenance_card(state, now)
    assert card.title == "电量最低" and card.data["fallback"]
    assert card.data["items"] == ["b  电量 20%", "a  电量 35%"]
    assert HomeState.from_dict(state.to_dict()) == state
    offline = StateBuilder.offline(state, now+timedelta(minutes=10))
    assert maintenance_card(offline, now).data == card.data
    states["sensor.filter"]["state"] = "9"
    card = maintenance_card(builder.build(states, now), now)
    assert not card.data["fallback"] and card.data["items"] == ["filter  剩余 9%"]
    states["sensor.filter"]["state"] = "10"
    assert maintenance_card(builder.build(states, now), now).data["fallback"]
    # Old caches can contain missing-value messages, which must never reappear.
    state.maintenance = [Message("old", "未接入", evidence={"percent": None})]
    assert maintenance_card(state, now).data["fallback"]
    assert HomeState.from_dict({"timestamp": now.isoformat()}).battery_levels == []


def test_dense_bottom_band_and_content_driven_positions(now, config):
    state = demo_state(now)
    state.alerts = [];state.insights = [];state.schedule = []
    state.outdoor.lux = state.outdoor.cct = None
    state.weather.condition = "Unknown"
    state.battery_levels = [Message("battery", "Door battery 35%", evidence={"percent": 35})]
    # The home average keeps its full-width presentation as room counts change.
    state.rooms = {str(i): RoomState(label=str(i), temperature=22, occupied=True,
                                   light_on=False,curtain_position=0) for i in range(8)}
    renderer = Renderer({**config["display"], "layout": "dense", "gap": 6})
    renderer.render(state, now)
    calm = {p.block.key:p for p in renderer.last_layout.placements}
    assert calm["maintenance"].bounds[3] == renderer.engine.bottom
    assert calm["climate"].bounds[1] == renderer.engine.top
    assert calm["climate"].bounds[2]-calm["climate"].bounds[0] == 768
    state.schedule = [ScheduleItem("Delivery", (now+timedelta(minutes=10)).isoformat())]
    renderer.render(state, now)
    event = {p.block.key:p for p in renderer.last_layout.placements}
    assert event["schedule"].bounds[1] < event["climate"].bounds[1]
    assert event["maintenance"].bounds[3] == renderer.engine.bottom
    assert event["schedule"].bounds[1] == event["home_check"].bounds[1]
    state.rooms = dict(list(state.rooms.items())[:3])
    state.schedule = []
    renderer.render(state, now)
    compact = {p.block.key:p for p in renderer.last_layout.placements}
    assert compact["climate"].block.span == 2
    for placement in compact.values():
        assert placement.bounds[3] <= renderer.engine.bottom
    for first in compact.values():
        for second in compact.values():
            if first is second: continue
            a,b=first.bounds,second.bounds
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_pinned_maintenance_never_displaces_critical_alert(now):
    from lares_display.layout.blocks import Block
    from lares_display.layout.engine import LayoutEngine
    engine = LayoutEngine(800,480,16,6,60,24)
    cards = [Block("critical", "Alert", 0, 340, 340, span=2),
             Block("maintenance", "Battery", 2, 60, 60, span=2, dock_bottom=True)]
    layout = engine.choose(cards,now)
    assert [p.block.key for p in layout.placements] == ["critical"]
    assert layout.dropped == ["maintenance"]


def test_lowest_battery_changes_trigger_refresh(now):
    builder = StateBuilder(EntityMapper(binding("battery", 20)))
    state = builder.build({"sensor.example_remaining": {"state": "35"}}, now)
    policy = RefreshPolicy(normal_seconds=600,minimum_seconds=60)
    policy.committed(state,0,True)
    updated = builder.build({"sensor.example_remaining": {"state": "34"}},now)
    assert not policy.evaluate(updated,100).refresh
    assert policy.evaluate(updated,130).reason == "state_change"
