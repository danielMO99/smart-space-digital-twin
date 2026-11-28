import test from 'node:test';
import assert from 'node:assert/strict';
import {runtimeView, presentation} from '../frontend/js/runtime.mjs';
import {poll} from '../frontend/js/diagnostics.mjs';

const target = {slot:1,x_m:1,y_m:2,speed_m_s:null,inside_room:true};
const frame = {source:'ld2450',targets:[target],acquisition:{telemetry_status:'fresh'}};
test('Explicit runtime modes, pending, provenance and controls', () => {
  for (const mode of ['frames','legacy']) {
    const v=runtimeView({mode:'ld2450',acquisition_mode:mode,simulation_enabled:true});
    assert.match(v.label,new RegExp(mode.toUpperCase()));
    assert.equal(v.simulation,false);assert.equal(v.replay,false);
  }
  assert.match(runtimeView({mode:'ld2450'}).label,/PENDIENTE/);
  assert.equal(runtimeView({mode:'simulator'}).simulation,true);
  for (const [kind,label] of [['synthetic','SINTÉTICOS'],['physical_capture','REAL'],['unspecified','DESCONOCIDA'],[undefined,'DESCONOCIDA']]) {
    const v=runtimeView({mode:'replay',evidence_kind:kind});
    assert.match(v.label,new RegExp(label));assert.equal(v.replay,true);assert.equal(v.simulation,false);
  }
  for (const value of [null,{}, {mode:'unexpected'}, {simulation_enabled:true}]) {
    const v=runtimeView(value);assert.equal(v.mode,'unknown');assert.equal(v.simulation,false);assert.equal(v.replay,false);
  }
});
test('Fresh zero is distinct from missing, stale, disconnected and partial legacy', () => {
  assert.equal(presentation({...frame,targets:[]}).count,0);
  for (const state of ['waiting','stale','disconnected']) {
    const v=presentation({...frame,acquisition:{telemetry_status:state}});
    assert.equal(v.count,null);assert.deepEqual(v.targets,[]);
  }
  assert.equal(presentation(null).count,null);
  assert.equal(presentation({targets:[],observation:{connected:true}}).count,null);
  assert.deepEqual(presentation({targets:[target],observation:{connected:false}}).targets,[]);
  assert.equal(presentation({source:'simulator',targets:[]}).count,0);
});
test('Counts 0..3, nonconsecutive slots and filters never change measurements', () => {
  for (let n=0;n<=3;n++) {
    const targets=Array.from({length:n},(_,i)=>({...target,slot:i+1}));
    const v=presentation({...frame,targets});assert.equal(v.count,n);assert.equal(v.onMap,n);
  }
  const targets=[target,{...target,slot:3,inside_room:false,speed_m_s:0}];
  const v=presentation({...frame,targets},new Set([3]));
  assert.equal(v.count,2);assert.equal(v.onMap,0);assert.equal(v.hidden,1);assert.equal(v.outside,1);
  assert.deepEqual(v.targets,targets);assert.equal(v.targets[0].speed_m_s,null);assert.equal(v.targets[1].speed_m_s,0);
});
test('Recovery uses only the new state, never merges old slots', () => {
  assert.equal(presentation(frame).count,1);
  assert.equal(presentation(null).onMap,0);
  const next={...frame,targets:[{...target,slot:3}]};
  assert.deepEqual(presentation(next).targets.map(t=>t.slot),[3]);
  assert.match(presentation({targets:[target],observation:{connected:true}}).telemetry,/no es una trama sincronizada/);
});
test('Reused serial poll accepts runtime endpoint without diagnostic interpretation', async () => {
  let url, result, cancelled=0;const timers=[];
  const stop=poll({url:'/api/runtime',parse:x=>x,fetcher:async u=>{url=u;return {ok:true,json:async()=>({mode:'ld2450'})};},onData:x=>result=x,onError:()=>assert.fail(),schedule:fn=>{timers.push(fn);return timers.length;},cancel:()=>cancelled++});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(url,'/api/runtime');assert.deepEqual(result,{mode:'ld2450'});
  assert.equal(timers.length,2);stop();assert.ok(cancelled>=2);
});
