// -------------------------------------
// Control de simulación desde el frontend
// -------------------------------------

const pauseBtn = document.getElementById("pause-btn");
const resumeBtn = document.getElementById("resume-btn");
const simulationStatus = document.getElementById("simulation-status");

function updateSimulationControls(paused) {
  spatial?.setPaused(paused);
  simulationStatus.textContent = paused
    ? "Simulación pausada"
    : "Simulación en ejecución";

  pauseBtn.disabled = paused;
  resumeBtn.disabled = !paused;
}

let controlBusy = false;

async function loadSimulationStatus() {
  if (runtimeMode !== 'simulator' || controlBusy) return;
  controlBusy = true;
  pauseBtn.disabled = resumeBtn.disabled = true;
  targetCountSelect.disabled = true;
  try {
    const response = await fetch("/api/simulation", {cache: "no-store", signal: AbortSignal.timeout(10000)});

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const state = await response.json();
    updateSimulationControls(state.paused);
    targetCountSelect.value = String(state.target_count);
    confirmSpeed(state.speed_factor);
    speedControlStatus.textContent = "Velocidad confirmada";

  } catch (error) {
    simulationStatus.textContent =
      `No se pudo consultar el estado: ${error.message}`;
    pauseBtn.disabled = resumeBtn.disabled = false;
    speedControlStatus.textContent = `No se pudo consultar la velocidad: ${error.message}. Selecciona un valor para reintentar.`;
    speedControlStatus.dataset.state = "error";
  } finally {
    controlBusy = false;
    targetCountSelect.disabled = false;
    speedSlider.disabled = false;
  }
}

async function controlSimulation(action) {
  if (controlBusy || runtimeMode !== 'simulator') return;
  controlBusy = true;
  pauseBtn.disabled = true;
  resumeBtn.disabled = true;
  simulationStatus.textContent = "Enviando orden...";

  try {
    const response = await fetch(
      `/api/simulation/${action}`,
      {
        method: "POST", signal: AbortSignal.timeout(10000)
      }
    );

    if (!response.ok) {
      throw new Error(`Error HTTP ${response.status}`);
    }

    const result = await response.json();

    updateSimulationControls(result.paused);

  } catch (error) {
    simulationStatus.textContent =
      `Error al controlar la simulación: ${error.message}`;

    pauseBtn.disabled = false;
    resumeBtn.disabled = false;
  } finally {
    controlBusy = false;
  }
}

pauseBtn.addEventListener("click", () => {
  controlSimulation("pause");
});

resumeBtn.addEventListener("click", () => {
  controlSimulation("resume");
});
import {runtimeView, presentation} from './runtime.mjs';
import {poll} from './diagnostics.mjs';
import { project, socketUrl, validFrame } from './geometry.mjs';
const $ = id => document.getElementById(id);
import {mountSpatial} from './spatial-ui.mjs';
import {slotView, setText} from './design.mjs';
import {mountOccupancy} from './occupancy-ui.mjs';
import {mountEnvironment} from './environment-ui.mjs';
const environmentPanel=mountEnvironment({root:$('environment-panel'),temporal:$('environment-temporal')});
window.addEventListener('pagehide',()=>environmentPanel.destroy(),{once:true});
const occupancyPanel=mountOccupancy({root:$('occupancy-panel'),temporal:$('occupancy-temporal'),mapIndicator:$('map-occupancy'),onSnapshot:s=>environmentPanel.observeOccupancy(s)});
window.addEventListener('pagehide',()=>occupancyPanel.destroy(),{once:true});
const colors = [1,2,3].map(i=>getComputedStyle(document.documentElement).getPropertyValue(`--slot${i}`).trim());
const svg = $('floor');
const slots = [];
let config, socket, retry, stopped = false, delay = 1000, lastArrival = 0;
let runtimeMode = 'unknown', currentFrame = null, roomRetry;
let streamCurrent = false, spatial = null, currentRuntime = null;
function status(text, state) { const label=`${state==='live'?'●':state==='error'?'×':'◇'} ${text}`; setText($('connection'),label); setText($('header-connection'),label); $('connection').dataset.state = $('header-connection').dataset.state = state; }
function node(tag, attrs, parent = svg, text) {
  const element = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [key, value] of Object.entries(attrs)) element.setAttribute(key, value);
  if (text !== undefined) element.textContent = text;
  parent.append(element); return element;
}
function setup() {
  const { room, radar } = config;
  const w = room.width_m * 100, h = room.length_m * 100;
  svg.setAttribute('viewBox', `-55 -35 ${w + 90} ${h + 95}`);
  $('room-name').textContent = room.name;
  $('dimensions').textContent = `${room.width_m} × ${room.length_m} m`;
  $('radar-info').textContent = `Radar ${radar.model} · (${radar.position.x_m}, ${radar.position.y_m}) m`;
  node('rect', {width:w, height:h, fill:'#0b1625', stroke:'#68819a', 'stroke-width':2});
  const grid = node('g', {id:'global-grid'});
  for (let x = 0; x <= room.width_m; x++) {
    node('line', {x1:x*100, x2:x*100, y1:0, y2:h, stroke:'#263b51'}, grid);
    node('text', {x:x*100, y:h+25, 'text-anchor':'middle', 'font-size':18}, grid, x);
  }
  for (let y = 0; y <= room.length_m; y++) {
    const sy = project(0,y,room)[1];
    node('line', {x1:0, x2:w, y1:sy, y2:sy, stroke:'#263b51'}, grid);
    node('text', {x:-14, y:sy+4, 'text-anchor':'end', 'font-size':18}, grid, y);
  }
  node('text', {x:w/2,y:h+48,'text-anchor':'middle','font-size':18}, grid, 'X (m) →');
  node('text', {x:-35,y:-15,'font-size':18}, grid, 'Y (m) ↑');
  const [rx, ry] = project(radar.position.x_m, radar.position.y_m, room);
  node('path', {'data-radar':'true',d:`M ${rx} ${ry-9} l 9 9 -9 9 -9 -9 Z`, fill:'#d4e3f4'});
  node('text', {x:rx+15,y:ry+4,'font-size':18},svg,'Radar');
  const markers = node('g', {id:'markers'});
  for (let i = 1; i <= 3; i++) {
    const marker = node('g', {display:'none'}, markers);
    node('circle', {r:14, fill:colors[i-1], stroke:'#0b1220','stroke-width':2}, marker);
    const label = node('text', {'text-anchor':'middle', y:4,'font-size':18,'font-weight':700}, marker, i);
    label.style.fill = '#0b1220';
    const card = document.createElement('article'); card.className = `target t${i} absent`;
    card.innerHTML = `<div class="target-heading"><h3>Slot ${i}</h3><span class="slot-status">◇ Posición desconocida</span></div><div class="metrics"><span>X <b>—</b></span><span>Y <b>—</b></span><span>vᵣ <b>—</b></span><span>Resolución <b>—</b></span></div><p class="muted">Sin posición válida actual</p>`;
    $('targets').append(card);
    slots.push({marker, card, values:card.querySelectorAll('b'), note:card.querySelector('p'), detection:card.querySelector('.slot-status')});
  }
  spatial = mountSpatial({svg,config,colors,runtime:currentRuntime});
}

// Slots que queremos visualizar
const visibleTargets = new Set([1, 2, 3]);

document.querySelectorAll(".target-visibility")
  .forEach(checkbox => {
    checkbox.addEventListener("change", () => {
      const slot = Number(checkbox.value);

      if (checkbox.checked) {
        visibleTargets.add(slot);
      } else {
        visibleTargets.delete(slot);
      }
      render(currentFrame);
    });
  });
  
function render(frame) {
  spatial?.present(frame,visibleTargets);
  const view = presentation(frame, visibleTargets);
  const targets = new Map(view.targets.map(target => [target.slot, target]));
  setText($('telemetry'),view.telemetry);
  setText($('count-context'),frame?.source==='simulator'?'Datos sintéticos · no ocupación física':runtimeMode==='replay'?'Slots de la reproducción':view.count===null?'Sin posiciones válidas actuales':'Slots del estado vigente · no personas');
  $('visibility-summary').textContent = `${view.onMap} en plano · ${view.outside} fuera de habitación · ${view.hidden} ocultos por filtro`;

  slots.forEach(({marker, card, values, note, detection}, index) => {
    const t = targets.get(index+1);
    card.classList.toggle('absent', !t);
    const visible = visibleTargets.has(index + 1);
    card.classList.toggle('filtered',!visible);
    card.dataset.outside = String(!!t && !t.inside_room);
    const detail=slotView(t,view.absent,visible);
    values.forEach((v,i)=>setText(v,detail.values[i]));
    setText(note,detail.note); setText(detection,detail.status);
    const isVisible =
    t?.inside_room && visibleTargets.has(index + 1);

  marker.setAttribute(
    "display",
    isVisible ? "inline" : "none"
  );
    if (t) {
      const [x,y] = project(t.x_m,t.y_m,config.room);
      marker.setAttribute('transform', `translate(${x} ${y})`);
    }
  });
  $('count').textContent = `${view.count ?? '—'} / 3`;
  if (frame) {
    $('timestamp').textContent = frame.timestamp;
    $('timestamp').dateTime = frame.timestamp;
  }
}
function clearPositions(message) {
  spatial?.interrupt(message);
  currentFrame = null; streamCurrent = false; render(null);
  $('notice').textContent = message;

}
function connect() {
  if (stopped) return;
  status('WebSocket · conectando…', 'waiting'); lastArrival = 0;
  socket = new WebSocket(socketUrl(window.location));
  socket.onopen = () => status('WebSocket conectado · esperando estados', 'waiting');
  socket.onmessage = event => {
    try {
      const frame = JSON.parse(event.data);
      if (!validFrame(frame) || frame.radar_id !== config.radar.id) throw new Error('Trama inválida');
      spatial?.receive(frame);
      currentFrame = frame; streamCurrent = true;
      render(frame); lastArrival = performance.now(); delay = 1000;
      $('notice').textContent = 'Los números son slots del radar, no identidades persistentes.';
      status('WebSocket conectado · recibiendo estados', 'live');
    } catch { spatial?.interrupt('Mensaje inválido: discontinuidad'); $('notice').textContent = 'Mensaje inválido descartado.'; }
  };
  socket.onerror = () => socket.close();
  socket.onclose = () => {
    clearPositions('WebSocket interrumpido: posiciones retiradas; estado del sensor no deducible.');
    status('WebSocket desconectado · reintentando', 'error');
    if (!stopped) { retry = setTimeout(connect, delay); delay = Math.min(delay*2, 10000); }
  };
}
const watchdog = setInterval(() => {
  spatial?.tick(performance.now());
  // Browser transport timeout only; backend owns sensor freshness/health.
  if (streamCurrent && performance.now()-lastArrival > 2000) {
    clearPositions('Sin estados WebSocket recientes; no confirma ausencia de objetivos.');
    status('WebSocket · sin estados recientes', 'stale');
  }
}, 500);
window.addEventListener('pagehide', () => { stopped=true; clearTimeout(retry); clearTimeout(roomRetry); clearInterval(watchdog); spatial?.destroy(); socket?.close(); });
window.addEventListener('pageshow', event => { if (event.persisted) window.location.reload(); });
async function start() {
  try {
    const response = await fetch('/api/room', {signal:AbortSignal.timeout(10000)});
    if (!response.ok) throw new Error('Configuración no disponible');
    const loaded = await response.json();
    if (stopped) return;
    config = loaded; setup(); connect();
  } catch { status('Error al cargar la habitación', 'error'); $('notice').textContent = 'Se reintentará cargar la habitación.'; if (!stopped) roomRetry=setTimeout(start, 2000); }
}

// --------------------------------------
// Control del número de objetivos
// --------------------------------------

const targetCountSelect =
  document.getElementById("target-count");

const targetControlStatus =
  document.getElementById("target-control-status");

let targetBusy = false;
async function setTargetCount(count) {
  if (targetBusy || runtimeMode !== 'simulator') return;
  targetBusy = true;
  targetCountSelect.disabled = true;
  targetControlStatus.textContent = "Actualizando objetivos...";

  try {
    const response = await fetch("/api/simulation/targets", {
      method: "POST",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({
        count: count
      }), signal: AbortSignal.timeout(10000)
    });

    if (!response.ok) {
      throw new Error(`Error HTTP ${response.status}`);
    }

    const result = await response.json();

    targetCountSelect.value = String(result.target_count);

    targetControlStatus.textContent =
      `${result.target_count} objetivos configurados`;

  } catch (error) {
    targetControlStatus.textContent =
      `Error: ${error.message}`;

    // Recuperar el valor real del backend
    try { await loadTargetCount(); }
    catch { targetControlStatus.textContent += " No se pudo recuperar el número actual."; }

  } finally {
    targetBusy = false;
    targetCountSelect.disabled = false;
  }
}

async function loadTargetCount() {
  const response = await fetch("/api/simulation", {cache: "no-store", signal: AbortSignal.timeout(10000)});

  if (!response.ok) {
    throw new Error(`Error HTTP ${response.status}`);
  }

  const state = await response.json();

  targetCountSelect.value = String(state.target_count);
}

targetCountSelect.addEventListener("change", () => {
  const count = Number(targetCountSelect.value);
  setTargetCount(count);
});

// Mostrar la selección al arrastrar; enviar solo al confirmar el cambio.
const speedSlider = document.getElementById("simulation-speed");
const speedValue = document.getElementById("simulation-speed-value");
const speedControlStatus = document.getElementById("speed-control-status");
let speedBusy = false;
let confirmedSpeed = null;

function confirmSpeed(value) {
  if (typeof value !== "number" || !Number.isFinite(value) || value <= 0 || value > 3) {
    throw new Error("Velocidad recibida no válida");
  }
  confirmedSpeed = value;
  speedSlider.value = String(value);
  // El backend también admite factores intermedios: mostrar el valor real.
  speedValue.textContent = `${value}×`;
}

speedSlider.addEventListener("input", () => {
  if (speedBusy) return;
  speedValue.textContent = `${Number(speedSlider.value)}×`;
  speedControlStatus.textContent = "Pendiente de aplicar";
  speedControlStatus.dataset.state = "pending";
});

async function setSimulationSpeed() {
  if (speedBusy || speedSlider.disabled || runtimeMode !== 'simulator') return;
  const value = Number(speedSlider.value);
  if (!Number.isFinite(value) || value < 0.5 || value > 3 || !Number.isInteger(value * 2)) return;
  speedBusy = true;
  speedSlider.disabled = true;
  speedControlStatus.textContent = "Actualizando velocidad…";
  speedControlStatus.dataset.state = "pending";
  try {
    const response = await fetch("/api/simulation/speed", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({speed_factor: value}),
      signal: AbortSignal.timeout(10000)
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const result = await response.json();
    confirmSpeed(result.speed_factor);
    speedControlStatus.textContent = "Velocidad confirmada";
    speedControlStatus.dataset.state = "success";
  } catch (error) {
    // Una respuesta perdida puede ocultar un cambio aplicado: consultar de nuevo.
    let recovered = false;
    try {
      const response = await fetch("/api/simulation", {
        cache: "no-store", signal: AbortSignal.timeout(10000)
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      confirmSpeed((await response.json()).speed_factor);
      recovered = true;
    } catch {
      if (confirmedSpeed !== null) speedSlider.value = String(confirmedSpeed);
      speedValue.textContent = confirmedSpeed === null ? "—" : `${confirmedSpeed}× (última confirmada)`;
    }
    speedControlStatus.textContent = `Error al actualizar la velocidad: ${error.message}. ${recovered ? "Valor actual recuperado." : "Estado actual sin confirmar."} Puedes reintentar.`;
    speedControlStatus.dataset.state = "error";
  } finally {
    speedBusy = false;
    speedSlider.disabled = false;
  }
}

speedSlider.addEventListener("change", setSimulationSpeed);

// Independent serial polling: unavailable runtime never implies simulation.
function showRuntime(runtime) {
  currentRuntime = runtime;
  occupancyPanel.setRuntime(runtime);
  environmentPanel.setRuntime(runtime);
  if (spatial?.setRuntime(runtime)) clearPositions('Cambio de fuente/sesión: esperando un estado nuevo.');
  const view = runtimeView(runtime), previousMode = runtimeMode;
  runtimeMode = view.mode;
  setText($('source'),view.label);
  setText($('acquisition-mode'),`Adquisición · ${view.mode==='simulator'?'generación sintética':['frames','legacy'].includes(runtime?.acquisition_mode)?runtime.acquisition_mode:'desconocida'}`);
  setText($('source-context'),view.mode==='simulator'?'DATOS SINTÉTICOS · SIN RADAR FÍSICO':view.mode==='replay'?'REPRODUCCIÓN · NO ES DIRECTO':view.mode==='ld2450'?'Adquisición actual · conectividad física no inferida':'Procedencia pendiente de confirmar');
  $('simulation-controls').hidden = !view.simulation;
  $('replay-banner').hidden = !view.replay;
  if (view.replay) {
    $('replay-description').textContent = `${view.label} · ${runtime.capture_name} · ${runtime.speed}× · Estado: ${runtime.phase} · MQTT recibidos: ${runtime.consumer_received} · Errores del consumidor: ${runtime.consumer_errors}`;
    $('replay-start').disabled = runtime.phase !== 'waiting';
  }
  if (view.simulation && previousMode !== 'simulator') loadSimulationStatus();
}
const stopRuntime = poll({url:'/api/runtime',parse:data=>{
  if (!data || typeof data.mode !== 'string') throw Error('Runtime inválido');
  return data;
}, onData:showRuntime, onError:()=>showRuntime(null)});
window.addEventListener('pagehide', stopRuntime, {once:true});
$('replay-start').addEventListener('click', async () => {
  if (runtimeMode !== 'replay') return;
  $('replay-start').disabled = true;
  try {
    const response = await fetch('/api/replay/start', {method:'POST',signal:AbortSignal.timeout(3000)});
    if (!response.ok) throw new Error('No se pudo iniciar');
  } catch { $('replay-description').textContent = 'No se pudo iniciar la reproducción. Se consultará su estado.'; }
});
start();

import { mount } from './diagnostics.mjs';
const stopDiagnostics = mount(document.getElementById('diagnostics'));
window.addEventListener('pagehide', stopDiagnostics, {once:true});
