// Presentation only: source comes from runtime, freshness from backend states.
export function runtimeView(runtime) {
  const mode = runtime?.mode;
  const acquisition = ['frames', 'legacy'].includes(runtime?.acquisition_mode) ? runtime.acquisition_mode : 'pendiente';
  if (mode === 'simulator') return {mode, label:'SIMULADOR', simulation:true, replay:false};
  if (mode === 'ld2450') return {mode, label:`DIRECTO LD2450 / ${acquisition.toUpperCase()}`, simulation:false, replay:false};
  if (mode === 'replay') {
    const kind = {synthetic:'DATOS SINTÉTICOS',physical_capture:'CAPTURA REAL'}[runtime.evidence_kind] || 'PROCEDENCIA DESCONOCIDA';
    return {mode, label:`REPLAY / ${kind} / ${acquisition.toUpperCase()}`, simulation:false, replay:true};
  }
  return {mode:'unknown', label:'DESCONOCIDA / PENDIENTE', simulation:false, replay:false};
}
export function presentation(frame, visible = new Set([1,2,3])) {
  const acquisition = frame?.acquisition, observation = frame?.observation;
  const current = !!frame && (acquisition ? acquisition.telemetry_status === 'fresh'
    : observation ? observation.connected === true : frame.source === 'simulator');
  const targets = current ? frame.targets : [];
  const measuredZero = current && (acquisition || frame.source === 'simulator');
  const count = targets.length ? targets.length : measuredZero ? 0 : null;
  const onMap = targets.filter(t => t.inside_room && visible.has(t.slot)).length;
  const outside = targets.filter(t => !t.inside_room).length;
  const hidden = targets.filter(t => t.inside_room && !visible.has(t.slot)).length;
  return {targets, count, onMap, outside, hidden,
    telemetry: !current ? 'Sin datos válidos actuales; ocupación desconocida.'
      : acquisition ? 'Informe completo vigente; ocupación física no confirmada.'
      : observation ? (targets.length ? 'Posiciones por asociación temporal; no es una trama sincronizada.' : 'Sin posiciones válidas; ocupación desconocida.')
      : 'Estado del simulador; no mide ocupación física.',
    absent: measuredZero ? 'Sin objetivo en el estado vigente' : 'Sin posición válida actual'};
}
