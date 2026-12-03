"""Hardware-free normalized evidence and explicit three-valued decisions."""
from dataclasses import dataclass
from enum import Enum


class State(str, Enum):
    UNKNOWN = 'UNKNOWN'
    OCCUPANCY_PENDING = 'OCCUPANCY_PENDING'
    OCCUPIED = 'OCCUPIED'
    VACANCY_PENDING = 'VACANCY_PENDING'
    VACANT = 'VACANT'


class EffectiveOccupancy(str, Enum):
    UNKNOWN = 'UNKNOWN'
    OCCUPIED = 'OCCUPIED'
    VACANT = 'VACANT'


@dataclass(frozen=True)
class Observation:
    source: str
    session_id: str
    sequence: int
    received_ns: int
    raw_target_count: int
    relevant_target_count: int
    timestamp: str | None = None

    def __post_init__(self):
        if not self.source or not self.session_id:
            raise ValueError('Source and session are required')
        for value in (self.sequence, self.received_ns, self.raw_target_count, self.relevant_target_count):
            if type(value) is not int or value < 0:
                raise ValueError('Evidence counts, sequence and receipt time must be nonnegative integers')
        if not self.relevant_target_count <= self.raw_target_count <= 3:
            raise ValueError('Relevant targets must be a subset of at most three raw targets')
