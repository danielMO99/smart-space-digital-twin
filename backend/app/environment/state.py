"""Bounded per-sensor state, with one lock and injectable monotonic time.

Availability is independent of last-message validation. No occupancy dependency.
"""
from collections import Counter, deque
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
import threading
import time
from .config import load_configs
from .models import Measurement

class SensorState:
    def __init__(self, config):
        self.config = config
        self.last = None
        self.last_result = None
        self.reason = 'no_valid_measurement'
        self.status = 'waiting'
        self.counters = Counter(received=0, accepted=0, invalid=0, duplicates=0,
                                out_of_order=0, retained=0, sequence_gaps=0, callback_errors=0)
        self.history = deque(maxlen=config.history_capacity)
        self.times = deque(maxlen=32)
        self.boots = set()  # Hard cap; never evict a retired session and accept it again.
        self.require_new = False
        self.previous = None

class Environment:
    def __init__(self, configs=(), *, clock_ns=time.monotonic_ns,
                 utc_now=lambda: datetime.now(timezone.utc).isoformat(),
                 source='live', evidence_kind='unknown', session_id=None,
                 time_basis='backend_monotonic'):
        self.configs = load_configs(configs)
        self.clock_ns, self.utc_now = clock_ns, utc_now
        self.source, self.evidence_kind = source, evidence_kind
        self.session_id, self.time_basis = session_id, time_basis
        self.lock = threading.RLock()
        self.sensors = {c.sensor_id: SensorState(c) for c in self.configs}
        self.by_topic = {c.topic: c.sensor_id for c in self.configs}
        self.connected = None
        self.unknown_messages = 0

    @property
    def topics(self):
        return tuple(self.by_topic)

    def event(self, s, kind, now, **data):
        s.history.append(dict(kind=kind, at_ns=now, **data))

    def _tick(self, now):
        for s in self.sensors.values():
            old = s.status
            if self.connected is False or s.require_new:
                s.status, s.reason = 'disconnected', 'acquisition_disconnected' if self.connected is False else 'awaiting_new_measurement_after_reconnect'
            elif s.last is None:
                s.status, s.reason = 'waiting', 'no_valid_measurement'
            elif now - s.last['received_ns'] >= s.config.ttl_ns:
                s.status, s.reason = 'stale', 'ttl_expired'
            else:
                s.status, s.reason = 'fresh', None
            if s.status == 'stale' and old != 'stale':
                self.event(s, 'discontinuity', s.last['received_ns'] + s.config.ttl_ns, reason='ttl_expired')
                s.times.clear()

    def tick(self):
        with self.lock:
            self._tick(self.clock_ns())

    def transport(self, connected):
        with self.lock:
            if self.connected == connected:
                return
            self.connected = connected
            now = self.clock_ns()
            for s in self.sensors.values():
                if not connected:
                    s.require_new = True
                    s.times.clear()
                    self.event(s, 'discontinuity', now, reason='acquisition_disconnected')
            self._tick(now)

    def reject(self, sensor_id, result, reason=None):
        with self.lock:
            s = self.sensors[sensor_id]
            s.last_result = dict(result=result, reason=reason)
            s.counters[result] += 1
            return result

    def accept(self, measurement: Measurement, *, received_utc=None):
        with self.lock:
            s = self.sensors[measurement.sensor_id]
            now = self.clock_ns()
            self._tick(now)
            p = s.previous
            if p is not None:
                if measurement.boot_id != p.boot_id:
                    if measurement.boot_id is None or measurement.boot_id in s.boots:
                        return self.reject(measurement.sensor_id, 'out_of_order', 'retired_or_missing_session')
                    if len(s.boots) >= 64:
                        return self.reject(measurement.sensor_id, 'invalid', 'session_capacity_reset_required')
                    self.event(s, 'discontinuity', now, reason='session_change')
                    s.times.clear()
                else:
                    # Reject metadata downgrade: it cannot establish a newer sample.
                    for field in ('seq', 'measured_monotonic_us'):
                        a, b = getattr(measurement, field), getattr(p, field)
                        if b is not None and a is None:
                            return self.reject(measurement.sensor_id, 'invalid', 'metadata_downgrade')
                        if a is not None and b is not None:
                            if a < b:
                                return self.reject(measurement.sensor_id, 'out_of_order', field)
                            if a == b:
                                return self.reject(measurement.sensor_id, 'duplicates', field)
                    if measurement.seq is None and measurement.measured_monotonic_us is None and measurement == p:
                        return self.reject(measurement.sensor_id, 'duplicates', 'no_new_sample_identity')
                    if measurement.seq is not None and p.seq is not None and measurement.seq > p.seq + 1:
                        missing = measurement.seq - p.seq - 1
                        s.counters['sequence_gaps'] += missing
                        self.event(s, 'discontinuity', now, reason='sequence_gap', missing=missing)
            if measurement.boot_id is not None:
                s.boots.add(measurement.boot_id)
            s.previous = measurement
            s.last = dict(measurement=measurement.payload(), received_ns=now,
                          received_utc=received_utc if received_utc is not None else self.utc_now(),
                          source=self.source, evidence_kind=self.evidence_kind,
                          capture_session_id=self.session_id)
            s.require_new = False
            # A received non-retained valid sample proves acquisition, not device health.
            self.connected = True
            s.counters['accepted'] += 1
            s.last_result = dict(result='accepted', reason=None)
            s.times.append(now)
            self.event(s, 'measurement', now, value=measurement.value, unit=measurement.unit,
                       boot_id=measurement.boot_id, seq=measurement.seq)
            self._tick(now)
            return 'accepted'

    def snapshot(self):
        with self.lock:
            now = self.clock_ns()
            self._tick(now)
            rows = []
            for s in self.sensors.values():
                c, last = s.config, s.last
                seq_known = s.previous is not None and s.previous.seq is not None
                elapsed = (s.times[-1] - s.times[0]) if len(s.times) > 1 else 0
                rows.append(dict(sensor_id=c.sensor_id, device=c.device, quantity=c.quantity,
                    unit=c.unit, status=s.status, value=last['measurement']['value'] if s.status == 'fresh' else None,
                    last_valid=last, age_s=None if last is None else (now-last['received_ns'])/1e9,
                    expected_interval_s=c.expected_interval_s, ttl_s=c.ttl_s,
                    configuration={**asdict(c), 'topic': c.topic},
                    diagnostics=dict(**{**dict(s.counters), 'sequence_gaps': s.counters['sequence_gaps'] if seq_known else None},
                        sequence_discontinuities=s.counters['sequence_gaps'] if seq_known else None,
                        observed_hz=(len(s.times)-1)*1e9/elapsed if elapsed > 0 else None,
                        frequency_basis='accepted_backend_receipts', last_message=s.last_result,
                        unavailable_reason=s.reason,
                        source_session=None if s.previous is None else s.previous.boot_id),
                    history=list(s.history)))
            return deepcopy(dict(schema_version=1, source=self.source, evidence_kind=self.evidence_kind,
                session_id=self.session_id, time_basis=self.time_basis, evaluated_at_ns=now,
                status='not_configured' if not rows else 'configured',
                acquisition_connected=self.connected, unknown_messages=self.unknown_messages, sensors=rows))
