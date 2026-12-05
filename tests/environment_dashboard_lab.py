"""Local synthetic browser harness. Test-only controls never enter production app."""
import argparse
import asyncio
import time
import uuid
from pathlib import Path
from fastapi.responses import JSONResponse
import uvicorn
from backend.app.environment import Environment, SensorConfig, ingest
from backend.app.environment.fixtures import fixture_environment, fixture_payload
from backend.app.environment.simulation import SyntheticEnvironment
from mqtt_capture.environment import EnvironmentReplay
from mqtt_capture.occupancy import OccupancyReplay
from mqtt_capture.replay import load_capture
from simulator.simulate_radar import load_config
from tests.occupancy_dashboard_lab import create_lab as occupancy_lab

ROOT=Path(__file__).resolve().parents[1]


def create_lab(frontend):
    app=occupancy_lab(frontend)
    select_occ=next(r.endpoint for r in app.routes if r.path=='/__occupancy')
    old_occ=next(r.endpoint for r in app.routes if r.path=='/api/occupancy')
    old_runtime=next(r.endpoint for r in app.routes if r.path=='/api/runtime')
    app.routes[:]=[r for r in app.routes if r.path not in ('/api/occupancy','/api/runtime')]
    state={'case':'low','epoch':uuid.uuid4().hex,'environment':None,'clock':None,'producer':None,'origin':time.monotonic()}

    async def select(payload):
        case=payload.get('case','low');state.update(case=case,epoch=uuid.uuid4().hex,producer=None)
        await select_occ({'case':payload.get('occupancy','occupied')})
        if case.startswith('replay'):
            capture=load_capture(ROOT/'tests/fixtures/environment/p33a-combined.synthetic.mqtt.jsonl')
            env=EnvironmentReplay(capture,[SensorConfig('room_illuminance')]);occ=OccupancyReplay(capture,load_config())
            until=payload.get('time',16)*1e9
            for record in capture.records:
                if record.get('replay_offset_ns',record['monotonic_ns'])>until:break
                env.advance(record)
                if '/environment/' not in record.get('topic',''):occ.advance(record)
            env.advance_time(round(until));occ.advance_time(round(until))
            state.update(environment=env.environment,occupancy=occ.engine)
            return {'case':case}
        configs=[SensorConfig('room_illuminance')]
        if case=='multiple':configs.append(SensorConfig('desk_illuminance'))
        e,clock=fixture_environment(configs);state.update(environment=e,clock=clock)
        if case=='not-configured':
            state['environment']=Environment(source='live');return {'case':case}
        if case=='benchmark':
            state['producer']=SyntheticEnvironment(configs,'low');state['environment']=state['producer'].environment
            state['producer'].control('room_illuminance','value',185.4);state['origin']=time.monotonic()
            return {'case':case}
        if case=='waiting':return {'case':case}
        value={'low':15.5,'high':1200.5,'zero':0}.get(case,185.4)
        for n,c in enumerate(configs):ingest(e,c.topic,fixture_payload(value+n*10,0,c))
        clock.ns=800_000_000
        if case=='invalid':ingest(e,configs[0].topic,b'invalid')
        if case in ('stale','recovered'):
            clock.ns=12_000_000_000;e.tick()
            if case=='recovered':
                clock.ns=15_000_000_000;ingest(e,configs[0].topic,fixture_payload(220.5,1,configs[0]))
        if case=='disconnected':e.transport(False)
        return {'case':case}

    @app.post('/__environment')
    async def set_case(payload:dict):return await select(payload)

    @app.get('/api/environment')
    async def environment():
        if state['environment'] is None:await select({'case':'low'})
        if state['case']=='api-error':return JSONResponse({},status_code=503)
        if state['case']=='malformed':return {'schema_version':99}
        if state['case']=='slow':await asyncio.sleep(2.5)
        if state['producer']:
            p=state['producer'];p.clock.ns=round((time.monotonic()-state['origin'])*1e9);p.tick()
        return JSONResponse(state['environment'].snapshot(),headers={'X-Environment-Evaluation':state['epoch'],'X-Smartspace-Timeline':state['epoch'],'Cache-Control':'no-store'})

    @app.get('/api/occupancy')
    async def occupancy():
        if state['case'].startswith('replay'):
            return JSONResponse(state['occupancy'].snapshot(),headers={'X-Occupancy-Evaluation':state['epoch'],'X-Smartspace-Timeline':state['epoch']})
        return await old_occ()

    @app.get('/api/runtime')
    async def runtime():
        if state['case'].startswith('replay'):return {'mode':'replay','evidence_kind':'synthetic','phase':'paused','speed':1,'capture_name':'P3.3a synthetic combined'}
        return await old_runtime()
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8033);parser.add_argument('--frontend',type=Path,default=ROOT/'frontend');args=parser.parse_args()
    uvicorn.run(create_lab(args.frontend),host='127.0.0.1',port=args.port,log_level='warning')
