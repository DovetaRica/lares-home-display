from dataclasses import replace
from datetime import datetime, timedelta, timezone

from .state.models import HomeState, LightingState, Message, OutdoorState, RoomState, ScheduleItem, WeatherState


def demo_state(now=None, scenario="normal"):
    now = now or datetime(2026,10,5,14,12,tzinfo=timezone.utc)
    rooms = {
        "study":RoomState("Study",True,23.2,46,260,5400,400,4600,42,4600,"Adaptive",70),
        "living":RoomState("Living",True,22.5,48,310,6000,350,3900,28,3900,"Adaptive",85),
        "bedroom":RoomState("Bedroom",False,21.8,47,480,6100,300,4000,0,None,"Natural",100),
    }
    state = HomeState(now.isoformat(),"Quiet",{key:room.occupied for key,room in rooms.items()},OutdoorState(8240,6850),rooms,
                      {key:LightingState(room.label,room.light_brightness,room.light_cct,room.lighting_mode) for key,room in rooms.items()},
                      {key:room.curtain_position for key,room in rooms.items()},WeatherState("cloudy",18.5),
                      [ScheduleItem("Package arriving",(now+timedelta(hours=2,minutes=18)).isoformat(),2,"delivery"),
                       ScheduleItem("Sunset",(now+timedelta(hours=4,minutes=30)).isoformat(),2,"sunset"),
                       ScheduleItem("Night mode",(now+timedelta(hours=7,minutes=48)).isoformat(),2,"sleep")],
                      {"HA":True,"NAS":True,"Network":True},source="demo")
    if scenario == "alert":
        state.alerts = [Message("water", "Water detected near the utility room.",0,100),
                        Message("door","Front door has been open for 14 minutes.",1,90)]
    elif scenario == "offline":
        state.timestamp = (now-timedelta(minutes=12)).isoformat()
        state.stale, state.system["HA"] = True,False
    elif scenario == "temperature":
        state.rooms["study"].temperature = 30.5
    return state


def demo_baseline(current, now):
    previous = HomeState.from_dict(current.to_dict())
    previous.timestamp = (now-timedelta(minutes=20)).isoformat()
    previous.outdoor.lux = 13200
    previous.rooms["study"].light_brightness = 31
    previous.source = "demo"
    return previous
