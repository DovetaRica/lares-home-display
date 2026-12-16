import asyncio
from datetime import timedelta
import json

from websockets.asyncio.server import serve

from lares_display.ha.client import HAClient
from lares_display.runtime import Runtime


def test_real_websocket_protocol_to_frame_and_offline(config, mapper, states, now, tmp_path):
    """Use a local HA protocol peer, not a mocked renderer or state builder."""
    async def run():
        commands = []
        advanced = asyncio.Event()
        key = "sensor.example_outdoor_lux"
        def event(value, seconds):
            new = {**states[key], "state":value, "last_updated":(now+timedelta(seconds=seconds)).isoformat()}
            return {"id":1,"type":"event","event":{"event_type":"state_changed","data":{"entity_id":key,"new_state":new}}}
        async def peer(socket):
            assert socket.request.path == "/api/websocket"
            await socket.send(json.dumps({"type":"auth_required"}))
            auth = json.loads(await socket.recv())
            assert auth == {"type":"auth","access_token":"synthetic-test-token"}
            await socket.send(json.dumps({"type":"auth_ok"}))
            commands.extend([json.loads(await socket.recv()),json.loads(await socket.recv())])
            # An older buffered event must not overwrite the newer snapshot.
            await socket.send(json.dumps(event("1",-10)))
            await socket.send(json.dumps({"type":"result","id":2,"success":True,"result":list(states.values())}))
            await socket.send(json.dumps({"type":"result","id":1,"success":True,"result":None}))
            await advanced.wait()
            await socket.send(json.dumps(event("6000",1)))
            await socket.close()
        async with serve(peer,"127.0.0.1",0) as server:
            port = server.sockets[0].getsockname()[1]
            client = HAClient(f"http://127.0.0.1:{port}","synthetic-test-token",mapper.entity_ids,"websocket",timeout=1)
            stopped = asyncio.Event()
            stream = client.updates(stopped)
            first = await asyncio.wait_for(anext(stream),2)
            assert first.connected and first.states[key]["state"] == "8240"
            runtime = Runtime(config,mapper,tmp_path/"frames",tmp_path/"cache.json")
            runtime.ingest(first,now)
            assert runtime.tick(now,0).refresh
            assert runtime.publisher.manifest["bytes"] == 48000
            assert runtime.state.outdoor.lux == 8240
            advanced.set()
            second = await asyncio.wait_for(anext(stream),2)
            assert second.connected and second.states[key]["state"] == "6000"
            runtime.ingest(second,now+timedelta(seconds=1))
            disconnected = await asyncio.wait_for(anext(stream),2)
            assert not disconnected.connected
            runtime.ingest(disconnected,now+timedelta(minutes=1))
            assert runtime.state.stale and runtime.state.outdoor.lux == 6000
            assert runtime.state.timestamp == (now+timedelta(seconds=1)).isoformat()
            stopped.set()
            await stream.aclose()
            assert {cmd["type"] for cmd in commands} == {"subscribe_events","get_states"}
            assert all(cmd["type"] != "call_service" for cmd in commands)
    asyncio.run(run())


def test_rest_fallback_and_websocket_retry(mapper, states, monkeypatch):
    async def run():
        client = HAClient("http://example.invalid","synthetic-test-token",mapper.entity_ids,retry_max=.01)
        attempts = []
        async def fail():
            attempts.append(1)
            raise OSError("synthetic failure")
            yield  # async-generator interface
        monkeypatch.setattr(client,"websocket_updates",fail)
        monkeypatch.setattr(client,"rest_snapshot",lambda: states)
        stopped = asyncio.Event()
        stream = client.updates(stopped)
        first, second = await anext(stream), await asyncio.wait_for(anext(stream),2)
        assert first.reason == second.reason == "rest_fallback"
        assert len(attempts) == 2
        stopped.set(); await stream.aclose()
    asyncio.run(run())


def test_missing_ha_and_auth_rejection_do_not_crash_or_leak(mapper, monkeypatch, caplog):
    async def run():
        stopped = asyncio.Event()
        missing = HAClient("","",mapper.entity_ids).updates(stopped)
        assert (await anext(missing)).reason == "configuration_missing"
        await missing.aclose()
        client = HAClient("http://example.invalid","synthetic-test-token",mapper.entity_ids)
        async def fail():
            raise PermissionError("synthetic-test-token should never be logged")
            yield
        monkeypatch.setattr(client,"websocket_updates",fail)
        def forbidden():
            raise AssertionError("Do not retry rejected credentials via REST")
        monkeypatch.setattr(client,"rest_snapshot",forbidden)
        stream = client.updates(stopped)
        assert not (await anext(stream)).connected
        await stream.aclose()
    asyncio.run(run())
    assert "synthetic-test-token" not in caplog.text


def test_event_removal_and_filtered_snapshot(mapper,states,now):
    client = HAClient("http://example.invalid","synthetic",mapper.entity_ids)
    values = list(states.values()) + [{"entity_id":"sensor.unmapped_example","state":"secret"}]
    snapshot = client.snapshot(values)
    assert "sensor.unmapped_example" not in snapshot
    key = "sensor.example_outdoor_lux"
    client.apply_event(snapshot,{"event":{"time_fired":now.isoformat(),"data":{"entity_id":key,"new_state":None}}})
    assert key not in snapshot
