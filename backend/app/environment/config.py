"""Immutable, bounded configuration; an empty registry is the safe default."""
from dataclasses import dataclass
import math
from .validation import identifier

@dataclass(frozen=True)
class SensorConfig:
    sensor_id: str
    device: str = 'smartspace-esp32'
    mqtt_node: str = 'esp32'
    quantity: str = 'illuminance'
    unit: str = 'lx'
    expected_interval_s: float = 2.0
    ttl_s: float = 10.0
    min_value: float = 0.0
    max_value: float | None = None
    history_capacity: int = 256

    def __post_init__(self):
        if not all(identifier(v) for v in (self.sensor_id, self.device, self.mqtt_node)):
            raise ValueError('Invalid sensor/device/MQTT identifier')
        if self.quantity != 'illuminance' or self.unit != 'lx':
            raise ValueError('Only illuminance in lx is supported')
        for v in (self.expected_interval_s, self.ttl_s):
            if type(v) not in (int, float) or not math.isfinite(v) or not .001 <= v <= 86400:
                raise ValueError('Intervals must be finite seconds in [.001, 86400]')
        if self.ttl_s < self.expected_interval_s:
            raise ValueError('TTL must cover the expected interval')
        for v in (self.min_value, self.max_value):
            if v is not None and (type(v) not in (int, float) or not math.isfinite(v) or v < 0):
                raise ValueError('Configured range must be finite and nonnegative')
        if self.min_value is None or (self.max_value is not None and self.max_value < self.min_value):
            raise ValueError('Invalid configured range')
        if type(self.history_capacity) is not int or not 1 <= self.history_capacity <= 10000:
            raise ValueError('history_capacity must be in [1,10000]')

    @property
    def topic(self):
        return f'smartspace/{self.mqtt_node}/environment/{self.sensor_id}/illuminance/v1'

    @property
    def ttl_ns(self):
        return round(self.ttl_s * 1e9)

def load_configs(rows):
    if not isinstance(rows, (list, tuple)) or len(rows) > 32:
        raise ValueError('Expected at most 32 configured sensors')
    configs = tuple(row if isinstance(row, SensorConfig) else SensorConfig(**row) for row in rows)
    if len({c.sensor_id for c in configs}) != len(configs):
        raise ValueError('Sensor identifiers must be unique')
    return configs
