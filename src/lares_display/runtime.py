"""Coordinate state, insights and publication; never query HA from a renderer."""
from datetime import datetime
import json
import logging
from pathlib import Path
import threading
import time

from .display.eink import FramePublisher
from .display.preview import PreviewDisplay, atomic_write
from .insight.engine import InsightEngine
from .refresh.policy import RefreshPolicy
from .render.renderer import Renderer
from .state.builder import StateBuilder
from .state.models import HomeState, utcnow

log = logging.getLogger(__name__)


class Runtime:
    def __init__(self, config, mapper, output=Path("output"), cache=Path("runtime/last_state.json"), demo=None):
        self.config, self.mapper, self.output, self.cache = config,mapper,Path(output),Path(cache)
        self.lock = threading.RLock()
        self.builder = StateBuilder(mapper, config["timezone"])
        self.insights = InsightEngine(config["insight"])
        self.renderer = Renderer(config["display"], timezone=config["timezone"])
        self.policy = RefreshPolicy(**config["refresh"])
        self.resolution = (config["display"]["width"],config["display"]["height"])
        self.publisher = FramePublisher(self.output,self.resolution)
        self.preview = PreviewDisplay(self.output/"preview.png",self.resolution)
        previous = None
        if demo is None:
            try:
                previous = HomeState.from_dict(json.loads(self.cache.read_text(encoding="utf-8")))
                if previous.source != "ha":
                    previous = None
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                pass
        self.state = demo if demo is not None else self.builder.offline(previous,utcnow())
        self.force_requested = False
        self.retry_render_at = 0
        self.health = {"ready":False,"ha_connected":False,"renders":0,"last_reason":None,
                       "hardware_confirmed":bool(config["display"]["hardware"].get("confirmed")),
                       "last_error":None}

    def ingest(self, update, now=None):
        now = now or utcnow()
        with self.lock:
            was_connected = self.health["ha_connected"]
            if update.connected and update.states is not None:
                self.state = self.builder.build(update.states,now)
                self.state.insights = self.insights.generate(self.state,now)
                try:
                    atomic_write(self.cache,(json.dumps(self.state.to_dict(),ensure_ascii=False,indent=2)+"\n").encode())
                except OSError:
                    log.warning("State cache unavailable; continuing with in-memory state")
            else:
                previous = None if self.state.source == "empty" else self.state
                self.state = self.builder.offline(previous,now)
            self.health["ha_connected"] = update.connected
            if was_connected != update.connected:
                log.info("HA connection %s", "restored" if update.connected else "unavailable; last state retained")
            log.debug("State update (%s), occupied=%d", update.reason,self.state.occupied_count)

    def request_refresh(self):
        with self.lock:
            self.force_requested = True

    def tick(self, now=None, clock=None):
        now,clock = now or utcnow(),time.monotonic() if clock is None else clock
        with self.lock:
            self.state.insights = self.insights.generate(self.state,now)
            self.state.alerts = [item for item in self.state.alerts if item.active(now)]
            decision = self.policy.evaluate(self.state,clock,self.force_requested)
            log.debug("Refresh decision: %s (%s)",decision.refresh,decision.reason)
            if not decision.refresh:
                return decision
            if clock < self.retry_render_at:
                return decision
            try:
                image = self.renderer.render(self.state,now)
                self.preview.show(image,full=decision.full)
                self.publisher.show(image,full=decision.full)
                self.policy.committed(self.state,clock,decision.full)
                self.force_requested = False
                self.health.update(ready=True,last_error=None,last_reason=decision.reason)
                self.health["renders"] += 1
                self.retry_render_at = 0
                log.info("Display published (%s)",decision.reason)
            except Exception as error:
                self.health["last_error"] = "render_or_publish_failed"
                self.retry_render_at = clock+30
                log.error("Display publication failed (%s); previous frame retained",type(error).__name__)
            return decision

    def state_dict(self):
        with self.lock:
            return self.state.to_dict()

    def health_dict(self):
        with self.lock:
            return {**self.health,"stale":self.state.stale,"state_age_seconds":int(self.state.age_seconds(utcnow())),
                    "resolution":list(self.resolution),"frame_bytes":self.resolution[0]*self.resolution[1]//8,
                    "layout":[p.block.key for p in self.renderer.last_layout.placements] if self.renderer.last_layout else []}
