# P1.3a — Consolidación funcional del frontend

## Alcance y causa raíz

Se conserva HTML/CSS/JavaScript/SVG, StateHub, un productor y un worker. Sin cambios en firmware, topics, normalización, geometría ni capturas. Sin dependencias nuevas. No hay cambio de fuente en caliente, nuevos endpoints, commit ni push.

La discrepancia original tenía tres causas verificadas en app.js antes de modificarlo:

1. setup() elegía la etiqueta mediante config.simulation.enabled.
2. bootstrap() consultaba y mostraba controles de simulación para cualquier fuente distinta de replay.
3. onmessage() llamaba «en directo» a cualquier WebSocket no replay, incluso al simulador.

simulation_enabled de /health sigue indicando el valor de configuración del simulador; no selecciona ni identifica el productor activo. SMARTSPACE_SOURCE lo selecciona en el arranque. El panel P1.2b ya usaba acquisition.source/mode y por eso identificaba bien el directo.

P1.2b estaba consolidada en 32bbd15 y Git limpio al comenzar. El usuario aporta validación física del panel: MQTT 11,1 Hz, ESP32 11,141 Hz, WS 9,1/10 Hz, edad 47 ms, 763 aceptados y cero errores de integridad/callback. No se han repetido esos ensayos físicos aquí; recuperación física y cero objetivos directos siguen pendientes de documentación específica.

## Contratos compatibles

/api/runtime conserva mode. Solo en ld2450 añade acquisition_mode: frames, legacy o null mientras no existe consumidor. Simulator conserva exactamente {"mode":"simulator"}. Replay conserva su snapshot y acquisition_mode anteriores.

ReplaySession.evidence_kind ahora solo clasifica como physical_capture o synthetic cuando lo declaran los metadatos. Si faltan o son desconocidos devuelve unknown. No se infiere procedencia por nombre, IP, número de objetivos o ausencia de marca sintética. La captura legacy del 24/11 no contiene esa marca y se muestra como procedencia desconocida, aunque su origen físico esté documentado externamente. Los imports explícitos de informes completos permiten mostrar captura real. No se altera ningún original, payload, temporización ni hash de captura.

/health, /api/diagnostics, /ws y algoritmos de adquisición conservan sus contratos funcionales. El ajuste backend es información operativa, no otra máquina de salud.

## Presentación y ciclo de vida

| Fuente explícita | Controles | Etiqueta |
|---|---|---|
| ld2450 + frames/legacy | Solo filtros visuales | Directo LD2450 / adquisición |
| simulator | Pausa, reanudación, cantidad, velocidad y filtros | Simulador |
| replay + physical_capture | Inicio existente y filtros | Replay / captura real |
| replay + synthetic | Inicio existente y filtros | Replay / datos sintéticos |
| replay sin procedencia | Inicio existente y filtros | Replay / procedencia desconocida |
| Runtime ausente o inválido | Solo filtros visuales | Desconocida / pendiente |

La fuente no depende del número de objetivos. Los controles específicos empiezan ocultos. Los filtros visuales están fuera del bloque del simulador, actualizan inmediatamente tarjetas y plano y no cambian las medidas. El contador muestra slots actuales; otro texto separa representados, exteriores y ocultos por filtro. Los puntos exteriores siguen sin recortarse ni desplazarse. Dos puntos cercanos pueden superponerse; no se han separado artificialmente ni cambiado la geometría.

WebSocket se etiqueta como conexión navegador-backend y recepción de estados. No se deduce de ella salud, conexión MQTT ni ocupación. El panel independiente conserva disponibilidad HTTP, servicio backend, MQTT backend-broker, frescura y diagnóstico general. Un error HTTP retira solo el diagnóstico anterior y no afirma que el radar se haya desconectado.

- Frames fresh: posiciones del estado vigente; targets=[] significa cero detecciones en ese informe, no habitación vacía confirmada.
- Frames waiting/stale/disconnected: posiciones retiradas y recuento desconocido (—).
- Legacy conectado: únicamente posiciones que ya validó el backend; sin posiciones no se confirma cero detecciones ni sincronización física X/Y.
- Simulador: cero es estado de simulación, no medida física.
- Velocidad null sigue siendo Desconocida, distinta de +0.00 m/s. Unidades y signos radiales conservados.
- Cierre WebSocket: se retiran posiciones inmediatamente; reconexión con backoff entre 1 y 10 s. Sin mensajes válidos durante más de 2 s: se retiran en el siguiente chequeo de 500 ms. Este plazo es una política de presentación del transporte del navegador, no TTL del sensor, ni una evaluación de salud. El backend sigue decidiendo la vigencia de mediciones. Si se configura una salida WS deliberadamente inferior a 0,5 Hz habrá intervalos sin posiciones visibles; no se cambian umbrales del backend para ocultarlo.
- Timestamp último recibido conservado, explícitamente etiquetado como potencialmente histórico. Nunca se reutilizan sus posiciones después de una interrupción.

Carga de habitación con reintento serial cada 2 s; runtime y diagnóstico se consultan independientemente. Se reutiliza poll de P1.2b: máximo una petición activa por endpoint, timeout 3 s, siguiente consulta 1 s después de terminar, sin crecimiento de historial ni listeners. pagehide cancela sondeos/reconexión/watchdog; pageshow desde caché recarga. No se recalcula salud en JavaScript.

## Verificación automática

- 215 pruebas Python correctas (206 anteriores + 9 nuevas), con capturas locales y compilador C++ disponibles.
- 12 pruebas MQTT correctas, con broker propio, incluidas las capturas opcionales.
- 21 pruebas JavaScript correctas (16 anteriores + 5 nuevas).
- Warning preexistente Starlette/httpx: deprecación del adaptador TestClient. No se instala otra dependencia en este incremento.

Se preservó la aserción anterior del runtime del simulador reduciendo la ampliación al modo directo. La primera ejecución de carga MQTT encontró una carrera en el ensayo: el contador accepted aumenta antes de que el callback publique en StateHub. La prueba ahora espera ambos efectos antes de comparar el informe; no cambia la lógica ni relaja la igualdad de contenido. La repetición de toda la suite MQTT pasa.

Las pruebas nuevas cubren fuente y controles por modo, procedencia ausente, campo simulation_enabled no autoritativo, 0–3 slots, 1+3, exteriores, filtros, null/0, ausencia, recuperación sin mezclar slots y reutilización serial del sondeo.

## Validación manual PowerShell — solo entorno aislado

Desde la raíz del repositorio, con dependencias instaladas según README. Adaptar únicamente ruta del ejecutable Mosquitto. No arrancar la configuración de producción para estos ensayos.

```powershell
$python=Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto=Read-Host 'Ruta completa a mosquitto.exe'
$run=Join-Path $PWD ('outputs\p13a-'+(Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $run | Out-Null
```

Banco DIRECTO con adquisición real pero mensajes **sintéticos**, no radar físico:

```powershell
& $python -m tests.frontend_lab --mosquitto $mosquitto --mode frames --port 8008 --seconds 40
# Tras finalizar el anterior:
& $python -m tests.frontend_lab --mosquitto $mosquitto --mode legacy --port 8008 --seconds 40
```

Abrir http://127.0.0.1:8008 inmediatamente. A los 3 s del arranque comienza una secuencia en bloques de 4 s: cero, uno, slots 1+3, tres, uno de ellos exterior, silencio, desconexión del consumidor, recuperación. Legacy publica NaN para ausencia/velocidad desconocida y por ello registra inválidos intencionados. No tiene una medida cero completa: en la primera fase debe mostrar —. La etiqueta Directo describe la ruta activa de la aplicación del banco, **no procedencia física de esos datos sintéticos**. El helper sustituye únicamente el conector del proceso por el propietario IsolatedBroker de P0.3; no cambia archivos ni abre producción. No añade endpoints al producto. Se cierra automáticamente y Ctrl+C también detiene el banco.

Simulador (Ctrl+C para detener):

```powershell
$env:SMARTSPACE_SOURCE='simulator'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir http://127.0.0.1:8000. Comprobar pausa/reanudación, cantidad 0–3, velocidad y filtros. Diagnóstico MQTT no disponible es esperado, distinto de fallo HTTP.

Replay sintético:

```powershell
& $python -m mqtt_capture.import_frames --input tests/fixtures/frame_reports/display.synthetic.jsonl --output "$run/display.import.jsonl" --evidence-kind synthetic
& $python -m mqtt_capture.replay_app --input "$run/display.import.jsonl" --mosquitto $mosquitto --acquisition frames --allow-unknown-retain --speed 0.5 --field-ttl 5 --manual-start --http-port 8001
```

Abrir http://127.0.0.1:8001 y pulsar Iniciar reproducción. Debe indicar datos sintéticos y ocultar simulación. TTL=5 es el procedimiento visual existente para mantener las transiciones de esta fixture lenta, no una modificación del default 2 s. Esperar el periodo de silencio y retirada de posiciones al final. Ctrl+C.

Replay real (archivo local, no incluido en Git):

```powershell
& $python -m mqtt_capture.import_frames --input captures/ld2450-controlled-test-v1.jsonl --output "$run/real.import.jsonl" --evidence-kind physical_capture
& $python -m mqtt_capture.replay_app --input "$run/real.import.jsonl" --mosquitto $mosquitto --acquisition frames --allow-unknown-retain --speed 10 --manual-start --http-port 8001
```

Abrir la misma URL y pulsar Iniciar. Datos reales reproducidos, no adquisición física actual. Un import de mosquitto_sub no recupera tiempos de recepción, QoS ni retain ausentes; el permiso de retain desconocido es explícito y se publica sin retain. Esperar complete y posterior caducidad.

Replay legacy con procedencia no declarada (la etiqueta debe ser desconocida):

```powershell
& $python -m mqtt_capture.replay_app --input captures/ld2450-2026-11-24-01.mqtt.jsonl --mosquitto $mosquitto --acquisition legacy --speed 10 --manual-start --http-port 8001
```

Para fallos HTTP manuales, en DevTools bloquear por separado */api/runtime y */api/diagnostics y después desbloquear. Runtime desconocido oculta controles; error de diagnóstico no retira posiciones que siguen llegando por WS. Para pérdida de conexión usar el modo sin conexión de DevTools, esperar retirada de posiciones y volver a conectar. Esto no equivale a desconexión MQTT ni a un ensayo físico del ESP32; esa desconexión del consumidor se prueba en el banco.

Repetición automática:

```powershell
& $python -m pytest -q
node --test tests/frontend.test.mjs tests/diagnostics.test.mjs tests/runtime.test.mjs
$env:SMARTSPACE_TEST_MOSQUITTO=$mosquitto
$env:SMARTSPACE_REPLAY_CAPTURE=(Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl')
$env:SMARTSPACE_FRAME_CAPTURES=(Join-Path $PWD 'captures')
& $python -m pytest -m mqtt -q
git diff --check
```

La suite local puede omitir pruebas opcionales si no encuentra capturas o SMARTSPACE_XTENSA_CXX. Para repetir las 215 sin omisiones, establecer también esas variables antes de pytest -q y SMARTSPACE_XTENSA_CXX a la ruta instalada de xtensa-esp32-elf-g++.exe; no es necesario recompilar ni cargar firmware en un ESP32.

## Límites y cierre

La evidencia del navegador prueba presentación y transporte local, no conectividad física del dispositivo, precisión multiobjetivo, sincronización UART ni ocupación real. Los eventos de desconexión del banco afectan al consumidor backend. No se redefine salud ni se implementan P1.3b/P1.3c/P2. La aprobación visual manual del usuario sigue siendo necesaria antes de commit/push.

## Evidencia visual local (2026-11-28)

Edge headless con perfil temporal, escritorio 1440×1400 y comprobación adicional móvil 390×1000. Navegación, clics reales en controles y lectura del DOM; servicios/brokers propios en loopback. Cero excepciones JavaScript detectadas. Las interrupciones HTTP/WS se provocaron mediante DevTools, separadas de la desconexión real del consumidor MQTT en el banco. No es un ensayo físico del radar.

| Escenario | Resultado observado |
|---|---|
| Directo frames, banco sintético | 0, 1, 2 (1+3), 3; exterior; stale y MQTT disconnected retiran posiciones; recuperación con 2. Sin controles simulador/replay. Cierre del ensayo: 233/233 aceptados, cero callback_errors e incidencias de integridad. |
| Directo legacy, banco sintético | 1, 2 (1+3), 3; velocidad Desconocida frente a +0.00; exterior; ausencia = —, no cero confirmado; desconexión y recuperación. NaN intencionados explican problemas de integridad del ensayo. |
| Simulador | Pausa, reanudación, cantidad 2 y velocidad 2× confirmadas; filtro inmediato sin alterar count; layout móvil; fuente nunca «en directo». |
| Replay real controlled-test | 1180/1180 recibidos; complete; cero errores; 1, 2 y 3 slots; posterior retirada por caducidad. |
| Replay sintético display | 6/6 recibidos; complete; cero errores; 0–3, 1+3, silencio, recuperación y caducidad final. |
| Replay legacy sin marca de procedencia | 767/767 publicaciones, 10 retenidos omitidos, complete, cero errores; etiqueta procedencia desconocida; slot 1 observado. |
| Runtime inaccesible | Fuente desconocida y controles específicos ocultos; vuelve a simulador al recuperar HTTP. |
| API diagnóstico bloqueada | API no disponible, sin diagnóstico anterior; posiciones WS continúan. Al recuperar reaparece el diagnóstico legítimo del simulador, no un falso estado normal. |
| WS cerrado / mensajes interrumpidos | Retirada inmediata al cerrar y tras watchdog si no hay estados; recuperación con estados nuevos. |
| /api/room falla en carga inicial | Diagnóstico HTTP sigue funcionando; count desconocido; reintento recupera plano y WS sin recargar manualmente. |

Medida de transporte del navegador en replay real a 10×: 9,232 Hz; mediana entre estados 109,15 ms y p95 118,3 ms. Compatible con los aproximadamente 9,1–9,2 Hz observados anteriormente a configuración 10 Hz. No se observó pérdida de fluidez ni excepciones; no es un benchmark causal exhaustivo ni mide latencia física extremo a extremo. Los sondeos no añaden historiales crecientes al frontend.

Evidencias locales en outputs/p13a/visual/{frames,legacy,simulator,real,synthetic,unknown}/. Cada carpeta contiene PNG y results.json con muestras del DOM; runtime.json/diagnostics.json cuando se recogieron al cierre. No se versionan por contener evidencia derivada de capturas locales. Ejemplos:

- [Directo frames](../outputs/p13a/visual/frames/state-7.png).
- [Directo legacy y velocidad desconocida](../outputs/p13a/visual/legacy/state-5.png).
- [Simulación](../outputs/p13a/visual/simulator/state-1.png).
- [Replay real con tres slots](../outputs/p13a/visual/real/state-5.png).
- [Replay sintético con slots 1 y 3](../outputs/p13a/visual/synthetic/state-5.png).
- [Procedencia desconocida](../outputs/p13a/visual/unknown/state-2.png).
- [API de diagnóstico no disponible](../outputs/p13a/visual/simulator/api-error-panel.png).
- [Recuperación HTTP](../outputs/p13a/visual/simulator/api-recovery-panel.png).
- [WebSocket interrumpido](../outputs/p13a/visual/simulator/ws-disconnected.png).

## Archivos y aceptación

Modificados: README.md; backend/app/main.py; mqtt_capture/replay_app.py; frontend/index.html; frontend/css/styles.css; frontend/js/app.js; frontend/js/diagnostics.mjs; tests/test_frame_backend_integration.py.

Nuevos: frontend/js/runtime.mjs; tests/runtime.test.mjs; tests/test_frontend_runtime.py; tests/frontend_lab.py; docs/frontend-functional-p13a.md; docs/progress-p13a.md.

| Criterio | Evidencia |
|---|---|
| Fuente y controles correctos | Contrato probado sin broker, modelos JS, seis escenarios de navegador. |
| WS separado de salud/API/MQTT | Fallos independientes HTTP/WS y desconexión real del consumidor aislado. |
| Ausencia no equivale a cero | Pruebas de presentación y banco frames/legacy con silencio. |
| Modos anteriores conservados | Suites completas y replay real/sintético; 10 retenidos legacy siguen omitidos. |
| Diagnóstico sigue funcionando | 11 tests originales del panel y error/recuperación en navegador. |
| Fluidez | Medida local 9,232 Hz y cero excepciones; límite de alcance del benchmark indicado arriba. |
| Causa documentada | Inspección inicial y cambios operativos mínimos descritos. |

Implementación y verificación local terminadas. Pendiente validación manual del usuario antes de publicar; no se ha hecho commit/push. Los cuatro SHA-256 originales coinciden con las referencias anteriores; diff sin cambios en firmware, fixtures, geometría o algoritmos de adquisición. El desarrollo se detiene en P1.3a.
