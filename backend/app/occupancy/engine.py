"""Deterministic bounded state machine. No I/O, transport or framework dependencies."""
from collections import deque
from copy import deepcopy
from dataclasses import asdict
import threading
import time

from .config import OccupancyConfig
from .models import EffectiveOccupancy as E, State as S


class OccupancyEngine:
    def __init__(self, config=None, *, clock_ns=time.monotonic_ns,
                 time_basis='backend_monotonic', source=None):
        self.config = config or OccupancyConfig()
        self.clock_ns, self.time_basis = clock_ns, time_basis
        self.lock = threading.RLock()
        self.history = deque(maxlen=self.config.history_capacity)
        self.event_sequence = 0
        self.source, self.session_id = source, None
        self.state, self.effective = S.UNKNOWN, E.UNKNOWN
        self.state_since = self.clock_ns()
        self.last_clock = self.state_since
        self.occupied_since = None
        self.last_valid = self.last_positive = None
        self.observation = None
        self.last_sequence = self.last_received = None
        self.pending_since = self.pending_positive = None
        self.status = 'unavailable'
        self.reason = 'startup'

    def _time(self):
        now = self.clock_ns()
        if type(now) is not int or now < self.last_clock:
            raise ValueError('Clock must be monotonic integer nanoseconds; reset with a new engine')
        self.last_clock = now
        return now

    def _change(self, state, effective, now, reason, observation=None):
        if state == self.state:
            return
        previous, previous_effective = self.state, self.effective
        self.event_sequence += 1
        self.history.append(dict(
            event_id=self.event_sequence, previous_state=previous.value, state=state.value,
            previous_effective_occupancy=previous_effective.value, effective_occupancy=effective.value,
            at_ns=now, timestamp=None if observation is None else observation.timestamp,
            source=self.source, session_id=self.session_id, reason=reason,
            relevant_target_count=None if observation is None else observation.relevant_target_count,
            previous_state_duration_s=(now-self.state_since)/1e9,
            configuration=asdict(self.config),
            observation_sequence=None if observation is None else observation.sequence))
        if effective != E.OCCUPIED:
            self.occupied_since = None
        elif previous_effective != E.OCCUPIED:
            self.occupied_since = now
        self.state, self.effective, self.state_since, self.reason = state, effective, now, reason

    def _cancel(self, now, reason, observation=None):
        self.pending_since = self.pending_positive = None
        if self.state in (S.OCCUPANCY_PENDING, S.VACANCY_PENDING):
            self._change(S(self.effective.value), self.effective, now, reason, observation)

    def _unknown(self, now, reason):
        self.pending_since = self.pending_positive = None
        self._change(S.UNKNOWN, E.UNKNOWN, now, reason)

    def _expire(self, now):
        if self.last_valid is not None and now - self.last_valid > self.config.ttl_ns:
            if self.status not in ('stale', 'disconnected', 'unavailable', 'unsupported'):
                self.status = 'stale'
                # The event belongs to the expiry boundary, independent of watcher cadence.
                self._unknown(self.last_valid + self.config.ttl_ns + 1, 'telemetry_expired')

    def tick(self):
        """Only invalidates stale evidence. A tick can never confirm presence/absence."""
        with self.lock:
            self._expire(self._time())

    def reset(self, *, source=None, session_id=None, reason='reset'):
        """New evaluation on the same monotonic clock; preserve bounded audit history."""
        with self.lock:
            now = self._time()
            self._unknown(now, reason)
            self.source, self.session_id = source, session_id
            self.last_valid = self.last_positive = self.observation = None
            self.last_sequence = self.last_received = None
            self.status = 'unavailable'
            self.reason = reason

    def invalidate(self, status='invalid'):
        if status not in ('invalid', 'stale', 'disconnected', 'unavailable', 'unsupported'):
            raise ValueError('Unknown unavailability status')
        with self.lock:
            now = self._time()
            self._expire(now)
            self.status = status
            if status == 'invalid':
                # Invalid is not empty. Keep a stable decision until its last valid evidence expires.
                self._cancel(now, 'invalid_observation')
            else:
                self._unknown(now, status)

    def observe(self, observation):
        with self.lock:
            now = self._time()
            if observation.received_ns > now:
                raise ValueError('Observation cannot be in the future')
            if (observation.source, observation.session_id) != (self.source, self.session_id):
                self.reset(source=observation.source, session_id=observation.session_id,
                           reason='source_or_session_changed')
            self._expire(now)
            if self.last_sequence is not None and (observation.sequence <= self.last_sequence
                    or observation.received_ns < self.last_received):
                return False
            if now - observation.received_ns > self.config.ttl_ns:
                return False
            self.last_sequence, self.last_received = observation.sequence, observation.received_ns
            self.observation = observation
            self.last_valid = observation.received_ns
            positive = observation.relevant_target_count >= self.config.minimum_relevant_targets
            self.status = ('positive' if positive else 'empty' if observation.raw_target_count == 0
                           else 'outside_only' if observation.relevant_target_count == 0 else 'below_threshold')
            if positive:
                self.last_positive = observation.received_ns
                if self.effective == E.OCCUPIED:
                    self.pending_since = self.pending_positive = None
                    self._change(S.OCCUPIED, E.OCCUPIED, now, 'positive_recovered', observation)
                    return True
                if self.pending_positive is not True:
                    self.pending_since, self.pending_positive = observation.received_ns, True
                    self._change(S.OCCUPANCY_PENDING, self.effective, now, 'positive_candidate', observation)
            else:
                if self.state == S.OCCUPANCY_PENDING:
                    self._cancel(now, 'positive_candidate_cancelled', observation)
                if self.effective == E.VACANT:
                    self.pending_since = self.pending_positive = None
                    return True
                if self.pending_positive is not False:
                    self.pending_since, self.pending_positive = observation.received_ns, False
                    if self.effective == E.OCCUPIED:
                        self._change(S.VACANCY_PENDING, E.OCCUPIED, now, 'negative_candidate', observation)
                    # UNKNOWN remains UNKNOWN during initial absence confirmation.
            elapsed = observation.received_ns - self.pending_since
            if elapsed >= self.config.confirmation_ns(positive):
                self.pending_since = self.pending_positive = None
                self._change(S.OCCUPIED if positive else S.VACANT,
                             E.OCCUPIED if positive else E.VACANT, now,
                             'presence_confirmed' if positive else 'absence_confirmed', observation)
            return True

    def snapshot(self):
        """Read-only coherent copy; transitions are driven by ingestion/watchers, never HTTP."""
        with self.lock:
            now = self.clock_ns()
            observation = self.observation
            available = self.status in ('positive', 'empty', 'outside_only', 'below_threshold')
            remaining = None if self.pending_since is None else max(0,
                (self.config.confirmation_ns(self.pending_positive) - (now-self.pending_since))/1e9)
            return dict(schema_version=1, state=self.state.value, effective_occupancy=self.effective.value,
                observation_status=self.status, source=self.source, session_id=self.session_id,
                time_basis=self.time_basis, snapshot_at_ns=now,
                raw_target_count=observation.raw_target_count if available and observation else None,
                relevant_target_count=observation.relevant_target_count if available and observation else None,
                observation_sequence=None if observation is None else observation.sequence,
                last_valid_observation_at=self.last_valid, last_positive_observation_at=self.last_positive,
                last_valid_observation_timestamp=None if observation is None else observation.timestamp,
                time_since_last_positive_s=None if self.last_positive is None else (now-self.last_positive)/1e9,
                state_duration_s=(now-self.state_since)/1e9,
                occupied_duration_s=None if self.occupied_since is None else (now-self.occupied_since)/1e9,
                pending_confirmation_remaining_s=remaining,
                pending_confirmation_kind=None if self.pending_since is None else ('presence' if self.pending_positive else 'absence'),
                last_transition=deepcopy(self.history[-1]) if self.history else None,
                transition_reason=self.reason, configuration=asdict(self.config),
                transition_count=self.event_sequence, history=deepcopy(list(self.history)))
