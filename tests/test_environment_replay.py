import json
from copy import deepcopy
import pytest
from backend.app.environment import SensorConfig
from mqtt_capture.environment import EnvironmentReplay
from mqtt_capture.environment_topics import ENVIRONMENT_TOPIC, is_environment_topic
from mqtt_capture.occupancy import OccupancyReplay
from mqtt_capture.replay import VirtualClock, replay, load_capture, CaptureValidationError
from simulator.simulate_radar import load_config
from tests.environment_capture_fixture import make_capture

C=SensorConfig('room_illuminance')

@pytest.mark.parametrize('mode',['radar','environment','combined'])
def test_lossless_capture_and_replay_modes(tmp_path,mode):
    path=tmp_path/'capture.jsonl';capture=make_capture(path,mode=mode)
    original=path.read_bytes();messages=[]
    result=replay(capture,clock=VirtualClock(),publish=lambda topic,payload,**kw:messages.append((topic,payload,kw)))
    assert result['status']=='complete' and result['published']==len(capture.payloads)
    assert [payload for _,payload,_ in messages]==list(capture.payloads.values())
    assert all(not flags['retain'] for _,_,flags in messages)
    assert path.read_bytes()==original
    assert load_capture(path).sha256==capture.sha256

@pytest.mark.parametrize('speed',[.5,1,10,100])
def test_combined_source_time_independent_of_speed(tmp_path,speed):
    capture=make_capture(tmp_path/'capture.jsonl')
    env=EnvironmentReplay(capture,[C]);occ=OccupancyReplay(capture,load_config())
    statuses=[];occupied=[]
    def advance(ns):env.advance_time(ns);occ.advance_time(ns)
    def emit(event):
        r=capture.records[event['sequence']];env.advance(r)
        if not is_environment_topic(r.get('topic')):occ.advance(r)
        statuses.append(env.environment.snapshot()['sensors'][0]['status'])
        occupied.append(occ.engine.snapshot()['state'])
    result=replay(capture,clock=VirtualClock(),speed=speed,emit=emit,advance_source_time=advance)
    assert result['status']=='complete'
    assert 'stale' in statuses and statuses[-1]=='fresh'
    assert occupied[-1]=='OCCUPIED' and 'UNKNOWN' not in occupied[10:]
    assert env.environment.snapshot()['sensors'][0]['age_s']==1
    frozen=env.environment.snapshot();env.environment.tick()
    assert env.environment.snapshot()==frozen  # no wall-time completion at EOF
    env.reset()
    assert env.environment.snapshot()['sensors'][0]['status']=='waiting'
    assert env.environment.snapshot()['evaluated_at_ns']==0

def test_pause_resume_and_clock_regression(tmp_path):
    capture=make_capture(tmp_path/'capture.jsonl',mode='environment')
    driver=EnvironmentReplay(capture,[C])
    driver.advance(capture.records[1]);driver.advance_time(9*10**9)
    frozen=driver.environment.snapshot()
    for _ in range(10):driver.environment.tick()
    assert driver.environment.snapshot()==frozen
    driver.advance_time(10*10**9)
    assert driver.environment.snapshot()['sensors'][0]['value'] is None
    with pytest.raises(ValueError):driver.advance_time(0)
    driver.reset();driver.advance(capture.records[1])
    assert driver.environment.snapshot()['sensors'][0]['value']==.5

def test_capture_rejects_nontelemetry_topic(tmp_path):
    path=tmp_path/'capture.jsonl';make_capture(path,mode='environment')
    text=path.read_text().replace(ENVIRONMENT_TOPIC,'smartspace/esp32/switch/light/command')
    bad=tmp_path/'bad.jsonl';bad.write_text(text)
    with pytest.raises(CaptureValidationError):load_capture(bad)

def test_recorded_disconnect_retained_duplicate_and_recovery(tmp_path):
    capture=make_capture(tmp_path/'capture.jsonl',mode='environment')
    driver=EnvironmentReplay(capture,[C])
    first=deepcopy(capture.records[1]);first['retain']=True
    assert driver.advance(first)=='retained'
    assert driver.environment.snapshot()['sensors'][0]['value'] is None
    second=deepcopy(capture.records[2]);second['dup']=True
    assert driver.advance(second)=='duplicates'
    driver.advance(dict(record_type='event',event='disconnected',sequence=3,monotonic_ns=3*10**9))
    assert driver.environment.snapshot()['sensors'][0]['status']=='disconnected'
    last=deepcopy(capture.records[3]);last['sequence']=4
    payloads=dict(capture.payloads);payloads[4]=capture.payloads[3]
    # Capture owns the original byte mapping; use a distinct derived view.
    from dataclasses import replace
    driver.capture=replace(capture,payloads=payloads)
    assert driver.advance(last)=='accepted'
    assert driver.environment.snapshot()['sensors'][0]['status']=='fresh'


def test_playback_clock_pause_speed_changes_and_source_engine(tmp_path):
    from mqtt_capture.playback_clock import PlaybackClock
    wall=VirtualClock();clock=PlaybackClock(1,wall_ns=wall.now_ns)
    capture=make_capture(tmp_path/'capture.jsonl',mode='environment')
    driver=EnvironmentReplay(capture,[C]);driver.advance(capture.records[1])
    wall.ns=2*10**9;driver.advance_time(clock.now_ns())
    assert driver.environment.snapshot()['sensors'][0]['age_s']==2
    clock.pause();wall.ns=100*10**9
    driver.advance_time(clock.now_ns())
    assert driver.environment.snapshot()['sensors'][0]['age_s']==2
    clock.set_speed(10);clock.resume();wall.ns+=10**9
    driver.advance_time(clock.now_ns())
    assert driver.environment.snapshot()['sensors'][0]['status']=='stale'
    assert driver.clock.ns==12*10**9
    clock.set_speed(.5);wall.ns+=2*10**9
    assert clock.now_ns()==13*10**9
    with pytest.raises(ValueError):clock.set_speed(0)


def test_long_replay_bounded_memory(tmp_path):
    capture=make_capture(tmp_path/'capture.jsonl',mode='environment')
    driver=EnvironmentReplay(capture,[SensorConfig('room_illuminance',history_capacity=16)])
    from backend.app.environment import ingest
    from tests.test_environment import payload
    for n in range(20000):
        driver.advance_time(n*2*10**9)
        ingest(driver.environment,C.topic,payload(seq=n))
    snapshot=driver.environment.snapshot()['sensors'][0]
    assert len(snapshot['history'])==16
    assert snapshot['diagnostics']['accepted']==20000
    assert snapshot['age_s']==0 and snapshot['value']==185.4
    assert snapshot['diagnostics']['observed_hz']==.5
