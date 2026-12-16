from datetime import timedelta

import pytest

from lares_display.ha.mapper import EntityMapper, number
from lares_display.state.builder import StateBuilder
from lares_display.state.models import HomeState


def test_builder_normalizes_attributes_and_constants(mapper,states,now):
    state = StateBuilder(mapper).build(states,now)
    assert state.rooms["study"].occupied is True
    assert state.occupied_count == 1
    assert state.outdoor.lux == 8240 and state.outdoor.cct == 6850
    assert 41 < state.rooms["study"].light_brightness < 43
    assert 4600 < state.rooms["study"].light_cct < 4610
    assert state.rooms["study"].target_lux == 400
    assert state.curtains["study"] == 70
    assert not state.alerts
    assert HomeState.from_dict(state.to_dict()) == state
    assert all("entity_id" not in key for key in state.to_dict())


def test_missing_unavailable_and_nonfinite_do_not_become_zero(mapper,states,now):
    states["sensor.example_outdoor_lux"]["state"] = "nan"
    states["light.example_study_main"]["state"] = "unavailable"
    states.pop("binary_sensor.example_study_presence")
    state = StateBuilder(mapper).build(states,now)
    assert state.outdoor.lux is None
    assert state.rooms["study"].occupied is None
    assert state.rooms["study"].light_cct is None
    assert state.rooms["study"].light_brightness is None


def test_builder_retains_power_state_without_brightness(mapper,states,now):
    states["light.example_study_main"]["attributes"] = {}
    room = StateBuilder(mapper).build(states,now).rooms["study"]
    assert room.light_on is True and room.light_is_on is True
    assert room.light_brightness is None
    assert number("inf") is None and number(-1,0) is None


def test_p0_alarm_and_delayed_door(mapper,states,now):
    states["binary_sensor.example_water"]["state"] = "on"
    states["binary_sensor.example_front_door"] = {"state":"on","last_changed":(now-timedelta(minutes=11)).isoformat()}
    state = StateBuilder(mapper).build(states,now)
    assert [(a.key,a.priority) for a in state.alerts] == [("water",0),("front_door",1)]
    states["binary_sensor.example_front_door"]["last_changed"] = now.isoformat()
    assert len(StateBuilder(mapper).build(states,now).alerts) == 1


def test_offline_preserves_last_valid_values_and_timestamp(mapper,states,now):
    last = StateBuilder(mapper).build(states,now)
    offline = StateBuilder.offline(last,now+timedelta(minutes=12))
    assert offline.timestamp == last.timestamp and offline.outdoor == last.outdoor
    assert offline.stale and offline.system["HA"] is False
    assert offline.age_seconds(now+timedelta(minutes=12)) == 720
    assert StateBuilder.offline(None,now).source == "empty"


def test_mapping_is_only_place_for_entity_names():
    with pytest.raises(ValueError): EntityMapper({"entities":{"lux":{"entity":"not_an_entity"}}})
    with pytest.raises(ValueError): EntityMapper({"alerts":[{"entity":"binary_sensor.example_water","text":"Alert","priority":9}]})
def test_nullable_attributes_and_fahrenheit(mapper,states,now):
    states["light.example_study_main"]["attributes"] = None
    states["sensor.example_study_temperature"].update(state="77",attributes={"unit_of_measurement":"°F"})
    state = StateBuilder(mapper).build(states,now)
    assert state.rooms["study"].temperature == 25
    assert state.rooms["study"].light_brightness is None
