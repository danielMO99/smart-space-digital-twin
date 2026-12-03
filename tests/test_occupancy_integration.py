"""P3.1 producer lifecycle and source-time replay integration, never production MQTT."""
import asyncio
import json
import os
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest
from backend.app.main import create_app, StateHub, watch_occupancy
from mqtt_capture.import_frames import import_file
from mqtt_capture.isolated_broker import IsolatedBroker, MqttPublisher
from mqtt_capture.replay import load_capture, VirtualClock
from mqtt_capture.replay_app import ReplaySession
from simulator.simulate_radar import load_config, make_frame


def wait_until(predicate, timeout=5):
    deadline = time.monotonic()+timeout
    while not predicate():
        if time.monotonic() > deadline:
            pytest.fail('Timed out waiting for occupancy condition')
        time.sleep(.01)


def test_simulation_confirms_without_http_or_websocket(monkeypatch):
    monkeypatch.setenv('SMARTSPACE_OCCUPANCY_CONFIG', '{"presence_confirmation_s":0.05}')
    with TestClient(create_app()) as client:
        engine = client.app.state.hub.occupancy
        wait_until(lambda: engine.snapshot()['state'] == 'OCCUPIED')
        assert not client.app.state.hub.subscribers
        assert client.get('/api/occupancy').json()['source'] == 'simulator'


def test_expiry_watcher_independent_of_http_and_websocket():
    async def check():
        clock = VirtualClock()
        hub = StateHub(load_config(), clock_ns=clock.now_ns)
        hub.publish(make_frame(hub.config, 0, targets=1), notify=False)
        task = asyncio.create_task(watch_occupancy(hub))
        try:
            clock.ns = 3_000_000_000
            await asyncio.sleep(.01)
            assert hub.occupancy.snapshot()['state'] == 'UNKNOWN'
            assert hub.occupancy.snapshot()['transition_reason'] == 'telemetry_expired'
        finally:
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
    asyncio.run(check())


@pytest.mark.mqtt
def test_real_live_bridge_occupancy_with_owned_broker(monkeypatch):
    """Exercise the live branch, changing only the endpoint to an owned local broker."""
    from backend.app import mqtt_consumer
    from mqtt_capture.frames import FRAME_TOPIC
    examples = json.loads((Path(__file__).parents[1]/'docs/contracts/ld2450-frame-v1.examples.json').read_text())
    with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
        import paho.mqtt.client as mqtt
        original_connect = mqtt.Client.connect
        def isolated_connect(client, host, port=1883, *args, **kwargs):
            assert host == broker.host and port == broker.port
            client.username_pw_set(broker.username, broker.password)
            return original_connect(client, host, port, *args, **kwargs)
        monkeypatch.setattr(mqtt.Client, 'connect', isolated_connect)
        monkeypatch.setattr(mqtt_consumer, 'BROKER', broker.host)
        monkeypatch.setattr(mqtt_consumer, 'PORT', broker.port)
        monkeypatch.setenv('SMARTSPACE_SOURCE', 'ld2450')
        monkeypatch.setenv('SMARTSPACE_ACQUISITION', 'frames')
        monkeypatch.setenv('SMARTSPACE_WS_HZ', '1')
        monkeypatch.setenv('SMARTSPACE_OCCUPANCY_CONFIG', '{"presence_confirmation_s":0.1,"absence_confirmation_s":0.2}')
        with TestClient(create_app()) as client, MqttPublisher(broker) as publisher:
            hub = client.app.state.hub
            wait_until(lambda: hasattr(hub, 'consumer') and hub.consumer.normalizer.connected)
            time.sleep(.1)  # allow the local SUBACK before first publication
            seq = 0
            def send(count):
                nonlocal seq
                seq += 1
                report = json.loads(json.dumps(examples[count]['payload']))
                report.update(seq=seq, selected_seq=seq, rx_us=seq*100000)
                publisher.publish(FRAME_TOPIC, json.dumps(report).encode(), qos=1)
                wait_until(lambda: hub.occupancy.snapshot()['observation_sequence'] == seq)
            send(1)
            time.sleep(.12)
            send(2)
            assert hub.occupancy.snapshot()['state'] == 'OCCUPIED'
            assert not hub.subscribers
            send(0)
            assert hub.occupancy.snapshot()['effective_occupancy'] == 'OCCUPIED'
            time.sleep(.22)
            send(0)
            assert hub.occupancy.snapshot()['state'] == 'VACANT'
            wait_until(lambda: hub.occupancy.snapshot()['state'] == 'UNKNOWN', 4)
            assert client.get('/api/occupancy').json()['observation_status'] == 'stale'
            assert client.get('/api/diagnostics').json()['service']['status'] == 'ok'
            assert client.get('/api/state').json()['observation']['occupancy'] == 'unknown'
            assert hub.consumer.callback_errors == 0


@pytest.mark.mqtt
def test_replay_api_source_time_is_identical_at_different_speeds(tmp_path):
    imported = tmp_path/'capture.jsonl'
    import_file(Path(__file__).parent/'fixtures/frame_reports/scenarios.synthetic.jsonl', imported,
                evidence_kind='synthetic')
    capture = load_capture(imported)
    snapshots = []
    for speed in ('10', '100'):
        with IsolatedBroker(os.environ['SMARTSPACE_TEST_MOSQUITTO']) as broker:
            session = ReplaySession(capture, broker, capture_name='synthetic', speed=speed,
                acquisition='frames', start_delay=0, allow_unknown_retain=True)
            with TestClient(create_app(replay_session=session)) as client:
                wait_until(lambda: session.summary is not None)
                snapshots.append(client.get('/api/occupancy').json())
                assert session.consumer.callback_errors == 0
                assert snapshots[-1]['time_basis'] == 'esp_processing_derived'
                assert snapshots[-1]['source'] == 'replay'
    assert snapshots[0] == snapshots[1]
