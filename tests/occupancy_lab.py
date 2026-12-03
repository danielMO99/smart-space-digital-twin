"""P3.1 reproducible offline scenarios, physical traces and local performance evidence.

Run with python -m tests.occupancy_lab --output <new directory> [--captures captures]
The output directory must be new. No sockets, commands, labels or source modifications.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import platform
import statistics
import time
import tracemalloc

from backend.app.acquisition_diagnostics import AcquisitionDiagnostics
from backend.app.frame_acquisition import FrameAcquisition
from backend.app.main import StateHub
from backend.app.occupancy import OccupancyEngine, Observation
from backend.app.radar_bridge import prepare_frame
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.import_frames import import_file
from mqtt_capture.occupancy import OccupancyReplay
from mqtt_capture.replay import VirtualClock, load_capture
from simulator.simulate_radar import load_config

ROOT = Path(__file__).resolve().parents[1]


def load_baseline(path):
    import sys
    from types import ModuleType
    module = ModuleType('p31_baseline')
    module.__file__ = str(ROOT/'backend/app/main.py')
    sys.modules[module.__name__] = module
    # Execute unchanged baseline code with its original resource directory.
    exec(compile(path.read_text(encoding='utf-8'), str(path), 'exec'), module.__dict__)
    return module


def runtime_performance(baseline_path):
    """Equivalent simulator/API/WebSocket cadence in-process, without a network broker."""
    from fastapi.testclient import TestClient
    from backend.app.main import create_app
    import os
    os.environ['SMARTSPACE_SOURCE'] = 'simulator'
    os.environ.pop('SMARTSPACE_OCCUPANCY_CONFIG', None)
    factories = {'P13c': load_baseline(baseline_path).create_app, 'P31': create_app}
    result = {}
    for name, factory in factories.items():
        intervals, http, diagnostics, occupancy = [], [], [], []
        with TestClient(factory()) as client, client.websocket_connect('/ws') as ws:
            ws.receive_json()
            previous = time.perf_counter_ns()
            for _ in range(50):
                assert len(ws.receive_json()['targets']) == 3
                now = time.perf_counter_ns()
                intervals.append((now-previous)/1e6)
                previous = now
                for endpoint, samples in (('/api/state', http), ('/api/diagnostics', diagnostics)):
                    start = time.perf_counter_ns()
                    assert client.get(endpoint).status_code == 200
                    samples.append((time.perf_counter_ns()-start)/1e6)
            if name == 'P31':
                # Separate API load, outside the equivalent WS cadence interval.
                for _ in range(100):
                    start = time.perf_counter_ns()
                    response = client.get('/api/occupancy')
                    assert response.status_code == 200
                    occupancy.append((time.perf_counter_ns()-start)/1e6)
                result['api_example'] = response.json()
        result[name] = dict(ws_intervals=len(intervals), ws_median_ms=statistics.median(intervals),
            ws_p95_ms=sorted(intervals)[int(len(intervals)*.95)],
            state_http_mean_ms=statistics.mean(http), diagnostics_http_mean_ms=statistics.mean(diagnostics),
            occupancy_http_mean_ms=statistics.mean(occupancy) if occupancy else None)
    result['scope'] = '50 simulator frames per version, three slots, TestClient HTTP/WS; Windows local'
    return result


def compact(snapshot, previous=0):
    return dict(time_s=snapshot['snapshot_at_ns']/1e9,
        observed_targets=snapshot['raw_target_count'], relevant_targets=snapshot['relevant_target_count'],
        telemetry=snapshot['observation_status'], state=snapshot['state'],
        effective=snapshot['effective_occupancy'],
        events=[e for e in snapshot['history'] if e['event_id'] > previous])


def comparison(rows):
    """A = instantaneous threshold; B = engine decision. No physical accuracy metric."""
    result = {}
    for strategy in ('A', 'B'):
        previous, since = 'UNKNOWN', 0
        changes, brief, transitions = 0, 0, []
        for row in rows:
            fresh = row['telemetry'] in ('positive', 'empty', 'outside_only', 'below_threshold')
            state = (('OCCUPIED' if row['relevant_targets'] else 'VACANT') if fresh else 'UNKNOWN') if strategy == 'A' else row['effective']
            if state != previous:
                changes += 1
                if previous != 'UNKNOWN' and row['time_s'] - since < 1:
                    brief += 1
                transitions.append(dict(at_s=row['time_s'], previous=previous, state=state))
                previous, since = state, row['time_s']
        result[strategy] = dict(changes=changes, concluded_decisions_under_1s=brief, transitions=transitions)
    return result


def synthetic_scenarios():
    """All labels describe intended synthetic inputs, not measured physical truth."""
    return {
        'initial_empty': [(35, 0)],
        'entry': [(2, 0), (5, 1)],
        'seated_zero_radial_speed': [(40, 1)],
        'loss_1s': [(2, 1), (1, 0), (3, 1)],
        'loss_10s': [(2, 1), (10, 0), (3, 1)],
        'loss_31s': [(2, 1), (31, 0), (3, 1)],
        'two_to_one': [(2, 2), (35, 1)],
        'slot_exchange': [(2, 1), (10, 1)],
        'exit_all': [(2, 1), (35, 0)],
        'radar_silence': [(2, 1), (5, None)],
        'broker_disconnected': [(2, 1), (5, 'disconnected')],
        'communication_recovery': [(2, 1), (5, None), (3, 1)],
        'brief_positive_0_2s': [(2, 0), (.2, 1), (35, 0)],
    }


def synthetic(output):
    results = {}
    config = load_config()
    for name, segments in synthetic_scenarios().items():
        clock = VirtualClock()
        hub = StateHub(config, clock_ns=clock.now_ns)
        rows, tick, previous = [], 0, 0
        for duration, count in segments:
            for _ in range(round(duration*10)):
                clock.ns = tick*100_000_000
                if count is None:
                    hub.occupancy.tick()
                elif isinstance(count, str):
                    hub.occupancy.invalidate(count)
                else:
                    slot_start = 2 if name == 'slot_exchange' and tick < 20 else 1
                    frame = dict(schema_version=1, source='simulator', radar_id=config['radar']['id'],
                        timestamp='2026-01-01T00:00:00Z', targets=[dict(slot=slot,
                            x_mm=100*slot, y_mm=1000, speed_cm_s=0)
                            for slot in range(slot_start, slot_start+count)])
                    hub.publish(frame, notify=False)
                s = hub.occupancy.snapshot()
                rows.append(compact(s, previous))
                previous = s['transition_count']
                tick += 1
        write_rows(output/f'{name}.synthetic.jsonl', rows)
        expected = ('VACANT' if name in ('initial_empty', 'exit_all', 'brief_positive_0_2s') else
                    'UNKNOWN' if name in ('radar_silence', 'broker_disconnected') else 'OCCUPIED')
        assert rows[-1]['state'] == expected, name
        if name in ('loss_1s', 'loss_10s', 'two_to_one', 'slot_exchange'):
            assert all(row['effective'] == 'OCCUPIED' for row in rows if row['time_s'] >= .5), name
        delays = []
        for row in rows:
            for event in row['events']:
                if event['reason'] in ('presence_confirmed', 'absence_confirmed'):
                    # State duration is the candidate duration except initial UNKNOWN,
                    # whose start is also the first empty observation in this bank.
                    delays.append(dict(reason=event['reason'], at_s=event['at_ns']/1e9,
                                       delay_s=event['previous_state_duration_s']))
        results[name] = dict(evidence_kind='synthetic', rows=len(rows), final=rows[-1]['state'],
                             comparison=comparison(rows), transitions=previous, confirmations=delays)
    return results


def write_rows(path, rows):
    with path.open('x', encoding='utf-8') as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True)+'\n')


def physical(captures, output):
    results = {}
    names = ['ld2450-frequency-v1.jsonl', 'ld2450-two-persons-v1.jsonl',
        'ld2450-controlled-test-v1.jsonl', 'P2-E03-A.mqtt.jsonl', 'P2-E03-B.mqtt.jsonl',
        'P2-E03-C.mqtt.jsonl', 'ld2450-2026-11-24-01.mqtt.jsonl']
    for name in names:
        source = captures/name
        if not source.exists():
            results[name] = dict(available=False)
            continue
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        path = source
        if name.endswith('-v1.jsonl'):
            path = output/(name+'.import.jsonl')
            import_file(source, path, evidence_kind='physical_capture')
        capture = load_capture(path, allow_incomplete=True)
        traces = []
        for _ in range(2):
            driver = OccupancyReplay(capture, load_config())
            rows, previous, counts = [], 0, Counter()
            for record in capture.records:
                accepted = driver.advance(record)
                snapshot = driver.engine.snapshot()
                if accepted:
                    counts[snapshot['raw_target_count']] += 1
                rows.append(compact(snapshot, previous))
                previous = snapshot['transition_count']
            traces.append(rows)
        assert traces[0] == traces[1]
        assert before == hashlib.sha256(source.read_bytes()).hexdigest()
        rows = traces[0]
        write_rows(output/(name+'.occupancy.jsonl'), rows)
        results[name] = dict(available=True, evidence_kind='physical_capture', source_sha256=before,
            accepted=driver.acquisition.counters['accepted'], deterministic=True,
            time_basis=capture.time_basis, source_incomplete=capture.incomplete,
            target_distribution=dict(counts),
            comparison=comparison(rows), transitions=previous,
            trace_sha256=hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest())
    return results


def performance(baseline_path=None):
    """Equivalent three-slot acquisition + diagnostics + hub + one bounded WS queue."""
    import asyncio
    examples = json.loads((ROOT/'docs/contracts/ld2450-frame-v1.examples.json').read_text())
    report = examples[3]['payload']
    config = load_config()
    classes = {'P31': StateHub}
    if baseline_path:
        classes['P13c'] = load_baseline(baseline_path).StateHub
    results = {name: [] for name in classes}
    diagnostic_results = {name: [] for name in classes}
    for repetition in range(6):
        order = list(classes.items())
        if repetition % 2:
            order.reverse()
        for name, cls in order:
            clock = VirtualClock()
            hub = cls(config)
            if name == 'P31':
                hub = cls(config, clock_ns=clock.now_ns)
            acquisition = FrameAcquisition(clock_ns=clock.now_ns)
            diagnostic = AcquisitionDiagnostics(acquisition, clock=lambda: clock.ns/1e9)
            hub.diagnostics = diagnostic
            queue = asyncio.Queue(maxsize=1)
            hub.subscribers.add(queue)
            durations, diagnostic_times = [], []
            for i in range(3100):
                clock.ns = i*88_985_765
                report.update(seq=i+1, selected_seq=i+1, rx_us=clock.ns//1000)
                payload = json.dumps(report).encode()
                start = time.perf_counter_ns()
                outcome = acquisition.ingest(FRAME_TOPIC, payload)
                diagnostic.observe(outcome)
                hub.publish(prepare_frame(acquisition.snapshot(), config['radar']['id']))
                duration = time.perf_counter_ns()-start
                if i >= 100:
                    durations.append(duration/1000)
                if i % 10 == 0:
                    start = time.perf_counter_ns()
                    diagnostic.snapshot()
                    if i >= 100:
                        diagnostic_times.append((time.perf_counter_ns()-start)/1000)
            assert queue.qsize() == 1 and hub.publications == 3100
            results[name].extend(durations)
            diagnostic_results[name].extend(diagnostic_times)
    def stats(values):
        values = sorted(values)
        return dict(n=len(values), mean_us=statistics.mean(values), median_us=statistics.median(values),
                    p95_us=values[int(len(values)*.95)], p99_us=values[int(len(values)*.99)], max_us=max(values))
    result = dict(host=platform.platform(), python=platform.python_version(),
        scope='Windows local in-memory; acquisition+diagnostics+transform+hub+bounded WS queue, three slots',
        processing={k: stats(v) for k,v in results.items()},
        diagnostics_snapshot={k: stats(v) for k,v in diagnostic_results.items()})
    clock = VirtualClock()
    engine = OccupancyEngine(clock_ns=clock.now_ns)
    tracemalloc.start()
    measurements = []
    start = time.perf_counter_ns()
    for i in range(100000):
        clock.ns = i*100_000_000
        count = (i//10) % 2
        engine.observe(Observation('synthetic', 'load', i, clock.ns, count, count))
        if i in (9999, 49999, 99999):
            current, peak = tracemalloc.get_traced_memory()
            measurements.append(dict(reports=i+1, current_bytes=current, peak_bytes=peak,
                                     history=len(engine.history)))
    result['long_run'] = dict(reports=100000, virtual_seconds=clock.ns/1e9,
        wall_s=(time.perf_counter_ns()-start)/1e9, tracemalloc=measurements,
        note='Wall time includes tracemalloc; not comparable to processing timings')
    tracemalloc.stop()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--captures', type=Path)
    parser.add_argument('--baseline-main', type=Path)
    parser.add_argument('--skip-performance', action='store_true')
    args = parser.parse_args(argv)
    args.output.mkdir(parents=True, exist_ok=False)
    result = dict(synthetic=synthetic(args.output))
    if args.captures:
        result['physical'] = physical(args.captures, args.output)
    if not args.skip_performance:
        result['performance'] = performance(args.baseline_main)
        if args.baseline_main:
            result['runtime_performance'] = runtime_performance(args.baseline_main)
    (args.output/'summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
