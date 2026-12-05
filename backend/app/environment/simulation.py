"""Opt-in in-memory producer. No MQTT client or physical command path."""
import asyncio
import uuid
from .fixtures import fixture_environment, fixture_payload, SCENARIOS
from .acquisition import ingest


class SyntheticEnvironment:
    def __init__(self, configs, scenario):
        self.environment, self.clock = fixture_environment(configs)
        self.environment.session_id = 'synthetic-' + uuid.uuid4().hex
        self.channels = {c.sensor_id: dict(events=list(SCENARIOS[scenario]), index=0,
                         origin=0, seq=0, mode='scenario', value=185.4, next_ns=0)
                         for c in self.environment.configs}

    def control(self, sensor_id, action, value=None):
        channel = self.channels[sensor_id]
        if action in SCENARIOS:
            channel.update(mode='scenario', events=list(SCENARIOS[action]), index=0,
                           origin=self.clock.ns)
        elif action == 'loss':
            channel['mode'] = 'loss'
        else:
            if action == 'value': channel['value'] = value
            channel.update(mode='constant', next_ns=self.clock.ns)

    def tick(self):
        for config in self.environment.configs:
            c = self.channels[config.sensor_id]
            values = []
            if c['mode'] == 'scenario':
                while c['index'] < len(c['events']):
                    at, value = c['events'][c['index']]
                    if c['origin'] + round(at*1e9) > self.clock.ns: break
                    values.append(value); c['index'] += 1
            elif c['mode'] == 'constant' and self.clock.ns >= c['next_ns']:
                values.append(c['value'])
                c['next_ns'] = self.clock.ns + round(config.expected_interval_s*1e9)
            for value in values:
                ingest(self.environment, config.topic, fixture_payload(value, c['seq'], config))
                c['seq'] += 1
                if isinstance(value, (int, float)) and value >= 0: c['value'] = value
        self.environment.tick()

    async def run(self, hub):
        while True:
            if not hub.paused: self.tick()
            await asyncio.sleep(.1)
            if not hub.paused: self.clock.ns += round(.1 * hub.speed_factor * 1e9)
