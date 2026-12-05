import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {validateEnvironment,EnvironmentSeries,environmentalTimeline,sensorView,provenance,MAX_OCCUPANCY} from '../frontend/js/environment.mjs';
import {poll} from '../frontend/js/diagnostics.mjs';
const fixture=name=>JSON.parse(readFileSync(new URL(`../docs/contracts/environment-api-v1.${name}.json`,import.meta.url)));
const fresh=()=>fixture('synthetic');
for(const name of ['not-configured','waiting','synthetic'])test(`Real API contract: ${name}`,()=>assert.equal(validateEnvironment(fixture(name)).schema_version,1));
for(const value of [0,185.4,1200.5])test(`Valid lux preserved: ${value}`,()=>{
  const s=fresh();s.sensors[0].value=s.sensors[0].last_valid.measurement.value=value;
  const row=validateEnvironment(s).sensors[0];assert.notEqual(sensorView(row).value,'—');assert.equal(row.value,value);
});
for(const status of ['waiting','stale','disconnected'])test(`No operational historical value in ${status}`,()=>{
  const s=fresh();s.sensors[0].status=status;s.sensors[0].value=null;
  assert.equal(sensorView(validateEnvironment(s).sensors[0]).value,'—');assert.match(sensorView(s.sensors[0]).historical,/histórica/);
});
test('Invalid latest message is independent of valid measurement',()=>{
  const s=fresh();s.sensors[0].diagnostics.last_message={result:'invalid',reason:'invalid_payload'};s.sensors[0].diagnostics.invalid=1;
  assert.equal(validateEnvironment(s).sensors[0].status,'fresh');assert.match(sensorView(s.sensors[0]).value,/185,4/);
});
test('API failure hides value and age, keeps explicitly historical data',()=>{
  const series=new EnvironmentSeries();series.accept(fresh(),1);series.fail();assert.equal(series.current,null);
  const view=sensorView(series.last.sensors[0],false);assert.equal(view.value,'—');assert.equal(view.age,'No verificada');
  assert(series.accept(fresh(),2));assert(series.current);
});
for(const mutate of [s=>s.schema_version=2,s=>s.sensors=null,s=>s.sensors[0].value=null,s=>s.sensors[0].value=true,
  s=>s.sensors[0].history[0].value='0',s=>s.sensors[0].status='invalid',s=>s.sensors[0].diagnostics=null,
  s=>s.sensors[0].history[0].at_ns=1e15,s=>s.status='not_configured',s=>s.sensors.push(s.sensors[0])]){
  test(`Malformed envelope rejected: ${mutate}`,()=>{const s=fresh();mutate(s);assert.throws(()=>validateEnvironment(s));});
}
test('Serial request and clock regression rejected',()=>{
  const series=new EnvironmentSeries(),s=fresh();assert(series.accept(s,2));assert(!series.accept(s,1));
  const old=structuredClone(s);old.evaluated_at_ns=0;assert(!series.accept(old,3));
  old.evaluation_id='new-evaluation';assert(series.accept(old,4));
});
test('Multiple sensors remain separate, no representative or averaging',()=>{
  const s=fresh(),r=structuredClone(s.sensors[0]);r.sensor_id='second';r.value=r.last_valid.measurement.value=0;s.sensors.push(r);
  assert.equal(validateEnvironment(s).sensors.length,2);assert.notEqual(sensorView(r).value,sensorView(s.sensors[0]).value);
});
test('Empty history means unknown coverage',()=>{const r=fresh().sensors[0];r.history=[];assert.equal(environmentalTimeline(r,100).first,null);});
test('20000 HTTP polls do not append measurements or duplicate history',()=>{
  const series=new EnvironmentSeries(),s=fresh();for(let i=0;i<20000;i++)series.accept(s,i);
  assert.equal(series.last.sensors[0].history.length,1);
});
test('History capacity is enforced at the presentation boundary',()=>{
  const s=fresh();s.sensors[0].configuration.history_capacity=1;s.sensors[0].history.push({...s.sensors[0].history[0]});assert.throws(()=>validateEnvironment(s));
});
test('Discontinuity spans from backend event to next actual receipt',()=>{
  const r=fresh().sensors[0];r.history=[{kind:'measurement',at_ns:0,value:0},{kind:'discontinuity',at_ns:10e9,reason:'ttl_expired'},{kind:'measurement',at_ns:15e9,value:7}];
  const t=environmentalTimeline(r,20e9);assert.equal(t.points.length,2);assert.deepEqual(t.gaps,[{start:10e9,end:15e9,reason:'ttl_expired'}]);
});
for(const seconds of [60,300,900])test(`Window ${seconds} keeps original zero and no invented points`,()=>{
  const r=fresh().sensors[0];r.history=[{kind:'measurement',at_ns:0,value:7},{kind:'measurement',at_ns:1000e9,value:0}];
  const t=environmentalTimeline(r,1000e9,seconds);assert.equal(t.points.length,1);assert.equal(t.points[0].value,0);
});
for(const source of ['live','synthetic','replay'])test(`Provenance ${source} explicit`,()=>{const s=fresh();s.source=source;assert.match(provenance(validateEnvironment(s)),source==='live'?/REAL/:source==='replay'?/REPLAY/:/SINTÉTICOS/);});
const occupancy=(t=0,extra={})=>({snapshot_at_ns:t,timeline_id:'common',evaluation_id:'occ',source:'replay',session_id:'radar-boot',time_basis:'mqtt_receive',effective_occupancy:'VACANT',observation_status:'empty',...extra});
test('Matching time labels alone cannot synchronize two clocks',()=>{
  const series=new EnvironmentSeries(),s=fresh();s.time_basis='mqtt_receive';series.accept(s,1);series.observeOccupancy(occupancy());assert(!series.compatible());
  s.timeline_id='common';series.accept(s,2);assert(series.compatible());
  s.time_basis='fixture_virtual';assert(!series.compatible());
});
test('Pause freezes samples, resume and speed change follow source timestamps',()=>{
  const series=new EnvironmentSeries();for(let i=0;i<100;i++)series.observeOccupancy(occupancy(1e9));assert.equal(series.occupancy.length,1);
  series.observeOccupancy(occupancy(2e9));series.observeOccupancy(occupancy(100e9));assert.deepEqual(series.occupancy.map(p=>p.t),[1e9,2e9,100e9]);
});
test('Replay restart and session change clear comparison samples',()=>{
  const series=new EnvironmentSeries();series.observeOccupancy(occupancy(3e9));series.observeOccupancy(occupancy(0,{evaluation_id:'restart'}));assert.equal(series.occupancy.length,1);
  series.accept(fresh(),1);const next=fresh();next.evaluation_id='next';series.accept(next,2);assert.equal(series.occupancy.length,0);
});
test('Comparison observations bounded in size and source time',()=>{
  const series=new EnvironmentSeries();for(let i=0;i<20000;i++)series.observeOccupancy(occupancy(i*1e8));assert(series.occupancy.length<=MAX_OCCUPANCY);assert(series.occupancy[0].t>=1099e9);
});
test('Occupancy unavailable never rewrites illuminance',()=>{const series=new EnvironmentSeries(),s=fresh();series.accept(s,1);series.observeOccupancy(null);assert.equal(series.current.sensors[0].value,185.4);});
test('Environmental HTTP errors recover through real poll without zero fallback',async()=>{
  let calls=0,failures=0,success=0;const done=new Promise(resolve=>{
    const stop=poll({interval:1,timeout:100,url:'/api/environment',parse:validateEnvironment,
      fetcher:async()=>{calls++;return calls===1?{ok:false}:{ok:true,json:async()=>fresh()};},onError:()=>failures++,onData:s=>{assert.equal(s.sensors[0].value,185.4);success++;stop();resolve();}});
  });await done;assert.equal(failures,1);assert.equal(success,1);
});
