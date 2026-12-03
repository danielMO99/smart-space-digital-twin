"""Sensor-independent measurement contract. No transport or wall-clock state."""
from dataclasses import dataclass

SCHEMA = 'smartspace.environment.measurement'
VERSION = 1
MAX_INTEGER = 2**63 - 1

@dataclass(frozen=True)
class Measurement:
    device: str
    sensor_id: str
    quantity: str
    value: float
    unit: str
    boot_id: str | None = None
    seq: int | None = None
    measured_monotonic_us: int | None = None

    def payload(self):
        from dataclasses import asdict
        return dict(schema=SCHEMA, version=VERSION,
                    **{k: v for k, v in asdict(self).items() if v is not None})
