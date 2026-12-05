# P3.3c — Dashboard ambiental e integración visual multisensor

Implementación técnica del 05-12-2026. **Adelantada respecto a P3.3b por disponibilidad
del hardware:** el VEML7700 todavía no está conectado ni validado físicamente.
Todas las mediciones de las evidencias nuevas son sintéticas. La respuesta real sin
sensores validada previamente por el usuario se conserva, incluido `sensors: []`.

## Diseño

Se mantienen HTML/CSS/JavaScript nativos, superficies industriales oscuras y SVG.
El panel **Condiciones ambientales** acompaña a ocupación; cada sensor configurado
tiene su propia tarjeta. No se promedian iluminancias ni se elige una como valor de
toda la habitación. Diagnóstico y controles sintéticos son desplegables. En móvil,
los paneles operativos aparecen como ocupación → ambiente → plano → históricos.
Se conservan los KPI, objetivos, filtros, trayectorias, inspección espacial, diagnóstico
radar, transiciones y controles anteriores. El diagnóstico ambiental no escribe en ellos.

![Escritorio con datos sintéticos](assets/environment-p33c/dashboard-1366x768.png)

![Móvil con datos sintéticos](assets/environment-p33c/dashboard-390x844.png)

Las tarjetas muestran magnitud, sensor, lux vigente, estado, antigüedad, intervalo,
TTL y procedencia. Un último mensaje rechazado se muestra separadamente; no invalida
por sí solo una lectura que el backend todavía declara vigente. Sin sensores aparece
**«Sin sensores ambientales configurados»** y no se generan tarjetas ni un gráfico vacío.
La conexión de adquisición no acredita una conexión física del VEML7700.

## Arquitectura y contrato

```text
Fuente real / fixture explícita / replay
  → validación y estado ambiental P3.3a, sin cambios
  → GET /api/environment
  → comprobación de envoltura HTTP / contrato de presentación
  → tarjetas por sensor + historial original acotado + diagnóstico

GET /api/occupancy → dashboard P3.2 → observaciones de comparación temporal
WebSocket → plano y trayectorias existentes, independientes
```

- `environment.mjs`: comprobación estructural de respuestas, etiquetas, formato,
  selección de ventana y observaciones de ocupación acotadas. No valida mensajes de
  dispositivos ni calcula TTL, disponibilidad o decisiones alternativas.
- `environment-ui.mjs`: DOM por sensor montado una vez; conserva foco y desplegables,
  actualiza textos y paths SVG, libera sondeo/observador/temporizadores en `pagehide`.
- `occupancy-ui.mjs`: callback aditivo de instantánea válida/fallo; no cambia el motor.
- `main.py`: cabeceras de identidad de evaluación y control de fuente sintética.
- `environment/simulation.py`: productor optativo en memoria que reutiliza los
  escenarios y payloads P3.3a; ingiere a través del adaptador ambiental real.

La API JSON v1 mantiene su contrato. Se consumen `source`, `evidence_kind`, `session_id`,
`time_basis`, `evaluated_at_ns`, `status`, `acquisition_connected`, `unknown_messages`
y `sensors`. Por sensor: `sensor_id`, `device`, `quantity`, `unit`, `value`, `status`,
`age_s`, `last_valid`, `expected_interval_s`, `ttl_s`, `configuration`, `diagnostics`,
`history`. Referencias: [adquisición P3.3a](environment-acquisition-p33a.md),
[schema de mensaje](contracts/environment-measurement-v1.schema.json) y
[ejemplo de API](contracts/environment-api-v1.synthetic.json).

Extensiones aditivas justificadas:

- `X-Environment-Evaluation`: cambia al reemplazar la instancia ambiental, incluso
  si se reinicia la misma captura. Evita mezclar evaluaciones con el mismo `session_id`.
- `X-Smartspace-Timeline`: identidad compartida en ambas APIs, regenerada si cambia
  cualquiera de los motores. Se exige además igualdad de `time_basis` para comparar.
  No se comparan identificadores de arranque del radar con identificadores de captura.
- `/api/runtime` añade `environment_simulation: true` **solo** cuando existe una fuente
  ambiental sintética explícita. Las respuestas habituales anteriores se conservan.
- `POST /api/simulation/environment`: solo acepta operaciones sobre esa fuente.
  En real, replay o simulación sin fixture devuelve 409; no tiene cliente MQTT ni
  ruta de publicación física. `POST /api/environment` continúa devolviendo 405.

La arquitectura visual usa `quantity` y `unit`, no un identificador fijo. Solo se
grafica iluminancia implementada. Hay etiquetas preparadas para temperatura, humedad,
CO₂ y potencia; admitir esas magnitudes en backend requerirá ampliar sus contratos
y pruebas. No se crean sensores ni tarjetas de esas magnitudes.

## Estados y comunicación

| Situación | Presentación |
|---|---|
| `not_configured`, lista vacía | Sin sensores configurados; ninguna tarjeta |
| `waiting` | Esperando mediciones, valor `—` |
| `fresh`, incluido valor 0 | Valor numérico en lx, estado Vigente |
| `stale` | Caducada, valor vigente `—`, última válida explícitamente histórica |
| `disconnected` | Adquisición desconectada, valor vigente `—` |
| Mensaje inválido/duplicado/retenido/fuera de orden | Aviso independiente y diagnóstico; no renueva la lectura |
| HTTP fallido/malformado/lento | API no disponible; valor y edad actuales desconocidos |
| Recuperación | Solo una nueva respuesta válida restituye la presentación vigente |

Sondeo serial con intervalo de **1000 ms después de finalizar cada petición**, próximo
a 1 Hz con respuestas rápidas. Configurable mediante `interval` en `mountEnvironment`
(mínimo 250 ms). Es suficiente para el intervalo previsto de 2 s y evita sondear a la
cadencia del radar. Timeout de 2 s; además, a los 3,5 s sin confirmación válida se retira
la presentación vigente. Este límite es de transporte HTTP, **no un TTL del sensor**.
La edad y la caducidad siempre se toman del backend. Durante una pausa siguen llegando
respuestas HTTP válidas pero no se avanza el tiempo virtual localmente.

Se reutiliza `poll` serial: aborta peticiones vencidas, ignora sus respuestas tardías,
no superpone solicitudes y reintenta. Se rechazan números de petición anteriores y
regresiones del reloj dentro de la misma evaluación. Un cambio de evaluación admite
un reloj reiniciado y reemplaza el historial. No se usa un fallo como cero lux.

## Historia y comparación temporal

Ventanas de **1, 5 y 15 minutos**, inicialmente 5. El eje temporal termina en
`evaluated_at_ns`, no en `Date.now()`. Se dibujan exclusivamente puntos de `history`
con `kind: measurement`. Sin interpolación, suavizado ni muestras fabricadas por HTTP.
Las repeticiones de una respuesta reemplazan la misma instantánea; no duplican datos.

Los eventos `discontinuity` delimitan franjas hasta la próxima medición original:
ámbar para `ttl_expired`, rosa para otras razones. Una discontinuidad y recuperación
en el mismo instante se representa como marca de un píxel. Los espacios anteriores
a la primera entrada son desconocidos. La leyenda informa del inicio disponible y
si se ha alcanzado la capacidad configurada. Cero permanece en el eje de 0 lx.

El navegador mantiene solo el historial del backend: por defecto **256 entradas por
sensor**, máximo contractual 10.000 y 32 sensores. No concatena respuestas ni persiste.
Por tanto, una ventana de 15 min **no garantiza 15 min de cobertura**: a 2 s, 256
mediciones cubren aproximadamente 8,5 min, menos si hay eventos de discontinuidad.
No se amplía silenciosamente la configuración para rellenar la ventana.
La preparación de puntos/discontinuidades es lineal en el número de entradas.

La comparación de ocupación usa observaciones HTTP ya obtenidas por P3.2 (~2 Hz),
sin consultas adicionales. Se limitan a 2.000 observaciones y 900 s del reloj fuente.
Se muestran puntos de ocupación estimada y disponibilidad de evidencia, sin extender
estados entre consultas ni rellenar huecos. Los colores tienen leyenda textual.

Solo se superponen con cabecera de reloj común e igual base temporal. El replay
combinado cumple esta condición; las fixtures ambientales usan `fixture_virtual`
y la ocupación simulada usa `backend_monotonic`: se informa que no pueden alinearse.
Si una API falla se retira la comparación verificada. Las tarjetas siguen siendo
independientes. Los cambios de sesión/evaluación limpian observaciones anteriores.
La vista no atribuye causalidad a cambios simultáneos de ocupación e iluminancia.

![Replay combinado real de la aplicación, captura sintética](assets/environment-p33c/actual-replay-timeline.png)

## Diagnóstico

Cada desplegable incluye identidad, magnitud, unidad, procedencia, recibidas, aceptadas,
inválidas, duplicadas, fuera de orden, retenidas, discontinuidades de secuencia,
frecuencia observada, último resultado/motivo e intervalo/TTL. Edad y disponibilidad
permanecen visibles en la tarjeta. `null` es desconocido, nunca cero. Las discontinuidades
de secuencia no se presentan como una cuenta completa de todos los fallos físicos;
los otros eventos se conservan en el historial. MQTT conectado no prueba salud I²C.

## Simulación

Se habilita exclusivamente al arrancar con `SMARTSPACE_SOURCE=simulator` y
`SMARTSPACE_ENVIRONMENT_FIXTURE` conocido. Sin esa opción el simulador de radar no
crea iluminancia. Todos los sensores configurados conservan controles separados.

El endpoint recibe `sensor_id`, `action` y opcionalmente `value`. Acciones:
`value`, `darkness`, `low`, `high`, `rising`, `falling`, `step`, `invalid`,
`loss_recovery`, `loss`, `recover`. Solo las acciones de inspección pertinentes
aparecen como botones; las demás permiten ensayos explícitos desde la API local.
`value` rechaza valores negativos/no finitos/booleanos y exige valor; desconocidos
devuelven 404, solicitudes malformadas 422. La fuente pasa por `ingest`, validación,
contadores y gestión ambiental P3.3a. No modifica la visualización directamente.

Los escenarios P3.3a son finitos; al terminar caducan si no se reciben más muestras.
`value` y `recover` generan una fuente periódica con el intervalo configurado.
`loss` deja de emitir; el backend declara la caducidad en su TTL. No modifica MQTT.
Pausa/reanudación y velocidad siguen los controles existentes de simulación. Durante
pausa una orden queda preparada pero no produce mediciones hasta reanudar.

![Cero lux desde el productor sintético real](assets/environment-p33c/control-darkness.png)

## Replay

Se conserva el planificador y el aislamiento de P3.3a. Radar solo no crea medidas
ambientales; ambiente solo no crea ocupación; combinado respeta distintas frecuencias.
Las pruebas existentes verifican 0,5×, 1×, 10× y 100×, pausa, cambio 10×→100× y reset.
La nueva integración navegador/API/MQTT verifica la aplicación completa a 1× y 10×,
igualdad del JSON ambiental final y congelación en EOF. La fixture conserva sus bytes.

No se añaden controles nuevos de pausa/velocidad/reinicio de replay en el producto:
se conserva el botón de inicio y `--speed`; los métodos Python existentes de
`ReplaySession` cubren pausa/reanudación/velocidad. Reiniciar la aplicación o una
evaluación crea una identidad nueva. El plano conserva su reloj de recepción anterior;
la comparación ambiental usa el reloj fuente compartido con ocupación.

## Rendimiento y validación

Resultados: **382 Python + 23 MQTT aisladas + 131 JavaScript = 536 superadas**.
No se elimina ni debilita ninguna prueba previa. Navegador: 29 escenarios ambientales,
9 comprobaciones contra productor sintético real, 4 contra replay completo y 46 de
regresión P3.2: **88 comprobaciones, 0 excepciones JavaScript**. Validación en
1920×1080, 1366×768, 768×1024 y 390×844: sin desbordamientos, escala del plano
conservada, foco/desplegables persistentes, etiquetas nativas y gráficos legibles.

Comparación local con el frontend P3.3a conservado, mismo banco radar y Edge headless,
12 s tras calentamiento. No es un ensayo estadístico ni una certificación de Pi5.

| Métrica | P3.3a | P3.3c |
|---|---:|---:|
| Frames WS observados | 111 | 112 |
| Intervalo WS medio (ms) | 108,612 | 107,875 |
| Tiempo medio del manejador WS (ms) | 0,689 | 0,685 |
| Consultas HTTP totales / 12 s | 48 | 60 |
| Consultas ambientales / 12 s | 0 | 12 |
| Tiempo total tareas navegador (s) | 0,498 | 0,538 |
| Tiempo layout acumulado (s) | 0,0895 | 0,0963 |
| Heap JS al inicio / final (MB decimales) | 2,61 / 6,18 | 2,37 / 6,24 |

Las mediciones muestran una cadencia espacial similar y el coste esperado de ~1
consulta adicional/s. El manejador WS incluye render espacial; el tiempo total de
tareas/layout incluye los paneles. Heap sin forzar GC no permite inferir una fuga.
Prueba de 20.000 muestras virtuales (11,1 h a 2 s) conserva 16 entradas configuradas;
20.000 consultas frontend no crean muestras extra. La serie de comparación también
se prueba por tamaño y tiempo. No se reconstruye el plano por medición ambiental.
Evidencia numérica: [environment-performance-p33c.json](environment-performance-p33c.json).

## Comandos PowerShell de validación manual

Desde la raíz indicada, en una terminal. Un worker. Detener cada servidor con Ctrl+C
antes de cambiar de escenario. Estos comandos no usan el broker de producción.

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$env:SMARTSPACE_SOURCE = 'simulator'
$env:SMARTSPACE_ENVIRONMENT_CONFIG = '[]'
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir `http://127.0.0.1:8000`. Verificar ausencia de tarjetas ambientales y funcionamiento
del plano. En otra terminal:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/environment' | ConvertTo-Json -Depth 20
Invoke-RestMethod 'http://127.0.0.1:8000/api/occupancy' | ConvertTo-Json -Depth 20
```

Para WAITING, detener y volver a arrancar con registro pero sin fixture:

```powershell
$env:SMARTSPACE_ENVIRONMENT_CONFIG = Get-Content .\config\environment.example.json -Raw
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Para controles interactivos, detener y volver a arrancar:

```powershell
$env:SMARTSPACE_ENVIRONMENT_FIXTURE = 'low'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir el desplegable «Simulación ambiental». Aplicar 0 y 185,4; probar oscuridad,
alta, gradual, pérdida (>10 s virtuales) y recuperación. En otra terminal se puede
enviar el valor exacto al productor:

```powershell
$body = @{sensor_id='room_illuminance'; action='value'; value=185.4} | ConvertTo-Json
Invoke-RestMethod 'http://127.0.0.1:8000/api/simulation/environment' -Method Post -ContentType 'application/json' -Body $body
```

Para replay combinado, cerrar el servidor y ejecutar:

```powershell
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
$env:SMARTSPACE_ENVIRONMENT_CONFIG = Get-Content .\config\environment.example.json -Raw
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
& $python -m mqtt_capture.replay_app --input .\tests\fixtures\environment\p33a-combined.synthetic.mqtt.jsonl --mosquitto $mosquitto --acquisition frames --speed 1 --manual-start --http-port 8001
```

Abrir `http://127.0.0.1:8001`, iniciar replay, observar caducidad en t=12 s,
recuperación en t=15 s y final t=16 s. Repetir con `--speed 10` y comprobar reloj
congelado al finalizar. La captura dura 16 s; los puntos ocupan solo ese tramo de
la ventana inicial de cinco minutos. Cambiar a un minuto para inspeccionarlos mejor.

Pruebas reproducibles completas:

```powershell
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
$env:SMARTSPACE_ENVIRONMENT_CONFIG = '[]'
$env:SMARTSPACE_XTENSA_CXX = 'C:\Users\danie\.platformio\packages\toolchain-xtensa-esp-elf\bin\xtensa-esp-elf-g++.exe'
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
$env:SMARTSPACE_TEST_MOSQUITTO = $mosquitto
& $python -m pytest -q -p no:cacheprovider
& $python -m pytest -q -p no:cacheprovider -m mqtt
node --test tests/*.test.mjs
& $python -m tests.environment_dashboard_browser --launch-lab --output .\outputs\p33c-browser
& $python -m tests.environment_dashboard_browser --launch-synthetic --actual --url http://127.0.0.1:8034 --output .\outputs\p33c-simulation
& $python -m tests.environment_dashboard_integration --mosquitto $mosquitto --output .\outputs\p33c-replay
& $python -m tests.occupancy_dashboard_browser --launch-lab --output .\outputs\p33c-p32-regression
git diff --check
```

El compilador se usa para la unidad C++ previa, no para construir/flashear firmware.
Las capturas locales son entradas de solo lectura y no se publican en el repositorio.
El banco `environment_dashboard_lab` tiene endpoints de prueba `__environment` que
no forman parte de la aplicación de producto. Su representación live vacía es una
fixture de contrato, no una nueva conexión física; la prueba Python verifica también
el endpoint real con un adaptador de adquisición aislado.

## Límites y propuesta P3.3b

Pendientes: recepción del hardware, soldadura/cableado, verificación física de placa,
cadencia, ganancia/integración, rangos, fallos I²C, reconexión y rendimiento en Pi5.
Se conserva el firmware activo sin cambios. No hay persistencia histórica ni ensayo
de varias horas en tiempo real; las pruebas prolongadas son virtuales/acotadas.
La accesibilidad comprobada es estructural, de teclado y visual; no una auditoría
con lector de pantalla. La comparación tiene resolución HTTP, no sincronización
de la exposición física del sensor con cada informe radar.

Inicialmente integrar **un único VEML7700**. Configuración propuesta pendiente de
verificar físicamente: ESP32, SDA GPIO21, SCL GPIO22, dirección I²C 0x10, intervalo
2 s y TTL 10 s. Los dos módulos adquiridos previsiblemente comparten dirección;
no conectarlos simultáneamente al mismo bus sin una solución específica verificada.
Registrar el sensor real cargando `config/environment.example.json` en
`SMARTSPACE_ENVIRONMENT_CONFIG`, quitar `SMARTSPACE_ENVIRONMENT_FIXTURE` y usar el
modo real ya existente **solo durante la futura validación física autorizada**.
Debe coincidir `sensor_id/device/mqtt_node`, unidad lx y topic del publicador.
No se requiere otro dashboard: el registro real alimentará las mismas tarjetas.
La propuesta de firmware sigue en `docs/veml7700-p33b.proposed.yaml`, sin activar.

P4 deberá considerar ocupación estimada, iluminancia vigente, estado actual de la
luminaria, vigencia de sensores, histéresis, retardos, tiempo mínimo entre actuaciones,
control manual, políticas de respaldo e influencia de la luminaria sobre el sensor.
La iluminancia es la luz total recibida, no necesariamente luz natural. P3.3c no
clasifica luz suficiente/insuficiente ni incorpora umbrales, decisiones u órdenes.

P3.3c termina aquí; P3.3b y P4 no se han iniciado. Pendiente validación manual del usuario.
