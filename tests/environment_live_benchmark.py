"""Equivalent live-loop benchmark in an owned broker, Windows only."""
import sys,os,json,time,statistics,threading,tracemalloc
from pathlib import Path
repo=Path(sys.argv[1]);sys.path.insert(0,str(repo))
import paho.mqtt.client as mqtt
from fastapi.testclient import TestClient
from backend.app import mqtt_consumer
from backend.app.main import create_app
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.isolated_broker import IsolatedBroker,MqttPublisher
try:
 from backend.app.environment import SensorConfig
except ImportError:SensorConfig=None

def stats(values):
 return dict(count=len(values),median_ms=statistics.median(values),p95_ms=sorted(values)[int(.95*len(values))]) if values else None
os.environ['SMARTSPACE_SOURCE']='ld2450';os.environ['SMARTSPACE_ACQUISITION']='frames';os.environ['SMARTSPACE_WS_HZ']='10'
errors=[];costs=[];envcost=[]
original_callback=mqtt_consumer.MQTTConsumer.on_message
def callback(self,client,userdata,msg):
 start=time.perf_counter_ns()
 result=original_callback(self,client,userdata,msg)
 (costs if msg.topic==FRAME_TOPIC else envcost).append((time.perf_counter_ns()-start)/1e6)
 return result
mqtt_consumer.MQTTConsumer.on_message=callback
with IsolatedBroker(sys.argv[2]) as broker:
 original_connect=mqtt.Client.connect
 def connect(client,host,port=1883,*a,**kw):
  assert (host,port)==(broker.host,broker.port)
  client.username_pw_set(broker.username,broker.password)
  return original_connect(client,host,port,*a,**kw)
 mqtt.Client.connect=connect
 mqtt_consumer.BROKER=broker.host;mqtt_consumer.PORT=broker.port
 config=SensorConfig('room_illuminance') if SensorConfig else None
 app=create_app(**({'environment_configs':[config]} if config else {}))
 with TestClient(app) as client,MqttPublisher(broker) as pub:
  time.sleep(.2)
  report=json.loads((repo/'docs/contracts/ld2450-frame-v1.examples.json').read_text(encoding='utf-8'))[1]['payload']
  def publish():
   try:
    start=time.monotonic()
    for i in range(60):
     time.sleep(max(0,start+i/11.24-time.monotonic()))
     report.update(seq=i+1,selected_seq=i+1,rx_us=round(i/11.24*1e6))
     pub.publish(FRAME_TOPIC,json.dumps(report).encode(),qos=1)
     if config and i%22==0:
      payload=dict(schema='smartspace.environment.measurement',version=1,device=config.device,sensor_id=config.sensor_id,quantity='illuminance',unit='lx',value=185.4,boot_id='bench',seq=i//22)
      pub.publish(config.topic,json.dumps(payload).encode(),qos=1)
   except BaseException as e:errors.append(type(e).__name__)
  times=[];http={k:[] for k in ('occupancy','environment')}
  tracemalloc.start()
  with client.websocket_connect('/ws') as ws:
   thread=threading.Thread(target=publish);thread.start()
   for i in range(50):
    ws.receive_json();times.append(time.perf_counter())
    if i%5==0:
     for endpoint in http:
      t=time.perf_counter_ns();r=client.get('/api/'+endpoint)
      if r.status_code==200:http[endpoint].append((time.perf_counter_ns()-t)/1e6)
   thread.join(10);assert not thread.is_alive() and not errors,errors
  current,peak=tracemalloc.get_traced_memory();tracemalloc.stop()
  result=dict(platform='Windows; owned loopback MQTT; synthetic 60 radar reports at 11.24 Hz, environment at 0.51 Hz when supported',websocket=stats([(b-a)*1000 for a,b in zip(times,times[1:])]),radar_callback=stats(costs),environment_callback=stats(envcost),http={k:stats(v) for k,v in http.items()},mqtt_accepted=app.state.hub.consumer.normalizer.counters['accepted'],traced_current_bytes=current,traced_peak_bytes=peak,occupancy=client.get('/api/occupancy').json()['state'])
Path(sys.argv[3]).write_text(json.dumps(result,indent=2),encoding='utf-8')
