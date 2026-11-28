import test from 'node:test';
import assert from 'node:assert/strict';
import {slotView,operational,metric,setText} from '../frontend/js/design.mjs';
import {history} from '../frontend/js/diagnostics.mjs';
const target={slot:3,x_m:-1,y_m:2,speed_m_s:null,inside_room:false,resolution_mm:320};
test('Cards distinguish unknown, absent, exterior and filtered without losing measurements',()=>{
  assert.match(slotView(null,'Sin posición válida actual',true).status,/desconocida/);
  assert.match(slotView(null,'Sin objetivo en el estado vigente',true).status,/Ausente/);
  const outside=slotView(target,'',true),hidden=slotView(target,'',false);
  assert.match(outside.note,/Fuera.*No representado/);assert.match(hidden.note,/Fuera.*Oculto por filtro/);
  assert.deepEqual(outside.values,hidden.values);assert.equal(outside.values[0],'-1.00 m');
  assert.equal(outside.values[2],'Desconocida');assert.equal(outside.values[3],'320 mm');
  assert.match(slotView({...target,inside_room:true},'',false).note,/Dentro.*Oculto/);
});
test('Resolution null, missing and zero are distinct',()=>{
  for(const resolution_mm of [undefined,null,NaN])assert.equal(slotView({...target,resolution_mm},'',true).values[3],'—');
  assert.equal(slotView({...target,resolution_mm:0},'',true).values[3],'0 mm');
  assert.equal(metric(0,' Hz'),'0 Hz');assert.equal(metric(null),'—');
});
test('KPI preserve backend zero/null, legacy age and replay clock semantics',()=>{
  const data={acquisition:{source:'replay',mode:'frames',frequency:{received_hz:0,ws_observed_hz:9.1,ws_configured_hz:10},freshness:{last_valid_age_s:0}}};
  const view=operational(data);assert.equal(view.mqtt,'0 Hz');assert.equal(view.age,'0 s');assert.equal(view.ws,'9.1 / 10 Hz');
  assert.match(view.mqttContext,/replay/);assert.match(view.ageContext,/no es latencia/);
  data.acquisition.mode='legacy';assert.match(operational(data).ageLabel,/campo/);
  assert.equal(operational(null).age,'—');assert.equal(operational(null).mqtt,'—');
  const sim=operational({acquisition:{source:'simulation',mode:'simulator',frequency:null,freshness:null}});
  assert.equal(sim.mqtt,'—');assert.match(sim.mqttContext,/No aplicable.*sintéticos/);
});
test('No repeated live-region write for unchanged status',()=>{
  let writes=0,value='Vigente';const node={get textContent(){return value;},set textContent(v){writes++;value=v;}};
  setText(node,'Vigente');assert.equal(writes,0);setText(node,'Caducada');assert.equal(writes,1);
});
test('Partial history keeps zero points and splits null, long gaps and backwards times',()=>{
  const a={mode:'frames',sampled_monotonic_s:70,policy:{minimum_hz:8},history:[{monotonic_s:10,accepted_hz:0},{monotonic_s:11,accepted_hz:null},{monotonic_s:12,accepted_hz:8},{monotonic_s:16,accepted_hz:4},{monotonic_s:15,accepted_hz:2}]};
  const h=history(a);assert.equal(h.points.length,4);assert.equal(h.segments.length,4);assert.equal(h.points[0][1],150);assert.ok(h.threshold!==null);
  assert.equal(history({...a,sampled_monotonic_s:null}).points.length,0);
});
