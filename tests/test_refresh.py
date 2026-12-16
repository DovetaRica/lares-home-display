from datetime import timedelta

from lares_display.demo import demo_state
from lares_display.refresh.policy import RefreshPolicy
from lares_display.state.models import Message
import pytest


def test_noise_no_refresh_and_periodic(now):
    state = demo_state(now)
    policy = RefreshPolicy()
    assert policy.evaluate(state,0).reason == "initial"
    policy.committed(state,0,True)
    state.outdoor.lux += 1
    state.timestamp = (now+timedelta(seconds=30)).isoformat()
    assert not policy.evaluate(state,200).refresh
    assert not policy.evaluate(state,599).refresh
    assert policy.evaluate(state,600).reason == "periodic"


def test_burst_debounce_and_minimum(now):
    state = demo_state(now); policy = RefreshPolicy()
    policy.committed(state,0,True)
    state.home_mode = "Sleep"
    assert not policy.evaluate(state,190).refresh
    state.occupancy["study"] = False
    assert not policy.evaluate(state,215).refresh
    assert policy.evaluate(state,220).reason == "state_change"
    policy.committed(state,220,False)
    state.home_mode = "Away"
    assert not policy.evaluate(state,250).refresh
    assert policy.evaluate(state,400).refresh


def test_p0_immediate_and_repeated_alarm_deduplicated(now):
    state = demo_state(now); policy = RefreshPolicy()
    policy.committed(state,0,True)
    state.alerts.append(Message("water","Water detected",0))
    assert policy.evaluate(state,1).reason == "P0"
    policy.committed(state,1,True)
    assert not policy.evaluate(state,2).refresh


def test_full_refresh_due_and_transient_change_cancel(now):
    state = demo_state(now); policy = RefreshPolicy(normal_seconds=99999,full_refresh_interval=1000)
    policy.committed(state,0,True)
    state.home_mode = "Away"
    policy.evaluate(state,200)
    state.home_mode = "Quiet"
    assert not policy.evaluate(state,220).refresh
    assert policy.evaluate(state,1000).full


def test_presence_and_stale_transition_trigger(now):
    state = demo_state(now); policy = RefreshPolicy()
    policy.committed(state,0,True)
    state.occupancy["bedroom"] = True
    policy.evaluate(state,200)
    assert policy.evaluate(state,230).refresh
    policy.committed(state,230,False)
    state.stale = True
    policy.evaluate(state,500)
    assert policy.evaluate(state,530).refresh


@pytest.mark.parametrize("field,value",[("humidity",70),("light_brightness",1),("curtain_position",1)])
def test_whole_home_readout_change_triggers_debounced_refresh(now,field,value):
    state = demo_state(now)
    room = state.rooms["bedroom"]
    room.light_brightness = 0
    room.curtain_position = 0
    policy = RefreshPolicy()
    policy.committed(state,0,True)
    setattr(room,field,value)
    assert not policy.evaluate(state,200).refresh
    assert policy.evaluate(state,230).reason == "state_change"
