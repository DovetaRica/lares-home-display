from datetime import timedelta
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from PIL import Image
import pytest

from lares_display.demo import demo_state
from lares_display.ha.client import HAClient, HAUpdate
from lares_display.runtime import Runtime
from lares_display.server import start_server
from lares_display.main import main


def test_rest_real_http_read_only(mapper,states):
    requests = []
    class Peer(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            requests.append((self.command,self.path,self.headers.get("Authorization")))
            self.send_response(200); self.end_headers()
            self.wfile.write(json.dumps(list(states.values())).encode())
    server = ThreadingHTTPServer(("127.0.0.1",0),Peer)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        client = HAClient(f"http://127.0.0.1:{server.server_port}","synthetic-test-token",mapper.entity_ids,"rest")
        assert client.rest_snapshot() == states
        assert requests == [("GET","/api/states","Bearer synthetic-test-token")]
    finally:
        server.shutdown(); server.server_close()


def test_minute_clock_changes_frame_without_sensor_events(config,mapper,now,tmp_path):
    runtime = Runtime(config,mapper,tmp_path/"output",tmp_path/"cache.json",demo=demo_state(now))
    runtime.tick(now,0)
    first = runtime.publisher.manifest["sha256"]
    assert not runtime.tick(now+timedelta(seconds=59),59).refresh
    assert runtime.tick(now+timedelta(minutes=1),60).reason == "periodic"
    assert runtime.publisher.manifest["sha256"] != first
    assert runtime.health["renders"] == 2
    assert runtime.state.timestamp == now.isoformat()


def test_cache_survives_restart_and_failed_publication(config,mapper,states,now,tmp_path,monkeypatch):
    output,cache = tmp_path/"output",tmp_path/"cache.json"
    runtime = Runtime(config,mapper,output,cache)
    runtime.ingest(HAUpdate(True,states),now)
    runtime.tick(now,0)
    previous = runtime.publisher.manifest.copy()
    restored = Runtime(config,mapper,output,cache)
    assert restored.state.stale and restored.state.outdoor.lux == 8240
    assert restored.publisher.manifest == previous
    assert restored.state.timestamp == now.isoformat()
    def fail(*args,**kwargs): raise OSError("synthetic disk failure")
    monkeypatch.setattr(restored.renderer,"render",fail)
    restored.tick(now+timedelta(minutes=12),0)
    assert restored.health["last_error"] == "render_or_publish_failed"
    assert restored.publisher.manifest == previous
    assert json.loads((output/"latest.json").read_text()) == previous


def test_http_frame_state_health_refresh_and_access(config,mapper,now,tmp_path):
    runtime = Runtime(config,mapper,tmp_path/"output",tmp_path/"cache.json",demo=demo_state(now))
    runtime.tick(now,0)
    server = start_server(runtime,port=0,api_token="synthetic-api-token")
    opener = build_opener(ProxyHandler({}))
    base = f"http://127.0.0.1:{server.server_port}"
    def get(path,method="GET",body=None,headers=None,authorized=True):
        actual = {"Authorization":"Bearer synthetic-api-token"} if authorized else {}
        actual.update(headers or {})
        request = Request(base+path,data=body,headers=actual,method=method)
        return opener.open(request,timeout=2)
    try:
        with get("/api/frame") as reply:
            image = Image.open(BytesIO(reply.read()))
            assert image.size == (800,480) and image.mode == "1"
        with get("/latest.json") as reply: manifest = json.load(reply)
        with get("/display/frame") as reply: raw = reply.read()
        assert len(raw) == 48000 and hashlib.sha256(raw).hexdigest() == manifest["sha256"]
        with get("/api/state") as reply:
            state = json.load(reply)
            assert state["source"] == "demo" and "entity_id" not in json.dumps(state)
        with get("/api/health") as reply: assert json.load(reply)["ready"]
        with get("/api/refresh","POST",b"{}",{"Content-Type":"application/json"}) as reply: assert reply.status == 202
        assert runtime.force_requested
        for path,headers,method,body,auth,status in [
            ("/api/state",{},"GET",None,False,401),
            ("/../.env",{},"GET",None,True,404),
            ("/api/refresh",{"Content-Type":"application/json","Origin":"http://example.invalid"},"POST",b"{}",True,403),
            ("/api/refresh",{"Content-Type":"text/plain"},"POST",b"{}",True,415),
        ]:
            with pytest.raises(HTTPError) as error: get(path,method,body,headers,auth)
            assert error.value.code == status
    finally:
        server.shutdown(); server.server_close()


def test_demo_cli_and_hardware_profile_guard(tmp_path,monkeypatch,config):
    for key in ("HA_URL","HA_TOKEN","LARES_FONT_REGULAR","LARES_FONT_BOLD"):
        monkeypatch.delenv(key,raising=False)
    output = tmp_path/"preview"
    args = ["--demo","--preview","--env-file",str(tmp_path/"absent.env"),"--output-dir",str(output)]
    assert main(args) == 0
    with Image.open(output/"preview.png") as image: assert image.size == (800,480) and image.mode == "1"
    assert main(args+["--display","eink"]) == 0
    import yaml
    directory = tmp_path/"unconfirmed"
    directory.mkdir()
    display = {**config["display"],"hardware":{**config["display"]["hardware"],"confirmed":False}}
    (directory/"display.yaml").write_text(yaml.safe_dump(display),encoding="utf-8")
    assert main(args+["--display","eink","--config-dir",str(directory)]) == 2


def test_corrupt_cache_and_empty_ha_still_render(config,mapper,now,tmp_path):
    cache = tmp_path/"cache.json"
    cache.write_text("null",encoding="utf-8")
    runtime = Runtime(config,mapper,tmp_path/"output",cache)
    runtime.ingest(HAUpdate(False,reason="unavailable"),now)
    runtime.tick(now,0)
    assert runtime.health["ready"] and runtime.state.stale and runtime.state.source == "empty"
