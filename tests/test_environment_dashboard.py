"""P3.3c boundaries: opt-in simulation and transport identities; no physical MQTT."""
import asyncio
import time
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from backend.app import main
from backend.app.environment import Environment, SensorConfig
from backend.app.environment.simulation import SyntheticEnvironment


@pytest.mark.parametrize('mode',['simulator','ld2450','replay'])
def test_controls_forbidden_without_explicit_synthetic_source(monkeypatch,mode):
    async def idle(hub): await asyncio.Event().wait()
    monkeypatch.setattr(main,'run_radar',idle)
    monkeypatch.setenv('SMARTSPACE_SOURCE',mode)
    replay=SimpleNamespace(run=idle,snapshot=lambda:{'mode':'replay'}) if mode=='replay' else None
    with TestClient(main.create_app(replay_session=replay)) as client:
        assert client.post('/api/simulation/environment',json={'sensor_id':'room_illuminance','action':'value','value':0}).status_code==409
        data=client.get('/api/environment').json();assert data['sensors']==[]
        assert 'environment_simulation' not in client.get('/api/runtime').json()


@pytest.mark.parametrize('action,value',[('value',0),('value',185.4),('darkness',None),('high',None),('rising',None),('falling',None),('loss',None),('recover',None)])
def test_interactive_source_controls(action,value):
    producer=SyntheticEnvironment([], 'low');producer.tick()
    producer.control('room_illuminance',action,value)
    producer.clock.ns=20_000_000_000;producer.tick()
    s=producer.environment.snapshot();r=s['sensors'][0]
    assert s['source']=='synthetic' and s['evidence_kind']=='synthetic'
    if action=='loss':assert r['status']=='stale' and r['value'] is None
    else:assert r['status']=='fresh' and r['diagnostics']['accepted']>=2
    if action=='value':assert r['value']==value


def test_simulation_goes_through_validation_and_is_per_sensor():
    producer=SyntheticEnvironment([SensorConfig('first'),SensorConfig('second')],'low');producer.tick()
    producer.control('first','invalid');producer.clock.ns=4_000_000_000;producer.tick()
    first,second=producer.environment.snapshot()['sensors']
    assert first['diagnostics']['invalid']==2 and first['value']==50
    assert second['diagnostics']['invalid']==0 and second['value']==15.5


def test_loss_recovery_and_bounded_long_simulation():
    producer=SyntheticEnvironment([SensorConfig('room_illuminance',history_capacity=16)],'low');producer.tick()
    producer.control('room_illuminance','loss');producer.clock.ns=11_000_000_000;producer.tick()
    assert producer.environment.snapshot()['sensors'][0]['status']=='stale'
    producer.control('room_illuminance','recover');producer.tick()
    for i in range(1,20001):producer.clock.ns=11_000_000_000+i*2_000_000_000;producer.tick()
    r=producer.environment.snapshot()['sensors'][0]
    assert r['status']=='fresh' and len(r['history'])==16
    assert r['diagnostics']['accepted']==20002


def test_api_control_contract_pause_and_independent_occupancy():
    with TestClient(main.create_app(environment_fixture='low')) as client:
        assert client.get('/api/runtime').json()['environment_simulation'] is True
        client.post('/api/simulation/pause')
        env=client.get('/api/environment').json();occ=client.get('/api/occupancy').json()
        response=client.post('/api/simulation/environment',json={'sensor_id':'room_illuminance','action':'value','value':0})
        assert response.status_code==200
        time.sleep(.15);assert client.get('/api/environment').json()==env
        assert client.app.state.hub.target_count==3
        assert client.get('/api/occupancy').json()['transition_count']==occ['transition_count']
        client.post('/api/simulation/resume');time.sleep(.15)
        assert client.get('/api/environment').json()['sensors'][0]['value']==0


@pytest.mark.parametrize('payload,status',[
    ({'sensor_id':'missing','action':'loss'},404),
    ({'sensor_id':'room_illuminance','action':'value'},422),
    ({'sensor_id':'room_illuminance','action':'value','value':-1},422),
    ({'sensor_id':'room_illuminance','action':'value','value':True},422),
    ({'sensor_id':'room_illuminance','action':'turn_on'},422)])
def test_control_rejects_bad_requests(payload,status):
    with TestClient(main.create_app(environment_fixture='low')) as client:
        assert client.post('/api/simulation/environment',json=payload).status_code==status


def test_headers_reset_with_engine_without_json_contract_changes():
    with TestClient(main.create_app()) as client:
        a=client.get('/api/environment');b=client.get('/api/occupancy')
        assert a.headers['x-smartspace-timeline']==b.headers['x-smartspace-timeline']
        assert a.headers['x-environment-evaluation']==client.get('/api/environment').headers['x-environment-evaluation']
        assert 'evaluation_id' not in a.json()
        client.app.state.hub.environment=Environment()
        c=client.get('/api/environment');d=client.get('/api/occupancy')
        assert c.headers['x-environment-evaluation']!=a.headers['x-environment-evaluation']
        assert c.headers['x-smartspace-timeline']==d.headers['x-smartspace-timeline']!=b.headers['x-smartspace-timeline']


def test_live_empty_registry_preserves_user_validated_contract(monkeypatch):
    async def connected_without_sensor(hub):
        hub.environment.transport(True)
        await asyncio.Event().wait()
    monkeypatch.setenv('SMARTSPACE_SOURCE','ld2450')
    monkeypatch.setattr(main,'run_radar',connected_without_sensor)
    with TestClient(main.create_app()) as client:
        s=client.get('/api/environment').json();assert s.pop('evaluated_at_ns')>=0
        assert s==dict(schema_version=1,source='live',evidence_kind='unknown',session_id=None,
                       time_basis='backend_monotonic',status='not_configured',acquisition_connected=True,
                       unknown_messages=0,sensors=[])
