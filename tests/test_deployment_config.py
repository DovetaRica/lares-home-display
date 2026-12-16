from pathlib import Path

import pytest

from lares_display.config import load_config
from lares_display.ha.mapper import EntityMapper


def test_presence_aggregation_preserves_unknown():
    mapper = EntityMapper({})
    binding = {"any": [{"entity": "binary_sensor.example_a"}, {"entity": "binary_sensor.example_b"}]}
    states = {"binary_sensor.example_a": {"state": "off"}}
    assert mapper.value(states, binding) is None
    states["binary_sensor.example_b"] = {"state": "off"}
    assert mapper.value(states, binding) is False
    states["binary_sensor.example_b"] = {"state": "on"}
    assert mapper.value(states, binding) is True
    binding["map"] = {"True": "Occupied"}
    assert mapper.value(states, binding) == "Occupied"


def test_secret_file_and_env_precedence(config, monkeypatch, tmp_path):
    secret = tmp_path / "token"
    secret.write_text("example-test-secret\n", encoding="utf-8")
    monkeypatch.setenv("HA_TOKEN_FILE", str(secret))
    assert load_config(env_file=tmp_path/"absent")["ha"]["token"] == "example-test-secret"
    monkeypatch.setenv("HA_TOKEN", "example-env-secret")
    assert load_config(env_file=tmp_path/"absent")["ha"]["token"] == "example-env-secret"
    monkeypatch.delenv("HA_TOKEN")
    secret.unlink()
    with pytest.raises(ValueError, match="HA_TOKEN_FILE"):
        load_config(env_file=tmp_path/"absent")


@pytest.mark.parametrize("normal,minimum",[(59,60),(60,59),(60,61)])
def test_refresh_config_rejects_fast_or_blocked_clock(config,tmp_path,normal,minimum):
    import yaml
    directory = tmp_path/"config"
    directory.mkdir()
    refresh = dict(config["refresh"],normal_seconds=normal,minimum_seconds=minimum)
    (directory/"refresh.yaml").write_text(yaml.safe_dump(refresh),encoding="utf-8")
    with pytest.raises(ValueError,match="60-second"):
        load_config(directory,tmp_path/"absent")
