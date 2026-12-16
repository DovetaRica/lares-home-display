from datetime import timedelta

from lares_display.demo import demo_baseline, demo_state
from lares_display.insight.engine import InsightEngine


def test_rules_use_twenty_minute_history(now):
    current = demo_state(now,"temperature")
    engine = InsightEngine()
    engine.generate(demo_baseline(current,now),now-timedelta(minutes=20))
    insights = engine.generate(current,now)
    assert {x.key for x in insights} >= {"daylight_drop","compensation:study","temperature:study"}
    assert next(x for x in insights if x.key == "compensation:study").evidence["brightness_delta"] == 11
    assert all(x.priority == 1 and x.expires_at for x in insights)


def test_short_history_does_not_claim_twenty_minute_change(now):
    current = demo_state(now)
    engine = InsightEngine()
    previous = demo_baseline(current,now)
    previous.timestamp = (now-timedelta(minutes=1)).isoformat()
    engine.generate(previous,now-timedelta(minutes=1))
    assert not engine.generate(current,now)


def test_low_baseline_and_unoccupied_room_do_not_trigger(now):
    current = demo_state(now)
    baseline = demo_baseline(current,now)
    baseline.outdoor.lux,current.outdoor.lux = 50,20
    engine = InsightEngine()
    engine.generate(baseline,now-timedelta(minutes=20))
    assert not engine.generate(current,now)


def test_upcoming_priority_event_and_expiry(now):
    current = demo_state(now)
    current.schedule[0].priority = 1
    current.schedule[0].at = (now+timedelta(minutes=15)).isoformat()
    engine = InsightEngine()
    messages = engine.generate(current,now)
    assert len(messages) == 1 and messages[0].key.startswith("event:delivery")
    current.insights,current.stale = messages,True
    assert not engine.generate(current,now+timedelta(minutes=16))
def test_history_samples_received_data_not_each_decision_tick(now):
    state = demo_state(now)
    engine = InsightEngine()
    engine.generate(state,now)
    for seconds in range(1,130):
        engine.generate(state,now+timedelta(seconds=seconds))
    assert len(engine.history) == 1
    state.timestamp = (now+timedelta(seconds=130)).isoformat()
    engine.generate(state,now+timedelta(seconds=130))
    assert len(engine.history) == 2
