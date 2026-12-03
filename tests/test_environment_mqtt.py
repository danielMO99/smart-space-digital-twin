"""Owned loopback broker only. Real callbacks, read-only API, combined replay."""
import json
import os
import time
from pathlib import Path
from fastapi.testclient import TestClient
import paho.mqtt.client as mqtt
import pytest
from backend.app import mqtt_consumer
from backend.app.environment import SensorConfig
from backend.app.main import create_app
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.isolated_broker import IsolatedBroker,MqttPublisher
from mqtt_capture.replay_app import ReplaySession
from tests.test_environment import payload
from tests.environment_capture_fixture import make_capture

pytestmark=pytest.mark.mqtt
C=SensorConfig('room_illuminance',expected_interval_s=.05,ttl_s=.3)

def wait(predicate,timeout=5):
    end=time.monotonic()+timeout
    while not predicate():
        assert time.monotonic()<end,'Isolated MQTT timeout'
        time.sleep(.01)

def isolate(monkeypatch,broker):
    original=mqtt.Client.connect
    def connect(client,host,port=1883,*args,**kwargs):
        assert host==broker.host and port==broker.port
        client.username_pw_set(broker.username,broker.password)
        return original(client,host,port,*args,**kwargs)
    monkeypatch.setattr(mqtt.Client,'connect',connect)
    monkeypatch.setattr(mqtt_consumer,'BROKER',broker.host)
    monkeypatch.setattr(mqtt_consumer,'PORT',broker.port)
    monkeypatch.setenv('SMARTSPACE_SOURCE','ld2450')
    monkeypatch.setenv('SMARTSPACE_ACQUISITION','frames')

@pytest.mark.parametrize('channel',['radar','environment','combined'])
def test_live_channel_independence(monkeypatch,channel):
    with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
        isolate(monkeypatch,broker)
        with TestClient(create_app(environment_configs=[C])) as client,MqttPublisher(broker) as pub:
            hub=client.app.state.hub
            wait(lambda:hasattr(hub,'consumer') and hub.consumer.normalizer.connected)
            time.sleep(.1)
            report=json.loads((Path(__file__).parents[1]/'docs/contracts/ld2450-frame-v1.examples.json').read_text())[1]['payload']
            def radar(n):
                report.update(seq=n,selected_seq=n,rx_us=n*100000)
                pub.publish(FRAME_TOPIC,json.dumps(report).encode(),qos=1)
            def env(n):pub.publish(C.topic,payload(seq=n),qos=1)
            for n in range(1,7):
                if channel!='environment':radar(n)
                if channel!='radar' and n%2==0:env(n)
                time.sleep(.02)
            if channel!='environment':wait(lambda:hub.consumer.normalizer.report is not None)
            if channel!='radar':wait(lambda:hub.environment.snapshot()['sensors'][0]['value']==185.4)
            before=hub.environment.snapshot()['sensors'][0]['last_valid']
            pub.publish(FRAME_TOPIC,b'invalid-radar',qos=1)
            pub.publish(C.topic,b'invalid-environment',qos=1)
            wait(lambda:hub.environment.snapshot()['sensors'][0]['diagnostics']['invalid']==1)
            assert hub.environment.snapshot()['sensors'][0]['last_valid']==before
            assert hub.consumer.callback_errors==0
            # Environmental silence expires while new radar reports keep flowing.
            for n in range(10,30):radar(n);time.sleep(.02)
            assert hub.environment.snapshot()['sensors'][0]['value'] is None
            assert hub.consumer.normalizer.snapshot()['acquisition']['telemetry_status']=='fresh'
            # Radar silence cannot invalidate independent fresh environmental readings.
            for n in range(40,64):env(n);time.sleep(.1)
            assert hub.consumer.normalizer.snapshot()['acquisition']['telemetry_status']=='stale'
            assert hub.environment.snapshot()['sensors'][0]['status']=='fresh'
            assert client.get('/health').status_code==200
            assert client.get('/api/environment').json()['source']=='live'
            assert not hub.subscribers
            # Explicit disconnect and reconnection must await a new environmental sample.
            hub.mqtt_client.disconnect();wait(lambda:hub.environment.connected is False)
            hub.mqtt_client.reconnect();hub.mqtt_client.loop_start()
            wait(lambda:hub.consumer.normalizer.connected)
            assert hub.environment.snapshot()['sensors'][0]['value'] is None
            time.sleep(.1);env(100)
            wait(lambda:hub.environment.snapshot()['sensors'][0]['value']==185.4)

@pytest.mark.parametrize('mode',['radar','environment','combined'])
def test_isolated_capture_replay_app(tmp_path,mode):
    capture=make_capture(tmp_path/'capture.jsonl',mode=mode)
    with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
        session=ReplaySession(capture,broker,capture_name='synthetic-p33a',speed=100,start_delay=0,acquisition='frames')
        with TestClient(create_app(replay_session=session,environment_configs=[SensorConfig('room_illuminance')])) as client:
            wait(lambda:session.state['phase'] in ('complete','error'))
            assert session.state['phase']=='complete',session.snapshot()
            before=client.get('/api/environment').json()
            time.sleep(.2)
            assert client.get('/api/environment').json()==before
            assert before['source']=='replay' and before['evidence_kind']=='synthetic'
            assert before['sensors'][0]['value']==(None if mode=='radar' else 150.5)
            occupancy=client.get('/api/occupancy').json()
            assert occupancy['state']==('UNKNOWN' if mode=='environment' else 'OCCUPIED')


def test_combined_replay_pause_and_speed_change(tmp_path):
    capture=make_capture(tmp_path/'pause.jsonl')
    with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
        session=ReplaySession(capture,broker,capture_name='synthetic-pause',speed=10,start_delay=0,acquisition='frames')
        with TestClient(create_app(replay_session=session,environment_configs=[SensorConfig('room_illuminance')])) as client:
            wait(lambda:session.environment_replay is not None and session.environment_replay.clock.ns>=2*10**9)
            session.pause()
            time.sleep(.1)  # let the in-flight callback finish
            before=client.get('/api/environment').json()
            time.sleep(.2)
            assert client.get('/api/environment').json()==before
            session.set_speed(100);session.resume()
            wait(lambda:session.state['phase'] in ('complete','error'))
            assert session.state['phase']=='complete'
            assert client.get('/api/environment').json()['sensors'][0]['age_s']==1
            assert client.get('/api/occupancy').json()['state']=='OCCUPIED'


@pytest.mark.parametrize('mode',['environment','combined'])
def test_actual_recorder_environment_and_combined_roundtrip(tmp_path,monkeypatch,mode):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from mqtt_capture.record import capture as record_capture, Recorder
    from mqtt_capture.replay import load_capture, replay, VirtualClock
    from mqtt_capture.environment import EnvironmentReplay
    ready=threading.Event()
    subscribed=Recorder.on_subscribe
    def on_subscribe(self,*args):
        subscribed(self,*args)
        if self.ready:ready.set()
    monkeypatch.setattr(Recorder,'on_subscribe',on_subscribe)
    with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
        path=tmp_path/'recorded.jsonl'
        def factory(**kwargs):
            client=mqtt.Client(**kwargs)
            client.username_pw_set(broker.username,broker.password)
            return client
        with ThreadPoolExecutor(max_workers=1) as pool,MqttPublisher(broker) as pub:
            job=pool.submit(record_capture,path,broker=broker.host,port=broker.port,
                            duration=1,client_factory=factory,topics_mode=mode)
            assert ready.wait(5)
            expected=[]
            report=json.loads((Path(__file__).parents[1]/'docs/contracts/ld2450-frame-v1.examples.json').read_text())[1]['payload']
            for n in range(1,4):
                raw=payload(seq=n);pub.publish(C.topic,raw,qos=1);expected.append(raw)
                if mode=='combined':
                    report.update(seq=n,selected_seq=n,rx_us=n*100000)
                    raw=json.dumps(report).encode();pub.publish(FRAME_TOPIC,raw,qos=1);expected.append(raw)
            assert job.result(5)==0
            original=path.read_bytes();capture=load_capture(path)
            assert list(capture.payloads.values())==expected
            env=EnvironmentReplay(capture,[SensorConfig('room_illuminance')])
            result=replay(capture,clock=VirtualClock(),publish=pub.publish,
                advance_source_time=env.advance_time,
                emit=lambda event:env.advance(capture.records[event['sequence']]))
            assert result['status']=='complete' and result['published']==len(expected)
            final=env.environment.snapshot()['sensors'][0]
            assert final['diagnostics']['accepted']==3
            assert final['last_valid']['measurement']['value']==185.4
            # Recorder.close preserves its explicit disconnect event; it is not sensor failure.
            assert final['status']=='disconnected' and final['value'] is None
            assert path.read_bytes()==original
