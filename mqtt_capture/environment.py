"""Source-time environmental replay; no real delivery timestamp becomes evidence."""
from backend.app.environment import Environment, ingest
from .replay import VirtualClock

class EnvironmentReplay:
    def __init__(self, capture, configs=()):
        self.capture, self.configs = capture, configs
        self.reset()

    def reset(self):
        self.clock = VirtualClock()
        meta = self.capture.records[0]['metadata']
        self.environment = Environment(self.configs, clock_ns=self.clock.now_ns,
            utc_now=lambda: None, source='replay',
            evidence_kind=meta.get('evidence_kind', 'unknown') if meta.get('evidence_kind') in ('synthetic','physical_capture') else 'unknown',
            session_id=self.capture.records[0]['session_id'], time_basis=self.capture.time_basis)
        self.last_record = -1

    def advance_time(self, source_ns):
        with self.environment.lock:
            if source_ns < self.clock.ns:
                raise ValueError('Replay clock cannot go backwards; reset required')
            self.clock.ns = source_ns
            self.environment.tick()

    def advance(self, record):
        with self.environment.lock:
            if record['sequence'] <= self.last_record:
                return False
            self.advance_time(record.get('replay_offset_ns', record['monotonic_ns']))
            self.last_record = record['sequence']
            if record['record_type'] == 'event':
                if record['event'] in ('disconnected', 'possible_loss', 'error'):
                    self.environment.transport(False)
                elif record['event'] in ('connected', 'reconnected'):
                    self.environment.transport(True)
            if record['record_type'] != 'message' or record['topic'] not in self.environment.topics:
                return False
            return ingest(self.environment, record['topic'], self.capture.payloads[record['sequence']],
                retain=record.get('retain', True), dup=record.get('dup', False),
                received_utc=record.get('timestamp_utc'))
