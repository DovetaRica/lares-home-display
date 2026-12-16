from datetime import timedelta, timezone

import pytest

from lares_display.demo import demo_state
from lares_display.ha.mapper import EntityMapper
from lares_display.layout.blocks import appliances_card, environment_card
from lares_display.refresh.policy import RefreshPolicy
from lares_display.render.renderer import Renderer, RenderContext
from lares_display.state.builder import StateBuilder
from lares_display.state.models import HomeState, Message, RoomState


def test_home_averages_exclude_invalid_readings_independently(now):
    state = HomeState(now.isoformat(),rooms={
        'a': RoomState(temperature=20,humidity=40,occupied=True),
        'b': RoomState(temperature=30,humidity=None,occupied=False),
        'c': RoomState(temperature=float('nan'),humidity=60),
        'd': RoomState(temperature=None,humidity=101),
    })
    assert environment_card(state).data == {'temperature':25,'humidity':50}
    state.rooms = {'a': RoomState(temperature=0,humidity=0)}
    assert environment_card(state).data == {'temperature':0,'humidity':0}
    state.rooms = {'a': RoomState(lux=500,occupied=True)}
    assert environment_card(state) is None


def test_dense_display_has_only_average_environment_without_presence_or_lux(now,config,monkeypatch):
    texts = []
    original = RenderContext.text
    def capture(self,xy,value,*args,**kwargs):
        texts.append(str(value))
        return original(self,xy,value,*args,**kwargs)
    monkeypatch.setattr(RenderContext,'text',capture)
    state = demo_state(now)
    state.insights = [Message('daylight_drop','Illuminance warning',1),
                      Message('temperature:study','Study is occupied and warm',1)]
    state.rooms['study'].occupied=False
    renderer=Renderer({**config['display'],'layout':'dense','gap':6})
    image=renderer.render(state,now)
    assert image.mode=='1' and len(image.tobytes())==48000
    assert '平均温度' in texts and '平均湿度' in texts
    assert not any(word in text for text in texts for word in
                   ['有人','无人','空房','照度','lux','Illuminance','occupied'])
    assert {'outdoor','insights','home','room_comfort'}.isdisjoint(
        p.block.key for p in renderer.last_layout.placements)


def appliance_mapping():
    return {'appliances':[{'key':'dishwasher','label':'Dishwasher',
        'entity':'sensor.example_operation','active_states':{'run':'Running'},
        'progress':{'entity':'sensor.example_progress'},
        'remaining':{'entity':'sensor.example_remaining'}}]}


@pytest.mark.parametrize('operation',['ready','inactive','finished','pause','unknown','unavailable','on'])
def test_appliances_are_hidden_unless_explicitly_working(now,operation):
    state=StateBuilder(EntityMapper(appliance_mapping())).build({
        'sensor.example_operation':{'state':operation},
        'sensor.example_progress':{'state':'100'}},now)
    assert state.appliances==[] and appliances_card(state,now) is None


@pytest.mark.parametrize('unit,value,expected',[('h',2,120),('h',1.91666666666667,115),('min',20,20),('s',90,1.5),('unknown',7,None)])
def test_running_appliance_units_cache_and_recovery(now,unit,value,expected):
    builder=StateBuilder(EntityMapper(appliance_mapping()))
    states={'sensor.example_operation':{'state':'run'},
            'sensor.example_progress':{'state':'27'},
            'sensor.example_remaining':{'state':str(value),'attributes':{'unit_of_measurement':unit}}}
    state=builder.build(states,now)
    item,=state.appliances
    assert item.text=='Dishwasher  Running'
    assert item.evidence=={'progress':27,'remaining_minutes':expected}
    assert HomeState.from_dict(state.to_dict())==state
    assert HomeState.from_dict({'timestamp':now.isoformat()}).appliances==[]
    offline=builder.offline(state,now+timedelta(minutes=5))
    assert offline.appliances==state.appliances and appliances_card(offline,now) is None
    policy=RefreshPolicy(normal_seconds=600,minimum_seconds=60)
    policy.committed(state,0,True)
    states['sensor.example_operation']['state']='finished'
    stopped=builder.build(states,now)
    assert appliances_card(stopped,now) is None
    assert not policy.evaluate(stopped,100).refresh
    assert policy.evaluate(stopped,130).reason=='state_change'


@pytest.mark.parametrize('count',[1,4,7])
def test_active_appliances_fit_and_keep_bottom_maintenance(now,config,count,monkeypatch):
    state=demo_state(now)
    state.appliances=[Message(str(i),f'Device {i} running',evidence={'progress':27,'remaining_minutes':30}) for i in range(count)]
    state.battery_levels=[Message('battery','Door 35%',evidence={'percent':35})]
    shown=[]
    original=RenderContext.text
    def capture(self,xy,value,*args,**kwargs):
        if str(value).startswith('Device '):shown.append(value)
        return original(self,xy,value,*args,**kwargs)
    monkeypatch.setattr(RenderContext,'text',capture)
    renderer=Renderer({**config['display'],'layout':'dense','gap':6})
    renderer.render(state,now)
    placements={p.block.key:p for p in renderer.last_layout.placements}
    assert {'appliances','climate','maintenance'} <= placements.keys()
    assert placements['maintenance'].bounds[3]==renderer.engine.bottom
    assert all(p.bounds[3]<=renderer.engine.bottom for p in placements.values())
    assert len(shown)==count


@pytest.mark.parametrize('bad',[None,{},[{'key':'bad','label':'Bad','entity':'sensor.example','active_states':[]}],
    [{'key':'bad','label':'Bad','entity':'sensor.example','active_states':{}}]])
def test_appliance_rules_require_explicit_active_state_mapping(bad):
    with pytest.raises(ValueError):EntityMapper({'appliances':bad})


@pytest.mark.parametrize('reported,expected',[('start',True),('pause',False),('idle',False),('0',False),(None,False)])
def test_reported_start_pause_attribute_does_not_use_power_state(now,reported,expected):
    mapping={'appliances':[{'key':'dryer','label':'Dryer','entity':'binary_sensor.example_status',
             'attribute':'control_status','active_states':{'start':'Drying'}}]}
    state=StateBuilder(EntityMapper(mapping)).build({'binary_sensor.example_status':{
        'state':'on','attributes':{'control_status':reported,'power':'on'}}},now)
    assert bool(state.appliances) is expected
