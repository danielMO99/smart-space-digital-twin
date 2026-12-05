"""Actual combined ReplaySession / MQTT / API / browser in an owned local broker."""
import argparse,json,os,subprocess,sys
from pathlib import Path
from backend.app.main import create_app
from backend.app.environment import SensorConfig
from mqtt_capture.isolated_broker import IsolatedBroker
from mqtt_capture.replay import load_capture
from mqtt_capture.replay_app import ReplaySession
from tests.occupancy_dashboard_integration import serve

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);parser.add_argument('--mosquitto',type=Path,required=True);args=parser.parse_args()
    os.environ['SMARTSPACE_SOURCE']='simulator';os.environ.pop('SMARTSPACE_ENVIRONMENT_FIXTURE',None)
    root=Path(__file__).resolve().parents[1]
    capture=load_capture(root/'tests/fixtures/environment/p33a-combined.synthetic.mqtt.jsonl')
    snapshots=[]
    for speed in ('1','10'):
        with IsolatedBroker(args.mosquitto) as broker:
            session=ReplaySession(capture,broker,capture_name='p33a-combined.synthetic.mqtt.jsonl',acquisition='frames',speed=speed,start_delay=0,manual_start=True)
            with serve(create_app(replay_session=session,environment_configs=[SensorConfig('room_illuminance')]),8037) as url:
                subprocess.run([sys.executable,'-m','tests.environment_dashboard_browser','--actual-replay','--url',url,'--output',str(args.output/(speed+'x'))],check=True,timeout=80,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            snapshots.append(json.loads((args.output/(speed+'x')/'api.json').read_text())[0])
    assert snapshots[0]==snapshots[1]
    (args.output/'summary.json').write_text(json.dumps({'speeds':[1,10],'identical_environment_api':True,'physical_evidence':False},indent=2))

if __name__=='__main__':main()
