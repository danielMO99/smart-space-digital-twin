import test from 'node:test';
import assert from 'node:assert/strict';
import {RecentTrails, MAX_SAMPLES, inspectTarget, references, trailPaths} from '../frontend/js/spatial.mjs';

const target=(slot=1,x=1,y=2,inside=true)=>({slot,x_m:x,y_m:y,inside_room:inside,speed_m_s:0});
const frame=(seq=1,targets=[target()],extra={})=>({source:'ld2450',radar_id:'radar_01',timestamp:'2026-11-29T00:00:00Z',targets,
  acquisition:{telemetry_status:'fresh',report:{boot_id:'boot-a',seq,rx_us:seq*100000,slots:targets.map(t=>({slot:t.slot,x_mm:-1000,y_mm:1400}))}},...extra});
const paths=(samples,now=1000)=>trailPaths(samples,now,10,(x,y)=>[x,y]);
const lineCount=rows=>paths(rows).lines.join('').split('L').length-1;

test('One, two nonconsecutive and three slots remain independent',()=>{
  for(const ids of [[1],[1,3],[1,2,3]]) {
    const h=new RecentTrails();h.observe(frame(1,ids.map(s=>target(s))),0);h.observe(frame(2,ids.map(s=>target(s,2))),100);
    h.snapshot(100).forEach((rows,i)=>{assert.equal(rows.length,ids.includes(i+1)?2:0);if(rows.length)assert.equal(lineCount(rows),1);});
  }
});
test('Disappearance and reappearance never join across an absent slot',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.observe(frame(2,[]),100);h.observe(frame(3),200);
  assert.equal(h.snapshot(200)[0].length,2);assert.equal(lineCount(h.snapshot(200)[0]),0);
});
test('Stale, waiting, disconnected and invalid transport interrupt without current ghosts',()=>{
  for(const state of ['stale','waiting','disconnected']) {
    const h=new RecentTrails();h.observe(frame(),0);h.observe(frame(2,[],{acquisition:{telemetry_status:state}}),100);h.observe(frame(3),200);
    assert.equal(lineCount(h.snapshot(200)[0]),0);
  }
  const h=new RecentTrails();h.observe(frame(),0);h.interrupt('WS closed');h.observe(frame(2),100);assert.equal(lineCount(h.snapshot(100)[0]),0);
});
test('Repeated WS report does not append or refresh its sample time',()=>{
  const h=new RecentTrails();h.observe(frame(),0);for(let t=100;t<4000;t+=100)h.observe(frame(),t);
  assert.equal(h.snapshot(4000)[0].length,1);assert.equal(h.snapshot(4000)[0][0].at,0);
  assert.equal(h.snapshot(31000,30)[0].length,0);
});
test('Manual clear preserves deduplication even when same report is redistributed',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.clear();h.observe(frame(),100);assert.equal(h.snapshot(100)[0].length,0);
  h.observe(frame(2),200);assert.equal(h.snapshot(200)[0].length,1);assert.equal(lineCount(h.snapshot(200)[0]),0);
});
test('Boot, sequence and source-clock regressions discard old sessions',()=>{
  for(const update of [r=>{r.boot_id='boot-b';},r=>{r.seq=1;},r=>{r.rx_us=1;}]) {
    const h=new RecentTrails();h.observe(frame(10),0);const next=frame(11);update(next.acquisition.report);h.observe(next,100);
    assert.equal(h.snapshot(100)[0].length,1);assert.equal(lineCount(h.snapshot(100)[0]),0);
  }
});
test('Observed sequence gaps and wall-clock silences break segments',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.observe(frame(3),100);h.observe(frame(4),2201);
  assert.equal(lineCount(h.snapshot(2201)[0]),0);
});
test('New source, acquisition, replay capture and replay restart clear history',()=>{
  const initial={mode:'replay',acquisition_mode:'frames',source_sha256:'a',phase:'running',speed:'1'};
  for(const change of [{mode:'simulator'},{...initial,source_sha256:'b'},{...initial,phase:'waiting'}]) {
    const h=new RecentTrails();h.setRuntime(initial);h.observe(frame(),0);assert.equal(h.setRuntime(change),true);assert.equal(h.snapshot(100)[0].length,0);
  }
  const h=new RecentTrails();h.observe(frame(),0);h.observe({source:'simulator',radar_id:'radar_01',timestamp:'2026-11-29T00:00:01Z',targets:[target()]},100);
  assert.equal(h.snapshot(100)[0].length,1);
});
test('Replay speed never synthesizes samples; recorded and arrival times remain separate',()=>{
  for(const speed of [.5,1,10]) {
    const h=new RecentTrails();h.setRuntime({mode:'replay',speed,phase:'running'});
    for(let i=1;i<=4;i++)h.observe(frame(i),i*100/speed);
    const rows=h.snapshot(800);assert.equal(rows[0].length,4);assert.equal(rows[0][3].rx,400000);assert.equal(rows[0][3].at,400/speed);
    h.setRuntime({mode:'replay',speed:20,phase:'running'});assert.equal(h.snapshot(800)[0].length,4);
  }
});
test('Pause and resume do not duplicate frozen states or bridge the interruption',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.setPaused(true);h.observe(frame(2),100);h.setPaused(false);h.observe(frame(3),200);
  assert.equal(h.snapshot(200)[0].length,2);assert.equal(lineCount(h.snapshot(200)[0]),0);
  h.setPaused(true);assert.equal(h.snapshot(31000,30)[0].length,0);
});
test('Time windows, expiry and maximum samples remain bounded',()=>{
  const h=new RecentTrails();for(let i=1;i<=40;i++)h.observe(frame(i),i*1000);
  for(const seconds of [5,10,15,30])assert.equal(h.snapshot(40000,seconds)[0].length,seconds+1);
  assert.throws(()=>h.snapshot(40000,20));assert.equal(h.snapshot(71000,30)[0].length,0);
  const fast=new RecentTrails();for(let i=1;i<=10000;i++)fast.observe(frame(i,[target(1),target(2),target(3)]),i);
  assert.deepEqual(fast.slots.map(s=>s.samples.length),[MAX_SAMPLES,MAX_SAMPLES,MAX_SAMPLES]);assert.equal(fast.capped,true);
});
test('Exterior samples remain in history but never create false edge points or joins',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.observe(frame(2,[target(1,8,2,false)]),100);h.observe(frame(3),200);
  const rows=h.snapshot(200)[0];assert.equal(rows.length,3);assert.equal(rows[1].x,8);assert.equal(lineCount(rows),0);
  assert.equal(paths(rows).dots.join('').match(/a2.5 2.5/g).length,4);
});
test('Age buckets preserve all and only observed vertices',()=>{
  const h=new RecentTrails();h.observe(frame(),0);h.observe(frame(2,[target(1,2)]),1000);
  const d=paths(h.snapshot(8000)[0],8000);assert.ok(d.dots[2]);assert.equal(d.dots[0],'');assert.equal(d.lines[0],'');
});
test('Frames without safe identity are excluded, including unsafe 64 bit JSON sequences',()=>{
  for(const seq of [undefined,null,1.5,Number.MAX_SAFE_INTEGER+1]) {const h=new RecentTrails();const f=frame();f.acquisition.report.seq=seq;h.observe(f,0);assert.equal(h.snapshot(0)[0].length,0);}
  const h=new RecentTrails();const f=frame();delete f.acquisition.report;h.observe(f,0);assert.equal(h.snapshot(0)[0].length,0);
});
test('Simulation deduplicates timestamp and detects a restarted clock',()=>{
  const h=new RecentTrails();const f={source:'simulator',radar_id:'radar_01',timestamp:'2026-11-29T00:00:02Z',targets:[target()]};
  h.observe(f,0);h.observe(f,100);assert.equal(h.snapshot(100)[0].length,1);
  h.observe({...f,timestamp:'2026-11-29T00:00:01Z'},200);assert.equal(h.snapshot(200)[0].length,1);
});
test('Legacy repeated snapshots and unchanged associations stay conservative',()=>{
  const h=new RecentTrails();const f={source:'ld2450',radar_id:'radar_01',timestamp:'2026-11-29T00:00:00Z',targets:[target()],observation:{connected:true,counters:{received:4}}};
  for(let t=0;t<5000;t+=100)h.observe(f,t);
  assert.equal(h.snapshot(5000)[0].length,1);h.clear();h.observe(f,5001);assert.equal(h.snapshot(5001)[0].length,0);
  h.observe({...f,targets:[]},5100);h.observe(f,5200);assert.equal(h.snapshot(5200)[0].length,1);
});
test('Axis signs, originals, planar distance, lateral and angle match configured rotation',()=>{
  const radar={position:{x_m:2,y_m:.6},rotation_deg:0};
  assert.deepEqual(references(radar).front,[-0,1]);
  const t=target(1,3,1.6);const m=inspectTarget(t,frame(1,[t]),radar);
  assert.ok(Math.abs(m.distance-Math.SQRT2)<1e-12);assert.equal(m.lateral,1);assert.equal(m.angle,45);
  assert.deepEqual(m.local,{x:-1000,y:1400}); // Read original, never inferred from global.
  const ninety={...radar,rotation_deg:90};const q=inspectTarget(target(1,1,.6),null,ninety);assert.ok(Math.abs(q.angle)<1e-10);
  assert.equal(q.local,null);assert.equal(inspectTarget(target(1,2,.6),null,radar).angle,null);
  assert.equal(inspectTarget(null,null,radar),null);
  const negative=inspectTarget(target(1,1,1.6),null,radar);assert.equal(negative.angle,-45);
  // Known forward transforms of local (1 m, 2 m), including negative rotation.
  for(const [rotation_deg,x,y] of [[90,0,1.6],[-45,2+3/Math.SQRT2,.6+1/Math.SQRT2],[180,1,-1.4]]) {
    const result=inspectTarget(target(1,x,y),null,{...radar,rotation_deg});
    assert.ok(Math.abs(result.lateral-1)<1e-10);
    assert.ok(Math.abs(result.forward-2)<1e-10);
    assert.ok(Math.abs(result.angle-26.56505117707799)<1e-10);
  }
});
test('Missing or stale originals are not reconstructed',()=>{
  for(const f of [null,{},frame(1,[target()],{acquisition:{telemetry_status:'stale',report:{slots:[{slot:1,x_mm:1,y_mm:2}]}}})])
    assert.equal(inspectTarget(target(),f,{position:{x_m:2,y_m:.6},rotation_deg:0}).local,null);
});
