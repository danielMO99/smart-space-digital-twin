"""P3.2 browser fixtures driven by the actual P3.1 engine. Local, synthetic, no MQTT.

Test-only /__occupancy controls never belong to the production application.
"""
import argparse
import asyncio
from copy import deepcopy
from pathlib import Path
import time
import uuid
from fastapi.responses import JSONResponse
import uvicorn
from backend.app.occupancy import OccupancyEngine, Observation
from mqtt_capture.replay import VirtualClock, load_capture
from mqtt_capture.occupancy import OccupancyReplay
from simulator.simulate_radar import load_config
from tests.spatial_lab import create_lab as spatial_lab
from tests.occupancy_lab import synthetic_scenarios

ROOT=Path(__file__).resolve().parents[1]


def engine_trace(segments, source='simulator'):
    clock=VirtualClock();engine=OccupancyEngine(clock_ns=clock.now_ns,source=source,
        time_basis='mqtt_receive' if source=='replay' else 'backend_monotonic')
    rows=[engine.snapshot()];sequence=0
    for duration,count in segments:
        for _ in range(round(duration*10)):
            clock.ns=sequence*100_000_000;sequence+=1
            if count is None:engine.tick()
            elif isinstance(count,str):engine.invalidate(count)
            else:engine.observe(Observation(source,'ui-synthetic',sequence,clock.ns,count,count))
            rows.append(engine.snapshot())
    return rows


def cases():
    clock=VirtualClock();engine=OccupancyEngine(clock_ns=clock.now_ns,source='simulator')
    result={'unknown':engine.snapshot()};seq=0
    def feed(t,count=1,relevant=None):
        nonlocal seq
        seq+=1;clock.ns=round(t*1e9)
        engine.observe(Observation('simulator','ui-synthetic',seq,clock.ns,count,count if relevant is None else relevant))
        return engine.snapshot()
    result['presence']=feed(0)
    result['occupied']=feed(.5)
    feed(1,0)
    for t in range(2,7):feed(t,0)
    result['absence']=engine.snapshot()
    result['recovered']=feed(7)
    feed(8,1,0);result['outside']=engine.snapshot()
    for t in range(9,39):feed(t,0)
    result['vacant']=engine.snapshot()
    clock.ns=41_000_000_000;engine.tick();result['stale']=engine.snapshot()
    initial=engine_trace([(5,0)]);result['initial_empty']=initial[-1]
    return result


def create_lab(frontend):
    app=spatial_lab(frontend)
    select_spatial=next(r.endpoint for r in app.routes if r.path=='/__lab')
    samples=cases()
    state={'case':'occupied','epoch':uuid.uuid4().hex,'trace':None,'index':0,'paused':False,
           'speed':1,'requests':0,'origin':time.monotonic()}
    dynamic_clock=VirtualClock();dynamic_engine=OccupancyEngine(clock_ns=dynamic_clock.now_ns)

    @app.post('/__occupancy')
    async def select(payload:dict):
        state.update(payload)
        if payload.get('reset',True):state['epoch']=uuid.uuid4().hex
        if 'scenario' in payload:
            state['trace']=engine_trace(synthetic_scenarios()[payload['scenario']],payload.get('source','simulator'))
            state['index']=int(payload.get('index',len(state['trace'])-1));state['case']='trace'
        elif 'capture' in payload:
            # Only known local fixtures; no arbitrary file/network paths.
            name=payload['capture']
            if name not in ('P2-E03-A.mqtt.jsonl','P2-E03-B.mqtt.jsonl','P2-E03-C.mqtt.jsonl'):
                return JSONResponse({},status_code=400)
            capture=load_capture(ROOT/'captures'/name)
            driver=OccupancyReplay(capture,load_config())
            state['trace']=[]
            for record in capture.records:
                driver.advance(record);state['trace'].append(driver.engine.snapshot())
            state['index']=int(payload.get('index',min(40,len(state['trace'])-1)));state['case']='trace'
        snap=state['trace'][min(state['index'],len(state['trace'])-1)] if state['case']=='trace' else samples.get(state['case'])
        count=(snap or {}).get('raw_target_count') or 0
        mode='replay-real' if payload.get('capture') else 'replay-synthetic' if (snap or {}).get('source')=='replay' else 'simulator'
        if state['case']=='benchmark':count=3;mode='benchmark'
        await select_spatial({'case':'outside' if state['case']=='outside' else mode,'count':count,
            'speed':state['speed'],'paused':state['paused'],'freeze':False,'generation':state['requests']})
        return {'case':state['case'],'epoch':state['epoch']}

    @app.get('/api/occupancy')
    async def occupancy():
        state['requests']+=1
        kind=state['case']
        if kind=='api-error':return JSONResponse({},status_code=503)
        if kind=='malformed':return JSONResponse({'schema_version':99})
        if kind=='slow':await asyncio.sleep(2.5)
        if kind=='benchmark':
            dynamic_clock.ns=round((time.monotonic()-state['origin'])*1e9)
            dynamic_engine.observe(Observation('ld2450','benchmark',state['requests'],dynamic_clock.ns,3,3))
            snapshot=dynamic_engine.snapshot()
        elif kind=='trace':
            snapshot=state['trace'][min(state['index'],len(state['trace'])-1)]
            if not state['paused']:state['index']=min(len(state['trace'])-1,state['index']+max(1,int(state['speed']*5)))
        else:snapshot=samples.get(kind,samples['occupied'])
        return JSONResponse(deepcopy(snapshot),headers={'X-Occupancy-Evaluation':state['epoch'],'Cache-Control':'no-store'})

    @app.get('/__occupancy_stats')
    async def stats():return {k:state[k] for k in ('requests','index','epoch','paused','speed')}
    return app


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--frontend',type=Path,default=ROOT/'frontend');p.add_argument('--port',type=int,default=8023)
    args=p.parse_args();uvicorn.run(create_lab(args.frontend),host='127.0.0.1',port=args.port,log_level='warning')
