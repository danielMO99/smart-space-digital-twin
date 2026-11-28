"""P1.3a visual LAB: synthetic MQTT only, owned broker, no production endpoint.

Run from repo: python -m tests.frontend_lab --mosquitto PATH --mode frames
Uses existing acquisition code and P0 isolated connection ownership. No new API.
"""
import argparse
import asyncio
from copy import deepcopy
import json
import os
from pathlib import Path
import time
from unittest.mock import patch

import uvicorn
from backend.app import main as backend
from backend.app.radar_bridge import run_radar
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.isolated_broker import IsolatedBroker, MqttPublisher
from mqtt_capture.replay import load_capture
from mqtt_capture.replay_app import ReplaySession

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mosquitto', required=True)
    parser.add_argument('--mode', choices=['frames','legacy'], default='frames')
    parser.add_argument('--port', type=int, default=8008)
    parser.add_argument('--seconds', type=float, default=40)
    args = parser.parse_args()
    reports = [json.loads(line) for line in (ROOT/'tests/fixtures/frame_reports/display.synthetic.jsonl').read_text().splitlines()]
    capture = load_capture(ROOT/'tests/fixtures/mqtt_replay/display_hold.synthetic.mqtt.jsonl')
    with IsolatedBroker(args.mosquitto) as broker:
        session = ReplaySession(capture, broker, capture_name='SYNTHETIC-LAB', acquisition=args.mode)
        connect = session.connect_consumer
        def connect_direct():
            client = connect()
            session.consumer.diagnostics.source = 'live'
            return client
        session.connect_consumer = connect_direct
        async def direct(hub):
            await run_radar(hub, replay_session=session)
        # Process-local injection only; the standard production connect branch is never called.
        with patch.object(backend, 'run_radar', direct), patch.dict(os.environ, {'SMARTSPACE_SOURCE':'ld2450'}):
            app = backend.create_app()
            server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=args.port, log_level='warning'))
            async def publish():
                while not server.started or not session.ready.is_set():
                    await asyncio.sleep(.05)
                await asyncio.sleep(3)
                start=time.monotonic();seq=0;previous=-1
                with MqttPublisher(broker) as publisher:
                    while time.monotonic()-start < args.seconds:
                        elapsed=time.monotonic()-start;stage=min(int(elapsed/4),7)
                        if stage != previous:
                            print(json.dumps({'synthetic_lab':True,'stage':stage,'mode':args.mode}), flush=True)
                            if stage == 6:
                                session.client.disconnect()
                                session.client.loop_stop()
                            if previous == 6:
                                session.ready.clear()
                                session.client.reconnect()
                                session.client.loop_start()
                                deadline=time.monotonic()+5
                                while not session.ready.is_set():
                                    if time.monotonic()>deadline:
                                        raise RuntimeError('Isolated consumer did not resubscribe')
                                    await asyncio.sleep(.01)
                            previous=stage
                        if stage not in (5,6):
                            report=deepcopy(reports[[0,1,2,3,3,0,0,2][stage]])
                            if stage == 4:
                                report['slots'][2]['x_mm']=10000
                            seq+=1;report.update(seq=seq,selected_seq=seq,rx_us=int(elapsed*1e6))
                            if args.mode == 'frames':
                                await asyncio.to_thread(publisher.publish,FRAME_TOPIC,json.dumps(report).encode(),qos=1)
                            else:
                                # Existing exact legacy topics; unknown speed on slot 1, zero on others.
                                for slot in report['slots']:
                                    for field,suffix in [('x_mm','x'),('y_mm','y'),('speed_mm_s','velocidad')]:
                                        value=slot[field]
                                        if field=='speed_mm_s' and slot['slot']==1:value=None
                                        topic=f"smartspace/esp32/sensor/objetivo_{slot['slot']}_{suffix}/state"
                                        await asyncio.to_thread(publisher.publish,topic,b'nan' if value is None else str(value).encode(),qos=1)
                        await asyncio.sleep(.1)
                server.should_exit=True
            async def serve():
                task=asyncio.create_task(publish())
                task.add_done_callback(lambda _: setattr(server, 'should_exit', True))
                try:await server.serve()
                finally:
                    task.cancel()
                    results = await asyncio.gather(task,return_exceptions=True)
                if isinstance(results[0], Exception):
                    raise results[0]
            asyncio.run(serve())

if __name__=='__main__':
    main()
