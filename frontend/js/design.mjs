// Presentation only. No sensor health, acquisition or coordinate decisions.
import {signedSpeed} from './geometry.mjs';

export const metric = (value, unit='') => typeof value === 'number' && Number.isFinite(value)
  ? `${Number(value.toFixed(2))}${unit}` : '—';

export function slotView(target, absent, visible) {
  return {
    status: target ? '● Detectado' : absent === 'Sin objetivo en el estado vigente' ? '○ Ausente' : '◇ Posición desconocida',
    values: target ? [`${target.x_m.toFixed(2)} m`, `${target.y_m.toFixed(2)} m`, signedSpeed(target.speed_m_s), metric(target.resolution_mm,' mm')] : ['—','—','—','—'],
    note: target ? `${target.inside_room ? 'Dentro del plano' : 'Fuera de habitación'} · ${!visible ? 'Oculto por filtro' : target.inside_room ? 'Visible' : 'No representado'}` : `${absent}${!visible ? ' · Filtro desactivado' : ''}`
  };
}

export function operational(data) {
  const a=data?.acquisition, f=a?.frequency, freshness=a?.freshness;
  const simulation=a?.source==='simulation', replay=a?.source==='replay';
  return {
    mqtt:metric(f?.received_hz,' Hz'), age:metric(freshness?.last_valid_age_s,' s'),
    ws:`${metric(f?.ws_observed_hz)} / ${metric(f?.ws_configured_hz)} Hz`,
    mqttContext:!a?'No disponible':simulation?'No aplicable · datos sintéticos':replay?'Recepción del replay · broker aislado':'Recepción del consumidor backend',
    ageLabel:a?.mode==='legacy'?'Edad del último campo válido':'Edad del último informe válido',
    ageContext:simulation?'No aplicable · sin informe físico':replay?'Desde recepción del replay · no es latencia':'Desde recepción · no es latencia',
    wsContext:simulation?'No disponible en la API del simulador':replay?'Distribuciones durante replay · no tasa física':'Distribuciones del backend · no entregas confirmadas'
  };
}

// Avoid replacing unchanged live-region text (and avoid coordinate announcements).
export function setText(node, text) { if (node.textContent !== text) node.textContent=text; }
