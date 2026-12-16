from datetime import timedelta, timezone
from io import BytesIO

from PIL import Image
import pytest

from lares_display.demo import demo_state
from lares_display.layout.blocks import Block, blocks_for, whole_home_card, home_check_card, lighting_card, lighting_readout, room_comfort_card, system_card
from lares_display.layout.engine import LayoutEngine
from lares_display.render.renderer import Renderer
from lares_display.render.typography import Typography


def test_priority_space_and_expiry(now):
    cards = [Block("background","SYSTEM",3,240,240),Block("critical","ALERT",0,200,200,100,span=2),
             Block("expired","OLD",1,100,100,expires_at=(now-timedelta(seconds=1)).isoformat()),
             Block("home","HOME",2,200,200,90,span=2)]
    layout = LayoutEngine().choose(cards,now)
    assert [p.block.key for p in layout.placements] == ["critical","home"]
    assert "background" in layout.dropped


def test_demo_and_alert_layout_change_within_bounds(config,now):
    renderer = Renderer(config["display"])
    normal = renderer.render(demo_state(now),now)
    normal_keys = [p.block.key for p in renderer.last_layout.placements]
    from lares_display.state.models import Message
    alert_state = demo_state(now,"alert")
    alert_state.insights = [Message("light_drop","Natural light is falling quickly.",1)]
    alert = renderer.render(alert_state,now)
    alert_keys = [p.block.key for p in renderer.last_layout.placements]
    assert normal_keys != alert_keys and alert_keys[0] == "alerts"
    assert "system" not in alert_keys
    for placement in renderer.last_layout.placements:
        x,y,right,bottom = placement.bounds
        assert 0 <= x < right <= 800 and 0 <= y < bottom < 480
    assert normal.tobytes() != alert.tobytes()


def test_renderer_is_exact_800_by_480_and_binary(config,now):
    image = Renderer(config["display"]).render(demo_state(now),now)
    assert image.size == (800,480) and image.mode == "1"
    assert len(image.tobytes()) == 48000
    assert set(image.convert("L").get_flattened_data()) == {0,255}
    buf = BytesIO();image.save(buf,format="PNG")
    restored = Image.open(BytesIO(buf.getvalue()))
    assert restored.mode == "1" and restored.size == (800,480)
    assert restored.tobytes() == image.tobytes()


def test_several_working_block_types(now):
    state = demo_state(now,"alert")
    assert {b.key for b in blocks_for(state,now,timezone.utc)} >= {"home","alerts","lighting","outdoor","schedule","room_comfort"}
    assert "system" not in {b.key for b in blocks_for(state,now,timezone.utc)}
    state.outdoor.lux,state.outdoor.cct = None,None
    assert "weather" in {b.key for b in blocks_for(state,now,timezone.utc)}


def test_missing_font_is_explicit(tmp_path):
    with pytest.raises(FileNotFoundError): Typography(regular=tmp_path/"missing.ttf")
def test_large_typography_grows_blocks_before_selection(now,config):
    display = {**config["display"],"typography":{"sizes":{"title":56,"primary":40,"body":30,"section":24}}}
    renderer = Renderer(display)
    image = renderer.render(demo_state(now,"alert"),now)
    assert image.size == (800,480) and image.mode == "1"
    assert renderer.last_layout.placements[0].block.key == "alerts"
    for placement in renderer.last_layout.placements:
        assert placement.bounds[3]-placement.bounds[1] >= placement.block.minimum_height

def test_normal_layout_keeps_today_with_default_type(now,config):
    renderer = Renderer(config["display"])
    renderer.render(demo_state(now),now)
    assert "schedule" in [p.block.key for p in renderer.last_layout.placements]

def test_960_preview_is_still_explicitly_supported(now,config):
    display = {**config["display"],"width":960,"height":640,"compact":False}
    image = Renderer(display).render(demo_state(now),now)
    assert image.size == (960,640) and len(image.tobytes()) == 76800

def test_compact_selection_preserves_important_events(now,config):
    from lares_display.state.models import ScheduleItem
    state = demo_state(now)
    state.schedule.append(ScheduleItem("Important delivery",(now+timedelta(hours=5)).isoformat(),1,"delivery"))
    renderer = Renderer(config["display"])
    renderer.render(state,now)
    blocks = {p.block.key:p.block for p in renderer.last_layout.placements}
    assert "Important delivery" in " ".join(blocks["schedule"].lines)
    assert len(blocks["lighting"].data["rooms"]) == 2
    assert blocks["lighting"].data["extra"] == 1


def test_evening_layout_fills_both_columns_with_live_room_climate(now,config):
    from lares_display.state.models import Message
    state = demo_state(now)
    state.schedule = []
    state.insights = [Message("warm", "Study is occupied and unusually warm.",1)]
    renderer = Renderer(config["display"])
    image = renderer.render(state,now)
    placements = {p.block.key:p for p in renderer.last_layout.placements}
    assert {"climate","home_check"} <= placements.keys()
    climate,check = placements["climate"],placements["home_check"]
    assert climate.bounds[1:4:2] == check.bounds[1:4:2]
    assert climate.bounds[2] + renderer.engine.gap == check.bounds[0]
    assert check.bounds[2] == renderer.engine.width-renderer.engine.margin
    assert climate.block.data["temperature_rooms"] == 3
    assert image.mode == "1" and image.size == (800,480)


def test_lone_card_expands_and_reflows_when_neighbor_expires(now):
    engine = LayoutEngine()
    cards = [Block("a","A",2,120,100),Block("b","B",3,120,100,expires_at=now.isoformat())]
    layout = engine.choose(cards,now)
    assert len(layout.placements) == 1
    assert layout.placements[0].bounds[0] == engine.margin
    assert layout.placements[0].bounds[2] == engine.width-engine.margin


def test_whole_home_includes_empty_rooms_and_preserves_missing_coverage(now):
    state = demo_state(now)
    for room in state.rooms.values():
        room.occupied = False
    state.rooms["bedroom"].temperature = 32
    state.rooms["study"].temperature = state.rooms["study"].humidity = None
    card = whole_home_card(state)
    assert "Bedroom max" in card.lines[0]
    assert "T2/3 RH2/3" in card.title
    for room in state.rooms.values():
        room.temperature = room.humidity = None
    assert whole_home_card(state) is None


def test_home_check_reports_empty_room_lights_and_partial_cover_coverage(now):
    state = demo_state(now)
    state.rooms["bedroom"].light_brightness = 1
    state.rooms["study"].light_brightness = None
    state.rooms["study"].occupied = None
    state.rooms["living"].curtain_position = None
    card = home_check_card(state)
    assert card.priority == 1 and "Empty-room lights: Bedroom" in card.lines[0]
    assert card.data["light_rooms"] == 2 and card.data["empty_lit_rooms"] == 1
    assert card.data["curtain_rooms"] == 2 and card.data["open_curtain_rooms"] == 2
    assert "Bedroom 100%" in card.lines[1]


def test_natural_light_omits_missing_colour_temperature_and_handles_no_weather(config,now):
    state = demo_state(now)
    state.outdoor.cct = None
    state.weather.condition = "Unknown"
    renderer = Renderer(config["display"])
    assert renderer.render(state,now).mode == "1"
    card = next(p.block for p in renderer.last_layout.placements if p.block.key == "outdoor")
    assert card.lines == []


def test_home_check_counts_non_dimmable_lights_and_ignores_unknown_occupancy(now):
    state = demo_state(now)
    room = state.rooms["bedroom"]
    room.light_on,room.light_brightness,room.occupied = True,None,None
    card = home_check_card(state)
    assert card.data["light_rooms"] == 3 and card.data["lit_rooms"] == 3
    assert card.data["empty_lit_rooms"] == 0 and card.priority == 2


@pytest.mark.parametrize("on,brightness,cct,expected",[
    (False,0,4600,("Off","")),
    (True,42,4600,("4,600 K","42%")),
    (True,42,None,("On","42%")),
    (True,None,None,("On","")),
    (None,None,None,("","")),
])
def test_lighting_readout_uses_power_and_measurements_without_mode_placeholders(now,on,brightness,cct,expected):
    room = demo_state(now).rooms["study"]
    room.light_on,room.light_brightness,room.light_cct = on,brightness,cct
    room.lighting_mode = "未接入"
    assert lighting_readout(room) == expected


def test_lighting_excludes_rooms_without_light_data(now):
    state = demo_state(now)
    state.rooms["study"].light_brightness = state.rooms["study"].light_on = None
    card = lighting_card(state,2)
    assert card.data["extra"] == 0
    assert [r.label for r in card.data["rooms"]] == ["Living","Bedroom"]
    for room in state.rooms.values():
        room.light_on = room.light_brightness = None
    assert lighting_card(state) is None


def test_system_only_shows_confirmed_failures(now):
    state = demo_state(now)
    state.system["Optional"] = None
    assert system_card(state) is None
    state.system["HA"] = False
    card = system_card(state)
    assert card.priority == 1 and card.lines == ["HA  OFFLINE"]


def test_room_comfort_prioritizes_occupied_rooms_and_omits_unknowns(now,config):
    state = demo_state(now)
    state.schedule = []
    state.insights = []
    state.rooms["bedroom"].temperature = 40
    state.rooms["study"].humidity = None
    card = room_comfort_card(state,2)
    assert [room.label for room in card.data["rooms"]] == ["Study","Living"]
    assert card.lines[0] == "Study  23.2 C"
    renderer = Renderer(config["display"])
    renderer.render(state,now)
    keys = {p.block.key for p in renderer.last_layout.placements}
    assert "room_comfort" in keys and "system" not in keys
    for room in state.rooms.values():
        room.temperature = room.humidity = None
    assert room_comfort_card(state) is None


def test_healthy_footer_has_no_connection_filler_but_offline_keeps_age(config,now,monkeypatch):
    from lares_display.render.renderer import RenderContext
    values = []
    original = RenderContext.text
    def capture(self,xy,value,*args,**kwargs):
        values.append(value)
        return original(self,xy,value,*args,**kwargs)
    monkeypatch.setattr(RenderContext,"text",capture)
    state = demo_state(now)
    state.source = "ha"
    renderer = Renderer(config["display"])
    renderer.render(state,now)
    assert not any("HA CONNECTED" in value or "HA  OK" in value for value in values)
    state.stale = True
    state.timestamp = (now-timedelta(minutes=12)).isoformat()
    renderer.render(state,now)
    assert "OFFLINE / DATA 12m OLD" in values
