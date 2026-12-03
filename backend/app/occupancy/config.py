"""Immutable policy; seconds are converted once to integer nanoseconds."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class OccupancyConfig:
    presence_confirmation_s: float = 0.5
    absence_confirmation_s: float = 30.0
    telemetry_ttl_s: float = 2.0
    minimum_relevant_targets: int = 1
    history_capacity: int = 256

    def __post_init__(self):
        for value in (self.presence_confirmation_s, self.absence_confirmation_s,
                      self.telemetry_ttl_s):
            if (type(value) not in (int, float) or not math.isfinite(value)
                    or not 1e-9 <= value <= 86400):
                raise ValueError('Durations must be finite seconds in [1e-9, 86400]')
        if type(self.minimum_relevant_targets) is not int or not 1 <= self.minimum_relevant_targets <= 3:
            raise ValueError('minimum_relevant_targets must be an integer in [1, 3]')
        if type(self.history_capacity) is not int or not 1 <= self.history_capacity <= 10000:
            raise ValueError('history_capacity must be an integer in [1, 10000]')

    @property
    def ttl_ns(self):
        return round(self.telemetry_ttl_s * 1_000_000_000)

    def confirmation_ns(self, positive):
        value = self.presence_confirmation_s if positive else self.absence_confirmation_s
        return round(value * 1_000_000_000)
