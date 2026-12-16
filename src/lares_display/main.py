import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import logging
import time
from pathlib import Path

from .config import load_config
from .demo import demo_baseline, demo_state
from .display.eink import EinkDisplay
from .ha.client import HAClient
from .ha.mapper import EntityMapper
from .runtime import Runtime
from .server import start_server
from .state.models import utcnow

log = logging.getLogger(__name__)


async def serve(runtime,client=None,host="127.0.0.1",port=8090,api_token=""):
    stopped = asyncio.Event()
    server = start_server(runtime,host,port,api_token)
    async def consume():
        async for update in client.updates(stopped):
            runtime.ingest(update)
    task = asyncio.create_task(consume()) if client else None
    log.info("Lares frame API started on port %d",server.server_port)
    try:
        while True:
            runtime.tick()
            await asyncio.sleep(1)
    finally:
        stopped.set()
        if task:
            task.cancel()
            try: await task
            except asyncio.CancelledError: pass
        server.shutdown(); server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Lares Home Display — household state on E-Ink")
    parser.add_argument("--demo",action="store_true")
    parser.add_argument("--preview",action="store_true",help="Render once and exit (HA uses one bounded snapshot attempt)")
    parser.add_argument("--serve",action="store_true",help="Keep demo running with the HTTP API")
    parser.add_argument("--debug",action="store_true")
    parser.add_argument("--scenario",choices=["normal","alert","offline","temperature"],default="normal")
    parser.add_argument("--display",choices=["preview","eink"],default="preview")
    parser.add_argument("--config-dir",type=Path,default=Path("config"))
    parser.add_argument("--entities",type=Path)
    parser.add_argument("--env-file",type=Path,default=Path(".env"))
    parser.add_argument("--output-dir",type=Path,default=Path("output"))
    parser.add_argument("--host",default="127.0.0.1")
    parser.add_argument("--port",type=int,default=8090)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.debug else logging.INFO,format="%(levelname)s %(message)s")
    # Never enable websocket wire logs: auth frames contain secrets.
    logging.getLogger("websockets").setLevel(logging.WARNING)
    try:
        config = load_config(args.config_dir,args.env_file)
        path = args.entities or config["entities"]
        mapper = EntityMapper.load(path) if path.is_file() else EntityMapper({})
        if not args.demo and not path.is_file():
            log.warning("No entity mapping configured; copy entities.example.yaml to entities.local.yaml")
        now = datetime(2026,10,5,14,12,tzinfo=timezone.utc) if args.demo and not args.serve else utcnow()
        demo = demo_state(now,args.scenario) if args.demo else None
        runtime = Runtime(config,mapper,args.output_dir,demo=demo)
        if demo and not demo.stale:
            runtime.insights.generate(demo_baseline(demo,now),now-timedelta(minutes=20))
        client = None if args.demo else HAClient(entity_ids=mapper.entity_ids,**config["ha"])
        if args.preview and client:
            async def once():
                stopped = asyncio.Event()
                stream = client.updates(stopped)
                try:
                    update = await asyncio.wait_for(anext(stream),25)
                    runtime.ingest(update)
                except (TimeoutError,OSError):
                    pass
                finally:
                    stopped.set(); await stream.aclose()
            asyncio.run(once())
        runtime.tick(now,0 if args.preview or (args.demo and not args.serve) else time.monotonic())
        if not runtime.health["ready"]:
            return 1
        width,height = runtime.resolution
        print(f"Preview: {args.output_dir/'preview.png'} ({width}x{height}, mode 1)")
        if args.display == "eink":
            try:
                EinkDisplay(args.output_dir,runtime.resolution,config["display"]["hardware"])
            except ValueError:
                log.error("Matching driver not confirmed. PNG/raw frame generated; no hardware write attempted.")
                return 2
        if args.preview or (args.demo and not args.serve):
            return 0
        asyncio.run(serve(runtime,client,args.host,args.port,config["api_token"]))
    except KeyboardInterrupt:
        return 0
    except (ValueError,FileNotFoundError) as error:
        log.error("Configuration error: %s",error)
        return 2
    return 0
