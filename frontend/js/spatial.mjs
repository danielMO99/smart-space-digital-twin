// Observations only. This module never changes acquired positions or sensor health.
import {presentation} from './runtime.mjs';

export const WINDOWS = [5, 10, 15, 30];
export const MAX_SAMPLES = 600; // Per slot, independent of the WS rate.
export const RETENTION_MS = 30000;
export const GAP_MS = 2000; // Presentation continuity, not a sensor threshold.

export function reportIdentity(frame) {
  const r = frame?.acquisition?.report;
  if (!r || typeof r.boot_id !== 'string' || !r.boot_id ||
      !Number.isSafeInteger(r.seq) || r.seq < 1) return null;
  return {boot:r.boot_id, seq:r.seq,
    rx:Number.isSafeInteger(r.rx_us) && r.rx_us >= 0 ? r.rx_us : null};
}

export class RecentTrails {
  constructor({limit=MAX_SAMPLES}={}) {
    if (!Number.isInteger(limit) || limit < 1 || limit > MAX_SAMPLES) throw Error('Invalid sample limit');
    this.limit = limit;
    this.slots = Array.from({length:3}, () => ({samples:[], previous:null, lastPosition:null}));
    this.segment = 0;
    this.last = null;
    this.source = null;
    this.lastArrival = null;
    this.runtimeKey = null;
    this.phase = null;
    this.paused = false;
    this.reason = 'Esperando muestras observadas';
    this.capped = false;
  }

  interrupt(reason) {
    this.segment = (this.segment + 1) % 1000000000;
    this.slots.forEach(slot => { slot.previous = null; slot.lastPosition = null; });
    this.reason = reason;
  }

  clear(reason='Histórico limpiado manualmente', resetIdentity=false) {
    this.slots.forEach(slot => { slot.samples.length = 0; });
    this.capped = false;
    const positions = this.slots.map(slot=>slot.lastPosition);
    this.interrupt(reason);
    if (!resetIdentity) this.slots.forEach((slot,i)=>{slot.lastPosition=positions[i];});
    // Manual clear must not reinsert a redistributed copy of the last report.
    if (resetIdentity) { this.last = null; this.lastArrival = null; }
  }

  setRuntime(runtime) {
    const key = JSON.stringify([runtime?.mode ?? 'unknown', runtime?.acquisition_mode ?? '',
      runtime?.source_sha256 ?? '', runtime?.capture_name ?? '', runtime?.session_id ?? '']);
    const phase = runtime?.phase;
    const restart = ['waiting','delay'].includes(phase) &&
      ['running','paused','complete','error'].includes(this.phase);
    const changed = this.runtimeKey !== null && this.runtimeKey !== key;
    if (changed || restart) this.clear(restart ? 'Reinicio de replay' : 'Cambio de fuente o sesión', true);
    const paused = phase === 'paused' || runtime?.paused === true;
    if (runtime?.mode === 'replay') this.setPaused(paused);
    else if (changed) this.setPaused(false);
    this.runtimeKey = key;
    this.phase = phase;
    return changed || restart;
  }

  setPaused(paused) {
    if (this.paused !== paused) this.interrupt(paused ? 'Pausa: sin nuevas muestras' : 'Reanudación: nuevo tramo');
    this.paused = paused;
  }

  prune(now) {
    for (const slot of this.slots) {
      const first = slot.samples.findIndex(p => now-p.at <= RETENTION_MS);
      if (first < 0) slot.samples.length = 0;
      else if (first > 0) slot.samples.splice(0, first);
      if (slot.previous && now-slot.previous.at > GAP_MS) slot.previous = null;
    }
  }

  observe(frame, now) {
    this.prune(now);
    const kind = `${frame.source}/${frame.radar_id}/${frame.acquisition ? 'frames' : frame.observation ? 'legacy' : 'simulation'}`;
    if (this.source !== null && this.source !== kind) this.clear('Cambio de fuente del estado', true);
    this.source = kind;
    const view = presentation(frame);
    if (view.count === null && !view.targets.length) {
      this.interrupt('Sin posiciones vigentes: trazo interrumpido');
      return false;
    }
    if (this.paused) return false;
    if (this.lastArrival !== null && (now-this.lastArrival > GAP_MS || now < this.lastArrival))
      this.interrupt('Silencio entre observaciones: nuevo tramo');

    const identity = reportIdentity(frame);
    if (frame.acquisition && !identity) {
      this.interrupt('Informe sin identidad segura: no se añade al histórico');
      return false;
    }
    if (identity && this.last?.identity) {
      const old = this.last.identity;
      if (identity.boot !== old.boot || identity.seq < old.seq ||
          (identity.rx !== null && old.rx !== null && identity.rx < old.rx))
        this.clear('Cambio de boot o reinicio de secuencia/reloj', true);
      else if (identity.seq === old.seq) return false;
      else if (identity.seq !== old.seq+1)
        this.interrupt('Informes intermedios no observados: nuevo tramo');
    } else if (!identity && frame.source === 'simulator') {
      const stamp = Date.parse(frame.timestamp);
      if (this.last?.stamp === stamp) return false;
      if (this.last?.stamp > stamp) this.clear('Reinicio del reloj del simulador', true);
    }
    // Legacy has no atomic report identity. Only changed positions are retained.
    // This is deliberately conservative; unchanged new measurements cannot be identified.
    const legacy = !frame.acquisition && !!frame.observation;
    const received = frame.observation?.counters?.received;
    if (legacy && Number.isSafeInteger(received) && Number.isSafeInteger(this.last?.received) && received < this.last.received)
      this.clear('Reinicio de contadores legacy', true);
    this.last = {identity, stamp:Date.parse(frame.timestamp), received};
    this.lastArrival = now;
    const targets = new Map(view.targets.map(t => [t.slot, t]));
    for (let i=0; i<3; i++) {
      const slot = this.slots[i], target = targets.get(i+1);
      if (!target) { slot.previous = null; slot.lastPosition = null; continue; }
      const previous = slot.previous;
      if (legacy && slot.lastPosition?.x === target.x_m && slot.lastPosition?.y === target.y_m) continue;
      const sample = {x:target.x_m, y:target.y_m, inside:target.inside_room, at:now,
        rx:identity?.rx ?? null, segment:this.segment,
        join:!!previous && previous.segment === this.segment && previous.inside && target.inside_room && now-previous.at <= GAP_MS};
      slot.samples.push(sample);
      if (this.reason === 'Esperando muestras observadas') this.reason = 'Histórico de muestras recibidas';
      slot.previous = sample;
      slot.lastPosition = sample;
      if (slot.samples.length > this.limit) { slot.samples.shift(); this.capped = true; }
    }
    return true;
  }

  snapshot(now, seconds=10) {
    if (!WINDOWS.includes(seconds)) throw Error('Invalid history window');
    this.prune(now);
    return this.slots.map(slot => slot.samples.filter(p => now-p.at <= seconds*1000));
  }
}

// Same rigid-transform convention as process_frame / local_measurement.
// Dot products are derived inspection values, NEVER original local coordinates.
export function references(radar) {
  const angle = radar.rotation_deg * Math.PI / 180;
  return {origin:[radar.position.x_m, radar.position.y_m],
    lateral:[Math.cos(angle), Math.sin(angle)], front:[-Math.sin(angle), Math.cos(angle)]};
}

export function inspectTarget(target, frame, radar) {
  if (!target) return null;
  const {origin, front, lateral} = references(radar);
  const dx = target.x_m-origin[0], dy = target.y_m-origin[1];
  const distance = Math.hypot(dx, dy);
  const offset = dx*lateral[0]+dy*lateral[1];
  const forward = dx*front[0]+dy*front[1];
  const original = frame?.acquisition?.telemetry_status === 'fresh'
    ? frame.acquisition.report?.slots?.find(s => s.slot === target.slot) : null;
  return {distance, lateral:offset, forward,
    angle:distance > 1e-9 ? Math.atan2(offset, forward)*180/Math.PI : null,
    local:original && Number.isFinite(original.x_mm) && Number.isFinite(original.y_mm)
      ? {x:original.x_mm, y:original.y_mm} : null};
}

// Paths contain only received vertices. Exterior samples break paths; no clipping
// intersections, interpolation, artificial edge points or hidden coordinates.
export function trailPaths(samples, now, seconds, projectPoint) {
  const lines=['','',''], dots=['','',''];
  let previous=null;
  for (const p of samples) {
    if (!p.inside) { previous=null; continue; }
    const [x,y]=projectPoint(p.x,p.y);
    const age=Math.min(2,Math.floor(Math.max(0,now-p.at)/(seconds*1000)*3));
    if (previous && p.join && previous.segment === p.segment) {
      const [px,py]=projectPoint(previous.x,previous.y);
      lines[age]+=`M${px} ${py}L${x} ${y}`;
    }
    dots[age]+=`M${x-2.5} ${y}a2.5 2.5 0 1 0 5 0a2.5 2.5 0 1 0 -5 0`;
    previous=p;
  }
  return {lines,dots};
}
