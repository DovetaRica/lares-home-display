from datetime import datetime, timezone
from pathlib import Path

import pytest

from lares_display.config import load_config
from lares_display.ha.mapper import EntityMapper


@pytest.fixture
def now():
    return datetime(2026,10,5,14,12,tzinfo=timezone.utc)


@pytest.fixture
def config(monkeypatch,tmp_path):
    for key in ("HA_URL","HA_TOKEN","HA_TOKEN_FILE","HA_TRANSPORT","LARES_ENTITIES","LARES_FONT_REGULAR","LARES_FONT_BOLD","LARES_API_TOKEN"):
        monkeypatch.delenv(key,raising=False)
    return load_config(Path(__file__).parents[1]/"config",tmp_path/"absent.env")


@pytest.fixture
def mapper():
    return EntityMapper.load(Path(__file__).parents[1]/"config/entities.example.yaml")


@pytest.fixture
def states(now):
    def item(key,state,attrs=None):
        return {"entity_id":key,"state":state,"attributes":attrs or {},"last_changed":now.isoformat(),"last_updated":now.isoformat()}
    rows = [item("input_select.example_home_mode","Quiet"),item("sensor.example_outdoor_lux","8240"),
            item("sensor.example_outdoor_cct","6850"),item("binary_sensor.example_study_presence","on"),
            item("sensor.example_study_temperature","23.2"),item("sensor.example_study_lux","260"),
            item("light.example_study_main","on",{"brightness":107,"color_temp":217}),
            item("cover.example_study_curtain","open",{"current_position":70}),
            item("weather.example_home","cloudy",{"temperature":18.5}),
            item("binary_sensor.example_water","off")]
    return {row["entity_id"]:row for row in rows}
