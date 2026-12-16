"""Minimal standard-library HTTP API; no browser framework or control service."""
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from urllib.parse import urlsplit


def handler_for(runtime, api_token=""):
    class Handler(BaseHTTPRequestHandler):
        server_version = "LaresHomeDisplay/0.1.5"

        def log_message(self,*args):
            pass

        def reply(self,status,data,content_type="application/json",immutable=False):
            if not isinstance(data,bytes):
                data = (json.dumps(data,ensure_ascii=False)+"\n").encode()
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","public, max-age=172800, immutable" if immutable else "no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.end_headers()
            if self.command != "HEAD":
                try: self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError): pass

        def authorized(self):
            if api_token and not hmac.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+api_token).encode()):
                self.reply(401,{"error":"authorization_required"})
                return False
            return True

        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            if not self.authorized(): return
            path = urlsplit(self.path).path
            if path == "/api/state":
                return self.reply(200,runtime.state_dict())
            if path == "/api/health":
                health = runtime.health_dict()
                return self.reply(200 if health["ready"] else 503,health)
            with runtime.lock:
                manifest = runtime.publisher.manifest
                if path == "/latest.json":
                    return self.reply(200,manifest) if manifest else self.reply(503,{"error":"no_frame_yet"})
                if path in ("/","/api/frame","/display/frame"):
                    if not manifest: return self.reply(503,{"error":"no_frame_yet"})
                    name = manifest["file"] if path == "/display/frame" else manifest["preview"]
                else:
                    name = path.removeprefix("/")
                    if not re.fullmatch(r"(?:frame-[0-9a-f]{64}\.bin|preview-[0-9a-f]{64}\.png)",name):
                        return self.reply(404,{"error":"not_found"})
                try: data = (runtime.output/name).read_bytes()
                except FileNotFoundError: return self.reply(404,{"error":"not_found"})
            return self.reply(200,data,"image/png" if name.endswith(".png") else "application/octet-stream",immutable=path not in ("/","/api/frame","/display/frame"))

        def do_POST(self):
            if not self.authorized(): return
            self.connection.settimeout(5)
            if urlsplit(self.path).path != "/api/refresh":
                return self.reply(404,{"error":"not_found"})
            origin = self.headers.get("Origin")
            if origin and urlsplit(origin).netloc != self.headers.get("Host"):
                return self.reply(403,{"error":"same_origin_required"})
            if self.headers.get("Content-Type","").split(";")[0] != "application/json":
                return self.reply(415,{"error":"json_required"})
            try:
                length = int(self.headers.get("Content-Length","0"))
                if not 0 < length <= 1024: return self.reply(413,{"error":"body_too_large"})
                value = json.loads(self.rfile.read(length))
                if not isinstance(value,dict): raise ValueError()
            except (ValueError,TimeoutError,OSError):
                return self.reply(400,{"error":"invalid_json"})
            runtime.request_refresh()
            self.reply(202,{"queued":True})
    return Handler


def start_server(runtime,host="127.0.0.1",port=8090,api_token=""):
    server = ThreadingHTTPServer((host,port),handler_for(runtime,api_token))
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever,daemon=True,name="lares-http").start()
    return server
