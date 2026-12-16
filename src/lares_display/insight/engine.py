from collections import deque
import logging

from ..state.models import HomeState, parse_time
from .rules import approaching_event, daylight_drop, lighting_compensation, occupied_temperature

log = logging.getLogger(__name__)


class InsightEngine:
    def __init__(self, options=None):
        self.options = options or {}
        self.history = deque(maxlen=180)
        self.last_sample_at = None
        self.rules = [daylight_drop, lighting_compensation, occupied_temperature, approaching_event]

    def generate(self, state: HomeState, now):
        if state.stale:
            return [item for item in state.insights if item.active(now)]
        eligible = [sample for sample in self.history if 15 * 60 <= (now - parse_time(sample.timestamp)).total_seconds() <= 25 * 60]
        baseline = min(eligible, key=lambda sample: abs((now - parse_time(sample.timestamp)).total_seconds() - 1200)) if eligible else None
        result = [message for rule in self.rules for message in rule(state, baseline, now, self.options)]
        if (self.last_sample_at is None or (now-self.last_sample_at).total_seconds() >= 60) and (not self.history or self.history[-1].timestamp != state.timestamp):
            self.history.append(HomeState.from_dict(state.to_dict()))
            self.last_sample_at = now
        result.sort(key=lambda message: (message.priority, -message.importance, message.key))
        log.debug("Insight rules generated %d messages", len(result))
        return result
