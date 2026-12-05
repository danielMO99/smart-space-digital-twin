// Presentation and bounded observation storage only. Decisions belong to P3.1.
export const INTERNAL = {
  UNKNOWN:'Sin decisión disponible', OCCUPANCY_PENDING:'Confirmando presencia',
  OCCUPIED:'Presencia confirmada', VACANCY_PENDING:'Confirmando ausencia', VACANT:'Ausencia confirmada'
};
export const EFFECTIVE = {UNKNOWN:'DESCONOCIDO', OCCUPIED:'OCUPADO', VACANT:'DESOCUPADO'};
export const EVIDENCE = {positive:'Detección interior vigente', empty:'Informe vacío vigente',
  outside_only:'Solo objetivos exteriores', below_threshold:'Por debajo del mínimo configurado',
  invalid:'Informe inválido · no es ausencia', stale:'Telemetría caducada',
  disconnected:'Adquisición desconectada', unavailable:'Telemetría no disponible', unsupported:'Fuente sin informes atómicos'};
export const REASONS = {startup:'Inicio del motor', source_changed:'Cambio de fuente',
  source_or_session_changed:'Cambio de fuente o sesión', reset:'Reinicio de evaluación',
  positive_candidate:'Comienza confirmación de presencia', negative_candidate:'Comienza confirmación de ausencia',
  positive_recovered:'Detección recuperada; ausencia cancelada', positive_candidate_cancelled:'Presencia breve no confirmada',
  presence_confirmed:'Presencia confirmada tras el retardo', absence_confirmed:'Ausencia confirmada tras el retardo',
  invalid_observation:'Informe inválido; candidato cancelado', telemetry_expired:'Telemetría caducada',
  stale:'Telemetría caducada', disconnected:'Adquisición desconectada', unavailable:'Evidencia no disponible',
  unsupported:'Fuente sin evidencia atómica'};
export const MAX_SAMPLES=2000, MAX_EVENTS=256, MAX_WINDOW_S=900;
export const POLL_INTERVAL_MS=500, API_MAX_AGE_MS=3000;
const finite=n=>typeof n==='number'&&Number.isFinite(n)&&n>=0;
const integer=n=>finite(n)&&Number.isInteger(n);
const count=n=>n===null||(integer(n)&&n<=3);
const nullable=n=>n===null||finite(n);
const text=v=>v===null||typeof v==='string';
const has=(o,k)=>Object.hasOwn(o,k);
const check=(condition)=>{if(!condition)throw Error('Contrato de ocupación inválido');};

export function validateOccupancy(data, response) {
  check(data&&typeof data==='object'&&data.schema_version===1);
  check(has(INTERNAL,data.state)&&has(EFFECTIVE,data.effective_occupancy)&&has(EVIDENCE,data.observation_status));
  check(text(data.source)&&text(data.session_id)&&typeof data.time_basis==='string'&&finite(data.snapshot_at_ns));
  check(count(data.raw_target_count)&&count(data.relevant_target_count));
  check(data.raw_target_count===null ? data.relevant_target_count===null : data.relevant_target_count!==null&&data.relevant_target_count<=data.raw_target_count);
  for(const key of ['last_valid_observation_at','last_positive_observation_at','time_since_last_positive_s',
      'occupied_duration_s','pending_confirmation_remaining_s'])check(nullable(data[key]));
  check(finite(data.state_duration_s)&&[null,'presence','absence'].includes(data.pending_confirmation_kind));
  check(text(data.last_valid_observation_timestamp)&&nullable(data.observation_sequence));
  const c=data.configuration;
  check(c&&['presence_confirmation_s','absence_confirmation_s','telemetry_ttl_s'].every(k=>finite(c[k])&&c[k]>0));
  check(integer(c.minimum_relevant_targets)&&c.minimum_relevant_targets>=1&&c.minimum_relevant_targets<=3);
  check(integer(c.history_capacity)&&c.history_capacity>=1&&c.history_capacity<=10000);
  check(integer(data.transition_count)&&Array.isArray(data.history)&&data.history.length<=c.history_capacity);
  for(const event of data.history){
    check(event&&integer(event.event_id)&&event.event_id>0&&event.event_id<=data.transition_count);
    check(finite(event.at_ns)&&event.at_ns<=data.snapshot_at_ns&&has(INTERNAL,event.state)&&has(INTERNAL,event.previous_state));
    check(has(EFFECTIVE,event.effective_occupancy)&&has(EFFECTIVE,event.previous_effective_occupancy));
    check(typeof event.reason==='string'&&text(event.source)&&text(event.session_id)&&text(event.timestamp)&&count(event.relevant_target_count));
  }
  // Validate reported relationships; never derive a replacement decision.
  const expected={UNKNOWN:'UNKNOWN',OCCUPIED:'OCCUPIED',VACANT:'VACANT',VACANCY_PENDING:'OCCUPIED'};
  check(!expected[data.state]||data.effective_occupancy===expected[data.state]);
  if(data.state==='OCCUPANCY_PENDING')check(['UNKNOWN','VACANT'].includes(data.effective_occupancy));
  if(['OCCUPANCY_PENDING','VACANCY_PENDING'].includes(data.state)){
    check(data.pending_confirmation_kind===(data.state==='OCCUPANCY_PENDING'?'presence':'absence'));
    check(finite(data.pending_confirmation_remaining_s));
  }
  if(['stale','disconnected','unavailable','unsupported','invalid'].includes(data.observation_status))check(data.raw_target_count===null);
  return {...data,timeline_id:response?.headers?.get('X-Smartspace-Timeline')??data.timeline_id??null,evaluation_id:response?.headers?.get('X-Occupancy-Evaluation')??data.evaluation_id??null};
}

export const duration = (value, missing='Desconocido') => !finite(value)?missing:
  value<60?`${value.toFixed(1)} s`:`${Math.floor(value/60)} min ${(value%60).toFixed(0)} s`;
export const reasonLabel = reason => REASONS[reason]??'Motivo comunicado por el motor';
export function sourceLabel(snapshot,runtime) {
  if(snapshot?.source==='simulator')return 'SIMULACIÓN · DATOS SINTÉTICOS';
  if(snapshot?.source==='ld2450')return 'LD2450 · ADQUISICIÓN REAL';
  if(snapshot?.source==='replay')return `REPLAY · ${{physical_capture:'CAPTURA FÍSICA',synthetic:'CAPTURA SINTÉTICA'}[runtime?.mode==='replay'?runtime.evidence_kind:null]??'PROCEDENCIA NO CONFIRMADA'}`;
  return 'FUENTE NO DISPONIBLE';
}

export function occupancyView(snapshot) {
  if(!snapshot)return {label:'NO DISPONIBLE',tone:'api-error',internal:'Estado actual sin verificar',
    explanation:'La API de ocupación no responde o su respuesta no es válida. No se puede verificar la estimación actual.',
    raw:'Desconocido',relevant:'Desconocido',evidence:'API sin respuesta válida',progress:null};
  const s=snapshot;
  let explanation='Estimación operativa basada en evidencia del sensor; no verifica presencia física.';
  if(s.state==='VACANCY_PENDING')explanation=s.raw_target_count===0?
    'No se detectan objetivos actualmente. La ocupación se mantiene hasta completar la confirmación de ausencia.':
    'Sin suficientes objetivos interiores. Se mantiene la ocupación durante la confirmación de ausencia.';
  else if(s.state==='OCCUPANCY_PENDING')explanation='Hay evidencia positiva. La decisión anterior se mantiene hasta confirmar presencia.';
  else if(s.state==='UNKNOWN')explanation=s.pending_confirmation_kind==='absence'?
    'Se reciben informes sin suficientes objetivos interiores. Aún no existe una decisión de ausencia confirmada.':
    'No existe evidencia suficiente y vigente para determinar la ocupación. Desconocido no significa desocupado.';
  else if(s.state==='VACANT')explanation='Ausencia estimada tras recibir informes sin suficientes objetivos interiores durante el retardo configurado.';
  if(s.observation_status==='invalid')explanation='Informe inválido: no equivale a cero objetivos. El motor conserva su última decisión mientras siga vigente.';
  const kind=['OCCUPANCY_PENDING','VACANCY_PENDING'].includes(s.state)?s.pending_confirmation_kind:null;
  const total=kind?s.configuration[kind==='presence'?'presence_confirmation_s':'absence_confirmation_s']:null;
  return {label:EFFECTIVE[s.effective_occupancy],internal:INTERNAL[s.state],
    tone:s.state==='OCCUPANCY_PENDING'?'presence':s.state==='VACANCY_PENDING'?'absence':s.effective_occupancy.toLowerCase(),
    explanation,raw:s.raw_target_count===null?'Desconocido':String(s.raw_target_count),
    relevant:s.relevant_target_count===null?'Desconocido':String(s.relevant_target_count),evidence:EVIDENCE[s.observation_status],
    progress:kind?{kind,total,remaining:s.pending_confirmation_remaining_s,
      percent:Math.max(0,Math.min(100,100*(1-s.pending_confirmation_remaining_s/total)))}:null};
}

export class OccupancySeries {
  constructor(){this.current=null;this.last=null;this.samples=[];this.events=[];this.request=0;this.broken=false;this.resetReason='Inicio de observación';this.truncated=false;}
  fail(){this.current=null;this.broken=true;}
  accept(snapshot,request=this.request+1){
    if(request<=this.request)return false;
    this.request=request;
    const previous=this.last;
    const identity=s=>JSON.stringify([s.evaluation_id,s.source,s.session_id,s.time_basis]);
    let reset=previous&&identity(previous)!==identity(snapshot);
    // A stable evaluation header distinguishes a stale response from a new engine.
    if(previous&&!reset&&snapshot.snapshot_at_ns<previous.snapshot_at_ns){
      if(snapshot.evaluation_id){this.fail();return false;}
      reset=true;
    }
    if(previous&&!reset&&snapshot.transition_count<previous.transition_count){this.fail();return false;}
    const events=new Map();
    for(const e of snapshot.history){
      if(e.source!==snapshot.source||e.session_id!==snapshot.session_id)continue;
      const old=events.get(e.event_id);
      if(old&&JSON.stringify(old)!==JSON.stringify(e)){this.fail();return false;}
      events.set(e.event_id,e);
    }
    const candidateEvents=[...events.values()].sort((a,b)=>a.event_id-b.event_id).slice(-MAX_EVENTS);
    // Inconsistent event chronology is not a timeline.
    if(candidateEvents.some((e,i)=>i>0&&e.at_ns<candidateEvents[i-1].at_ns)){this.fail();return false;}
    if(reset){this.samples=[];this.resetReason='Nueva fuente o evaluación: histórico del navegador reiniciado';this.broken=true;}
    this.events=candidateEvents;
    this.truncated=snapshot.transition_count>this.events.length;
    const t=snapshot.snapshot_at_ns/1e9;
    const last=this.samples.at(-1);
    const observation={t,raw:snapshot.raw_target_count,relevant:snapshot.relevant_target_count,
        status:snapshot.observation_status,sequence:snapshot.observation_sequence,
        breakBefore:this.broken||(!last?false:(t-last.t)>Math.max(2,snapshot.configuration.telemetry_ttl_s))};
    if(last?.t===t)this.samples[this.samples.length-1]={...observation,breakBefore:last.breakBefore||this.broken};
    else this.samples.push(observation);
    this.samples=this.samples.filter(s=>s.t>=t-MAX_WINDOW_S).slice(-MAX_SAMPLES);
    this.current=this.last=snapshot;this.broken=false;
    return true;
  }
  timeline(seconds=60){
    if(!this.last)return {start:0,end:0,samples:[],segments:[],events:[],gaps:[]};
    const end=this.last.snapshot_at_ns/1e9,start=end-seconds;
    const samples=this.samples.filter(s=>s.t>=start&&s.t<=end);
    const segments=[],events=this.events.filter(e=>e.at_ns/1e9>=start&&e.at_ns/1e9<=end);
    for(let i=0;i<this.events.length;i++){
      const e=this.events[i],next=this.events[i+1];
      // Missing event IDs: only the observed event instant is known, never bridge the hole.
      if(next&&next.event_id!==e.event_id+1)continue;
      const a=Math.max(start,e.at_ns/1e9),b=Math.min(end,next?next.at_ns/1e9:end);
      // A truncated/filtered tail cannot prove persistence up to the snapshot.
      if(!next&&e.event_id!==this.last.transition_count)continue;
      if(b>a)segments.push({start:a,end:b,state:e.state,effective:e.effective_occupancy});
    }
    const gaps=[];
    for(let i=1;i<samples.length;i++)if(samples[i].breakBefore)gaps.push([samples[i-1].t,samples[i].t]);
    return {start,end,samples,segments,events,gaps};
  }
}

export function timelinePaths(timeline){
  const paths={};
  const x=t=>Math.max(0,Math.min(1000,1000*(t-timeline.start)/(timeline.end-timeline.start||1)));
  const add=(key,path)=>{paths[key]=(paths[key]??'')+path;};
  for(const s of timeline.samples){
    const color=s.raw===null?'unknown':s.relevant>0?'positive':s.raw>0?'outside':'zero';
    add(`sample-${color}`,`M${x(s.t).toFixed(2)} 14v16`);
    add(`telemetry-${['positive','empty','outside_only','below_threshold'].includes(s.status)?'fresh':s.status==='invalid'?'invalid':'unavailable'}`,`M${x(s.t).toFixed(2)} 122v16`);
  }
  for(const s of timeline.segments){
    add(`state-${s.state}`,`M${x(s.start).toFixed(2)} 58H${x(s.end).toFixed(2)}`);
    add(`effective-${s.effective}`,`M${x(s.start).toFixed(2)} 94H${x(s.end).toFixed(2)}`);
  }
  return paths;
}
