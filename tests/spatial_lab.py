"""P1.3c spatial presentation fixtures only. No MQTT, radar or production connection.

Local HTTP/WS harness for P1.3c screenshots and equivalent frontend benchmarks.
All /__lab endpoints exist only in this test application, never in the product.
"""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from backend.app.main import process_frame
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT/'docs/contracts/acquisition-diagnostics-v1.examples.json').read_text())[0]['response']

def create_lab(frontend):
    app = FastAPI()
    state = {'case':'frames', 'count':3, 'paused':False, 'speed':1, 'freeze':False, 'boot':'d421040d-993a-4eb2-9931-c26279ec87cd', 'generation':0}
    app.mount('/static', StaticFiles(directory=frontend), name='static')

    @app.get('/')
    async def page(): return FileResponse(frontend/'index.html')

    @app.post('/__lab')
    async def select(payload:dict): state.update(payload); return state

    @app.get('/api/room')
    async def room(): return json.loads((ROOT/'config/room.json').read_text())

    @app.get('/api/runtime')
    async def runtime():
        case=state['case']
        if case=='unknown': return {'mode':'unknown'}
        if case=='simulator': return {'mode':'simulator'}
        if case.startswith('replay'):
            return {'mode':'replay','acquisition_mode':'frames','evidence_kind':{'replay-real':'physical_capture','replay-synthetic':'synthetic'}.get(case,'unknown'),'capture_name':'SYNTHETIC UI FIXTURE','speed':state['speed'],'phase':'paused' if state['paused'] else 'running','consumer_received':226,'consumer_errors':0}
        return {'mode':'ld2450','acquisition_mode':'legacy' if case=='legacy' else 'frames'}

    @app.get('/api/diagnostics')
    async def diagnostic():
        case=state['case']
        if case=='api-error': return JSONResponse({},status_code=503)
        d=deepcopy(BASE);a=d['acquisition'];a['source']='replay' if case.startswith('replay') else 'live';a['time_basis']='backend_monotonic';a['sampled_monotonic_s']=70
        a['frequency'].update(ws_observed_hz=9.2,ws_configured_hz=10)
        a['freshness'].update(last_valid_age_s=.047,last_received_age_s=.047)
        a['current_targets']=state['count']
        a['history']=[{'monotonic_s':i,'accepted_hz':11.3 if i%7 else 11.2,'overall':'normal','freshness':'fresh','integrity':'clear','targets':3} for i in range(10,71)]
        if case=='partial':
            a['history']=[{'monotonic_s':i,'accepted_hz':None if 20<=i<=30 else 0 if i<20 else 4 if i<45 else 9,'overall':'normal','freshness':'fresh','integrity':'clear','targets':3} for i in range(10,71) if not 45<i<55]
            a['memory']['window_complete']=False
        if case in ('stale','disconnected'):
            a['overall']=case;a['freshness']['state']=case;a['current_targets']=None;a['mqtt']['connected']=case!='disconnected'
        if case=='legacy': a['mode']='legacy';a['frequency']['esp_processing_hz']=None
        if case=='service-error': d['service'].update(status='error',producer_failed=True)
        if case=='nulls':
            a['frequency']={k:None for k in a['frequency']};a['freshness']['last_valid_age_s']=None
        if case=='simulator':
            a={k:None for k in ['mqtt','freshness','integrity','frequency','esp32','session','current_targets']}
            a.update(schema_version=1,mode='simulator',source='simulation',overall='unavailable',reasons=['no_mqtt_diagnostic_engine'],history=[]);d['acquisition']=a
        return d

    @app.get('/api/simulation')
    async def simulation(): return {'paused':state['paused'],'target_count':state['count'],'speed_factor':state['speed']}

    @app.post('/api/simulation/{action}')
    async def control(action:str,payload:dict=None):
        if action in ('pause','resume'):state['paused']=action=='pause'
        elif action=='targets':state['count']=payload['count']
        elif action=='speed':state['speed']=payload['speed_factor']
        return await simulation()

    @app.websocket('/ws')
    async def socket(ws:WebSocket):
        await ws.accept()
        step=0; seq=0; previous=None; generation=state['generation']
        config=json.loads((ROOT/'config/room.json').read_text())
        report_base=json.loads((ROOT/'tests/fixtures/frame_reports/display.synthetic.jsonl').read_text().splitlines()[1])
        try:
            while True:
                case=state['case']
                if generation!=state['generation']:
                    generation=state['generation'];seq=0;step=0;previous=None
                if (state['freeze'] or state['paused']) and previous:
                    await ws.send_json(previous);await asyncio.sleep(.1);continue
                ids=[1,3] if state['count']==2 else list(range(1,state['count']+1))
                seq+=1
                step+=.1*float(state['speed'])
                report=deepcopy(report_base)
                report.update(boot_id=state['boot'],seq=seq,selected_seq=seq,rx_us=round(step*1e6),targets=ids)
                for slot in report['slots']:
                    i=slot['slot']
                    present=i in ids
                    slot.update(x_mm=round(900*math.sin(step*.6+i)) if present else None,
                                y_mm=round(2000+900*math.cos(step*.4+i)) if present else None,
                                speed_mm_s=100 if present else None,resolution_mm=320 if present else None)
                    if present and case=='outside' and i==ids[-1]:slot['x_mm']=10000
                raw={'schema_version':1,'source':'simulator' if case=='simulator' else 'ld2450','radar_id':'radar_01',
                     'timestamp':datetime.now(timezone.utc).isoformat(),
                     'targets':[dict(slot=r['slot'],x_mm=r['x_mm'],y_mm=r['y_mm'],speed_cm_s=r['speed_mm_s']/10,resolution_mm=r['resolution_mm']) for r in report['slots'] if r['slot'] in ids]}
                if case=='legacy':
                    raw['observation']={'reported_count':len(ids),'observed_slots':len(ids),'count_inconsistent':False,
                        'occupancy':'unknown','association':'temporal_not_synchronized','connected':True,'ttl_seconds':2,
                        'xy_skew_seconds':.25,'rejected_slots':{},'counters':{'received':seq*9}}
                elif case!='simulator':
                    freshness=case if case in ('stale','disconnected') else 'fresh'
                    if freshness!='fresh':raw['targets']=[]
                    raw['acquisition']={'mode':'frames','telemetry_status':freshness,'backend_received_ns':seq*100000000,
                        'backend_received_utc':raw['timestamp'],'report':report}
                frame=process_frame(raw,config)
                await ws.send_json(frame);previous=frame;await asyncio.sleep(.1)
        except WebSocketDisconnect: pass
    return app

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--frontend',type=Path,default=ROOT/'frontend');parser.add_argument('--port',type=int,default=8018);args=parser.parse_args()
    uvicorn.run(create_lab(args.frontend),host='127.0.0.1',port=args.port,log_level='warning')
