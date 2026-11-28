"""Synthetic presentation fixtures only. No MQTT, radar or production connection.

Local HTTP/WS harness for P1.3b screenshots and equivalent frontend benchmarks.
All /__lab endpoints exist only in this test application, never in the product.
"""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT/'docs/contracts/acquisition-diagnostics-v1.examples.json').read_text())[0]['response']

def create_lab(frontend):
    app = FastAPI()
    state = {'case':'frames', 'count':3, 'paused':False, 'speed':1}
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
            return {'mode':'replay','acquisition_mode':'frames','evidence_kind':{'replay-real':'physical_capture','replay-synthetic':'synthetic'}.get(case,'unknown'),'capture_name':'SYNTHETIC UI FIXTURE','speed':1,'phase':'running','consumer_received':226,'consumer_errors':0}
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
        step=0
        try:
            while True:
                case=state['case'];slots=[1,3] if state['count']==2 else list(range(1,state['count']+1))
                targets=[{'slot':i,'x_m':1+(i-1)*.8,'y_m':1+i,'speed_m_s':None if case=='legacy' and i==1 else 0 if i==2 else -.2,'inside_room':True,'resolution_mm':320} for i in slots]
                if case=='benchmark':
                    for target in targets:
                        target['x_m']+=math.sin(step*.1+target['slot'])*.15
                        target['y_m']+=math.cos(step*.1+target['slot'])*.1
                    step+=1
                if case=='outside' and targets:targets[-1].update(x_m=12,inside_room=False)
                frame={'schema_version':1,'radar_id':'radar_01','source':'simulator' if case=='simulator' else 'ld2450','timestamp':datetime.now(timezone.utc).isoformat(),'targets':targets}
                if case=='legacy':frame['observation']={'connected':True}
                elif case!='simulator':frame['acquisition']={'telemetry_status':case if case in ('stale','disconnected') else 'fresh'}
                await ws.send_json(frame);await asyncio.sleep(.1)
        except WebSocketDisconnect: pass
    return app

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--frontend',type=Path,default=ROOT/'frontend');parser.add_argument('--port',type=int,default=8018);args=parser.parse_args()
    uvicorn.run(create_lab(args.frontend),host='127.0.0.1',port=args.port,log_level='warning')
