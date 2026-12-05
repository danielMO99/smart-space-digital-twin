import {poll} from './diagnostics.mjs';
import {setText} from './design.mjs';
import {validateEnvironment,EnvironmentSeries,environmentalTimeline,sensorView,provenance,number,QUANTITIES,POLL_MS,MAX_API_AGE_MS} from './environment.mjs';

export function mountEnvironment({root,temporal,fetcher=fetch,interval=POLL_MS}){
  const doc=root.ownerDocument,series=new EnvironmentSeries(),rows=new Map();
  let seconds=300,request=0,expiry=null,stopped=false,capability=false;
  const el=(tag,text,parent=root,cls)=>{const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;parent.append(n);return n;};
  root.replaceChildren();temporal.replaceChildren();
  const head=el('div',undefined,root,'panel-heading');el('h2','Condiciones ambientales',head);
  const api=el('span','Consultando…',head,'monitor-api');api.id='environment-api';api.setAttribute('role','status');
  const source=el('p','PROCEDENCIA NO VERIFICADA',root,'monitor-source');source.id='environment-source';
  const empty=el('p','Consultando sensores configurados…',root,'environment-empty');empty.id='environment-empty';
  const cards=el('div',undefined,root,'environment-cards');
  const acquisition=el('p','',root,'monitor-disclaimer');
  const title=el('div',undefined,temporal,'panel-heading');el('h2','Iluminancia y ocupación',title);
  const controls=el('div',undefined,title,'monitor-window');const label=el('label','Ventana',controls);label.htmlFor='environment-window';
  const select=el('select',undefined,controls);select.id='environment-window';
  for(const [v,t] of [[60,'1 min'],[300,'5 min'],[900,'15 min']]){const o=el('option',t,select);o.value=v;}select.value='300';
  const clock=el('p','Reloj pendiente',temporal,'muted');clock.id='environment-clock';
  const comparison=el('p','Comparación temporal pendiente',temporal,'monitor-disclaimer');comparison.id='environment-comparison';
  const charts=el('div',undefined,temporal);
  const note=el('p','Puntos: mediciones originales del backend, sin suavizado ni muestras HTTP artificiales. Franjas ámbar: caducidad; rosa: otras discontinuidades. Huecos: desconocido, nunca cero. Las filas inferiores son observaciones HTTP de ocupación y evidencia, no todos los informes del radar. No se infiere causalidad.',temporal,'monitor-disclaimer');
  const svgEl=(tag,attrs,parent)=>{const n=doc.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v]of Object.entries(attrs))n.setAttribute(k,String(v));parent.append(n);return n;};
  function createRow(id){
    const card=el('article',undefined,cards,'environment-card');card.dataset.sensor=id;
    const heading=el('h3','',card),sensor=el('p',id,card,'muted'),value=el('strong','—',card,'environment-value');value.dataset.field='value';
    const status=el('p','',card,'environment-status');status.dataset.field='status';
    const age=el('p','',card,'muted'),history=el('p','',card,'muted');
    const validation=el('p','',card,'muted');validation.dataset.field='validation';validation.hidden=true;
    const details=el('details',undefined,card,'monitor-details');el('summary','Diagnóstico ambiental',details);
    const diagnostics=el('dl',undefined,details,'environment-diagnostics'),fields={};
    for(const [key,text]of Object.entries({identity:'Sensor / magnitud / unidad',source:'Procedencia',received:'Recibidas',accepted:'Aceptadas',invalid:'Inválidas',duplicates:'Duplicadas',out_of_order:'Fuera de orden',retained:'Retenidas',sequence_discontinuities:'Discontinuidades de secuencia',observed_hz:'Frecuencia observada',last_message:'Último mensaje',timing:'Intervalo esperado / TTL',unavailable_reason:'Motivo de disponibilidad'})){
      const cell=el('div',undefined,diagnostics);el('dt',text,cell);fields[key]=el('dd','—',cell);
    }
    const simulation=el('details',undefined,card,'monitor-details');simulation.hidden=true;simulation.dataset.simulation='true';el('summary','Simulación ambiental · solo datos sintéticos',simulation);
    const form=el('form',undefined,simulation,'environment-form');
    const inputLabel=el('label','Valor de iluminancia (lx)',form);const input=el('input',undefined,form);input.id=`env-value-${rows.size}`;inputLabel.htmlFor=input.id;input.type='number';input.min='0';input.step='any';input.value='185.4';input.required=true;
    const submit=el('button','Aplicar valor',form);submit.type='submit';
    const message=el('p','Las mediciones pasan por la validación del backend.',simulation,'muted');message.setAttribute('role','status');
    el('p','Los escenarios son finitos: después de sus muestras el sensor caduca. Aplicar valor y Recuperar mantienen una fuente periódica. Pausa y velocidad se controlan en el panel de simulación.',simulation,'muted');
    const buttons=[];
    async function send(action,v){
      if(!capability||series.current?.source!=='synthetic')return;
      for(const b of [submit,...buttons])b.disabled=true;
      try{const response=await fetcher('/api/simulation/environment',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sensor_id:id,action,...(v===undefined?{}:{value:v})}),signal:AbortSignal.timeout(2000)});
        if(!response.ok)throw Error('HTTP');setText(message,'Solicitud aceptada; esperando medición del backend.');
      }catch{setText(message,'No se pudo confirmar la solicitud. Comprueba la API.');}
      finally{for(const b of [submit,...buttons])b.disabled=false;}
    }
    form.addEventListener('submit',e=>{e.preventDefault();if(form.reportValidity())send('value',Number(input.value));});
    const actions=el('div',undefined,simulation,'environment-actions');
    for(const [action,text]of [['darkness','Oscuridad'],['low','Luz baja'],['high','Luz elevada'],['rising','Subida gradual'],['falling','Bajada gradual'],['loss','Perder mediciones'],['recover','Recuperar sensor']]){
      const b=el('button',text,actions);b.type='button';b.dataset.action=action;buttons.push(b);b.addEventListener('click',()=>send(action));
    }
    const graph=el('section',undefined,charts,'environment-graph');el('h3',id,graph);
    const svg=svgEl('svg',{role:'img','aria-label':`Iluminancia en lux y observaciones de ocupación para ${id}`,viewBox:'0 0 600 230'},graph);svg.classList.add('environment-chart');
    const paths={};for(const key of ['stale','gap','points','occupied','vacant','unknown','available','unavailable'])paths[key]=svgEl('path',{'data-series':key,'vector-effect':'non-scaling-stroke'},svg);
    const texts={};for(const key of ['max','zero','start','end','occ','evidence'])texts[key]=svgEl('text',{},svg);
    const coverage=el('p','',graph,'muted');coverage.dataset.coverage=id;
    const row={card,heading,sensor,value,status,age,history,validation,fields,simulation,graph,svg,paths,texts,coverage};rows.set(id,row);return row;
  }
  function draw(){
    const snapshot=series.last;if(!snapshot)return;
    const compatible=series.compatible();
    setText(comparison,compatible?'Reloj común verificado por la API. Ocupación: verde = ocupado, gris = desocupado, ámbar = desconocido. Evidencia: verde = disponible, rosa = no disponible. Solo instantes observados.':'Sin comparación temporal: APIs no verificadas o referencias temporales distintas. Las tarjetas conservan sus estados independientes.');
    setText(clock,`${snapshot.time_basis} · t=${number(snapshot.evaluated_at_ns/1e9,' s')} · reloj del backend; no avanza localmente${series.current?'':' · histórico, API no verificada'}`);
    for(const sensor of snapshot.sensors){
      const r=rows.get(sensor.sensor_id);if(!r)continue;r.graph.hidden=sensor.quantity!=='illuminance';if(r.graph.hidden)continue;
      const t=environmentalTimeline(sensor,snapshot.evaluated_at_ns,seconds),w=Math.max(260,r.svg.getBoundingClientRect().width),left=48,right=w-12;
      const max=Math.max(1,...t.points.map(p=>p.value)),x=ns=>left+(ns-t.start)/(t.end-t.start)*(right-left),y=v=>128-(v/max)*100;
      r.svg.setAttribute('viewBox',`0 0 ${w} 230`);
      const paths=Object.fromEntries(Object.keys(r.paths).map(k=>[k,'']));
      const dot=(px,py)=>`M${px-2},${py}a2,2 0 1,0 4,0a2,2 0 1,0 -4,0 `;
      for(const p of t.points)paths.points+=dot(x(p.at_ns),y(p.value));
      for(const g of t.gaps){const a=x(g.start),b=Math.max(a+1,x(g.end));paths[g.reason==='ttl_expired'?'stale':'gap']+=`M${a},24H${b}V132H${a}Z `;}
      if(compatible)for(const p of series.occupancy){if(p.t<t.start||p.t>t.end)continue;
        paths[{OCCUPIED:'occupied',VACANT:'vacant',UNKNOWN:'unknown'}[p.state]]+=dot(x(p.t),167);
        paths[['positive','empty','outside_only','below_threshold'].includes(p.evidence)?'available':'unavailable']+=dot(x(p.t),192);
      }
      for(const [key,d]of Object.entries(paths))r.paths[key].setAttribute('d',d);
      const labels={max:[0,28,`${number(max)} lx`],zero:[0,132,'0 lx'],start:[left,220,`−${seconds/60} min`],end:[right-68,220,'consulta'],occ:[0,170,'Ocup.'],evidence:[0,195,'Evid.']};
      for(const [key,[a,b,text]]of Object.entries(labels)){r.texts[key].setAttribute('x',a);r.texts[key].setAttribute('y',b);setText(r.texts[key],text);}
      setText(r.coverage,t.first===null?'Histórico vacío: sin cobertura disponible.':`${t.points.length} mediciones en ventana · cobertura disponible desde t=${number(t.first/1e9,' s')} · ${t.partial?'capacidad del backend alcanzada; historial parcial':'historial limitado a esta evaluación'}. Antes de ese instante: desconocido.`);
    }
  }
  function render(){
    const s=series.current,last=series.last;
    temporal.hidden=!last?.sensors.some(sensor=>sensor.quantity==='illuminance');
    setText(api,s?'● API ambiental verificada':'× API ambiental no disponible');api.dataset.state=s?'live':'error';
    setText(source,provenance(s));
    empty.hidden=!!last?.sensors.length;
    setText(empty,s?'Sin sensores ambientales configurados':'No se puede consultar el registro ambiental. Reintento automático.');
    setText(acquisition,s?`Adquisición: ${s.acquisition_connected===true?'conectada':s.acquisition_connected===false?'desconectada':'sin confirmar'}. La conexión MQTT no confirma el sensor físico. Mensajes de sensores desconocidos: ${s.unknown_messages}.`:'Estado ambiental sin verificar; el diagnóstico del radar es independiente.');
    const ids=new Set(last?.sensors.map(r=>r.sensor_id)??[]);
    for(const [id,r]of rows)if(!ids.has(id)){r.card.remove();r.graph.remove();rows.delete(id);}
    for(const sensor of last?.sensors??[]){
      const r=rows.get(sensor.sensor_id)??createRow(sensor.sensor_id),v=sensorView(sensor,!!s);
      setText(r.heading,QUANTITIES[sensor.quantity]??sensor.quantity);setText(r.value,v.value);setText(r.status,v.status);r.status.dataset.state=s?sensor.status:'error';
      setText(r.age,`Última válida: ${v.age} · intervalo ${number(sensor.expected_interval_s,' s')} · TTL ${number(sensor.ttl_s,' s')}`);
      r.history.hidden=!!s&&sensor.status==='fresh';setText(r.history,v.historical);
      r.simulation.hidden=!(capability&&s?.source==='synthetic');
      const d=sensor.diagnostics;
      r.validation.hidden=!d.last_message||d.last_message.result==='accepted';
      setText(r.validation,r.validation.hidden?'':`Último mensaje${s?'':' histórico'}: ${{invalid:'inválido',duplicates:'duplicado',out_of_order:'fuera de orden',retained:'retenido rechazado'}[d.last_message.result]??d.last_message.result}. No renueva la última medición válida.`);
      for(const [k,n]of Object.entries(r.fields)){
        let value=number(d[k]);
        if(k==='identity')value=`${sensor.sensor_id} / ${sensor.quantity} / ${sensor.unit}`;
        if(k==='source')value=provenance(last)+(s?'':' · histórico no vigente');
        if(k==='timing')value=`${number(sensor.expected_interval_s,' s')} / ${number(sensor.ttl_s,' s')}`;
        if(k==='observed_hz')value=number(d[k],' Hz');
        if(k==='last_message')value=d.last_message?`${d.last_message.result}${d.last_message.reason?' · '+d.last_message.reason:''}`:'Sin mensajes';
        if(k==='unavailable_reason')value=s?(d[k]??'Sin motivo de indisponibilidad'):'API no verificada';
        setText(n,value);
      }
    }
    draw();
  }
  const fail=()=>{if(stopped)return;series.fail();render();};
  const stop=poll({url:'/api/environment',fetcher,interval:Math.max(250,interval),timeout:2000,parse:validateEnvironment,onPending:()=>request++,onError:fail,onData:s=>{
    if(!series.accept(s,request)){fail();return;}clearTimeout(expiry);expiry=setTimeout(fail,MAX_API_AGE_MS);render();
  }});
  const onWindow=()=>{seconds=Number(select.value);draw();};select.addEventListener('change',onWindow);
  const observer=new ResizeObserver(draw);observer.observe(charts);
  return {setRuntime(runtime){capability=runtime?.mode==='simulator'&&runtime?.environment_simulation===true;render();},
    observeOccupancy(s){series.observeOccupancy(s);draw();},
    destroy(){stopped=true;stop();clearTimeout(expiry);observer.disconnect();select.removeEventListener('change',onWindow);}};
}
