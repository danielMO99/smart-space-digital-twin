"""Small deterministic capture fixture made with the real lossless recorder writer."""
from pathlib import Path
from types import SimpleNamespace
from datetime import datetime, timezone
import json
from mqtt_capture.record import JsonlWriter, Recorder
from mqtt_capture.frames import FRAME_TOPIC
from mqtt_capture.environment_topics import ENVIRONMENT_TOPIC
from mqtt_capture.replay import VirtualClock, load_capture

ROOT=Path(__file__).resolve().parents[1]

def make_capture(path, *, mode='combined', duration_s=16):
    clock=VirtualClock()
    topics = (FRAME_TOPIC,ENVIRONMENT_TOPIC) if mode=='combined' else (FRAME_TOPIC,) if mode=='radar' else (ENVIRONMENT_TOPIC,)
    with Path(path).open('x',encoding='utf-8') as stream:
        writer=JsonlWriter(stream,clock_ns=clock.now_ns,
            utc_now=lambda:datetime.fromtimestamp(1800000000+clock.ns/1e9,tz=timezone.utc),
            session_id='00000000-0000-4000-8000-000000000033')
        writer.emit('session_start',metadata=dict(topics=list(topics),payload_encoding='base64',
            time_origin='session_start',evidence_kind='synthetic'))
        recorder=Recorder(writer,SimpleNamespace(),topics)
        recorder.connections=1
        report=json.loads((ROOT/'docs/contracts/ld2450-frame-v1.examples.json').read_text(encoding='utf-8'))[1]['payload']
        env=dict(schema='smartspace.environment.measurement',version=1,device='smartspace-esp32',
            sensor_id='room_illuminance',quantity='illuminance',value=185.4,unit='lx',boot_id='fixture',seq=1)
        for n in range(round(duration_s*10)+1):
            clock.ns=n*100000000
            if FRAME_TOPIC in topics:
                report.update(seq=n+1,selected_seq=n+1,rx_us=n*100000)
                recorder.on_message(None,None,SimpleNamespace(topic=FRAME_TOPIC,payload=json.dumps(report).encode(),qos=1,retain=False,dup=False,mid=1))
            if ENVIRONMENT_TOPIC in topics and n in (0,20,150):
                env.update(seq=n+1,value=n+0.5)
                recorder.on_message(None,None,SimpleNamespace(topic=ENVIRONMENT_TOPIC,payload=json.dumps(env).encode(),qos=1,retain=False,dup=False,mid=2))
        writer.emit('session_end',finalized=True,status='complete',reason='duration',
            messages_received=recorder.received,messages_written=recorder.written,
            ignored_messages=0,errors=0,unexpected_disconnects=0,connections=1)
    return load_capture(path)
