import {RecentTrails, inspectTarget, references, trailPaths, MAX_SAMPLES} from './spatial.mjs';
import {project} from './geometry.mjs';
import {presentation} from './runtime.mjs';
import {setText} from './design.mjs';

export function mountSpatial({svg, config, colors, runtime=null}) {
  const doc=svg.ownerDocument, $=id=>doc.getElementById(id);
  const history=new RecentTrails();
  let seconds=10, current=null, visible=new Set([1,2,3]), source=runtime?.mode;
  const listeners=[];
  const listen=(id,type,fn)=>{const element=$(id);element.addEventListener(type,fn);listeners.push(()=>element.removeEventListener(type,fn));};
  const node=(tag,attrs,parent)=>{
    const e=doc.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [key,value]of Object.entries(attrs))e.setAttribute(key,String(value));
    parent.append(e);return e;
  };
  const layer=node('g',{id:'trails','aria-hidden':'true'},svg);
  svg.insertBefore(layer,svg.querySelector('[data-radar]'));
  const paths=colors.map((color,i)=>{
    const g=node('g',{'data-slot':i+1},layer);
    return {g, lines:[0,1,2].map(age=>node('path',{fill:'none',stroke:color,'stroke-width':2.5,opacity:[.8,.5,.25][age],'stroke-linecap':'round'},g)),
      dots:[0,1,2].map(age=>node('path',{fill:color,opacity:[.95,.6,.3][age]},g))};
  });
  const defs=node('defs',{},svg), clip=node('clipPath',{id:'reference-room'},defs);
  node('rect',{width:config.room.width_m*100,height:config.room.length_m*100},clip);
  const reference=node('g',{id:'spatial-reference','aria-hidden':'true'},svg);
  svg.insertBefore(reference,svg.querySelector('[data-radar]'));
  const basis=references(config.radar), [rx,ry]=project(...basis.origin,config.room);
  const length=Math.hypot(config.room.width_m,config.room.length_m)*2;
  const [fx,fy]=project(basis.origin[0]+basis.front[0]*length,basis.origin[1]+basis.front[1]*length,config.room);
  const axis=node('g',{'clip-path':'url(#reference-room)'},reference);
  node('line',{x1:rx,y1:ry,x2:fx,y2:fy,stroke:'#a4b7ca','stroke-width':1.5,'stroke-dasharray':'7 6'},axis);
  const labelPoint=project(basis.origin[0]+basis.front[0]*.8,basis.origin[1]+basis.front[1]*.8,config.room);
  const label=node('text',{x:labelPoint[0]+10,y:labelPoint[1],'font-size':14},axis);label.textContent='+Y local';
  const origin=node('g',{},reference);
  node('circle',{cx:rx,cy:ry,r:18,fill:'none',stroke:'#a4b7ca','stroke-width':1.5},origin);
  const originLabel=node('text',{x:rx+24,y:ry+26,'font-size':14},origin);originLabel.textContent='Origen local (0, 0)';

  function draw(now=performance.now()) {
    const samples=history.snapshot(now,seconds);
    layer.style.display=$('trail-enabled').checked?'':'none';
    paths.forEach((entry,i)=>{
      entry.g.style.display=visible.has(i+1)?'':'none';
      const d=trailPaths(samples[i],now,seconds,(x,y)=>project(x,y,config.room));
      entry.lines.forEach((path,age)=>{path.setAttribute('d',d.lines[age]);path.style.display=$('trail-points').checked?'none':'';});
      entry.dots.forEach((path,age)=>path.setAttribute('d',d.dots[age]));
    });
    const all=samples.flat(), exterior=all.filter(p=>!p.inside).length;
    const hidden=samples.reduce((sum,rows,i)=>sum+(visible.has(i+1)?0:rows.length),0);
    setText($('trail-summary'),`${all.length} muestras en ${seconds} s de navegador · ${exterior} exteriores · ${hidden} ocultas por filtro${history.capped?' · Límite de capacidad alcanzado':''}`);
    setText($('trail-event'),`Último evento del histórico: ${history.reason}`);
    const recorded=all.map(p=>p.rx).filter(Number.isFinite);
    setText($('trail-clock'),source==='replay'
      ? `Replay: ventana en tiempo de recepción del navegador. ${recorded.length?`Intervalo grabado ESP32 representado: ${((Math.max(...recorded)-Math.min(...recorded))/1e6).toFixed(2)} s (rx_us).`:'Reloj grabado no disponible.'} La velocidad del ensayo no es velocidad física.`
      : `Tiempo monotónico del navegador · máximo ${MAX_SAMPLES} muestras por slot y 30 s en memoria.`);
    axis.style.display=$('show-front-axis').checked?'':'none';
    origin.style.display=$('show-local-origin').checked?'':'none';
    $('global-grid').style.display=$('show-global').checked?'':'none';
    $('inspection-global').hidden=!$('show-global').checked;
    $('inspection-local').hidden=!$('show-local').checked;
    $('inspection-derived').hidden=!$('show-derived').checked;
  }

  const value=(x,unit)=>Number.isFinite(x)?`${x.toFixed(2)} ${unit}`:'—';
  function inspect() {
    const slot=Number($('inspect-slot').value);
    const target=presentation(current).targets.find(t=>t.slot===slot);
    const m=inspectTarget(target,current,config.radar);
    setText($('inspection-state'),target?`Slot ${slot} · ${target.inside_room?'dentro del plano':'fuera de habitación'}${visible.has(slot)?'':' · oculto por filtro'}`:`Slot ${slot} · sin posición vigente`);
    setText($('inspect-global-x'),value(target?.x_m,'m'));
    setText($('inspect-global-y'),value(target?.y_m,'m'));
    setText($('inspect-local-x'),m?.local?`${m.local.x} mm`:'No disponible');
    setText($('inspect-local-y'),m?.local?`${m.local.y} mm`:'No disponible');
    setText($('inspect-distance'),value(m?.distance,'m'));
    setText($('inspect-lateral'),value(m?.lateral,'m'));
    setText($('inspect-angle'),value(m?.angle,'°'));
  }
  for(const id of ['trail-enabled','trail-points','show-front-axis','show-local-origin','show-global','show-local','show-derived'])listen(id,'change',()=>draw());
  listen('trail-window','change',()=>{seconds=Number($('trail-window').value);draw();});
  listen('trail-clear','click',()=>{history.clear();draw();});
  listen('inspect-slot','change',inspect);
  history.setRuntime(runtime);draw();inspect();
  return {
    receive(frame,now=performance.now()){history.observe(frame,now);},
    present(frame,filters){current=frame;visible=filters;draw();inspect();},
    interrupt(reason){history.interrupt(reason);current=null;draw();inspect();},
    setRuntime(data){source=data?.mode;const reset=history.setRuntime(data);draw();return reset;},
    setPaused(paused){history.setPaused(paused);draw();},
    tick(now){draw(now);},
    destroy(){listeners.forEach(stop=>stop());},
  };
}
