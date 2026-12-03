# Progreso P3.1 — Motor determinista de ocupación

## Bloque 1 — Revisión y estado inicial

Repositorio original `C:\Users\danie\Desktop\smart-space-digital-twin`, HEAD `f7a8962`, limpio.
Revisados AGENTS.md, FastAPI/StateHub, informes completos, normalización, diagnóstico,
simulador, relojes/replay y documentación P1.1–P1.3. Disponibles las tres capturas P2-E03
y tres archivos de informes P1.1c, además de captura legacy. P2 se interpreta según
el encargo: UART independiente, geometría y pruebas multiobjetivo aplazadas, no completadas.

Referencia ejecutada: 213 Python pasadas, 2 omitidas por recursos opcionales, 12 MQTT
excluidas; 44 JavaScript pasadas. Aviso conocido Starlette/httpx.

## Bloque 2 — Núcleo y decisiones

Núcleo independiente, reloj inyectable en ns, configuración inmutable, cinco estados,
salida ternaria, historial acotado y bloqueo RLock. Sin I/O en el núcleo.
Arranque vacío permanece UNKNOWN con candidato de ausencia; VACANCY_PENDING siempre
mantiene OCCUPIED. Solo un informe nuevo vigente completa confirmaciones; tick solo
caduca. Caducidad estrictamente mayor que TTL, conforme a FrameAcquisition.
Informe inválido cancela candidato; conserva decisión estable hasta TTL.
Legacy conserva contratos pero no acredita informes únicos: estimación UNKNOWN/unsupported.

## Bloque 3 — Integración y primeras verificaciones

StateHub.publish alimenta el adaptador después de process_frame. Endpoint independiente,
watcher de caducidad sin navegadores, notificación de invalidez/desconexión desde el
consumidor existente. Se reutiliza TTL de adquisición. No cambian aceptación ni coordenadas.
ReplayOccupancy evalúa los registros en orden con VirtualClock, FrameAcquisition y
process_frame existentes. La API expone el tiempo de captura; el WS conserva el tiempo de
transporte histórico. Sin segunda suscripción, sin dependencia de velocidad ni reloj real.
Legacy queda explícitamente no soportado para estimación atómica; sigue funcionando la app.

55 pruebas iniciales P3.1 pasadas; después, suite completa 270 pasadas, 2 omitidas,
14 MQTT excluidas. Se añaden pruebas de productor sin clientes, watcher, broker aislado
y comparación de API replay a velocidades distintas. Banco de 12 escenarios y siete
capturas locales implementado. Primer benchmark detectó que el archivo baseline fuera
del repositorio resolvía mal la carpeta frontend; corregido el contexto de carga, sin
alterar el código de referencia.

## Bloque 4 — Validación reproducible y rendimiento

- 277 pruebas Python pasadas, sin omisiones, usando recursos opcionales locales; incluye
  62 nuevas de P3.1 y los 215 casos anteriores. 14 MQTT aisladas (12 anteriores + 2 nuevas)
  superadas en la primera pasada; revalidación final tras ampliar el planificador indicada
  en bloque 5. 44 JavaScript pasadas sin cambios de frontend. Aviso previo Starlette/httpx.
- 13 escenarios sintéticos con líneas temporales JSONL y aserciones; pausa del reloj,
  caducidad durante silencios, reentrada, retardo de salida, cambios de slots y counts.
- 4.551 informes atómicos físicos evaluados dos veces idénticamente; 2.022 de P2. Originales
  comprobados por SHA256 antes/después, sin alterarlos. La captura legacy adicional se
  documenta UNKNOWN/unsupported; no se inventa una secuencia atómica.
- P2 A/B/C: cambios operativos A/B = 6/2, 2/2, 6/2. B no confirma VACANT; la desconexión
  final registrada lleva a UNKNOWN. No se asigna ground truth ni precisión de presencia.
- Pipeline tres slots: media 0,223 ms referencia frente a 0,251 ms P3.1, P95 0,419/0,479 ms.
  18.000 muestras por versión, seis rondas alternadas. Extra medio 0,028 ms; margen amplio
  frente al periodo de ~89 ms. No certifica Raspberry Pi 5.
- 100.000 informes / 9.999,9 s virtuales: historial 256; memoria Python del núcleo ~189 KB
  estable. WS TestClient: mediana 94,659/94,532 ms, P95 110,467/115,569 ms (50 intervalos).
  Se conserva la capacidad 1 de las colas. API ocupación ~6,619 ms media en 100 lecturas.
- La revisión detectó que un reloj de replay avanzado solo al recibir registros dejaba
  la API sin caducar durante silencios largos. Se añadió callback opcional de avance
  de fuente cada <=100 ms virtuales; no cambia el comportamiento de otros consumidores
  del reproductor. Los ticks nunca confirman ausencia. No se añade tiempo después de EOF.
- Se corrigió que un cambio a legacy debía limpiar la fuente/evidencia sintética anterior.
  Se comprueba copia del historial, coherencia concurrente y marcas temporales sin UTC ficticio.
- Se añade un positivo sintético de 0,2 s para comparar decisiones breves: A produce
  una decisión <1 s y B ninguna; no se interpreta como precisión física.

## Archivos creados y modificados

Modificados (6): `README.md`, `backend/app/main.py`, `backend/app/mqtt_consumer.py`,
`backend/app/radar_bridge.py`, `mqtt_capture/replay.py`, `mqtt_capture/replay_app.py`.

Creados (13):

- `backend/app/occupancy/__init__.py`
- `backend/app/occupancy/config.py`
- `backend/app/occupancy/models.py`
- `backend/app/occupancy/engine.py`
- `backend/app/occupancy/adapter.py`
- `mqtt_capture/occupancy.py`
- `tests/test_occupancy.py`
- `tests/test_occupancy_integration.py`
- `tests/occupancy_lab.py`
- `docs/contracts/occupancy-v1.schema.json`
- `docs/contracts/occupancy-v1.example.json`
- `docs/occupancy-engine-p31.md`
- `docs/progress-p31.md`

Sin cambios de firmware, capturas originales, geometría, diseño visual ni algoritmo de
aceptación. No hay nuevas dependencias, dispositivos, órdenes MQTT, persistencia, red
desde el núcleo ni despliegue. Los resultados voluminosos locales no se versionan.

## Limitaciones y siguiente incremento

La evaluación replay usa evidencia fuente, mientras diagnóstico/WS retienen tiempo de
transporte histórico. Legacy no acredita informes únicos. No se añade API de pausa al
replay previo; se comprueba congelación/reanudación del reloj inyectable. El EOF congela
tiempos y las importaciones P1.1c no aportan UTC de recepción. No se conoce ground truth.
Los intervalos 0,5/30 s son provisionales. La calibración y UART de P2 siguen aplazadas.

Propuesta P3.2, sin iniciar: ensayo físico sincronizado de vacío, entrada, persona quieta,
salida y fallos; evaluar retardos/errores geométricos. Diseñar después políticas explícitas
por dispositivo, control manual y tratamiento seguro de UNKNOWN. Ninguna actuación en P3.1.

Parada en P3.1, pendiente de validación manual del usuario antes de commit o fase posterior.

## Bloque 5 — Cierre y entrega

- Regresión final completa: **277 Python, 14 MQTT, 44 JavaScript pasadas**, cero omisiones.
  MQTT final tras ampliar el planificador: 14/14, 66,75 s. Las pruebas P3.1 afectadas por
  el último escenario y la revisión se repitieron correctamente. No se ocultó el aviso
  conocido Starlette/httpx, no se cambiaron dependencias.
- Documentación y contrato v1 dentro del repositorio original. README actualizado hasta
  P3.1, P2 aplazada y P3.2 solamente propuesta. Se guarda respuesta real de API con
  datos del simulador, sin atribuirla a presencia física.
- Revisión final `git diff --check` y compileall sin errores. Se revisó alcance: 6 archivos
  existentes modificados y 13 nuevos; no había trabajo pendiente al inicio. Sin staging,
  commit, push, producción, firmware, originales alterados ni despliegue Raspberry.
- Entrega de copia de documentación, trazas derivadas sintéticas/físicas, comparativas,
  mediciones, logs de pruebas y lista de archivos. Se conservan en el directorio outputs
  de la tarea de Codex; las capturas locales originales y secretos no forman parte del código.
- **P3.1 técnicamente implementada; validación manual y fiabilidad física pendientes.**
  Se detiene el desarrollo y no se inicia P3.2.
