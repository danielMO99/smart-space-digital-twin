import {operational, setText} from './design.mjs';
export const states = {initializing:'Esperando datos',observing:'Periodo de observación',normal:'Funcionamiento normal',frequency_degraded:'Frecuencia degradada',stale:'Telemetría caducada',disconnected:'MQTT desconectado',integrity_problem:'Problemas de integridad',diagnostic_limited:'Diagnóstico limitado',unavailable:'Diagnóstico no disponible'};
const labels = {telemetry_stale:'Telemetría caducada',low_acceptance_frequency:'Frecuencia de aceptación baja',mqtt_disconnected:'MQTT backend-broker desconectado',telemetry_waiting:'Esperando telemetría',recent_integrity_issues:'Incidencias recientes de integridad',diagnostic_window_truncated:'Ventana incompleta',no_mqtt_diagnostic_engine:'Sin motor MQTT (simulación o inicio)'};
export const number = (v,unit='') => typeof v==='number' && Number.isFinite(v) ? `${Number(v.toFixed(3))}${unit}` : 'No disponible';
export function validate(d) {
  if(d?.schema_version!==1 || !d.service || !d.acquisition || d.acquisition.schema_version!==1 || !Object.hasOwn(states,d.acquisition.overall) || !Array.isArray(d.acquisition.history) || !Array.isArray(d.acquisition.reasons)) throw Error('Contrato inválido');
  if(d.acquisition.history.length>8192) throw Error('Histórico excesivo');
  return d;
}
export function model(data) {
  const {service:s,acquisition:a}=validate(data),f=a.frequency||{},t=a.freshness||{};
  return {state:a.overall,title:states[a.overall],reasons:a.reasons.map(x=>labels[x]||x).join(' · ')||'Sin motivos de degradación',
    rows:[['Fuente / modo',`${{live:'Directo',replay:'Reproducción',simulation:'Simulación'}[a.source]||a.source} / ${a.mode}`],['Servicio backend',s.status==='ok'?'Operativo':'Error'],['MQTT backend-broker',a.mqtt==null?'No disponible':a.mqtt.connected?'Conectado':'Desconectado'],['Conectividad del dispositivo','No observable por esta conexión'],['MQTT recibida',number(f.received_hz,' Hz')],['MQTT aceptada',number(f.accepted_hz,' Hz')],['Procesamiento ESP32',number(f.esp_processing_hz,' Hz')],['WebSocket observada / configurada',`${number(f.ws_observed_hz,' Hz')} / ${number(f.ws_configured_hz,' Hz')}`],['Edad del último recibido',number(t.last_received_age_s,' s')],['Edad del último válido',number(t.last_valid_age_s,' s')],['Frescura / TTL',`${({fresh:'Vigente',stale:'Caducada',waiting:'Esperando',disconnected:'Desconectada'})[t.state]||'No disponible'} / ${number(t.ttl_s,' s')}`],['Detecciones actuales',a.current_targets==null?'Desconocidas':number(a.current_targets)],['Ocupación física','Desconocida'],['Ventana histórica',a.memory==null?'No disponible':a.memory.window_complete?'Completa':'Incompleta']],
    clock:a.time_basis==='virtual_backend_monotonic'?'Tiempo virtual del ensayo':a.source==='replay'?'Tiempo real del backend durante replay; ESP32 histórico':'Tiempo monotónico del backend',a,s};
}
export function history(a) {
  const end=a.sampled_monotonic_s;
  if(!Number.isFinite(end)) return {segments:[],points:[],threshold:null};
  const rows=a.history.filter(r=>Number.isFinite(r.monotonic_s)&&r.monotonic_s>=end-60&&r.monotonic_s<=end).slice(-8192);
  const threshold=a.mode==='frames'&&Number.isFinite(a.policy?.minimum_hz)?a.policy.minimum_hz:null;
  const max=Math.max(1,threshold||0,...rows.map(r=>Number.isFinite(r.accepted_hz)?r.accepted_hz:0));
  const segments=[],points=[];let segment=[],previous=null;
  for(const r of rows) {
    const valid=typeof r.accepted_hz==='number'&&Number.isFinite(r.accepted_hz)&&r.accepted_hz>=0;
    if(!valid || (previous!==null&&(r.monotonic_s-previous>2||r.monotonic_s<=previous))) {if(segment.length)segments.push(segment);segment=[];}
    if(valid){const point=[40+(r.monotonic_s-end+60)*8,150-r.accepted_hz/max*120];segment.push(point);points.push(point);}
    previous=r.monotonic_s;
  }
  if(segment.length)segments.push(segment);
  return {segments,points,threshold:threshold===null?null:150-threshold/max*120,max};
}
export function poll({fetcher=fetch,onData,onError,onPending=()=>{},schedule=setTimeout,cancel=clearTimeout,timeout=3000,interval=1000,url='/api/diagnostics',parse=validate}) {
  let stopped=false,timer=null,deadline=null,controller=null;
  async function tick(){
    if(stopped)return;
    controller=new AbortController();onPending();
    deadline=schedule(()=>{controller.abort();if(!stopped)onError();},timeout);
    try {const r=await fetcher(url,{cache:'no-store',signal:controller.signal});if(!r.ok)throw Error('HTTP');const data=parse(await r.json(),r);if(!stopped&&!controller.signal.aborted)onData(data);}
    catch {if(!stopped)onError();}
    finally {cancel(deadline);deadline=null;if(!stopped)timer=schedule(tick,interval);}
  }
  tick();return ()=>{stopped=true;cancel(timer);cancel(deadline);controller?.abort();};
}
// Mount once: HTTP updates values and bounded SVG paths, preserving focus/details.
export function mount(root) {
  const doc=root.ownerDocument;
  const el=(tag,text,parent=root,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;parent.append(n);return n;};
  const summary=root.querySelector('summary');
  const status=el('p','Consultando diagnóstico…',root,'diagnostic-status');status.setAttribute('role','status');
  const content=el('div');content.hidden=true;
  const reasons=el('p','',content,'diagnostic-reasons');
  const primary=el('dl',undefined,content,'diagnostic-grid diagnostic-primary');
  const bindings=[];
  function field(parent,label,get) {const cell=el('div',undefined,parent);el('dt',label,cell);const value=el('dd','No disponible',cell);bindings.push({value,get});}
  const n=(get,unit='')=>m=>number(get(m),unit);
  field(primary,'MQTT aceptada',n(m=>m.a.frequency?.accepted_hz,' Hz'));
  field(primary,'Procesamiento ESP32',n(m=>m.a.frequency?.esp_processing_hz,' Hz'));
  field(primary,'Integridad reciente',m=>({clear:'Sin incidencias',issues:'Con incidencias',unknown:'Desconocida'})[m.a.integrity?.state]||'No disponible');
  field(primary,'Ventana histórica',m=>m.a.memory==null?'No disponible':m.a.memory.window_complete?'Completa':'Incompleta');
  const provenance=el('p','',content,'muted');
  el('h3','Frecuencia de aceptación',content,'chart-heading');
  const clock=el('p','',content,'muted');
  const ns='http://www.w3.org/2000/svg';
  const svg=doc.createElementNS(ns,'svg');svg.classList.add('diagnostic-chart');svg.setAttribute('role','img');svg.setAttribute('aria-label','Frecuencia de aceptación en Hz, últimos 60 segundos. Los intervalos desconocidos interrumpen el trazo.');content.append(svg);
  function node(tag,attrs,text){const item=doc.createElementNS(ns,tag);for(const [k,v]of Object.entries(attrs))item.setAttribute(k,String(v));if(text)item.textContent=text;svg.append(item);return item;}
  const yTicks=Array.from({length:5},()=>({line:node('line',{stroke:'#294057'}),label:node('text',{'text-anchor':'end'})}));
  const xTicks=Array.from({length:5},()=>node('text',{}));
  node('text',{x:8,y:16},'Hz');
  const threshold=node('line',{stroke:'#ffca76','stroke-dasharray':'5 4'});
  const thresholdLabel=node('text',{'text-anchor':'end'});
  const series=node('path',{fill:'none',stroke:'#6ce5cf','stroke-width':2});
  const dots=node('path',{fill:'#6ce5cf'});
  const chartNote=el('p','',content,'muted');
  const technical=el('div',undefined,content,'technical-sections');
  function section(title,note){const details=el('details',undefined,technical);el('summary',title,details);if(note)el('p',note,details,'muted');return el('dl',undefined,details,'diagnostic-grid');}
  const integrity=section('Integridad de los informes','Acumulados de adquisición; no equivalen a incidentes físicos independientes.');
  const names={received:'Recibidos',accepted:'Aceptados',invalid:'Inválidos',retained:'Retenidos rechazados',duplicate:'Duplicados',conflicting_duplicate:'Conflictos',out_of_order:'Fuera de orden',clock_regression:'Regresiones temporales',sequence_gaps:'Saltos de secuencia',missing_sequences:'Secuencias ausentes',boot_changes:'Cambios de sesión',unexpected:'Topics inesperados',retired_boot:'Sesión retirada'};
  for(const [key,label] of Object.entries(names))field(integrity,label,n(m=>m.a.integrity?.counters?.[key]));
  field(integrity,'Mensajes aceptados',n(m=>m.a.accepted_messages));
  field(integrity,'Unidades de incidencia recientes',n(m=>m.a.integrity?.recent_issue_units));
  field(integrity,'Errores del callback backend',n(m=>m.s.callback_errors));
  const accumulated=section('Diagnósticos acumulados del ESP32','Valores comunicados por el dispositivo; en replay son históricos. El máximo de callback no es un contador ni la duración del último callback.');
  const espNames={invalid_reports:'Informes inválidos',offline_reports:'Informes sin conexión',decimated_reports:'Informes decimados',enqueue_failures:'Fallos de encolado',previous_callback_max_us:'Máximo histórico callback (µs)'};
  for(const [key,label] of Object.entries(espNames))field(accumulated,label,n(m=>m.a.esp32?.accumulated?.[key]));
  const increments=section('Incrementos observados','Diferencias conocidas en la sesión. Un acumulado constante no representa fallos nuevos.');
  for(const [key,label] of Object.entries(espNames))if(key!=='previous_callback_max_us')field(increments,label,n(m=>m.a.esp32?.observed_increments?.[key]));
  field(increments,'Regresiones de contadores',n(m=>m.a.esp32?.counter_resets));
  const session=section('Información de sesión');
  field(session,'boot_id',m=>m.a.session?.boot_id??'No disponible');
  field(session,'Última secuencia',n(m=>m.a.session?.last_seq));
  field(session,'Procesamiento rx_us',n(m=>m.a.session?.last_rx_us,' µs'));
  const extra=section('Datos técnicos adicionales','Edad = tiempo desde recepción; no latencia extremo a extremo. Cero detecciones no confirma una habitación vacía.');
  // Keep all former panel rows available, without duplicating them in the main summary.
  for(let i=0;i<14;i++)field(extra,modelRowLabel(i),m=>m.rows[i][1]);
  for(const [key,label] of [['interval_mean_s','Intervalo medio'],['interval_stddev_s','Desviación del intervalo'],['interval_p95_s','Intervalo p95']])field(extra,label,n(m=>m.a.frequency?.[key],' s'));
  field(extra,'Intervalos observados',n(m=>m.a.frequency?.interval_samples));
  const rawDetails=el('details',undefined,extra.parentNode);el('summary','Política, memoria y referencia de origen',rawDetails);const raw=el('pre','',rawDetails);raw.tabIndex=0;
  let latest=null;
  function draw() {
    if(!latest||content.hidden)return;
    const h=history(latest.a),width=Math.max(280,Math.round(svg.getBoundingClientRect().width)||560),left=46,right=width-18,top=32,bottom=176;
    svg.setAttribute('viewBox',`0 0 ${width} 220`);
    const xy=p=>[left+(p[0]-40)/480*(right-left),bottom-(150-p[1])/120*(bottom-top)];
    const attrs=(item,values)=>{for(const [k,v]of Object.entries(values))item.setAttribute(k,String(v));};
    yTicks.forEach((tick,i)=>{const y=bottom-i*(bottom-top)/4;attrs(tick.line,{x1:left,x2:right,y1:y,y2:y});attrs(tick.label,{x:left-8,y:y+4});setText(tick.label,number((h.max||1)*i/4));});
    xTicks.forEach((tick,i)=>{attrs(tick,{x:left+i*(right-left)/4,y:201,'text-anchor':i===0?'start':i===4?'end':'middle'});setText(tick,i===4?'ahora':`−${60-i*15} s`);});
    threshold.style.display=thresholdLabel.style.display=h.threshold===null?'none':'';
    if(h.threshold!==null){const y=xy([40,h.threshold])[1];attrs(threshold,{x1:left,x2:right,y1:y,y2:y});attrs(thresholdLabel,{x:right,y:20});setText(thresholdLabel,`Mínimo: ${number(latest.a.policy?.minimum_hz,' Hz')}`);}
    series.setAttribute('d',h.segments.map(points=>points.map((p,i)=>`${i?'L':'M'}${xy(p).join(' ')}`).join(' ')).join(' '));
    dots.setAttribute('d',h.points.map(p=>{const [x,y]=xy(p);return `M${x-2} ${y}a2 2 0 1 0 4 0a2 2 0 1 0 -4 0`;}).join(' '));
    setText(chartNote,h.points.length?`${h.points.length} muestras disponibles · huecos >2 s o valores desconocidos sin trazo · 0 Hz es un valor válido.`:'Sin muestras conocidas disponibles. No se reconstruyen datos ausentes.');
  }
  const observer=new ResizeObserver(draw);observer.observe(svg);
  function external(id,text,state) {const item=doc.getElementById(id);if(!item)return;setText(item,text);if(state)item.dataset.state=state;}
  function overview(data) {
    const o=operational(data);for(const [id,key]of [['kpi-mqtt','mqtt'],['kpi-age','age'],['kpi-ws','ws'],['mqtt-context','mqttContext'],['age-label','ageLabel'],['age-context','ageContext'],['ws-context','wsContext']])external(id,o[key]);
    if(!data) {
      external('diagnostic-state','× API de diagnóstico no disponible','api-error');external('api-state','× No disponible · reintentando','error');
      for(const id of ['service-state','mqtt-state','freshness-state'])external(id,'◇ Sin confirmar · API no disponible','waiting');
      return;
    }
    const {a,s,title,state}=model(data);
    external('diagnostic-state',`${state==='normal'?'●':state==='disconnected'?'×':'◇'} ${title}`,state);
    external('api-state','● Disponible · respuesta válida','live');
    external('service-state',s.status==='ok'?'● Operativo':'× Error informado',s.status==='ok'?'live':'error');
    external('mqtt-state',a.mqtt==null?'— No aplicable / disponible':a.mqtt.connected?'● Conectado':'× Desconectado',a.mqtt==null?'unavailable':a.mqtt.connected?'live':'disconnected');
    const freshness=a.freshness?.state;
    external('freshness-state',({fresh:'● Vigente',stale:'◇ Caducada',waiting:'◇ Esperando informe',disconnected:'× Desconectada'})[freshness]||'— No aplicable / disponible',freshness||'unavailable');
  }
  function show(data) {
    latest=model(data);content.hidden=false;
    setText(status,'Diagnóstico vigente · última respuesta HTTP válida');setText(summary,`Diagnóstico del sensor · ${latest.title}`);root.dataset.state=latest.state;
    setText(reasons,latest.reasons);for(const {value,get} of bindings)setText(value,get(latest));
    setText(clock,`${latest.clock} · últimos 60 s disponibles`);
    setText(provenance,latest.a.source==='replay'?'Replay: MQTT y WebSocket describen el ensayo actual; ESP32 describe datos históricos.':latest.a.source==='simulation'?'Simulación: métricas físicas y diagnóstico MQTT no disponibles.':'ESP32: frecuencia derivada de informes aceptados; no es una medición UART independiente.');
    setText(raw,JSON.stringify({policy:latest.a.policy??null,memory:latest.a.memory??null,baseline:latest.a.esp32?.baseline??null,source_time_reference:latest.a.source_time_reference??null,time_basis:latest.a.time_basis??null,service:latest.s},null,2));
    overview(data);draw();
  }
  const stop=poll({onData:show,onError:()=>{latest=null;content.hidden=true;setText(summary,'Diagnóstico del sensor · API no disponible');setText(status,'Diagnóstico no vigente: respuesta ausente o inválida. Reintento automático.');root.dataset.state='api-error';overview(null);}});
  return ()=>{stop();observer.disconnect();};
}
function modelRowLabel(i) {
  return ['Fuente / modo','Servicio backend','MQTT backend-broker','Conectividad del dispositivo','MQTT recibida','MQTT aceptada','Procesamiento ESP32','WebSocket observada / configurada','Edad del último recibido','Edad del último válido','Frescura / TTL','Detecciones actuales','Ocupación física','Ventana histórica'][i];
}
