"""Browser against the actual app in simulation and physical replay; owned local broker only."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uvicorn
from backend.app.main import create_app
from mqtt_capture.isolated_broker import IsolatedBroker
from mqtt_capture.replay import load_capture
from mqtt_capture.replay_app import ReplaySession

ROOT=Path(__file__).resolve().parents[1]


@contextmanager
def serve(app,port):
    server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=port,log_level='warning'))
    thread=threading.Thread(target=server.run,daemon=True);thread.start()
    try:
        for _ in range(100):
            if server.started:break
            if not thread.is_alive():raise RuntimeError('Test server stopped')
            time.sleep(.05)
        if not server.started:raise RuntimeError('Test server did not start')
        yield f'http://127.0.0.1:{port}'
    finally:
        server.should_exit=True;thread.join(10)
        if thread.is_alive():raise RuntimeError('Test server did not stop')


def browser(url,output):
    subprocess.run([sys.executable,'-m','tests.occupancy_dashboard_browser','--actual',
        '--url',url,'--output',str(output)],check=True,timeout=100,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--mosquitto',type=Path,required=True);args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    os.environ['SMARTSPACE_SOURCE']='simulator';os.environ.pop('SMARTSPACE_OCCUPANCY_CONFIG',None)
    with serve(create_app(),8024) as url:browser(url,args.output/'simulator')
    snapshots=[]
    capture=load_capture(ROOT/'captures/P2-E03-C.mqtt.jsonl')
    for speed in ('10','100'):
        with IsolatedBroker(args.mosquitto) as broker:
            session=ReplaySession(capture,broker,capture_name='P2-E03-C.mqtt.jsonl',acquisition='frames',
                speed=speed,start_delay=0,manual_start=True)
            with serve(create_app(replay_session=session),8025) as url:
                browser(url,args.output/('replay-'+speed+'x'))
            snapshots.append(json.loads((args.output/('replay-'+speed+'x')/'occupancy.json').read_text()))
    assert snapshots[0]==snapshots[1]
    (args.output/'summary.json').write_text(json.dumps(dict(simulation='passed',replay_speeds=[10,100],
        deterministic_api=True,capture='P2-E03-C.mqtt.jsonl',ground_truth='not_available'),indent=2))


if __name__=='__main__':main()
