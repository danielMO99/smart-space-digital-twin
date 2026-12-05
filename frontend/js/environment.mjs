// Transport checks and presentation only. Availability and validity belong to the backend.
export const STATES={waiting:'Esperando mediciones',fresh:'Vigente',stale:'Caducada',disconnected:'Adquisición desconectada'};
export const QUANTITIES={illuminance:'Iluminancia ambiental',temperature:'Temperatura',relative_humidity:'Humedad relativa',co2:'CO₂',power:'Potencia eléctrica'};
export const POLL_MS=1000, MAX_API_AGE_MS=3500, MAX_EVENTS=10000, MAX_OCCUPANCY=2000;
const finite=x=>typeof x==='number'&&Number.isFinite(x);
const nonnegative=x=>finite(x)&&x>=0;
const str=x=>typeof x==='string';
const nullable=x=>x===null||nonnegative(x);
const check=x=>{if(!x)throw Error('Respuesta ambiental malformada');};
export function validateEnvironment(s,response){
  check(s?.schema_version===1&&['live','synthetic','simulator','replay'].includes(s.source));
  check(['unknown','synthetic','physical_capture'].includes(s.evidence_kind));
  check((s.session_id===null||str(s.session_id))&&str(s.time_basis)&&nonnegative(s.evaluated_at_ns));
  check([true,false,null].includes(s.acquisition_connected)&&nonnegative(s.unknown_messages));
  check(Array.isArray(s.sensors)&&s.sensors.length<=32);
  check(s.status===(s.sensors.length?'configured':'not_configured'));
  const ids=new Set();
  for(const r of s.sensors){
    check(r&&str(r.sensor_id)&&!ids.has(r.sensor_id));ids.add(r.sensor_id);
    check(str(r.quantity)&&str(r.unit)&&str(r.device)&&Object.hasOwn(STATES,r.status));
    check(r.status==='fresh'?finite(r.value):r.value===null);
    check(nullable(r.age_s)&&nonnegative(r.expected_interval_s)&&r.expected_interval_s>0&&nonnegative(r.ttl_s));
    check(r.configuration&&Number.isInteger(r.configuration.history_capacity)&&r.configuration.history_capacity>0&&r.configuration.history_capacity<=MAX_EVENTS);
    check(Array.isArray(r.history)&&r.history.length<=r.configuration.history_capacity);
    let at=-1;
    for(const e of r.history){
      check(e&&['measurement','discontinuity'].includes(e.kind)&&nonnegative(e.at_ns)&&e.at_ns>=at&&e.at_ns<=s.evaluated_at_ns);at=e.at_ns;
      check(e.kind==='measurement'?finite(e.value)&&str(e.unit):str(e.reason));
    }
    check(r.diagnostics&&['received','accepted','invalid','duplicates','out_of_order','retained','callback_errors'].every(k=>nonnegative(r.diagnostics[k])));
    check(nullable(r.diagnostics.observed_hz)&&nullable(r.diagnostics.sequence_discontinuities));
    check(r.diagnostics.last_message===null||(str(r.diagnostics.last_message?.result)&&(r.diagnostics.last_message.reason===null||str(r.diagnostics.last_message.reason))));
    check(r.last_valid===null||(finite(r.last_valid?.measurement?.value)&&nonnegative(r.last_valid.received_ns)));
    if(r.status==='fresh')check(r.last_valid!==null&&r.age_s!==null&&r.value===r.last_valid.measurement.value);
  }
  return {...s,evaluation_id:response?.headers?.get('X-Environment-Evaluation')??s.evaluation_id??null,
    timeline_id:response?.headers?.get('X-Smartspace-Timeline')??s.timeline_id??null};
}
export const number=(x,unit='')=>finite(x)?`${new Intl.NumberFormat('es-ES',{maximumFractionDigits:2}).format(x)}${unit}`:'Desconocido';
export function provenance(s){
  if(!s)return 'PROCEDENCIA NO VERIFICADA';
  if(s.source==='synthetic')return 'SIMULACIÓN · DATOS SINTÉTICOS';
  if(s.source==='replay')return `REPLAY · ${{synthetic:'CAPTURA SINTÉTICA',physical_capture:'CAPTURA FÍSICA',unknown:'PROCEDENCIA DESCONOCIDA'}[s.evidence_kind]}`;
  return s.source==='live'?'ADQUISICIÓN REAL · conexión física no inferida':'SIMULADOR · sin mediciones ambientales implícitas';
}
export function sensorView(r,current=true){
  return {value:current&&r.status==='fresh'?number(r.value,` ${r.unit}`):'—',
    status:current?STATES[r.status]:'API no disponible · valor actual desconocido',
    age:current?number(r.age_s,' s'):'No verificada',
    historical:r.last_valid?`Última válida histórica: ${number(r.last_valid.measurement.value,` ${r.unit}`)} · no es valor vigente`:'Sin mediciones válidas'};
}
export class EnvironmentSeries{
  constructor(){this.current=null;this.last=null;this.request=-1;this.occupancy=[];this.occupancyCurrent=null;this.occKey=null;}
  accept(s,request){
    if(request<=this.request)return false;
    this.request=request;
    const key=x=>JSON.stringify([x?.evaluation_id,x?.source,x?.session_id,x?.time_basis]);
    if(this.last&&key(s)===key(this.last)&&s.evaluated_at_ns<this.last.evaluated_at_ns)return false;
    if(this.last&&key(s)!==key(this.last))this.occupancy=[];
    // Replace the bounded backend history; HTTP polls never create measurement samples.
    this.current=this.last=s;return true;
  }
  fail(){this.current=null;}
  observeOccupancy(s){
    this.occupancyCurrent=s;
    if(!s)return;
    const key=JSON.stringify([s.evaluation_id,s.timeline_id,s.session_id,s.source,s.time_basis]);
    if(key!==this.occKey){this.occupancy=[];this.occKey=key;}
    const last=this.occupancy.at(-1),t=s.snapshot_at_ns;
    if(last&&t<=last.t)return;
    this.occupancy.push({t,state:s.effective_occupancy,evidence:s.observation_status});
    this.occupancy=this.occupancy.filter(p=>p.t>=t-900e9).slice(-MAX_OCCUPANCY);
  }
  compatible(){const a=this.current,b=this.occupancyCurrent;return !!(a&&b&&a.timeline_id&&a.timeline_id===b.timeline_id&&a.time_basis===b.time_basis);}
}
export function environmentalTimeline(sensor,end,seconds=300){
  const start=end-seconds*1e9, events=sensor.history, points=[],gaps=[];
  const nextMeasurement=new Array(events.length);let next=end;
  for(let i=events.length-1;i>=0;i--){nextMeasurement[i]=next;if(events[i].kind==='measurement')next=events[i].at_ns;}
  // Only actual measurements are drawn; discontinuities delimit unavailable spans.
  for(let i=0;i<events.length;i++){
    const e=events[i];
    if(e.kind==='measurement'&&e.at_ns>=start&&e.at_ns<=end)points.push(e);
    if(e.kind==='discontinuity'){
      const until=nextMeasurement[i];
      if(until>=start&&e.at_ns<=end)gaps.push({start:Math.max(start,e.at_ns),end:Math.min(end,until),reason:e.reason});
    }
  }
  return {start,end,points,gaps,first:events[0]?.at_ns??null,partial:events.length>=sensor.configuration.history_capacity};
}
