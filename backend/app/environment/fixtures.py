"""Explicit synthetic scenarios; never enabled by a live MQTT configuration."""
import asyncio
import json
from mqtt_capture.replay import VirtualClock
from . import Environment, SensorConfig, ingest
from .models import Measurement

SCENARIOS = {
    'darkness': [(0, 0), (2, 0)],
    'low': [(0, 15.5), (2, 15.5)],
    'high': [(0, 1200.5), (2, 1200.5)],
    'rising': [(i*2, i*100) for i in range(6)],
    'falling': [(i*2, 500-i*100) for i in range(6)],
    'step': [(0, 10), (2, 800)],
    'invalid': [(0, 50), (2, -1), (4, 'invalid')],
    'loss_recovery': [(0, 100), (2, 110), (15, 120)],
}

def fixture_environment(configs=()):
    clock = VirtualClock()
    environment = Environment(configs or [SensorConfig('room_illuminance')], clock_ns=clock.now_ns,
        utc_now=lambda: None, source='synthetic', evidence_kind='synthetic',
        session_id='environment-fixture', time_basis='fixture_virtual')
    return environment, clock

def fixture_payload(value, seq, config):
    return json.dumps(Measurement(config.device, config.sensor_id, 'illuminance', value, 'lx',
                                  'synthetic-fixture', seq, seq*2000000).payload()).encode()

async def run_fixture(hub, environment, clock, scenario):
    events = SCENARIOS[scenario]
    index = 0
    c = environment.configs[0]
    while True:
        if not hub.paused:
            while index < len(events) and round(events[index][0]*1e9) <= clock.ns:
                ingest(environment, c.topic, fixture_payload(events[index][1], index, c))
                index += 1
            environment.tick()
        await asyncio.sleep(.1)
        if not hub.paused:
            clock.ns += round(.1 * hub.speed_factor * 1e9)
