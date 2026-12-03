"""P3.3a contract, isolation, freshness and deterministic clocks; no external broker."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from backend.app.environment import Environment, SensorConfig, ingest
from backend.app.environment.validation import validate, MeasurementError
from backend.app.environment.fixtures import SCENARIOS, fixture_environment, fixture_payload
from backend.app.main import create_app, StateHub, watch_environment
from backend.app.mqtt_consumer import MQTTConsumer
from mqtt_capture.environment_topics import ENVIRONMENT_TOPIC
from mqtt_capture.replay import VirtualClock
from simulator.simulate_radar import load_config

C = SensorConfig('room_illuminance')
def payload(**changes):
    p = dict(schema='smartspace.environment.measurement', version=1, device=C.device,
             sensor_id=C.sensor_id, quantity='illuminance', value=185.4, unit='lx', boot_id='boot-a', seq=1)
    p.update(changes)
    return json.dumps(p).encode()

def setup(configs=(C,)):
    clock = VirtualClock()
    return Environment(configs, clock_ns=clock.now_ns, utc_now=lambda: None), clock

def row(e, index=0):
    return e.snapshot()['sensors'][index]

def test_empty_and_waiting():
    assert Environment().snapshot()['sensors'] == []
    assert Environment().snapshot()['status'] == 'not_configured'
    e, _ = setup()
    assert row(e)['status'] == 'waiting' and row(e)['value'] is None

@pytest.mark.parametrize('value', [0, 0.0, .01, 185.4, 200000.25])
def test_first_and_update_numeric(value):
    e, clock = setup()
    assert ingest(e, C.topic, payload(value=value)) == 'accepted'
    assert row(e)['value'] == value
    clock.ns = 2_000_000_000
    assert ingest(e, C.topic, payload(value=value+1, seq=2)) == 'accepted'
    assert row(e)['value'] == value+1 and row(e)['age_s'] == 0

@pytest.mark.parametrize('changes', [dict(value=-1), dict(value=float('nan')), dict(value=float('inf')),
    dict(value='0'), dict(value=True), dict(value=None), dict(unit='lux'), dict(quantity='temperature'),
    dict(version=2), dict(version=True), dict(schema='smartspace.ld2450.frame'), dict(sensor_id='../a'),
    dict(device=''), dict(boot_id=None), dict(seq=-1), dict(seq=True), dict(seq=1.5),
    dict(measured_monotonic_us=-1), dict(measured_monotonic_us=2**63), dict(extra=1)])
def test_invalid_contract(changes):
    e, clock = setup()
    ingest(e, C.topic, payload())
    clock.ns = 9_000_000_000
    assert ingest(e, C.topic, payload(**changes)) == 'invalid'
    assert row(e)['value'] == 185.4 and row(e)['age_s'] == 9
    assert row(e)['diagnostics']['last_message']['result'] == 'invalid'
    clock.ns = 10_000_000_000
    assert row(e)['status'] == 'stale' and row(e)['value'] is None

@pytest.mark.parametrize('raw', [b'\xff', b'', b'[]', b'null', b'{', b'{"version":1,"version":1}', b'x'*4097])
def test_bad_bytes(raw):
    e, _ = setup()
    assert ingest(e, C.topic, raw) == 'invalid'
    assert row(e)['last_valid'] is None and row(e)['status'] == 'waiting'

def test_unknown_registry_and_topic_identity():
    e, _ = setup()
    for i in range(1000):
        assert ingest(e, f'smartspace/esp32/environment/unknown{i}/illuminance/v1', payload()) == 'unauthorized'
    assert len(e.sensors) == 1 and e.snapshot()['unknown_messages'] == 1000
    assert ingest(e, C.topic, payload(sensor_id='other')) == 'invalid'
    assert ingest(e, C.topic, payload(device='other')) == 'invalid'

def test_duplicates_order_sessions_gaps_and_metadata_downgrade():
    e, clock = setup()
    ingest(e, C.topic, payload())
    clock.ns = 9_000_000_000
    assert ingest(e, C.topic, payload()) == 'duplicates'
    assert ingest(e, C.topic, payload(seq=0)) == 'out_of_order'
    assert row(e)['age_s'] == 9
    assert ingest(e, C.topic, payload(seq=4)) == 'accepted'
    assert row(e)['diagnostics']['sequence_discontinuities'] == 2
    assert ingest(e, C.topic, payload(boot_id='boot-b',seq=0)) == 'accepted'
    assert ingest(e, C.topic, payload(boot_id='boot-a',seq=99)) == 'out_of_order'
    p=json.loads(payload(boot_id='boot-b'));p.pop('seq')
    assert ingest(e,C.topic,json.dumps(p).encode()) == 'invalid'
    assert len([x for x in row(e)['history'] if x['kind']=='measurement']) == 3

def test_optional_metadata_and_unknown_sequence_diagnostics():
    e, clock = setup()
    p=json.loads(payload());p.pop('boot_id');p.pop('seq')
    b=json.dumps(p).encode()
    assert ingest(e,C.topic,b) == 'accepted'
    assert row(e)['diagnostics']['sequence_discontinuities'] is None
    assert row(e)['last_valid']['measurement'].get('measured_monotonic_us') is None
    clock.ns=9_000_000_000
    assert ingest(e,C.topic,b) == 'duplicates'
    p['value']=190
    assert ingest(e,C.topic,json.dumps(p).encode()) == 'accepted'
    assert row(e)['age_s'] == 0

def test_retained_and_mqtt_dup_do_not_establish_freshness():
    e, clock = setup()
    assert ingest(e,C.topic,payload(),retain=True) == 'retained'
    assert row(e)['status'] == 'waiting'
    ingest(e,C.topic,payload())
    clock.ns=10_000_000_000
    for flags in ({'retain':True},{'dup':True}):
        ingest(e,C.topic,payload(seq=2),**flags)
        assert row(e)['status'] == 'stale' and row(e)['value'] is None
    assert ingest(e,C.topic,payload(seq=2)) == 'accepted'
    assert row(e)['status'] == 'fresh'

def test_expiry_disconnect_reconnect_and_independent_sensors():
    c2=SensorConfig('desk_illuminance',ttl_s=20)
    e,clock=setup((C,c2))
    ingest(e,C.topic,payload())
    ingest(e,c2.topic,payload(sensor_id=c2.sensor_id))
    clock.ns=10_000_000_000
    assert row(e)['status']=='stale' and row(e,1)['status']=='fresh'
    e.transport(False)
    assert all(r['status']=='disconnected' and r['value'] is None for r in e.snapshot()['sensors'])
    e.transport(True)
    assert row(e,1)['status']=='disconnected'
    ingest(e,C.topic,payload(seq=2))
    assert row(e)['status']=='fresh' and row(e,1)['value'] is None

def test_frequency_variable_intervals_and_history_expiry_boundary():
    e,clock=setup()
    for n,t in enumerate([0,2,5]):
        clock.ns=t*10**9;ingest(e,C.topic,payload(seq=n))
    assert row(e)['diagnostics']['observed_hz'] == .4
    clock.ns=18*10**9;e.tick();e.tick()
    gaps=[x for x in row(e)['history'] if x['kind']=='discontinuity']
    assert gaps == [dict(kind='discontinuity',at_ns=15*10**9,reason='ttl_expired')]
    assert row(e)['diagnostics']['observed_hz'] is None
    ingest(e,C.topic,payload(seq=3))
    assert row(e)['status']=='fresh'

@pytest.mark.parametrize('config', [dict(ttl_s=0),dict(ttl_s=float('nan')),dict(ttl_s=1),
    dict(expected_interval_s=-1),dict(history_capacity=0),dict(history_capacity=True),
    dict(max_value=-1),dict(max_value=float('inf')),dict(min_value=100,max_value=10),
    dict(sensor_id='a/b'),dict(quantity='co2')])
def test_config_limits(config):
    with pytest.raises(ValueError):
        SensorConfig(**dict({'sensor_id':'room_illuminance'},**config))

def test_range_and_registry_limits():
    e,_=setup((SensorConfig('room_illuminance',max_value=100),))
    assert ingest(e,C.topic,payload(value=101))=='invalid'
    assert ingest(e,C.topic,payload(value=0))=='accepted'
    for configs in ([C,C],[SensorConfig('sensor'+str(i)) for i in range(33)]):
        with pytest.raises(ValueError): Environment(configs)

def test_memory_and_snapshot_concurrency():
    e,clock=setup((SensorConfig('room_illuminance',history_capacity=12),))
    def produce():
        for n in range(2000):
            ingest(e,C.topic,payload(seq=n))
    def read():
        for _ in range(300):
            r=row(e)
            if r['last_valid']:
                assert r['value']==r['last_valid']['measurement']['value']
                assert r['diagnostics']['accepted']>=1
            r['history'].clear()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures=[pool.submit(produce),pool.submit(read),pool.submit(read),pool.submit(read)]
        for f in futures:f.result()
    assert len(row(e)['history'])==12
    assert row(e)['diagnostics']['accepted']==2000
    assert len(e.sensors[C.sensor_id].times)==32

def test_session_memory_bound_fails_closed():
    e,_=setup()
    for n in range(64):assert ingest(e,C.topic,payload(boot_id=f'boot-{n}'))=='accepted'
    assert ingest(e,C.topic,payload(boot_id='boot-65'))=='invalid'
    assert len(e.sensors[C.sensor_id].boots)==64

def test_origin_clock_order():
    e,_=setup()
    ingest(e,C.topic,payload(measured_monotonic_us=10))
    assert ingest(e,C.topic,payload(seq=2,measured_monotonic_us=9))=='out_of_order'
    assert ingest(e,C.topic,payload(seq=2,measured_monotonic_us=10))=='duplicates'

def test_channel_isolation_even_adapter_failure(monkeypatch):
    e,_=setup();consumer=MQTTConsumer(mode='frames',environment=e)
    before=deepcopy(consumer.normalizer.counters)
    assert consumer.on_message(None,None,SimpleNamespace(topic=C.topic,payload=b'bad',retain=False))=='invalid'
    def fail(*args,**kwargs):raise RuntimeError('fixture failure')
    monkeypatch.setattr('backend.app.mqtt_consumer.ingest_environment',fail)
    assert consumer.on_message(None,None,SimpleNamespace(topic=C.topic,payload=payload(),retain=False))=='environment_callback_error'
    assert consumer.normalizer.counters==before and consumer.callback_errors==0
    assert row(e)['diagnostics']['callback_errors']==1

def test_exact_subscriptions_and_transport():
    e,_=setup();consumer=MQTTConsumer(mode='frames',environment=e)
    subscriptions=[]
    client=SimpleNamespace(subscribe=lambda *args,**kwargs: subscriptions.append((args,kwargs)))
    consumer.on_connect(client,None,None,0,None)
    assert subscriptions[-1]==((C.topic,),{'qos':1})
    assert len(subscriptions)==2 and not any('#' in a[0][0] for a in subscriptions)
    consumer.on_disconnect(client,None,None,0,None)
    assert row(e)['status']=='disconnected'

def test_api_default_and_configured_without_hardware():
    for configs in ([],[C]):
        with TestClient(create_app(environment_configs=configs)) as client:
            r=client.get('/api/environment')
            assert r.status_code==200 and r.headers['cache-control']=='no-store'
            data=r.json()
            assert data['source']=='simulator'
            if configs:assert data['sensors'][0]['value'] is None
            else:assert data['sensors']==[]
            assert client.get('/health').status_code==200
            assert client.get('/api/occupancy').status_code==200
            assert client.get('/api/diagnostics').status_code==200
            assert client.post('/api/environment',json={}).status_code==405

def test_watcher_without_http_clients():
    async def check():
        hub=StateHub(load_config());hub.environment,clock=setup()
        ingest(hub.environment,C.topic,payload())
        task=asyncio.create_task(watch_environment(hub))
        clock.ns=10*10**9
        await asyncio.sleep(.01)
        assert hub.environment.sensors[C.sensor_id].status=='stale'
        task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
    asyncio.run(check())

@pytest.mark.parametrize('name',SCENARIOS)
def test_explicit_scenarios_deterministic(name):
    traces=[]
    for _ in range(2):
        e,clock=fixture_environment();trace=[]
        for n,(t,value) in enumerate(SCENARIOS[name]):
            clock.ns=round(t*1e9)
            ingest(e,C.topic,fixture_payload(value,n,C));trace.append(e.snapshot())
        traces.append(trace)
    assert traces[0]==traces[1]
    assert traces[0][-1]['source']=='synthetic'

def test_fixture_api_identifies_synthetic_and_pause(monkeypatch):
    import time
    with TestClient(create_app(environment_fixture='darkness')) as client:
        data=client.get('/api/environment').json()
        assert data['source']=='synthetic' and data['sensors'][0]['value']==0
        client.post('/api/simulation/pause')
        before=client.get('/api/environment').json()
        time.sleep(.15)
        assert client.get('/api/environment').json()==before
        client.post('/api/simulation/resume');time.sleep(.15)
        assert client.get('/api/environment').json()['evaluated_at_ns']>before['evaluated_at_ns']


def test_documented_wire_examples_and_schema():
    root=Path(__file__).parents[1]/'docs/contracts'
    examples=json.loads((root/'environment-measurement-v1.examples.json').read_text(encoding='utf-8'))
    schema=json.loads((root/'environment-measurement-v1.schema.json').read_text(encoding='utf-8'))
    assert schema['additionalProperties'] is False
    assert schema['properties']['value']=={'type':'number','minimum':0}
    for p in examples['valid']:
        assert validate(json.dumps(p).encode()).payload()==p
        assert set(schema['required'])<=set(p)<=set(schema['properties'])
    for case in examples['invalid']:
        with pytest.raises(MeasurementError):validate(json.dumps(case['payload']).encode())
    for raw in examples['invalid_raw']:
        with pytest.raises(MeasurementError):validate(raw.encode())
    with pytest.raises(MeasurementError):validate(bytes.fromhex(examples['invalid_binary_hex']))


def test_wrong_environment_topic_does_not_touch_radar():
    e,_=setup();consumer=MQTTConsumer(mode='frames',environment=e)
    before=deepcopy(consumer.normalizer.counters)
    assert consumer.on_message(None,None,SimpleNamespace(topic=C.topic.replace('illuminance/v1','temperature/v1'),payload=b'bad',retain=False))=='unauthorized'
    assert consumer.normalizer.counters==before
