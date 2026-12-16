"""All entity IDs live in mapping data, never in state or renderer logic."""
import math
import re
from pathlib import Path
from typing import Any

import yaml


UNAVAILABLE = {"unknown", "unavailable", "none", ""}


def number(value: Any, low: float | None = None, high: float | None = None) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result) or (low is not None and result < low) or (high is not None and result > high):
        return None
    return result


def binary(value: Any) -> bool | None:
    text = str(value).lower()
    if text in {"on", "true", "occupied", "home", "open", "wet", "detected"}:
        return True
    if text in {"off", "false", "clear", "not_home", "closed", "dry"}:
        return False
    return None


class EntityMapper:
    def __init__(self, mapping: dict[str, Any]):
        if not isinstance(mapping, dict):
            raise ValueError("Entity mapping must be a YAML object")
        self.mapping = mapping
        for key in ("entities","rooms","system"):
            if not isinstance(mapping.get(key,{}),dict):
                raise ValueError("Entity groups must be YAML mappings")
        if any(not isinstance(value,dict) for value in mapping.get("rooms",{}).values()):
            raise ValueError("Each room must be a mapping")
        maintenance = mapping.get("maintenance", [])
        if not isinstance(maintenance, list):
            raise ValueError("Maintenance bindings must be a YAML list")
        keys = set()
        for spec in maintenance:
            if not isinstance(spec, dict) or spec.get("kind") not in ("battery", "filter"):
                raise ValueError("Maintenance kind must be battery or filter")
            key, label = spec.get("key"), spec.get("label")
            if not isinstance(key, str) or not key or key in keys or not isinstance(label, str) or not label.strip():
                raise ValueError("Maintenance bindings need unique keys and readable labels")
            if number(spec.get("below"), 0, 100) is None or isinstance(spec.get("below"), bool):
                raise ValueError("Maintenance thresholds must be percentages from 0 to 100")
            if "entity" not in spec and not ("value" in spec and spec["value"] is None):
                raise ValueError("Maintenance bindings require an entity or explicit value: null")
            keys.add(key)
        appliances = mapping.get("appliances", [])
        if not isinstance(appliances, list):
            raise ValueError("Appliance bindings must be a YAML list")
        keys = set()
        for spec in appliances:
            if not isinstance(spec, dict):
                raise ValueError("Each appliance must be a mapping")
            key, label, active = spec.get("key"), spec.get("label"), spec.get("active_states")
            if not isinstance(key, str) or not key or key in keys or not isinstance(label, str) or not label.strip():
                raise ValueError("Appliances need unique keys and readable labels")
            if "entity" not in spec or not isinstance(active, dict) or not active or any(
                    not isinstance(k, str) or not k or not isinstance(v, str) or not v.strip() for k,v in active.items()):
                raise ValueError("Appliances require an entity and explicit active state labels")
            keys.add(key)
        for key in ("alerts","schedule"):
            if not isinstance(mapping.get(key,[]),list):
                raise ValueError("Alerts and schedule must be YAML lists")
            for spec in mapping.get(key,[]):
                if not isinstance(spec,dict) or type(spec.get("priority",1 if key == "alerts" else 2)) is not int or spec.get("priority",1 if key == "alerts" else 2) not in range(4):
                    raise ValueError("Message priorities must be integers P0-P3")
                if key == "alerts" and (not isinstance(spec.get("text"),str) or not spec["text"].strip() or not isinstance(spec.get("after_seconds",0),(int,float)) or spec.get("after_seconds",0)<0):
                    raise ValueError("Alert rules require text and a nonnegative delay")
        self.entity_ids: set[str] = set()
        self._collect(mapping)

    def _collect(self, item: Any):
        if isinstance(item, dict):
            if "any" in item and (not isinstance(item["any"],list) or not item["any"]):
                raise ValueError("Presence aggregation requires a nonempty list")
            if "entity" in item:
                value = item["entity"]
                if not isinstance(value, str) or not re.fullmatch(r"[a-z_]+\.[a-z0-9_]+", value):
                    raise ValueError("Each entity binding needs a valid domain.object_id")
                self.entity_ids.add(value)
            for value in item.values():
                self._collect(value)
        elif isinstance(item, list):
            for value in item:
                self._collect(value)

    @classmethod
    def load(cls, path: Path) -> "EntityMapper":
        return cls(yaml.safe_load(path.read_text(encoding="utf-8")) or {})

    def raw(self, states: dict[str, dict], binding: Any) -> dict:
        raw = states.get(binding.get("entity", ""), {}) if isinstance(binding, dict) else {}
        if not isinstance(raw, dict):
            return {}
        return {**raw, "attributes": raw.get("attributes") if isinstance(raw.get("attributes"), dict) else {}}

    def value(self, states: dict[str, dict], binding: Any) -> Any:
        if isinstance(binding,dict) and "value" in binding:
            return binding["value"]
        if isinstance(binding,dict) and "any" in binding:
            values = [binary(self.value(states,item)) for item in binding["any"]]
            value = True if True in values else False if values and all(value is False for value in values) else None
            return binding.get("map",{}).get(str(value),value)
        raw = self.raw(states, binding)
        if str(raw.get("state", "")).lower() in UNAVAILABLE:
            return None
        value = raw.get("attributes", {}).get(binding["attribute"]) if isinstance(binding, dict) and "attribute" in binding else raw.get("state")
        return binding.get("map",{}).get(str(value),value) if isinstance(binding,dict) else value
