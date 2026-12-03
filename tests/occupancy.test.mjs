import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {validateOccupancy,occupancyView,OccupancySeries,timelinePaths,duration,sourceLabel,
  INTERNAL,MAX_SAMPLES,MAX_EVENTS} from '../frontend/js/occupancy.mjs';
import {poll} from '../frontend/js/diagnostics.mjs';
const example=JSON.parse(fs.readFileSync(new URL('../docs/contracts/occupancy-v1.example.json',import.meta.url)));
function sample(overrides={}){
  const s=structuredClone(example);s.snapshot_at_ns=100e9;s.last_valid_observation_at=s.last_positive_observation_at=100e9;
  s.history.forEach((e,i)=>e.at_ns=(10+i*10)*1e9);s.last_transition=s.history.at(-1);
  s.evaluation_id='run-a';return {...s,...overrides};
}
const effective={UNKNOWN:'UNKNOWN',OCCUPANCY_PENDING:'UNKNOWN',OCCUPIED:'OCCUPIED',VACANCY_PENDING:'OCCUPIED',VACANT:'VACANT'};
for(const state of Object.keys(INTERNAL))test(`Presentation of ${state} uses the reported effective decision`,()=>{
  const pending=state==='OCCUPANCY_PENDING'?'presence':state==='VACANCY_PENDING'?'absence':null;
  const s=sample({state,effective_occupancy:effective[state],pending_confirmation_kind:pending,pending_confirmation_remaining_s:pending ? .2 : null});
  const v=occupancyView(validateOccupancy(s));
  assert.equal(v.internal,INTERNAL[state]);assert.ok(v.label);assert.equal(Boolean(v.progress),!!pending);
  if(state==='VACANCY_PENDING')assert.equal(v.label,'OCUPADO');
});
test('Occupancy candidate preserves previous VACANT decision and never changes it locally',()=>{
  const s=sample({state:'OCCUPANCY_PENDING',effective_occupancy:'VACANT',pending_confirmation_kind:'presence',pending_confirmation_remaining_s:0});
  const v=occupancyView(validateOccupancy(s));assert.equal(v.label,'DESOCUPADO');assert.equal(v.progress.percent,100);
  assert.equal(s.state,'OCCUPANCY_PENDING');
});
test('Presence and absence progress use configuration supplied by backend',()=>{
  const s=sample({state:'VACANCY_PENDING',pending_confirmation_kind:'absence',pending_confirmation_remaining_s:60});
  s.configuration.absence_confirmation_s=120;
  assert.equal(occupancyView(validateOccupancy(s)).progress.percent,50);
  s.state='OCCUPANCY_PENDING';s.effective_occupancy='UNKNOWN';s.pending_confirmation_kind='presence';s.pending_confirmation_remaining_s=.25;
  assert.equal(occupancyView(validateOccupancy(s)).progress.percent,50);
});
test('Recovery cancels timer without creating a frontend transition',()=>{
  const s=sample();assert.equal(occupancyView(s).progress,null);assert.equal(s.history.length,2);
});
test('Initial UNKNOWN hides backend initial absence candidate countdown',()=>{
  const s=sample({state:'UNKNOWN',effective_occupancy:'UNKNOWN',pending_confirmation_kind:'absence',pending_confirmation_remaining_s:20});
  const v=occupancyView(s);assert.equal(v.progress,null);assert.match(v.explanation,/Aún no existe/);
});
test('Zero targets while vacancy pending stays occupied and explains the difference',()=>{
  const s=sample({state:'VACANCY_PENDING',raw_target_count:0,relevant_target_count:0,observation_status:'empty',pending_confirmation_kind:'absence',pending_confirmation_remaining_s:25});
  const v=occupancyView(validateOccupancy(s));assert.equal(v.raw,'0');assert.equal(v.label,'OCUPADO');assert.match(v.explanation,/No se detectan/);
});
test('Null, zero and not applicable are different',()=>{
  assert.equal(duration(null),'Desconocido');assert.equal(duration(null,'No aplicable'),'No aplicable');assert.equal(duration(0),'0.0 s');
  const v=occupancyView(sample({raw_target_count:null,relevant_target_count:null}));assert.equal(v.raw,'Desconocido');
});
test('Exterior targets stay reported and do not become interior detections',()=>{
  const v=occupancyView(sample({raw_target_count:2,relevant_target_count:0,observation_status:'outside_only'}));
  assert.equal(v.raw,'2');assert.equal(v.relevant,'0');assert.match(v.evidence,/exteriores/);
});
for(const status of ['stale','disconnected','unavailable','unsupported'])test(`Unavailable evidence ${status} is not zero or VACANT`,()=>{
  const s=sample({state:'UNKNOWN',effective_occupancy:'UNKNOWN',observation_status:status,raw_target_count:null,relevant_target_count:null});
  const v=occupancyView(validateOccupancy(s));assert.equal(v.label,'DESCONOCIDO');assert.equal(v.raw,'Desconocido');assert.equal(v.progress,null);
});
test('Invalid report preserves a backend stable decision without claiming empty room',()=>{
  const v=occupancyView(validateOccupancy(sample({observation_status:'invalid',raw_target_count:null,relevant_target_count:null})));
  assert.equal(v.label,'OCUPADO');assert.match(v.explanation,/inválido/);
});
test('API failure is separate from backend UNKNOWN and recovery requires valid response',()=>{
  const series=new OccupancySeries();series.accept(sample());series.fail();
  assert.equal(occupancyView(series.current).label,'NO DISPONIBLE');assert.equal(series.samples.length,1);
  series.accept(sample({snapshot_at_ns:101e9}));assert.equal(series.current.effective_occupancy,'OCCUPIED');assert.equal(series.samples.at(-1).breakBefore,true);
});
test('Out of order request results do not replace the newer snapshot',()=>{
  const series=new OccupancySeries();series.accept(sample(),2);
  assert.equal(series.accept(sample({snapshot_at_ns:99e9}),1),false);assert.equal(series.current.snapshot_at_ns,100e9);
});
test('Stale timestamp from same evaluation is rejected, not mistaken for replay restart',()=>{
  const series=new OccupancySeries();series.accept(sample());assert.equal(series.accept(sample({snapshot_at_ns:99e9})),false);assert.equal(series.current,null);
});
for(const bad of [{schema_version:2},{state:'VACANT',effective_occupancy:'OCCUPIED'},{raw_target_count:0,relevant_target_count:1},
  {state:'BOGUS'},{snapshot_at_ns:NaN},{history:null},{observation_status:'stale',raw_target_count:0,relevant_target_count:0},
  {state:'VACANCY_PENDING',pending_confirmation_kind:null},{raw_target_count:false}])test(`Malformed response rejected: ${Object.keys(bad).join(',')}`,()=>{
  assert.throws(()=>validateOccupancy(sample(bad)));
});
test('Response header supplies restart identity without changing API JSON requirement',()=>{
  const s=sample();delete s.evaluation_id;
  assert.equal(validateOccupancy(s,{headers:{get:()=> 'engine-2'}}).evaluation_id,'engine-2');
  assert.equal(validateOccupancy(s).evaluation_id,null);
});
test('Empty backend history does not invent an initial event or a historical band',()=>{
  const series=new OccupancySeries();series.accept(sample({history:[],transition_count:0,last_transition:null}));
  assert.equal(series.timeline().segments.length,0);assert.equal(series.events.length,0);
});
test('Repeated polls and duplicate events do not accumulate artificial transitions',()=>{
  const series=new OccupancySeries();const s=sample();s.history.push(structuredClone(s.history[1]));
  for(let i=0;i<100;i++)series.accept(s);
  assert.equal(series.events.length,2);assert.equal(series.samples.length,1);
});
test('Conflicting duplicate event is treated as invalid data',()=>{
  const series=new OccupancySeries();const s=sample();s.history.push({...s.history[1],state:'VACANT'});
  assert.equal(series.accept(s),false);assert.equal(series.current,null);
});
test('Invalid chronology never replaces the last verified event history',()=>{
  const series=new OccupancySeries();series.accept(sample());const previous=structuredClone(series.events);
  const s=sample({snapshot_at_ns:101e9});s.history[0].at_ns=30e9;
  assert.equal(series.accept(s),false);assert.deepEqual(series.events,previous);
});
test('Snapshots sharing a virtual instant replace the sample instead of duplicating it',()=>{
  const series=new OccupancySeries();series.accept(sample());series.accept(sample({raw_target_count:0,relevant_target_count:0,observation_status:'empty'}));
  assert.equal(series.samples.length,1);assert.equal(series.samples[0].raw,0);
});
for(const overrides of [{session_id:'new-boot'},{source:'replay',time_basis:'mqtt_receive'},{evaluation_id:'run-b',snapshot_at_ns:0,transition_count:0,history:[]}])test(`Session/source/restart clears browser series: ${Object.keys(overrides)[0]}`,()=>{
  const series=new OccupancySeries();series.accept(sample());series.accept(sample({...overrides,snapshot_at_ns:overrides.snapshot_at_ns??101e9}));
  assert.equal(series.samples.length,1);assert.match(series.resetReason,/reiniciado/);
});
test('Paused replay freezes samples and timers across repeated successful API reads',()=>{
  const series=new OccupancySeries();const s=sample({source:'replay',state:'VACANCY_PENDING',pending_confirmation_kind:'absence',pending_confirmation_remaining_s:17});
  for(let i=0;i<20;i++)series.accept(s);
  assert.equal(series.samples.length,1);assert.equal(occupancyView(series.current).progress.remaining,17);
  series.accept({...s,snapshot_at_ns:110e9,pending_confirmation_remaining_s:7});
  assert.equal(series.samples.length,2);assert.equal(occupancyView(series.current).progress.remaining,7);
});
test('Accelerated replay uses source seconds, marks sampling gaps and never fills raw detections',()=>{
  const series=new OccupancySeries();series.accept(sample({source:'replay'}));series.accept(sample({source:'replay',snapshot_at_ns:150e9}));
  const t=series.timeline(60);assert.equal(t.end-t.start,60);assert.equal(t.gaps.length,1);
  assert.equal((timelinePaths(t)['sample-positive'].match(/M/g)||[]).length,2);
});
test('Missing event IDs prevent state interpolation across unknown history',()=>{
  const series=new OccupancySeries();const s=sample();s.history[1].event_id=4;s.transition_count=4;
  series.accept(s);const t=series.timeline(120);assert.equal(t.segments.length,1);assert.equal(t.segments[0].start,20);assert.equal(series.truncated,true);
});
test('Historical bands begin only at an actual backend event, never at window start',()=>{
  const series=new OccupancySeries();series.accept(sample());const t=series.timeline(120);
  assert.equal(t.start,-20);assert.equal(t.segments[0].start,10);
});
test('Long runs keep bounded memory and support 60/300/900 second windows',()=>{
  const series=new OccupancySeries();
  for(let i=0;i<10000;i++)series.accept(sample({snapshot_at_ns:(100+i/2)*1e9}));
  assert.ok(series.samples.length<=MAX_SAMPLES);assert.ok(series.events.length<=MAX_EVENTS);
  for(const window of [60,300,900])assert.ok(series.timeline(window).samples.every(s=>s.t>=series.last.snapshot_at_ns/1e9-window));
});
test('A larger backend history is truncated explicitly to the frontend event limit',()=>{
  const series=new OccupancySeries(),s=sample();s.configuration.history_capacity=512;s.transition_count=512;
  s.history=Array.from({length:512},(_,i)=>({...s.history[1],event_id:i+1,at_ns:i*1e8}));
  series.accept(validateOccupancy(s));assert.equal(series.events.length,MAX_EVENTS);
  assert.equal(series.events[0].event_id,257);assert.equal(series.events.at(-1).event_id,512);assert.equal(series.truncated,true);
});
test('No state inference from raw count: positive radar and backend VACANT remain distinguishable',()=>{
  const v=occupancyView(sample({state:'OCCUPANCY_PENDING',effective_occupancy:'VACANT',raw_target_count:3,relevant_target_count:3,pending_confirmation_kind:'presence',pending_confirmation_remaining_s:.5}));
  assert.equal(v.label,'DESOCUPADO');assert.equal(v.raw,'3');
});
test('Physical/synthetic/unknown provenance comes from source/runtime, not position count',()=>{
  assert.match(sourceLabel(sample(),null),/SINTÉTICOS/);
  assert.match(sourceLabel(sample({source:'replay'}),{mode:'replay',evidence_kind:'physical_capture'}),/FÍSICA/);
  assert.match(sourceLabel(sample({source:'replay'}),null),/NO CONFIRMADA/);
});
test('Panel owns no floor markers, slot filters, trajectories or control rules',()=>{
  const code=fs.readFileSync(new URL('../frontend/js/occupancy-ui.mjs',import.meta.url),'utf8');
  for(const token of ['#floor','#markers','target-visibility','mountSpatial','/api/simulation/','POST'])assert.ok(!code.includes(token));
  const app=fs.readFileSync(new URL('../frontend/js/app.js',import.meta.url),'utf8');assert.match(app,/spatial\?\.receive\(frame\)/);
});
test('500 ms polling is serial, times out and rejects late responses',async()=>{
  let resolve,count=0,received=0,errors=0,id=0;const timers=new Map();
  const stop=poll({interval:500,url:'/api/occupancy',parse:validateOccupancy,
    fetcher:()=>{count++;return new Promise(r=>resolve=r);},onData:()=>received++,onError:()=>errors++,
    schedule:(fn,ms)=>{timers.set(++id,{fn,ms});return id;},cancel:i=>timers.delete(i)});
  assert.equal(count,1);[...timers.values()][0].fn();
  resolve({ok:true,json:async()=>sample()});await new Promise(r=>setImmediate(r));
  assert.equal(received,0);assert.ok(errors);assert.equal(count,1);
  assert.equal([...timers.values()][0].ms,500);stop();assert.equal(timers.size,0);
});
