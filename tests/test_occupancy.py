"""P3.1 deterministic unit/in-process tests; no radar, broker or wall-clock sleeps."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from backend.app.occupancy import OccupancyEngine, OccupancyConfig, Observation
from backend.app.main import StateHub, create_app, process_frame
from backend.app.frame_acquisition import FrameAcquisition
from backend.app.mqtt_consumer import MQTTConsumer
from backend.app.radar_bridge import prepare_frame
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.import_frames import import_file
from mqtt_capture.occupancy import OccupancyReplay, timeline
from mqtt_capture.replay import VirtualClock, load_capture, replay
from simulator.simulate_radar import load_config, make_frame


class Rig:
    def __init__(self, **config):
        self.clock = VirtualClock()
        self.engine = OccupancyEngine(OccupancyConfig(**config), clock_ns=self.clock.now_ns)
        self.sequence = 0

    def at(self, seconds):
        self.clock.ns = round(seconds * 1e9)
        return self

    def feed(self, seconds, count=1, *, relevant=None, source='synthetic', session='a', seq=None):
        self.at(seconds)
        self.sequence += 1
        self.engine.observe(Observation(source, session, self.sequence if seq is None else seq,
            self.clock.ns, count, count if relevant is None else relevant))
        return self.engine.snapshot()

    def state(self):
        return self.engine.snapshot()['state']

    def occupied(self):
        self.feed(0)
        self.feed(.5)
        assert self.state() == 'OCCUPIED'


def test_startup_unknown_and_null_are_not_zero():
    r = Rig()
    s = r.engine.snapshot()
    assert s['state'] == s['effective_occupancy'] == 'UNKNOWN'
    assert s['raw_target_count'] is s['last_positive_observation_at'] is None
    assert s['last_transition'] is None and not s['history']


def test_empty_startup_requires_full_interval_of_fresh_reports():
    r = Rig()
    for t in range(30):
        s = r.feed(t, 0)
        assert s['state'] == s['effective_occupancy'] == 'UNKNOWN'
        assert s['pending_confirmation_kind'] == 'absence'
    assert r.feed(30, 0)['state'] == 'VACANT'


def test_presence_exact_boundary_and_no_tick_confirmation():
    r = Rig()
    assert r.feed(0)['state'] == 'OCCUPANCY_PENDING'
    r.at(.5).engine.tick()
    assert r.state() == 'OCCUPANCY_PENDING'
    assert r.feed(.5)['state'] == 'OCCUPIED'


def test_short_presence_cancels_and_empty_interval_starts_again():
    r = Rig(absence_confirmation_s=1)
    r.feed(0)
    assert r.feed(.49, 0)['state'] == 'UNKNOWN'
    assert r.feed(1.48, 0)['state'] == 'UNKNOWN'
    assert r.feed(1.49, 0)['state'] == 'VACANT'
    assert r.feed(1.6)['effective_occupancy'] == 'VACANT'
    assert r.feed(1.7, 0)['state'] == 'VACANT'


@pytest.mark.parametrize('loss', [1, 5, 10, 29])
def test_brief_detection_loss_preserves_occupied_and_recovers(loss):
    r = Rig()
    r.occupied()
    for t in range(1, loss+1):
        s = r.feed(t, 0)
        assert s['state'] == 'VACANCY_PENDING' and s['effective_occupancy'] == 'OCCUPIED'
    assert r.feed(loss+.5)['state'] == 'OCCUPIED'
    assert r.engine.snapshot()['pending_confirmation_remaining_s'] is None


def test_normal_exit_and_reentry_and_duration():
    r = Rig()
    r.occupied()
    for t in range(1, 31):
        assert r.feed(t, 0)['effective_occupancy'] == 'OCCUPIED'
    s = r.feed(31, 0)
    assert s['state'] == 'VACANT' and s['occupied_duration_s'] is None
    assert r.feed(32)['effective_occupancy'] == 'VACANT'
    assert r.feed(32.5)['state'] == 'OCCUPIED'


@pytest.mark.parametrize('setup', ['occupied', 'vacant', 'presence_pending', 'absence_pending', 'initial_empty'])
def test_silence_from_all_states_never_confirms_vacant(setup):
    r = Rig(absence_confirmation_s=1)
    if setup in ('occupied', 'absence_pending'):
        r.occupied()
        if setup == 'absence_pending':
            r.feed(1, 0)
    elif setup == 'vacant':
        r.feed(0, 0)
        r.feed(1, 0)
    else:
        r.feed(0, int(setup == 'presence_pending'))
    before = r.engine.event_sequence
    r.at(100).engine.tick()
    assert r.state() == 'UNKNOWN'
    assert all(e['state'] != 'VACANT' for e in r.engine.snapshot()['history'] if e['event_id'] > before)
    assert r.feed(101)['state'] == 'OCCUPANCY_PENDING'
    assert r.feed(101.5)['state'] == 'OCCUPIED'


def test_ttl_exact_boundary_and_old_report_cannot_finish():
    r = Rig()
    r.feed(0)
    r.at(2).engine.tick()
    assert r.state() == 'OCCUPANCY_PENDING'
    r.clock.ns += 1
    r.engine.tick()
    assert r.state() == 'UNKNOWN'
    assert not r.engine.observe(Observation('synthetic', 'a', 2, 0, 1, 1))
    assert r.state() == 'UNKNOWN'


def test_new_report_after_unobserved_gap_starts_new_candidate():
    r = Rig()
    r.feed(0)
    assert r.feed(3)['state'] == 'OCCUPANCY_PENDING'
    assert r.engine.snapshot()['pending_confirmation_remaining_s'] == .5


@pytest.mark.parametrize('setup', ['occupied', 'pending', 'empty'])
def test_invalid_is_not_negative_evidence_and_cancels_candidates(setup):
    r = Rig(absence_confirmation_s=1)
    if setup == 'occupied':
        r.occupied()
    else:
        r.feed(0, int(setup == 'pending'))
    r.at(.6).engine.invalidate('invalid')
    s = r.engine.snapshot()
    assert s['raw_target_count'] is None and s['observation_status'] == 'invalid'
    assert s['pending_confirmation_remaining_s'] is None
    assert s['state'] == ('OCCUPIED' if setup == 'occupied' else 'UNKNOWN')
    r.at(3).engine.tick()
    assert r.state() == 'UNKNOWN'


@pytest.mark.parametrize('sequence', [1, 0])
def test_duplicate_or_out_of_order_never_refreshes_evidence(sequence):
    r = Rig()
    r.feed(0, seq=1)
    before = r.engine.snapshot()
    r.feed(1, seq=sequence)
    after = r.engine.snapshot()
    for key in ('history', 'last_valid_observation_at', 'pending_confirmation_kind'):
        assert after[key] == before[key]
    r.at(2.1).engine.tick()
    assert r.state() == 'UNKNOWN'


@pytest.mark.parametrize('change', [{'source': 'other'}, {'session': 'b'}])
def test_source_and_boot_change_start_over(change):
    r = Rig()
    r.occupied()
    assert r.feed(1, **change)['effective_occupancy'] == 'UNKNOWN'
    assert r.feed(1.5, **change)['state'] == 'OCCUPIED'


@pytest.mark.parametrize('status', ['disconnected', 'unavailable', 'stale'])
def test_acquisition_loss_is_immediate_unknown_and_recovery_rechecks(status):
    r = Rig()
    r.occupied()
    r.at(.6).engine.invalidate(status)
    assert r.state() == 'UNKNOWN'
    assert r.feed(.7)['state'] == 'OCCUPANCY_PENDING'
    assert r.feed(1.2)['state'] == 'OCCUPIED'


@pytest.mark.parametrize('times', [[0, .1, .2, .5], [0, .17, .41, .5], [0, .5], [0, .001, .499, .5]])
def test_frequency_and_irregular_intervals_use_elapsed_time(times):
    r = Rig()
    for t in times:
        assert r.feed(t)['state'] == ('OCCUPIED' if t == .5 else 'OCCUPANCY_PENDING')


def test_minimum_targets_and_outside_only_are_explicit():
    r = Rig(minimum_relevant_targets=2)
    assert r.feed(0, 3, relevant=1)['observation_status'] == 'below_threshold'
    assert r.feed(.5, 2, relevant=0)['observation_status'] == 'outside_only'
    assert r.feed(1, 0)['observation_status'] == 'empty'
    assert r.feed(1.5, 3, relevant=2)['state'] == 'OCCUPANCY_PENDING'
    assert r.feed(2, 3, relevant=2)['state'] == 'OCCUPIED'


@pytest.mark.parametrize('slot,speed', [(2, 0), (3, 0), (2, None), (3, None)])
def test_adapter_uses_room_geometry_not_slot_speed_or_resolution(slot, speed):
    clock = VirtualClock()
    hub = StateHub(load_config(), clock_ns=clock.now_ns)
    frame = make_frame(hub.config, 0, targets=0)
    frame['targets'] = [dict(slot=slot, x_mm=0, y_mm=1000, speed_cm_s=speed, resolution_mm=360)]
    hub.publish(frame)
    clock.ns = 500_000_000
    frame['targets'][0]['slot'] = 1
    hub.publish(frame)
    assert hub.occupancy.snapshot()['state'] == 'OCCUPIED'
    assert hub.latest == process_frame(frame, hub.config)
    for count in (1, 2, 3):
        clock.ns += 100_000_000
        hub.publish(make_frame(hub.config, 1, targets=count))
        assert hub.occupancy.snapshot()['state'] == 'OCCUPIED'


def test_mixed_inside_outside_and_no_geometry_modification():
    hub = StateHub(load_config())
    frame = make_frame(hub.config, 0, targets=0)
    frame['targets'] = [dict(slot=1, x_mm=0, y_mm=1000, speed_cm_s=0),
                        dict(slot=3, x_mm=9999, y_mm=1000, speed_cm_s=None)]
    original = deepcopy(frame)
    hub.publish(frame)
    assert frame == original and hub.latest['targets'][1]['x_m'] == 11.999
    assert hub.occupancy.snapshot()['relevant_target_count'] == 1
    assert hub.occupancy.snapshot()['raw_target_count'] == 2


@pytest.mark.parametrize('config', [dict(presence_confirmation_s=0), dict(absence_confirmation_s=-1),
    dict(telemetry_ttl_s=float('nan')), dict(absence_confirmation_s=float('inf')),
    dict(presence_confirmation_s=True), dict(history_capacity=0), dict(history_capacity=1.5),
    dict(minimum_relevant_targets=0), dict(minimum_relevant_targets=4), dict(minimum_relevant_targets=True)])
def test_invalid_config(config):
    with pytest.raises(ValueError):
        OccupancyConfig(**config)


def test_multi_minute_absence_configuration():
    r = Rig(absence_confirmation_s=600)
    for t in range(600):
        assert r.feed(t, 0)['state'] == 'UNKNOWN'
    assert r.feed(600, 0)['state'] == 'VACANT'


def test_reset_clears_evidence_and_history_is_bounded_and_copied():
    r = Rig(history_capacity=5)
    for t in range(100):
        r.feed(t, t % 2)
    s = r.engine.snapshot()
    assert len(s['history']) == 5
    assert len({e['event_id'] for e in s['history']}) == 5
    s['history'].clear()
    assert len(r.engine.history) == 5
    r.engine.reset()
    assert r.state() == 'UNKNOWN' and r.engine.snapshot()['last_valid_observation_at'] is None


def test_stable_reports_do_not_repeat_transitions():
    r = Rig()
    r.occupied()
    for t in range(1, 100):
        r.feed(t)
    assert r.engine.event_sequence == 2


def test_concurrent_snapshots_and_ingestion_are_coherent():
    r = Rig()
    def writer():
        for i in range(1000):
            r.engine.observe(Observation('synthetic', 'a', i, 0, 1, 1))
    def reader():
        for _ in range(500):
            s = r.engine.snapshot()
            assert s['state'] in ('UNKNOWN', 'OCCUPANCY_PENDING')
            assert s['effective_occupancy'] == 'UNKNOWN'
            assert s['raw_target_count'] == s['relevant_target_count']
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(writer), *(pool.submit(reader) for _ in range(3))]
        for f in futures:
            f.result()


def test_virtual_clock_pause_resume_does_not_count_wall_time():
    r = Rig()
    r.feed(0)
    before = r.engine.snapshot()
    for _ in range(1000):
        r.engine.tick()
    assert r.engine.snapshot() == before
    assert r.feed(.5)['state'] == 'OCCUPIED'


def test_clock_regression_requires_new_engine():
    r = Rig()
    r.feed(1)
    with pytest.raises(ValueError):
        r.at(0).engine.tick()


def test_atomic_reports_duplicate_and_invalid_acquisition_callback():
    from types import SimpleNamespace
    r = Rig()
    hub = StateHub(load_config(), clock_ns=r.clock.now_ns)
    acq = FrameAcquisition(clock_ns=r.clock.now_ns)
    consumer = MQTTConsumer(acq, mode='frames')
    acq.transport(True)
    consumer.on_frame = lambda raw: hub.publish(prepare_frame(raw, hub.config['radar']['id']), notify=False)
    consumer.on_occupancy_status = hub.occupancy.invalidate
    report = json.loads((Path(__file__).parents[1]/'docs/contracts/ld2450-frame-v1.examples.json').read_text())[1]['payload']
    msg = SimpleNamespace(topic=FRAME_TOPIC, payload=json.dumps(report).encode(), retain=False)
    assert consumer.on_message(None, None, msg) == 'accepted'
    r.clock.ns = 500_000_000
    assert consumer.on_message(None, None, msg) == 'duplicate'
    assert hub.occupancy.snapshot()['state'] == 'OCCUPANCY_PENDING'
    msg.payload = b'invalid'
    assert consumer.on_message(None, None, msg) == 'invalid'
    assert hub.occupancy.snapshot()['state'] == 'UNKNOWN'
    assert hub.latest['observation']['occupancy'] == 'unknown'


def test_api_is_read_only_and_preserves_old_contracts(monkeypatch, tmp_path):
    config = load_config()
    config['simulation']['enabled'] = False
    path = tmp_path/'room.json'
    path.write_text(json.dumps(config))
    with TestClient(create_app(path)) as client:
        before = client.app.state.hub.occupancy.event_sequence
        s = client.get('/api/occupancy').json()
        assert s['schema_version'] == 1 and s['source'] == 'simulator'
        assert s['state'] == 'UNKNOWN'
        assert client.get('/api/state').json() is None
        assert client.get('/health').status_code == 200
        assert client.get('/api/diagnostics').json()['schema_version'] == 1
        assert client.app.state.hub.occupancy.event_sequence == before
        assert client.post('/api/occupancy', json={}).status_code == 405


@pytest.fixture
def frame_capture(tmp_path):
    path = tmp_path/'frames.jsonl'
    import_file(Path(__file__).parent/'fixtures/frame_reports/scenarios.synthetic.jsonl', path,
                evidence_kind='synthetic')
    return load_capture(path)


def test_replay_determinism_speed_pause_and_restart(frame_capture):
    outputs = []
    for speed in ('0.5', '1', '10', '100'):
        driver = OccupancyReplay(frame_capture, load_config())
        states = []
        def emit(event):
            driver.advance(frame_capture.records[event['sequence']])
            states.append(driver.engine.snapshot())
        result = replay(frame_capture, speed=speed, clock=VirtualClock(), emit=emit,
                        allow_unknown_retain=True, include_invalid_frames=True,
                        advance_source_time=driver.advance_time)
        assert result['status'] == 'complete'
        outputs.append(states)
        before = driver.engine.snapshot()
        driver.engine.tick()
        assert driver.engine.snapshot() == before
        driver.reset()
        assert driver.engine.snapshot()['state'] == 'UNKNOWN'
        assert driver.engine.snapshot()['history'] == []
    assert all(s == outputs[0] for s in outputs)
    assert list(timeline(frame_capture, load_config())) == outputs[0]
    assert all(s['last_valid_observation_timestamp'] is None for s in outputs[0])


def test_adapter_source_change_to_legacy_does_not_carry_simulated_occupancy():
    r = Rig()
    hub = StateHub(load_config(), clock_ns=r.clock.now_ns)
    frame = make_frame(hub.config, 0, targets=1)
    hub.publish(frame)
    r.clock.ns = 500_000_000
    hub.publish(frame)
    frame['source'] = 'ld2450'
    hub.publish(frame)
    s = hub.occupancy.snapshot()
    assert s['source'] == 'ld2450' and s['observation_status'] == 'unsupported'
    assert s['state'] == 'UNKNOWN' and s['last_positive_observation_at'] is None


def test_invalid_empty_sequence_restarts_absence_timer():
    r = Rig(absence_confirmation_s=1)
    r.feed(0, 0)
    r.at(.8).engine.invalidate('invalid')
    assert r.feed(.9, 0)['state'] == 'UNKNOWN'
    assert r.feed(1.0, 0)['state'] == 'UNKNOWN'
    assert r.feed(1.9, 0)['state'] == 'VACANT'


def test_synthetic_scenarios_are_executable_acceptance_checks(tmp_path):
    from tests.occupancy_lab import synthetic
    result = synthetic(tmp_path)
    assert len(result) == 13
    assert result['loss_1s']['comparison']['A']['changes'] == 3
    assert result['loss_1s']['comparison']['B']['changes'] == 1
    assert result['exit_all']['confirmations'][-1]['delay_s'] == 30
    assert result['brief_positive_0_2s']['comparison']['A']['concluded_decisions_under_1s'] == 1
    assert result['brief_positive_0_2s']['comparison']['B']['concluded_decisions_under_1s'] == 0


def test_replay_source_silence_and_disconnect_never_create_vacancy(frame_capture):
    # Build a small source trace from valid contract payloads, with explicit receipt time.
    examples = json.loads((Path(__file__).parents[1]/'docs/contracts/ld2450-frame-v1.examples.json').read_text())
    records, payloads = [], {}
    for i, t in enumerate((0, .5, 5, 5.5)):
        report = deepcopy(examples[1]['payload'])
        report.update(seq=i+1, selected_seq=i+1, rx_us=int(t*1e6))
        records.append(dict(record_type='message', sequence=i, monotonic_ns=round(t*1e9),
            timestamp_utc=None, topic=FRAME_TOPIC, retain=False))
        payloads[i] = json.dumps(report).encode()
    capture = replace(frame_capture, records=tuple(records), payloads=payloads, time_basis='mqtt_receive')
    driver = OccupancyReplay(capture, load_config())
    for record in records:
        driver.advance(record)
    s = driver.engine.snapshot()
    assert s['state'] == 'OCCUPIED'
    assert [e['state'] for e in s['history']] == ['OCCUPANCY_PENDING', 'OCCUPIED',
        'UNKNOWN', 'OCCUPANCY_PENDING', 'OCCUPIED']
    assert s['history'][2]['at_ns'] == 2_500_000_001
    driver.advance(dict(record_type='event', sequence=4, monotonic_ns=6_000_000_000, event='disconnected'))
    assert driver.engine.snapshot()['state'] == 'UNKNOWN'


def test_replay_scheduler_advances_during_recorded_silence(frame_capture):
    driver = OccupancyReplay(frame_capture, load_config())
    times = []
    def advance(ns):
        driver.advance_time(ns)
        times.append(ns)
    result = replay(frame_capture, clock=VirtualClock(), advance_source_time=advance,
                    emit=lambda e: driver.advance(frame_capture.records[e['sequence']]),
                    allow_unknown_retain=True)
    assert result['status'] == 'complete'
    assert times == sorted(times)
    assert max(b-a for a,b in zip(times, times[1:])) <= 100_000_000
