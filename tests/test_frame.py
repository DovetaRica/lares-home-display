from datetime import timedelta
import json
from zoneinfo import ZoneInfo

from PIL import Image
import pytest

from lares_display.display.eink import FramePublisher
from lares_display.state.builder import StateBuilder
from lares_display.ha.mapper import EntityMapper


@pytest.mark.parametrize("resolution,stride,frame_size",[((800,480),100,48000),((960,640),120,76800)])
def test_packed_protocol_msb_left_one_white(tmp_path,resolution,stride,frame_size):
    image = Image.new("1",resolution,1)
    image.putpixel((0,0),0); image.putpixel((7,0),0); image.putpixel((0,1),0)
    manifest = FramePublisher(tmp_path,resolution).show(image,full=True)
    raw = (tmp_path/manifest["file"]).read_bytes()
    assert raw[0] == 0b01111110 and raw[1] == 255 and raw[stride] == 0b01111111
    assert len(raw) == frame_size and manifest["refresh"]["full_requested"]
    assert FramePublisher(tmp_path,resolution).manifest == manifest


def test_frame_rejects_bad_size_and_tampered_cache(tmp_path):
    publisher = FramePublisher(tmp_path)
    with pytest.raises(ValueError): publisher.show(Image.new("1",(960,640)))
    manifest = publisher.show(Image.new("1",(800,480),1))
    (tmp_path/manifest["file"]).write_bytes(b"bad frame")
    assert FramePublisher(tmp_path).manifest is None

def test_manifest_matches_existing_esp32_contract(tmp_path):
    manifest = FramePublisher(tmp_path).show(Image.new("1",(800,480),1))
    assert (manifest["width"],manifest["height"],manifest["bytes"]) == (800,480,48000)
    assert manifest["format"] == "mono-msb-1white-v1"
    assert manifest["version"] == manifest["sha256"]
    assert manifest["file"] == "frame-"+manifest["sha256"]+".bin"
    assert len(json.dumps(manifest).encode()) <= 2048


def test_calendar_naive_time_uses_configured_zone(now):
    mapper = EntityMapper({"schedule":[{"entity":"calendar.example_home"}]})
    builder = StateBuilder(mapper,ZoneInfo("Asia/Shanghai"))
    states = {"calendar.example_home":{"state":"off","attributes":{"start_time":"2026-10-05 23:30:00","message":"Evening event"}}}
    state = builder.build(states,now)
    assert state.schedule[0].at == "2026-10-05T23:30:00+08:00"
