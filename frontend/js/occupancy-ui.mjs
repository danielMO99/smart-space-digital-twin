import {poll} from './diagnostics.mjs';
import {setText} from './design.mjs';
import {validateOccupancy,occupancyView,OccupancySeries,timelinePaths,duration,sourceLabel,
  INTERNAL,EFFECTIVE,reasonLabel,POLL_INTERVAL_MS,API_MAX_AGE_MS} from './occupancy.mjs';

// Panel owns its DOM and lifecycle; it never receives or changes positions/filters.
export function mountOccupancy({root,temporal,mapIndicator,fetcher=fetch,onSnapshot=()=>{}}) {
  const doc=root.ownerDocument, series=new OccupancySeries();
  let runtime=null,seconds=60,expired=null,request=0,stopped=false,selection=null,eventKey='';
  root.replaceChildren();temporal.replaceChildren();
  const el=(tag,text,parent=root,cls)=>{
    const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;
    parent.append(n);return n;
  };
  const heading=el('div',undefined,root,'panel-heading');el('h2','Gestión de ocupación',heading);
  const api=el('span','◇ Consultando',heading,'monitor-api');api.id='occupancy-api';
  const source=el('p','FUENTE POR CONFIRMAR',root,'monitor-source');source.id='occupancy-source';
  const decision=el('strong','NO DISPONIBLE',root,'occupancy-decision');decision.id='occupancy-effective';decision.setAttribute('role','status');
  const internal=el('p','Estado actual sin verificar',root,'occupancy-internal');internal.id='occupancy-internal';
  const explanation=el('p','Consultando evidencia…',root,'occupancy-explanation');explanation.id='occupancy-explanation';
  const progressBox=el('div',undefined,root,'occupancy-progress');progressBox.hidden=true;
  const progressLabel=el('label','Confirmación',progressBox);progressLabel.htmlFor='occupancy-progress';
  const progressText=el('span','',progressBox);progressText.id='occupancy-remaining';
  const progress=el('progress',undefined,progressBox);progress.id='occupancy-progress';progress.max=100;
  const bindings={};
  const metrics=el('dl',undefined,root,'monitor-metrics');
  for(const [key,label]of Object.entries({raw:'Objetivos del informe',relevant:'Relevantes · interiores',
    evidence:'Disponibilidad de evidencia',last:'Desde última detección positiva',state:'Duración del estado',occupied:'Duración ocupación estimada'})){
    const cell=el('div',undefined,metrics);el('dt',label,cell);bindings[key]=el('dd','Desconocido',cell);bindings[key].id=`occupancy-${key}`;
  }
  const configDetails=el('details',undefined,root,'monitor-details');
  el('summary','Configuración efectiva · solo lectura',configDetails);
  const config=el('p','No disponible',configDetails);config.id='occupancy-config';
  el('p','0,5 s y 30 s son valores iniciales de desarrollo, pendientes de optimización física.',configDetails,'muted');
  el('p','Supervisión de una estimación; no es una orden de encendido ni una medida de seguridad.',root,'monitor-disclaimer');
  const replayNotice=el('p','En replay, la ocupación sigue el tiempo de captura; el plano y el diagnóstico conservan el tiempo de recepción. Sus estados pueden diferir al acelerar la reproducción.',root,'monitor-disclaimer');
  replayNotice.hidden=true;

  const timeHeading=el('div',undefined,temporal,'panel-heading');el('h2','Inspección temporal',timeHeading);
  const controls=el('div',undefined,timeHeading,'monitor-window');
  const windowLabel=el('label','Ventana',controls);windowLabel.htmlFor='occupancy-window';
  const windowSelect=el('select',undefined,controls);windowSelect.id='occupancy-window';
  for(const [value,label]of [[60,'60 s'],[300,'5 min'],[900,'15 min']]){const n=el('option',label,windowSelect);n.value=value;}
  const clock=el('p','Reloj pendiente',temporal,'muted');clock.id='occupancy-clock';
  const chart=el('div',undefined,temporal,'occupancy-chart');
  const labels=el('div',undefined,chart,'occupancy-lanes');
  for(const text of ['Detección¹','Estado²','Ocupación²','Telemetría¹'])el('span',text,labels);
  const svg=doc.createElementNS('http://www.w3.org/2000/svg','svg');chart.append(svg);
  svg.id='occupancy-timeline';svg.setAttribute('viewBox','0 0 1000 152');svg.setAttribute('preserveAspectRatio','none');
  svg.setAttribute('role','img');svg.setAttribute('aria-label','Línea temporal de muestras de detección y eventos de ocupación. Los espacios vacíos no son ausencia.');
  const paths={};
  const addPath=(key)=>{const p=doc.createElementNS(svg.namespaceURI,'path');p.dataset.series=key;p.setAttribute('vector-effect','non-scaling-stroke');svg.append(p);paths[key]=p;};
  for(const key of ['sample-positive','sample-zero','sample-outside','sample-unknown',
    ...Object.keys(INTERNAL).map(s=>'state-'+s),...Object.keys(EFFECTIVE).map(s=>'effective-'+s),
    'telemetry-fresh','telemetry-invalid','telemetry-unavailable'])addPath(key);
  const axis=el('div',undefined,temporal,'occupancy-axis'),axisStart=el('span','−60 s',axis),axisEnd=el('span','Último instante consultado',axis);
  const legend=el('div',undefined,temporal,'occupancy-legend');
  for(const [text,cls]of [['● Positiva / ocupado','occ-positive'],['● Sin objetivos / desocupado','occ-zero'],
    ['● Confirmando presencia','occ-presence'],['● Confirmando ausencia / exteriores','occ-absence'],['◇ Desconocido','occ-unknown']])el('span',text,legend,cls);
  const coverage=el('p','Sin histórico disponible',temporal,'muted');coverage.id='occupancy-coverage';
  el('p','¹ Muestras HTTP del navegador, aproximadamente 2 Hz; no son todos los informes del radar. ² Estados delimitados por eventos del backend. Los huecos son información no observada, nunca desocupación.',temporal,'monitor-disclaimer');
  const inspect=el('details',undefined,temporal,'monitor-details');el('summary','Inspeccionar muestras consultadas',inspect);
  const sliderLabel=el('label','Muestra HTTP',inspect);sliderLabel.htmlFor='occupancy-sample';
  const slider=el('input',undefined,inspect);slider.id='occupancy-sample';slider.type='range';slider.min=0;slider.max=0;slider.value=0;slider.disabled=true;
  const sampleText=el('p','Sin muestras',inspect,'muted');sampleText.id='occupancy-sample-detail';
  const history=el('details',undefined,temporal,'monitor-details occupancy-history');history.open=true;
  const historySummary=el('summary','Transiciones del motor',history);historySummary.id='occupancy-history-summary';
  const historyNote=el('p','Sin transiciones',history,'muted');historyNote.id='occupancy-history-note';
  const list=el('ol',undefined,history);list.id='occupancy-events';list.setAttribute('aria-label','Últimas transiciones; más recientes primero');
  list.tabIndex=0;

  function renderSample(samples){
    slider.disabled=!samples.length;slider.max=Math.max(0,samples.length-1);
    let index=selection===null?samples.length-1:samples.findIndex(s=>s.t>=selection);
    if(index<0)index=samples.length-1;
    if(index<0){setText(sampleText,'Sin muestras en esta ventana');return;}
    slider.value=String(index);
    const s=samples[index];
    setText(sampleText,`t=${s.t.toFixed(1)} s · objetivos ${s.raw??'desconocidos'} · interiores ${s.relevant??'desconocidos'} · ${s.status} · informe ${s.sequence??'no disponible'}`);
    slider.setAttribute('aria-valuetext',sampleText.textContent);
  }
  function renderTimeline(){
    const t=series.timeline(seconds),data=timelinePaths(t);
    for(const [key,path]of Object.entries(paths)){const d=data[key]??'';if(path.getAttribute('d')!==d)path.setAttribute('d',d);}
    setText(axisStart,`−${seconds<60?seconds+' s':seconds/60+' min'}`);
    setText(axisEnd,series.last?`t=${t.end.toFixed(1)} s`:'Sin instante disponible');
    const base=series.last?.time_basis;
    setText(clock,base?`${base==='backend_monotonic'?'Reloj monotónico del backend':base==='mqtt_receive'?'Reloj virtual · recepción de captura':'Reloj virtual · intervalos ESP derivados'} · sin interpolación local`:'Reloj pendiente');
    setText(coverage,`${t.samples.length} muestras en ventana · ${t.events.length} eventos del motor · ${t.gaps.length} huecos entre muestras. ${series.resetReason}.${series.current?'':' La consulta actual no está verificada; se conserva solo el histórico identificado.'}`);
    renderSample(t.samples);
    const shown=series.events.slice(-8).reverse();
    const key=JSON.stringify(shown);
    if(key!==eventKey){
      eventKey=key;list.replaceChildren();
      for(const event of shown){
        const row=el('li',undefined,list);
        const first=el('div',undefined,row,'occupancy-event-title');
        el('strong',`${INTERNAL[event.previous_state]} → ${INTERNAL[event.state]}`,first);
        const time=el('span',`t=${(event.at_ns/1e9).toFixed(1)} s`,first);time.title=event.timestamp??'UTC no disponible; instante en el reloj indicado';
        el('p',`${reasonLabel(event.reason)} · ${event.source??'fuente desconocida'} · interiores: ${event.relevant_target_count??'desconocidos'}`,row);
        el('small',`#${event.event_id} · ${event.previous_state} → ${event.state} · ${event.reason}`,row);
      }
    }
    setText(historySummary,`Transiciones del motor · ${shown.length} recientes`);
    const capacity=series.last?.configuration.history_capacity;
    const atCapacity=series.last&&series.last.history.length>=capacity;
    setText(historyNote,series.events.length?
      `${series.truncated?'Historial parcial: hay eventos anteriores fuera del tramo disponible. ':''}${atCapacity?`Límite del motor alcanzado (${capacity} eventos). `:''}Orden: más recientes primero. Hasta 8 visibles; ${series.events.length} eventos disponibles para la línea temporal.`:
      'Sin transiciones disponibles de esta sesión. No se reconstruyen eventos anteriores.');
  }
  function render(){
    const s=series.current,v=occupancyView(s);
    root.dataset.tone=v.tone;mapIndicator.dataset.tone=v.tone;
    setText(api,s?'● API verificada':'× API no disponible');api.dataset.state=s?'live':'error';
    setText(decision,`${s?.effective_occupancy==='OCCUPIED'?'●':s?.effective_occupancy==='VACANT'?'○':'◇'} ${v.label}`);
    setText(source,sourceLabel(s,runtime));
    replayNotice.hidden=s?.source!=='replay';
    setText(internal,s?`${v.internal} · ${s.state}`:v.internal);
    setText(explanation,v.explanation);
    setText(mapIndicator,`◇ Ocupación estimada · ${v.label}${s&&['OCCUPANCY_PENDING','VACANCY_PENDING'].includes(s.state)?' · '+v.internal:''}`);
    for(const key of ['raw','relevant','evidence'])setText(bindings[key],v[key]);
    setText(bindings.last,s?duration(s.time_since_last_positive_s):'Desconocido');
    setText(bindings.state,s?duration(s.state_duration_s):'Desconocido');
    setText(bindings.occupied,s?duration(s.occupied_duration_s,'No aplicable'):'Desconocido');
    progressBox.hidden=!v.progress;
    if(v.progress){
      setText(progressLabel,v.progress.kind==='presence'?'Confirmación de presencia':'Confirmación de ausencia');
      setText(progressText,`${duration(v.progress.remaining)} restantes`);progress.value=v.progress.percent;
      progress.setAttribute('aria-valuetext',`${duration(v.progress.remaining)} restantes de ${duration(v.progress.total)}; solo el backend confirma`);
    }else{setText(progressText,'No aplicable');progress.value=0;progress.removeAttribute('aria-valuetext');}
    setText(config,s?`Presencia ${duration(s.configuration.presence_confirmation_s)} · ausencia ${duration(s.configuration.absence_confirmation_s)} · TTL ${duration(s.configuration.telemetry_ttl_s)} · mínimo ${s.configuration.minimum_relevant_targets} objetivo(s) interior(es).`:'Configuración actual no verificada');
    renderTimeline();
  }
  const onWindow=()=>{seconds=Number(windowSelect.value);selection=null;renderTimeline();};
  const onSample=()=>{const samples=series.timeline(seconds).samples;selection=samples[Number(slider.value)]?.t??null;renderSample(samples);};
  windowSelect.addEventListener('change',onWindow);slider.addEventListener('input',onSample);
  const fail=()=>{if(stopped)return;series.fail();onSnapshot(null);render();};
  const stopPoll=poll({url:'/api/occupancy',fetcher,interval:POLL_INTERVAL_MS,timeout:2000,
    parse:validateOccupancy,onPending:()=>request++,onError:fail,onData:s=>{
      if(!series.accept(s,request)){fail();return;}
      clearTimeout(expired);expired=setTimeout(fail,API_MAX_AGE_MS);onSnapshot(s);render();
    }});
  return {setRuntime(value){runtime=value;if(series.current)setText(source,sourceLabel(series.current,runtime));},
    destroy(){stopped=true;stopPoll();clearTimeout(expired);windowSelect.removeEventListener('change',onWindow);slider.removeEventListener('input',onSample);}};
}
