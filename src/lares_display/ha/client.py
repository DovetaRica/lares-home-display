"""HA state reads only: WebSocket auth/snapshot/events, with REST fallback."""
import asyncio
from dataclasses import dataclass
import json
import logging
import random
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, build_opener, ProxyHandler

from websockets.asyncio.client import connect

from ..state.models import parse_time

log = logging.getLogger(__name__)


@dataclass
class HAUpdate:
    connected: bool
    states: dict[str, dict] | None = None
    reason: str = ""


class HAClient:
    def __init__(self, url: str, token: str, entity_ids: set[str], transport="auto", timeout=10,
                 heartbeat=30, rest_interval=30, retry_max=60):
        self.url, self.token, self.entity_ids = url.rstrip("/"), token, entity_ids
        self.transport, self.timeout, self.heartbeat = transport, timeout, heartbeat
        self.rest_interval, self.retry_max = rest_interval, retry_max
        parts = urlsplit(url)
        if url and (parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password or parts.query or parts.fragment):
            raise ValueError("HA_URL must be an http/https base URL without credentials")
        if transport not in ("auto", "websocket", "rest"):
            raise ValueError("HA_TRANSPORT must be auto, websocket or rest")

    @property
    def websocket_url(self):
        parts = urlsplit(self.url)
        return urlunsplit(("wss" if parts.scheme == "https" else "ws", parts.netloc,
                          parts.path.rstrip("/") + "/api/websocket", "", ""))

    def snapshot(self, values):
        if not isinstance(values, list):
            raise ValueError("HA snapshot is not a state array")
        return {item["entity_id"]: item for item in values if isinstance(item, dict) and item.get("entity_id") in self.entity_ids}

    @staticmethod
    def apply_event(states, message):
        event = message.get("event", {})
        data = event.get("data", {})
        key, new = data.get("entity_id"), data.get("new_state")
        existing_time = parse_time(states.get(key, {}).get("last_updated"))
        incoming_time = parse_time(new.get("last_updated")) if isinstance(new, dict) else parse_time(event.get("time_fired"))
        if existing_time and incoming_time and incoming_time < existing_time:
            return
        if new is None:
            states.pop(key, None)
        elif isinstance(new, dict):
            states[key] = new

    async def websocket_updates(self):
        async with connect(self.websocket_url, open_timeout=self.timeout, close_timeout=1,
                           ping_interval=20, ping_timeout=self.timeout, max_size=4 * 1024 * 1024) as socket:
            async def receive():
                return json.loads(await asyncio.wait_for(socket.recv(), self.timeout))
            if (await receive()).get("type") != "auth_required":
                raise ValueError("Unexpected HA authentication phase")
            await socket.send(json.dumps({"type": "auth", "access_token": self.token}))
            if (await receive()).get("type") != "auth_ok":
                raise PermissionError("HA authentication rejected")
            # Subscribe before taking the snapshot, then reconcile buffered events.
            await socket.send(json.dumps({"id": 1, "type": "subscribe_events", "event_type": "state_changed"}))
            await socket.send(json.dumps({"id": 2, "type": "get_states"}))
            pending, acknowledged, states = [], set(), None
            while acknowledged != {1, 2}:
                message = await receive()
                if message.get("type") == "result" and message.get("id") in (1, 2):
                    if not message.get("success"):
                        raise ValueError("HA read subscription failed")
                    acknowledged.add(message["id"])
                    if message["id"] == 2:
                        states = self.snapshot(message["result"])
                elif message.get("type") == "event":
                    pending.append(message)
            for message in pending:
                if message.get("event", {}).get("data", {}).get("entity_id") in self.entity_ids:
                    self.apply_event(states, message)
            yield HAUpdate(True, dict(states), "websocket")
            while True:
                try:
                    message = json.loads(await asyncio.wait_for(socket.recv(), self.heartbeat))
                except asyncio.TimeoutError:
                    pong = await socket.ping()
                    await asyncio.wait_for(pong, self.timeout)
                    yield HAUpdate(True, dict(states), "heartbeat")
                    continue
                if message.get("type") == "event" and message.get("event", {}).get("data", {}).get("entity_id") in self.entity_ids:
                    self.apply_event(states, message)
                    yield HAUpdate(True, dict(states), "state_changed")

    def rest_snapshot(self):
        request = Request(self.url + "/api/states", headers={"Authorization": "Bearer " + self.token})
        with build_opener(ProxyHandler({})).open(request, timeout=self.timeout) as response:
            data = response.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise ValueError("HA snapshot exceeds size limit")
        return self.snapshot(json.loads(data))

    async def updates(self, stopped: asyncio.Event):
        delay = 1.0
        while not stopped.is_set():
            if not self.url or not self.token:
                yield HAUpdate(False, reason="configuration_missing")
                pause = self.retry_max
            else:
                try:
                    if self.transport == "rest":
                        states = await asyncio.to_thread(self.rest_snapshot)
                        yield HAUpdate(True, states, "rest")
                        delay, pause = 1.0, self.rest_interval
                    else:
                        async for update in self.websocket_updates():
                            if stopped.is_set():
                                return
                            delay = 1.0
                            yield update
                        raise ConnectionError("HA stream ended")
                except asyncio.CancelledError:
                    raise
                except Exception as error:
                    # Exception text may contain a private URL or authentication data.
                    log.debug("HA connection lost (%s)", type(error).__name__)
                    recovered = False
                    if self.transport == "auto" and not isinstance(error, PermissionError):
                        try:
                            states = await asyncio.to_thread(self.rest_snapshot)
                            yield HAUpdate(True, states, "rest_fallback")
                            recovered = True
                        except Exception:
                            pass
                    if not recovered:
                        yield HAUpdate(False, reason="unavailable")
                    pause = delay + random.uniform(0, delay * .2)
                    delay = min(self.retry_max, delay * 2)
            try:
                await asyncio.wait_for(stopped.wait(), pause)
            except asyncio.TimeoutError:
                pass
