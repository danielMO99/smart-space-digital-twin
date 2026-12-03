import sys,json,time,statistics,tracemalloc,asyncio,os,faulthandler
from pathlib import Path
os.environ["SMARTSPACE_SOURCE"]="simulator";faulthandler.dump_traceback_later(30,repeat=True);repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
from backend.app.main import StateHub,create_app
from backend.app.mqtt_consumer import MQTTConsumer
from simulator.simulate_radar import load_config,make_frame
from fastapi.testclient import TestClient
from types import SimpleNamespace
import paho.mqtt.client as mqtt
def reject(*args,**kwargs): raise RuntimeError("Network forbidden in benchmark")
mqtt.Client.connect=reject
from mqtt_capture.frames import FRAME_TOPIC
try:
 from backend.app.environment import Environment,SensorConfig
except ImportError:
 Environment=SensorConfig=None

def run():
 config=load_config();hub=StateHub(config)
 env=Environment([SensorConfig('room_illuminance')]) if Environment else None
 consumer=MQTTConsumer(mode='frames',**({'environment':env} if env else {}))
 report=json.loads((repo/'docs/contracts/ld2450-frame-v1.examples.json').read_text())[1]['payload']
 env_payload=dict(schema='smartspace.environment.measurement',version=1,device='smartspace-esp32',sensor_id='room_illuminance',quantity='illuminance',value=185.4,unit='lx',boot_id='bench')
 costs=[];publish_costs=[];environment_costs=[]
 tracemalloc.start()
 for n in range(1500):
  report.update(seq=n+1,selected_seq=n+1,rx_us=(n+1)*100000)
  msg=SimpleNamespace(topic=FRAME_TOPIC,payload=json.dumps(report).encode(),retain=False,dup=False)
  t=time.perf_counter_ns();consumer.on_message(None,None,msg);costs.append(time.perf_counter_ns()-t)
  raw=make_frame(config,n/11.24)
  t=time.perf_counter_ns();hub.publish(raw,notify=False);publish_costs.append(time.perf_counter_ns()-t)
  if env and n%22==0:
   env_payload['seq']=n//22
   msg=SimpleNamespace(topic=env.topics[0],payload=json.dumps(env_payload).encode(),retain=False,dup=False)
   t=time.perf_counter_ns();consumer.on_message(None,None,msg);environment_costs.append(time.perf_counter_ns()-t)
 current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
 http={}
 with TestClient(create_app()) as client:
  for endpoint in ('occupancy','environment'):
   times=[]
   for _ in range(100):
    t=time.perf_counter_ns();r=client.get('/api/'+endpoint);times.append(time.perf_counter_ns()-t)
   if r.status_code==200:http[endpoint]=summary(times)
 return dict(radar_callback=summary(costs),publish_with_occupancy=summary(publish_costs),environment=summary(environment_costs),http=http,traced_current_bytes=current,traced_peak_bytes=peak)
def summary(a):
 return None if not a else dict(median_us=statistics.median(a)/1000,p95_us=sorted(a)[int(len(a)*.95)]/1000)
print(json.dumps(dict(platform='Windows; synthetic microbenchmark; no physical performance claim',passes=[run() for _ in range(3)]),indent=2))

