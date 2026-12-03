"""Source-time occupancy replay. Reuses acquisition, geometry and the existing virtual clock.

No broker or file writes. Original observation contracts retain their transport times.
This derived evaluation uses captured time, never the delivery speed of isolated MQTT.
"""
from datetime import datetime, timezone

from backend.app.frame_acquisition import FrameAcquisition
from backend.app.occupancy import OccupancyEngine, Observation
from .frames import FRAME_TOPIC
from .replay import VirtualClock


class OccupancyReplay:
    def __init__(self, capture, config, policy=None, *, source='replay'):
        self.capture, self.room_config, self.policy, self.source = capture, config, policy, source
        self.reset()

    def reset(self):
        self.clock = VirtualClock()
        self.engine = OccupancyEngine(self.policy, clock_ns=self.clock.now_ns,
            source=self.source, time_basis=self.capture.time_basis)
        # Required only to validate the old normalized Frame model. Never exposed as
        # an occupancy timestamp: that comes exclusively from the source record.
        self.acquisition = FrameAcquisition(ttl=self.engine.config.telemetry_ttl_s,
            clock_ns=self.clock.now_ns, utc_now=lambda: datetime(2000, 1, 1, tzinfo=timezone.utc))
        self.last_record = -1

    def advance_time(self, source_ns):
        """Progress during recorded silence; freeze naturally while the scheduler pauses."""
        with self.engine.lock:
            if source_ns < self.clock.ns:
                raise ValueError('Replay source clock cannot go backwards; reset the evaluation')
            self.clock.ns = source_ns
            self.engine.tick()

    def advance(self, record):
        # Snapshot/tick and virtual-time advance share the engine's lock.
        with self.engine.lock:
            return self._advance(record)

    def _advance(self, record):
        from backend.app.main import process_frame
        from backend.app.radar_bridge import prepare_frame
        if record['sequence'] <= self.last_record:
            return False
        self.last_record = record['sequence']
        offset = record.get('replay_offset_ns', record.get('monotonic_ns'))
        if offset is None or offset < self.clock.ns:
            self.engine.invalidate('unavailable')
            return False
        self.clock.ns = offset
        self.engine.tick()
        if record.get('timing_boundary') in ('collapsed_unknown_boundary', 'unknown_invalid_report'):
            self.engine.invalidate('unavailable')
        if record['record_type'] == 'event':
            if record.get('event') in ('disconnected', 'possible_loss', 'error'):
                self.engine.invalidate('disconnected')
                self.acquisition.transport(False)
            elif record.get('event') in ('connected', 'reconnected'):
                self.acquisition.transport(True)
                self.engine.invalidate('unavailable')
            return False
        if record['record_type'] != 'message':
            return False
        if record['topic'] != FRAME_TOPIC:
            self.engine.invalidate('unsupported')
            return False
        # Receipt of a new source message establishes restored acquisition even if
        # a partial capture omitted the corresponding connection event.
        self.acquisition.transport(True)
        outcome = self.acquisition.ingest(record['topic'],
            self.capture.payloads[record['sequence']], retain=record.get('retain') is True)
        if outcome != 'accepted':
            if outcome == 'invalid':
                self.engine.invalidate('invalid')
            return False
        state = process_frame(prepare_frame(self.acquisition.snapshot(), self.room_config['radar']['id']),
                              self.room_config)
        report = self.acquisition.report
        return self.engine.observe(Observation(source=self.source, session_id=report['boot_id'],
            sequence=report['seq'], received_ns=self.clock.ns,
            timestamp=record.get('timestamp_utc'), raw_target_count=len(state['targets']),
            relevant_target_count=sum(t['inside_room'] for t in state['targets'])))


def timeline(capture, config, policy=None):
    evaluation = OccupancyReplay(capture, config, policy)
    for record in capture.records:
        evaluation.advance(record)
        yield evaluation.engine.snapshot()
