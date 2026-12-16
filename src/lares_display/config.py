from importlib.resources import files
import os
import math
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
import yaml


def read_yaml(path):
    value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(value,dict):
        raise ValueError("Configuration files must contain YAML objects")
    return value


def load_config(directory=Path("config"), env_file=Path(".env")):
    load_dotenv(env_file,override=False)
    result = {}
    for name in ("display", "refresh", "insight"):
        path = directory / (name + ".yaml")
        result[name] = read_yaml(path) if path.is_file() else yaml.safe_load(files("lares_display").joinpath("defaults",name+".yaml").read_text(encoding="utf-8"))
    display, refresh = result["display"],result["refresh"]
    resolution = (display.get("width"),display.get("height"))
    if resolution not in ((800,480),(960,640)):
        raise ValueError("Supported render profiles are 800x480 and 960x640; images are never rescaled")
    if type(display.get("compact",resolution == (800,480))) is not bool:
        raise ValueError("Display compact must be a YAML boolean")
    if display.get("layout", "cards") not in ("cards", "dense"):
        raise ValueError("Display layout must be cards or dense")
    if not 16 <= display.get("margin",24) <= 48 or not 4 <= display.get("gap",12) <= 32:
        raise ValueError("Invalid layout margins/gap")
    for key in ("normal_seconds","debounce_seconds","minimum_seconds","full_refresh_interval"):
        value = refresh.get(key)
        if type(value) not in (int,float) or not math.isfinite(value) or value < 0:
            raise ValueError("Refresh values must be nonnegative numbers")
    if refresh["normal_seconds"] < 60 or refresh["full_refresh_interval"] < refresh["normal_seconds"] or refresh["minimum_seconds"] < 60 or refresh["minimum_seconds"] > refresh["normal_seconds"]:
        raise ValueError("Use >=60-second periodic/minimum, minimum <= periodic, and a longer full refresh interval")
    sizes = display.get("typography",{}).get("sizes",{})
    if set(sizes) - {"title","primary","body","section"} or any(type(v) is not int or not 16 <= v <= 56 for v in sizes.values()):
        raise ValueError("Use the four typography levels with sizes 16-56")
    typography = display.setdefault("typography",{})
    hardware = display.setdefault("hardware",{})
    if type(hardware.get("confirmed", False)) is not bool:
        raise ValueError("Hardware confirmed must be a YAML boolean")
    if hardware.get("confirmed") and (resolution != (800,480) or tuple(hardware.get("resolution",[])) != resolution or hardware.get("driver") != "GxEPD2_750_GDEY075T7"):
        raise ValueError("Only the verified 800x480 GxEPD2_750_GDEY075T7 hardware profile is supported")
    for weight in ("regular","bold"):
        configured = os.environ.get("LARES_FONT_"+weight.upper()) or typography.get(weight)
        typography[weight] = str(Path(configured).resolve()) if configured else None
    result["timezone"] = ZoneInfo(display.get("timezone","UTC"))
    token = os.environ.get("HA_TOKEN","")
    token_file = os.environ.get("HA_TOKEN_FILE","")
    if not token and token_file:
        try:
            with Path(token_file).open(encoding="utf-8-sig") as secret:
                token = secret.read(8193).strip()
            if not token or len(token) > 8192:
                raise ValueError()
        except (OSError,UnicodeError,ValueError):
            raise ValueError("HA_TOKEN_FILE must be readable and contain a valid token") from None
    result["ha"] = {"url":os.environ.get("HA_URL",""),"token":token,
                    "transport":os.environ.get("HA_TRANSPORT","auto")}
    entities = Path(os.environ.get("LARES_ENTITIES",str(directory/"entities.local.yaml")))
    result["entities"] = entities
    result["api_token"] = os.environ.get("LARES_API_TOKEN","")
    return result
