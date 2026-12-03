"""Backend adapter; consumes geometry already transformed by process_frame."""
from .models import Observation


class OccupancyAdapter:
    def __init__(self, engine):
        self.engine = engine
        self.simulation_sequence = 0

    def accept(self, state, *, source=None, received_ns=None, timestamp=None):
        source = source or state['source']
        if source != self.engine.source:
            self.engine.reset(source=source, reason='source_changed')
        acquisition = state.get('acquisition')
        if acquisition is not None:
            status = acquisition['telemetry_status']
            if status != 'fresh':
                self.engine.invalidate({'waiting': 'unavailable'}.get(status, status))
                return
            report = acquisition['report']
            session, sequence = report['boot_id'], report['seq']
            received_ns = acquisition['backend_received_ns'] if received_ns is None else received_ns
            timestamp = acquisition['backend_received_utc'] if timestamp is None else timestamp
        elif state['source'] == 'simulator':
            self.simulation_sequence += 1
            session, sequence = 'simulation', self.simulation_sequence
            received_ns = self.engine.clock_ns() if received_ns is None else received_ns
            timestamp = state['timestamp']
        else:
            # Independent legacy entities cannot prove a unique atomic empty observation.
            self.engine.invalidate('unsupported')
            return
        self.engine.observe(Observation(source=source, session_id=session, sequence=sequence,
            received_ns=received_ns, timestamp=timestamp,
            raw_target_count=len(state['targets']),
            relevant_target_count=sum(t['inside_room'] for t in state['targets'])))
