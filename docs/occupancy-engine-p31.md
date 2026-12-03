# P3.1 — Motor determinista de gestión de ocupación

Implementado el 02-12-2026 sobre `f7a8962` (P1.3c). Estimación operativa, **no medición
de presencia física ni señal de seguridad**. No se realizan actuaciones. Validación
manual y validación física posteriores pendientes. P2: UART independiente, geometría,
calibración y pruebas multiobjetivo **aplazadas, no completadas**.

## Arquitectura

```text
MQTT existente → FrameAcquisition → MQTTConsumer.on_frame → StateHub.publish
Simulador existente ────────────────────────────────────────┘
                                      process_frame (geometría existente)
                                                ↓
                                      OccupancyAdapter
                                                ↓
                             OccupancyEngine + reloj monotónico
                                                ↓
                          GET /api/occupancy (snapshot con RLock)

Replay: registros originales → planificador existente → OccupancyReplay
                         → VirtualClock + FrameAcquisition + process_frame
                         → mismo OccupancyEngine → misma API
```

- `backend/app/occupancy/engine.py`: máquina de estados, sin FastAPI, MQTT, hardware,
  disco, red ni esperas. Solo biblioteca estándar; observaciones normalizadas con
  recuento original y relevante. `models.py` define estados y observación; `config.py`
  valida política inmutable; `adapter.py` separa la integración.
- Se utiliza `StateHub.publish`, después de la validación y la única transformación
  geométrica existente. El adaptador cuenta `inside_room`, sin recalcular coordenadas.
  Su coste es O(3). No se emplean slots, velocidad, identidad ni resolución como confianza.
- El callback existente entrega todos los informes aceptados, incluidos los que no
  llegan a mostrarse por coalescencia WebSocket. Sin nueva suscripción, operaciones de
  red, disco, esperas o tareas por informe. Se añade una notificación de invalidez y
  transporte en el consumidor, sin modificar aceptación ni algoritmos de adquisición.
- Un watcher del ciclo de vida ejecuta `tick` cada `min(0.1, TTL/2)` segundos. Funciona
  sin HTTP ni navegadores; únicamente caduca evidencia. Las confirmaciones solo ocurren
  durante ingestión. Se cancela al cerrar la aplicación. Un worker, como antes.
- Los estados del radar, `/api/state`, `/ws`, `/health` y `/api/diagnostics` conservan
  contratos y significado. `observation.occupancy="unknown"` sigue siendo desconocimiento
  de ocupación física. La nueva estimación se consulta por separado.
- Los bloqueos son acotados: adquisición → hub → motor; el watcher y las lecturas solo
  toman el del motor. El historial y el último evento se devuelven mediante copias.
  No se crean colas de observaciones que puedan perder informes o crecer indefinidamente.

## Máquina de estados y reglas temporales

| Interno | Salida operativa | Interpretación |
|---|---|---|
| UNKNOWN | UNKNOWN | Sin decisión vigente suficiente |
| OCCUPANCY_PENDING | Última decisión válida o UNKNOWN | Candidato positivo |
| OCCUPIED | OCCUPIED | Presencia confirmada operativamente |
| VACANCY_PENDING | OCCUPIED | Candidato negativo; se conserva ocupación |
| VACANT | VACANT | Ausencia confirmada con informes negativos |

```mermaid
stateDiagram-v2
    [*] --> UNKNOWN
    UNKNOWN --> OCCUPANCY_PENDING: informe positivo
    UNKNOWN --> UNKNOWN: candidato negativo inicial
    UNKNOWN --> VACANT: negativos vigentes durante T_ausencia
    VACANT --> OCCUPANCY_PENDING: informe positivo
    OCCUPANCY_PENDING --> OCCUPIED: positivos vigentes durante T_presencia
    OCCUPANCY_PENDING --> UNKNOWN: negativo / inválido, sin decisión previa
    OCCUPANCY_PENDING --> VACANT: negativo / inválido, última decisión VACANT
    OCCUPIED --> VACANCY_PENDING: informe negativo
    VACANCY_PENDING --> OCCUPIED: positivo recuperado / candidato invalidado
    VACANCY_PENDING --> VACANT: negativos vigentes durante T_ausencia
    OCCUPIED --> UNKNOWN: caducidad / desconexión / cambio de fuente o sesión
    VACANT --> UNKNOWN: caducidad / desconexión / cambio de fuente o sesión
    OCCUPANCY_PENDING --> UNKNOWN: caducidad / desconexión / discontinuidad
    VACANCY_PENDING --> UNKNOWN: caducidad / desconexión / discontinuidad
```

**Arranque vacío:** permanece UNKNOWN con `pending_confirmation_kind="absence"`.
No se utiliza VACANCY_PENDING porque su salida OCCUPIED afirmaría una decisión inexistente.
La primera confirmación negativa requiere todo el intervalo configurado.

Un candidato empieza con el primer informe de su signo. Lo confirma otro informe
único, válido, vigente y del mismo signo, cuya recepción alcanza o supera el intervalo.
Se comparan nanosegundos enteros; no se cuentan informes ni ticks. Separaciones entre
informes de hasta TTL se toleran; un salto de secuencia por sí solo no prueba ausencia
ni invalida continuidad si adquisición lo acepta y las recepciones siguen vigentes.
Esto define continuidad operativa, no observación continua de una persona.

Caduca cuando `ahora - última_recepción_válida > TTL`, igual que FrameAcquisition.
El evento se fecha en `última_recepción + TTL + 1 ns`, aunque el watcher lo observe
después. El retraso normal de publicación de esa caducidad queda acotado por el watcher
y la planificación del proceso. Un snapshot es una lectura de la última evaluación;
no obliga a adquirir ni modifica la máquina. Durante esa pequeña latencia puede mostrar
la última decisión evaluada. Los tiempos se calculan al tomar el snapshot.

**Un tick nunca confirma presencia o ausencia.** Un informe que ya excede TTL se ignora.
Duplicados o secuencias antiguas de una sesión no refrescan la recepción ni candidatos.
La adquisición además rechaza boots retirados, conflictos y regresiones de `rx_us`.
Una regresión del reloj del núcleo produce error: un replay rebobinado crea motor nuevo.

Invalidez cancela el candidato, conserva la decisión estable anterior si existe y no
refresca TTL. Si el primer negativo interrumpe un candidato positivo, comienza un candidato
negativo nuevo. Desconexión, indisponibilidad, caducidad o cambio de fuente/sesión llevan
a UNKNOWN; al recuperar se reevalúa desde el primer informe nuevo. Reiniciar el motor
en el mismo reloj conserva un historial acotado y borra evidencia; reiniciar un replay
crea reloj, adquisición, contador de eventos e historial nuevos.

## Parámetros y alcance geométrico

| Parámetro | Inicial | Validación / unidad |
|---|---:|---|
| `presence_confirmation_s` | 0.5 | Segundos, finito, [1e-9, 86400] |
| `absence_confirmation_s` | 30.0 | Igual; admite varios minutos, hasta 24 h |
| `telemetry_ttl_s` | 2.0 | Igual; en directo/replay se reutiliza el TTL de adquisición |
| `minimum_relevant_targets` | 1 | Entero [1,3], no booleano |
| `history_capacity` | 256 | Entero [1,10000], no booleano |

0,5 s y 30 s son valores provisionales de desarrollo, no optimización experimental.
Los intervalos se redondean a ns una sola vez por comparación. No hay configuración
dinámica. `SMARTSPACE_OCCUPANCY_CONFIG` acepta un objeto JSON al arrancar. En frames
real el TTL efectivo lo fija FrameAcquisition; en replay lo fija `--field-ttl`. Una
variable de ocupación no sustituye silenciosamente la política del sensor. En simulación
el TTL proviene de esta configuración y actúa sobre recepciones sintéticas.

Positivo: al menos el mínimo configurado de objetivos validados cuyo `inside_room`
existente es verdadero. Se admiten bordes según la tolerancia geométrica previa. Objetivos
exteriores se conservan en observaciones; no activan ocupación interior. Un exterior
podría ser un error espacial del radar: la validación geométrica sigue pendiente.
Slot 2/3, velocidad cero/desconocida y alternancia 1/2/3 objetivos son válidos. No se
emplea `resolution_mm` (constante 360 mm en los ensayos P2) para discriminar confianza.

## Contrato de salida v1

Esquema completo: `docs/contracts/occupancy-v1.schema.json`. Ejemplo completo obtenido
de TestClient, con productor real de la app y **datos sintéticos**:
`docs/contracts/occupancy-v1.example.json`. No es una medición de personas.

| Campo | Significado y unidad |
|---|---|
| `schema_version` | 1; nuevo contrato separado de los existentes |
| `state`, `effective_occupancy` | Estado interno y decisión ternaria |
| `observation_status` | `positive`, `empty`, `outside_only`, `below_threshold`, `invalid`, `stale`, `disconnected`, `unavailable`, `unsupported` |
| `source` | `simulator`, `ld2450`, `replay` en integración; null sin fuente |
| `session_id` | boot_id aceptado o `simulation`; null antes de evidencia |
| `time_basis` | `backend_monotonic`, `mqtt_receive` o `esp_processing_derived` |
| `snapshot_at_ns` | Lectura del reloj al tomar snapshot, nanosegundos en esa base |
| `raw_target_count` | Objetivos presentes en informe aceptado, incluidos exteriores; no personas; null si evidencia no disponible |
| `relevant_target_count` | Subconjunto interior; null si no disponible |
| `observation_sequence` | seq del último informe válido, o secuencia sintética; null antes del primero |
| `last_valid_observation_at` | Última recepción válida, **ns en time_basis**, no UTC; null si no existe |
| `last_positive_observation_at` | Última recepción relevante positiva, ns; null si no existe |
| `last_valid_observation_timestamp` | Timestamp conocido del último informe: UTC de recepción backend, timestamp del simulador o UTC grabado. null si no consta |
| `time_since_last_positive_s` | Segundos desde esa evidencia; null antes de positivo o tras reset |
| `state_duration_s` | Segundos en el estado interno actual |
| `occupied_duration_s` | Segundos continuados con decisión OCCUPIED, incluidos VACANCY_PENDING; null fuera de ella |
| `pending_confirmation_remaining_s` | Segundos restantes; null sin candidato; cero significa que aún se requiere un informe nuevo válido |
| `pending_confirmation_kind` | `presence`, `absence` o null; también informa candidato inicial en UNKNOWN |
| `last_transition` | Último evento estructurado o null |
| `transition_reason` | Motivo de la última transición; startup/reset/source_changed antes de ella |
| `configuration` | Política efectiva e inmutable, cinco parámetros anteriores |
| `transition_count` | Contador acumulado; puede superar tamaño del historial |
| `history` | Últimos N eventos, acotado por history_capacity, en orden |

Cero significa una observación vacía válida; null significa falta de magnitud disponible.
Los tiempos positivos históricos pueden conservarse tras caducidad para inspección,
pero no son evidencia vigente. Cambios de fuente/sesión los borran.

Cada evento incluye `event_id` incremental local al motor, `previous_state`, `state`,
`previous_effective_occupancy`, `effective_occupancy`, `at_ns`, `timestamp`, `source`,
`session_id`, `reason`, `relevant_target_count`, `previous_state_duration_s`,
`configuration` y `observation_sequence`. Las últimas dos magnitudes de observación
son null si el cambio no lo provoca un informe válido. El timestamp UTC es null en
caducidad/desconexión sin timestamp aportado: no se sintetiza un reloj de pared. Un evento
de invalidación de sesión referencia la sesión abandonada; el siguiente candidato
referencia la nueva. No se repiten eventos cuando no cambia el estado interno.

Fragmento de la respuesta real guardada (los campos omitidos están en el archivo):

```json
{
  "schema_version": 1,
  "state": "OCCUPIED",
  "effective_occupancy": "OCCUPIED",
  "observation_status": "positive",
  "source": "simulator",
  "raw_target_count": 3,
  "relevant_target_count": 3,
  "pending_confirmation_remaining_s": null,
  "transition_reason": "presence_confirmed",
  "configuration": {
    "presence_confirmation_s": 0.5,
    "absence_confirmation_s": 30.0,
    "telemetry_ttl_s": 2.0,
    "minimum_relevant_targets": 1,
    "history_capacity": 256
  }
}
```

## Replay, pausa, errores y fuentes

La API de ocupación en replay evalúa **la evidencia fuente de la captura**, no los
intervalos de entrega del broker acelerado. `OccupancyReplay` reutiliza FrameAcquisition,
VirtualClock, prepare_frame y process_frame; no inventa otro decodificador ni suscripción.
Es una evaluación derivada separada de la prueba de transporte. La adquisición/diagnóstico
y el WS anteriores siguen reflejando sus recepciones de transporte en tiempo real; por
eso, a velocidad distinta de 1× sus caducidades pueden diferir de las de ocupación.

`replay()` admite un callback opcional `advance_source_time`. Solo cuando se usa,
planifica pasos virtuales de hasta 100 ms entre registros. La velocidad escala las
esperas del planificador, **no los tiempos del motor**. Estos pasos permiten ver
UNKNOWN durante un silencio antes del próximo informe y nunca confirman VACANT.
El algoritmo de publicación, bytes, orden, retain y formato de eventos preexistente
no cambia. Registros omitidos por retain desconocido no aportan evidencia en la app.
Los inválidos cancelan candidatos incluso cuando el reproductor no los publica.

Al congelar el reloj se congelan duraciones, candidatos y caducidad. La app anterior
solo ofrece inicio y velocidad de arranque, no una API de pausa/reanudación o reinicio:
P3.1 no añade controles visuales. Se comprueba pausa/reanudación del reloj inyectable;
un replay nuevo arranca con motor y reloj nuevos (`OccupancyReplay.reset` en el banco).
En EOF el reloj se queda en el último instante registrado; no se inventa una cola de
silencio posterior. Una desconexión incluida en el archivo sí lleva a UNKNOWN.

Capturas completas: tiempo monotónico del receptor (`mqtt_receive`), UTC solo cuando
está en el registro. Importados P1.1c: intervalos derivados de `rx_us` del ESP, no reloj
de recepción MQTT ni latencia medida. Los límites temporales desconocidos se invalidan;
no se unen candidatos a través de cambios de boot o intervalos no reconstruibles.
El modelo previo Frame necesita un datetime: se reutiliza el marcador interno de la
normalización offline para validar geometría, pero **nunca se expone ese marcador como
timestamp de ocupación**; en el contrato nuevo esos timestamps son null.

Legacy: sin informes atómicos únicos no se confirma ausencia ni presencia. La app,
diagnóstico y replay legacy siguen disponibles; ocupación es UNKNOWN/unsupported.
La simulación conserva su semántica previa: pausar congela movimiento, sigue generando
muestras sintéticas con tiempo de recepción. No se confunde con pausar el reloj de replay.

## Validación automatizada

| Comprobación final | Resultado |
|---|---|
| Python sin broker | 277 pasadas, sin omisiones; 62 nuevas P3.1 |
| MQTT con broker propio aislado | 14 pasadas; 2 nuevas P3.1 |
| Regresión JavaScript | 44 pasadas |
| Escenarios sintéticos | 13 con trazas y aserciones |
| Capturas atómicas | 6, 4.551 informes; evaluación repetida idéntica |
| Captura legacy adicional | Evaluada; UNKNOWN/unsupported explícito |
| Revisión de diff y compilación Python | Sin errores |

Resultados finales y comandos se registran también en `docs/progress-p31.md`.
La suite cubre los 34 grupos solicitados: arranque/ausencia inicial, confirmaciones,
pérdidas de 1/5/10/29 s, recuperación, salida, silencio desde cada estado, TTL exacto,
inválidos, duplicados/desorden, boot/fuente, slots 2/3 e intercambios, velocidad cero/null,
exteriores/mixtos, recuentos variables, cadencias regulares/irregulares, configuración,
reset, límites de memoria, concurrencia, eventos únicos y reloj virtual pausado.
Incluye simulación sin HTTP/WS, watcher independiente, API y broker local aislado.
Las pruebas existentes verifican carga a 11,25 y 100 Hz y los contratos anteriores.

No se conecta al broker de producción. Las dos pruebas nuevas MQTT comprueban el
camino directo contra un broker propio y la igualdad completa de `/api/occupancy`
al reproducir a 10×/100×. El banco offline compara 0,5×/1×/10×/100× con reloj virtual.

## Escenarios sintéticos y comparación A/B

`python -m tests.occupancy_lab` produce una línea JSONL por instante y escenario:
`time_s`, `observed_targets`, `relevant_targets`, `telemetry`, `state`, `effective`,
`events`. Cada archivo lleva `.synthetic.jsonl`. El banco verifica resultados esperados.

A: existencia instantánea de objetivos interiores, UNKNOWN si no hay evidencia válida.
B: confirmación temporal asimétrica. Ambas usan la misma geometría y validez. Se cuentan
cambios de **salida operativa**, incluidos entrada/salida de UNKNOWN. También se reportan
decisiones concluidas de menos de 1 s; no se cuenta como breve el arranque UNKNOWN.

| Escenario | Cambios A / B | Resultado B |
|---|---:|---|
| Inicialmente vacía | 1 / 1 | UNKNOWN → VACANT a los 30 s |
| Entrada tras 2 s vacíos | 2 / 1 | OCCUPIED a los 2,5 s |
| Sentada, velocidad cero | 1 / 1 | Mantiene OCCUPIED |
| Pérdida de detección 1 s | 3 / 1 | Mantiene OCCUPIED |
| Pérdida de detección 10 s | 3 / 1 | Mantiene OCCUPIED |
| Pérdida de detección 31 s | 3 / 3 | VACANT tras 30 s negativos; reentrada 0,5 s |
| Dos objetivos pasan a uno | 1 / 1 | Mantiene OCCUPIED |
| Intercambio de slots | 1 / 1 | Mantiene OCCUPIED |
| Salida de todos | 2 / 2 | Confirma VACANT 30 s después |
| Silencio del radar | 2 / 2 | UNKNOWN tras TTL; ninguna confirmación de ausencia |
| Broker desconectado | 2 / 2 | UNKNOWN inmediatamente |
| Recuperación de comunicación | 3 / 3 | Nuevo candidato y confirmación de 0,5 s |
| Positivo breve de 0,2 s | 3 / 1 | No confirma presencia; confirma ausencia tras nueva evidencia negativa |

En los primeros doce escenarios ambas estrategias tienen cero decisiones concluidas
de menos de 1 s. Se añade un decimotercero con un positivo de 0,2 s: A produce una
decisión breve y B ninguna. La latencia A es cero respecto al primer informe del signo;
B confirma en 0,5/30 s con la cuadrícula sintética. En cadencias irregulares se confirma
en el primer informe posterior al umbral, nunca por tick. Los JSON incluyen cada
instante de transición y el tiempo del candidato. Reducir cambios no demuestra precisión.

## Grabaciones físicas disponibles

Evaluación duplicada idéntica (trazas y hashes), con originales verificados por SHA256
antes/después. Se procesan 4.551 informes atómicos aceptados, de ellos 2.022 en P2.
No se asignan etiquetas físicas sincronizadas ni tasas de acierto.

| Archivo | Informes | Distribución 0/1/2/3 | Cambios A/B | Eventos internos B |
|---|---:|---|---:|---:|
| ld2450-frequency-v1.jsonl | 675 | 0/612/63/0 | 1/1 | 2 |
| ld2450-two-persons-v1.jsonl | 674 | 0/535/139/0 | 1/1 | 2 |
| ld2450-controlled-test-v1.jsonl | 1180 | 0/954/192/34 | 1/1 | 2 |
| P2-E03-A.mqtt.jsonl | 674 | 0/564/110/0 | 6/2 | 7 |
| P2-E03-B.mqtt.jsonl | 674 | 0/312/292/70 | 2/2 | 3 |
| P2-E03-C.mqtt.jsonl | 674 | 19/546/109/0 | 6/2 | 7 |
| ld2450-2026-11-24-01.mqtt.jsonl | legacy | No atómica | 0/0 | 0; UNKNOWN/unsupported |

En P2 se reproducen los 511 informes con dos objetivos, 25,27 % del total; **no es
precisión de ocupación**. B no confirma VACANT en estas tres capturas. Tras la confirmación
inicial conserva OCCUPIED durante las variaciones de slots y recuentos hasta la desconexión
final grabada. Los dos cambios B incluyen esa transición a UNKNOWN al cierre registrado.

En A hay intervalos exclusivamente exteriores, sin informes crudos vacíos: la estrategia
directa cambia a VACANT entre 9,860–13,422 s y 48,219–56,766 s. B mantiene ocupación.
En C los intervalos negativos interiores son 8,875–10,047 s y 52,907–54,969 s; B también
los tolera. No se interpreta ninguno como salida física demostrada. La confirmación
inicial B ocurre a los 0,610/0,641/0,594 s, respectivamente; transcurren 0,532/0,531/0,500 s
desde la primera observación positiva. No se calcula precisión sin ground truth.

Las capturas P1.1c no distinguen periodos completos con una persona por etiqueta
sincronizada. Se conserva esa limitación: sus nombres no son etiquetas físicas fiables.
No hay nuevas capturas ni validación UART durante P3.1.

## Rendimiento local y memoria

Windows local, Python 3.11.9, mismo código P1.3c guardado antes de editar y mismo banco
de tres slots; seis rondas alternadas, 18.000 informes medidos por versión después de
calentamiento. Incluye adquisición, diagnóstico, transformación, StateHub y cola WS
de capacidad 1. Periodo virtual nominal 88,986 ms (~11,24 Hz); sin red ni disco en núcleo.

| Métrica | P1.3c | P3.1 |
|---|---:|---:|
| Procesamiento medio por informe | 0,223 ms | 0,251 ms |
| P95 por informe | 0,419 ms | 0,479 ms |
| P99 por informe | 0,750 ms | 0,819 ms |
| Snapshot diagnóstico medio | 0,518 ms | 0,557 ms |
| Mediana intervalo WS (TestClient, simulación 10 Hz) | 94,659 ms | 94,532 ms |
| P95 intervalo WS | 110,467 ms | 115,569 ms |
| HTTP /api/state medio | 7,410 ms | 7,011 ms |
| HTTP /api/diagnostics medio | 7,154 ms | 6,533 ms |
| HTTP /api/occupancy medio (100 lecturas aparte) | n/a | 6,619 ms |

El coste medio añadido del pipeline es ~0,028 ms (+12,5 % de una base pequeña), muy
inferior al periodo nominal. No se observa pérdida significativa de cadencia en esta
muestra. WS/HTTP usan 50 intervalos por versión y TestClient, con tres slots y consultas
equivalentes; no son percentiles certificados de red. El diagnóstico conserva algoritmo
y contrato; pequeñas diferencias de tiempo incluyen ruido del host y planificación.

Prueba prolongada: 100.000 informes, 9.999,9 s virtuales; historial fijo en 256 entradas.
Tracemalloc actual a 10k/50k/100k: 188.480/188.784/189.056 bytes; pico final 189.928 bytes.
La pequeña diferencia incluye la lista de mediciones del banco. CPU de esa pasada 5,315 s,
con tracemalloc activo; no comparable con las cifras sin instrumentación. Solo mide
asignaciones Python del núcleo, no RSS completo, MQTT o navegador. No certifica rendimiento
de Raspberry Pi 5 ni sustituye un ensayo físico continuo de larga duración.

## Comandos exactos de PowerShell

Desde el repositorio original. No ejecutar el modo directo para pruebas automatizadas.

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
$env:SMARTSPACE_SOURCE = 'simulator'
$env:SMARTSPACE_XTENSA_CXX = 'C:\Users\danie\.platformio\packages\toolchain-xtensa-esp-elf\bin\xtensa-esp32-elf-g++.exe'
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
$env:SMARTSPACE_TEST_MOSQUITTO = $mosquitto
& $python -m pytest -q
& $python -m pytest -m mqtt -q
node --test tests/frontend.test.mjs tests/diagnostics.test.mjs tests/runtime.test.mjs tests/design.test.mjs tests/spatial.test.mjs
git diff --check
```

Simulación manual (terminal 1):

```powershell
$env:SMARTSPACE_SOURCE = 'simulator'
$env:SMARTSPACE_OCCUPANCY_CONFIG = '{"presence_confirmation_s":0.5,"absence_confirmation_s":30,"minimum_relevant_targets":1}'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Terminal 2, sin necesidad de abrir navegador:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/occupancy' | ConvertTo-Json -Depth 10
Invoke-RestMethod 'http://127.0.0.1:8000/api/simulation/targets' -Method Post -ContentType 'application/json' -Body '{"count":0}'
# Consultar ahora: VACANCY_PENDING y effective_occupancy OCCUPIED.
# Tras 30 s de muestras sintéticas vacías: VACANT.
Invoke-RestMethod 'http://127.0.0.1:8000/api/occupancy' | ConvertTo-Json -Depth 10
Invoke-RestMethod 'http://127.0.0.1:8000/api/simulation/targets' -Method Post -ContentType 'application/json' -Body '{"count":1}'
# Tras al menos 0,5 s de muestras: OCCUPIED.
```

Replay P2 aislado (no mezcla radar real ni producción):

```powershell
Remove-Item Env:SMARTSPACE_OCCUPANCY_CONFIG -ErrorAction SilentlyContinue
& $python -m mqtt_capture.replay_app --input .\captures\P2-E03-C.mqtt.jsonl --mosquitto $mosquitto --acquisition frames --speed 10 --http-port 8001 --start-delay 0 --manual-start
# En otra terminal:
Invoke-RestMethod 'http://127.0.0.1:8001/api/replay/start' -Method Post
Invoke-RestMethod 'http://127.0.0.1:8001/api/occupancy' | ConvertTo-Json -Depth 10
```

Banco completo offline, carpeta nueva; escribe solo derivados:

```powershell
$resultados = Join-Path $PWD ('outputs\p31-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
& $python -m tests.occupancy_lab --captures .\captures --output $resultados
```

Para repetir exactamente la comparación con el código anterior, añadir
`--baseline-main` apuntando a una copia intacta de `backend/app/main.py` del commit
`f7a8962`. No hace falta checkout, commit ni modificar la rama para ejecutar el banco.
Los tiempos pueden variar con carga del ordenador. Recursos físicos/compiler ausentes
producen omisiones explícitas en la suite portable, no validación inferida.

## Limitaciones, automatización futura y P3.2

- No se estima número real de personas, identidad, seguridad personal ni certeza física.
- No se han optimizado los retardos; una detección espuria persistente puede confirmar
  presencia y una pérdida real de detección >30 s con informes negativos puede confirmar
  VACANT aunque siga habiendo alguien. Geometría y radar condicionan el resultado.
- UNKNOWN nunca debe equivaler automáticamente a apagar; estados transitorios no deben
  provocar actuaciones contradictorias. Debe existir control manual y una política
  explícita por dispositivo ante pérdida de comunicación.
- No usar este radar como único sistema de seguridad o evacuación. No hay actuaciones,
  zonas, ML, Kalman, persistencia, publicación de derivados MQTT, control IoT ni despliegue.
- El historial es reciente y puede truncarse; event_id permite detectar que faltan eventos
  anteriores. No se garantiza persistencia entre reinicios.
- P3.2 propuesto, **no implementado**: validación física sincronizada de habitación vacía,
  entrada, persona quieta, salida y fallos; evaluar retardos y geometría con control manual.
  Después, diseñar una política de automatización explícita sin equiparar UNKNOWN a VACANT.
  Mantener aplazadas las pruebas P2 que no se hayan ejecutado realmente.

Detenerse en P3.1 para validación manual del usuario. Sin commit, push ni despliegue.
