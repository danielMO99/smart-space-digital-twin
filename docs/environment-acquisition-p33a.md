# P3.3a — Adquisición y gestión ambiental

## Estado y alcance

Implementación técnica sin VEML7700 físico. No existe validación física de este sensor.
El hardware pertenece a P3.3b. La validación inicial manual de P3.1/P3.2 es satisfactoria
según el usuario; siguen pendientes ausencias prolongadas, desconexiones y permanencia
estática larga. P2 mantiene aplazados UART independiente, geometría y multiobjetivo.

Repositorio original, referencia inicial limpia `d6c26b4f0d9d767cbb78ec2c7fc045b7fba3450f`.
No se alteran firmware, motor de ocupación, transformaciones, frontend ni capturas.
No se han realizado commits, push, despliegues, actuaciones ni conexiones al broker de
producción. Las pruebas MQTT usan instancias Mosquitto propias en loopback con puerto
aleatorio distinto de 1883, autenticación efímera y ACL de telemetría exacta.

## Arquitectura

```text
MQTT compartido ─┬─ radar/frame/v1 → adquisición radar → StateHub → ocupación P3.1
                └─ environment/<sensor>/illuminance/v1 → adaptador ambiental
                      → validación → registro cerrado → estado / diagnóstico / historial
                                                        └─ GET /api/environment
```

`backend/app/environment/` contiene modelos, configuración, validación, adaptador MQTT,
estado/diagnóstico e inyección explícita de fixtures. El diagnóstico reside en `state.py`
para compartir su lock e instantánea; no necesita una segunda jerarquía de clases.
El núcleo no depende de VEML7700 ni de ocupación. `acquisition.py` separa transporte de
`Measurement`. Una futura magnitud requiere contrato, validación y pruebas explícitas.
No se añaden magnitudes ficticias ni abstracciones de fusión.

Se reutiliza la conexión Paho de `MQTTConsumer`. El encaminamiento ambiental ocurre
antes del procesamiento radar y contiene sus propios errores. `radar_bridge.py` solo
inyecta el módulo ambiental al construir el consumidor; no cambia frecuencia, parsing,
publicación espacial, TTL radar ni reglas P3.1. Un watcher de 100 ms actualiza el estado
ambiental aunque no haya clientes. Las lecturas/API recalculan también en el instante
exacto de consulta. Un worker por instancia; RLock único para recepción/estado/snapshot.

## Contrato de dispositivo y envoltura backend

Se adopta `schema/version/device`, igual que el contrato radar, en lugar de mezclarlo
con `schema_version/device_id` del ejemplo conceptual. El JSON API mantiene la convención
`schema_version` del backend. Los dos contratos se versionan por separado.

Ejemplo **sintético**, no medición física:

```json
{"schema":"smartspace.environment.measurement","version":1,"device":"smartspace-esp32","sensor_id":"room_illuminance","quantity":"illuminance","value":185.4,"unit":"lx","boot_id":"example-session","seq":125,"measured_monotonic_us":250000000}
```

Obligatorios: schema, version, device, sensor_id, quantity, value, unit.
Opcionales: boot_id, seq y measured_monotonic_us; se omiten cuando no existen, no se
rellenan ni se envían como null. Sesión es un identificador de hasta 64 caracteres,
no obligatoriamente UUID, para admitir otros adaptadores. Seq/reloj son enteros entre
0 y 2^63−1. El reloj de origen no se compara directamente con el reloj del backend.
`measured_monotonic_us` significa instante monotónico de origen disponible de la muestra;
no se inventa una hora UTC ni el instante de exposición a partir de la recepción.

El backend añade `received_ns`, `received_utc`, `source`, `evidence_kind` y
`capture_session_id` en `last_valid`. No se aceptan esos campos en el payload.
`source` distingue live, simulator, synthetic y replay. `evidence_kind` es unknown salvo
fixtures explícitos o metadatos de captura synthetic/physical_capture. Live no equivale
a haber verificado físicamente un sensor. Una captura sin procedencia queda unknown.

Archivos verificables:

- [JSON Schema 2020-12](contracts/environment-measurement-v1.schema.json).
- [Ejemplos válidos, inválidos y bytes no UTF-8](contracts/environment-measurement-v1.examples.json).
- [API sin sensores](contracts/environment-api-v1.not-configured.json).
- [API configurada sin mediciones](contracts/environment-api-v1.waiting.json).
- [API sintética completa](contracts/environment-api-v1.synthetic.json).

El validador real prueba todos los ejemplos. Además del schema, exige JSON UTF-8 de
hasta 4096 bytes, claves únicas, enteros estrictos y números finitos representables;
rechaza booleanos numéricos, NaN, Infinity, unidades incompatibles, magnitudes desconocidas,
versiones no admitidas y campos ajenos. El schema no pretende limitar el rango físico
comercial del sensor. No se añadió una dependencia de validación JSON Schema al runtime.

## Registro y configuración efectiva

Por defecto `SMARTSPACE_ENVIRONMENT_CONFIG=[]`: no hay sensores ambientales operativos,
ni siquiera al simular el radar. El archivo [environment.example.json](../config/environment.example.json)
es una propuesta y no se carga automáticamente. Configuración de arranque, sin edición
en caliente ni endpoints de escritura. Cada fila tiene:

| Campo | Inicial | Límite/semántica |
|---|---|---|
| sensor_id | room_illuminance | único en la instancia |
| device / mqtt_node | smartspace-esp32 / esp32 | identidad payload / segmento topic |
| quantity / unit | illuminance / lx | única magnitud implementada |
| expected_interval_s | 2 | entre 0,001 y 86400 s |
| ttl_s | 10 | al menos intervalo esperado, hasta 86400 s |
| min_value / max_value | 0 / null | rango operativo configurado, no rango físico |
| history_capacity | 256 | 1–10000 entradas por sensor |

Máximo 32 sensores. Identificadores: `[A-Za-z0-9][A-Za-z0-9_-]{0,63}`. Registro cerrado:
los desconocidos incrementan un contador global y no crean estado. Device y sensor_id
deben coincidir con la configuración del topic. Varias iluminancias conservan sus propios
valores/TTL, sin promedios, selección automática, fusión o estimación espacial.

Cero y decimales válidos. Negativos inválidos. Sin máximo arbitrario: `max_value=null`
significa sin techo operativo añadido al requisito numérico finito. Si se configura
un rango, el valor exterior se rechaza; no se recorta. El rango físico dependerá de la
placa, ganancia, integración y compensación verificadas en P3.3b. Lux no estima confort.

## MQTT

Topic definitivo inicial:

`smartspace/esp32/environment/room_illuminance/illuminance/v1`

Patrón **documental**, nunca suscripción wildcard:
`smartspace/<mqtt_node>/environment/<sensor_id>/illuminance/v1`.
El sensor en el topic permite varios de la misma magnitud. Payload repite la identidad
para detectar contaminación de contratos. Se conserva `smartspace/esp32/radar/frame/v1`.
La suscripción ambiental usa exactamente los topics configurados, QoS 1. La propuesta
ESPHome publica QoS 1, retain=false. Grabador conserva QoS/retain/dup originales; replay
publica QoS 1 y nunca retain. La conexión legacy radar mantiene su suscripción previa.
No se han creado subscriptions ambientales genéricas ni publicaciones de comandos.

Los retenidos se validan para diagnóstico, pero jamás establecen evidencia actual:
su antigüedad no se conoce. Tampoco se renueva TTL por DUP MQTT (política conservadora),
seq repetida, reloj de origen repetido, mensajes fuera de orden o inválidos. Sin identidad
ni reloj de muestra, un payload semánticamente igual al último se trata como repetido.
Esta política evita falsa frescura, pero puede caducar una lectura constante de un
adaptador sin metadatos. Un payload distinto sin metadatos sí constituye recepción nueva;
no permite demostrar pérdidas, orden de origen o detectar toda repetición no consecutiva.
El futuro adaptador debe conservar la evidencia disponible, sin fabricar secuencias
como si fueran del sensor. MQTT DUP puede excluir una primera entrega retrasada: se
prioriza no presentar antigüedad desconocida como evidencia nueva.

Las secuencias se comparan dentro de la sesión. Cambio de boot_id permite reinicio;
un boot ya retirado se rechaza. Si antes había metadatos y desaparecen dentro de la
misma sesión, se rechaza la degradación. Sin boot_id, una regresión de seq/reloj no puede
confirmarse como reinicio: requiere reiniciar explícitamente la evaluación. Se recuerdan
hasta 64 sesiones; al agotarse se rechazan nuevas sesiones con motivo explícito, sin
crecimiento ilimitado ni olvidar sesiones antiguas que podrían regresar.

## Estados, reloj e historial

| Situación | status | value |
|---|---|---|
| Registro vacío | not_configured (nivel global), sensors=[] | no sensor |
| Configurado, ninguna válida | waiting | null |
| Válida y edad < TTL | fresh | valor, incluido 0 |
| Edad ≥ TTL | stale | null |
| Pérdida explícita del transporte | disconnected | null |
| Reconectado sin nueva válida | disconnected, motivo awaiting_new_measurement_after_reconnect | null |
| Último mensaje inválido | disponibilidad anterior + last_message.result=invalid | anterior solo si vigente |

INVALID se expresa como resultado de validación, no como sustituto de la disponibilidad.
Así un error no destruye una lectura válida ni oculta que ya está caducada. No se deduce
desconexión física por silencio ni disponibilidad física por conectar al broker.
`last_valid` conserva el histórico aun cuando `value=null`. `age_s` nunca equivale a
lux; cuando no existe lectura vale null. En desconexión se exige una medición nueva
para recuperar, aunque la histórica tuviera edad inferior a TTL.

TTL usa nanosegundos monotónicos inyectables. El historial deque acotado conserva
mediciones válidas y eventos de discontinuidad (TTL en su fecha exacta, salto de seq,
cambio de sesión, pérdida de adquisición). No hay interpolación, persistencia ni
prolongación artificial. Duplicados y snapshots no crean mediciones. La retención
por capacidad puede eliminar entradas antiguas; no significa cobertura completa.

Diagnóstico por sensor: recibidos, aceptados, inválidos, repetidos, retenidos, fuera
de orden, huecos de secuencia cuando hay seq, errores del adaptador, sesión, último
resultado, motivo de indisponibilidad, edad y frecuencia de las últimas 32 recepciones
aceptadas. Frecuencia null sin dos instantes distintos; se reinicia tras caducidad,
desconexión o cambio de sesión. Los huecos no prueban pérdidas MQTT ni fallos físicos.
Cero errores observados tampoco garantiza ausencia de errores.

## API y simulación explícita

`GET /api/environment`, snapshot coherente bajo lock, `Cache-Control: no-store`.
No cambia `/health`, `/api/diagnostics`, `/api/occupancy`, WebSocket ni diseño frontend.
Esqueleto sin sensor conectado por defecto (tiempo de evaluación ilustrativo):

```json
{"schema_version":1,"source":"live","evidence_kind":"unknown","session_id":null,"time_basis":"backend_monotonic","evaluated_at_ns":0,"status":"not_configured","acquisition_connected":null,"unknown_messages":0,"sensors":[]}
```

Extracto **sintético** (el ejemplo enlazado incluye configuración, histórico y diagnóstico):

```json
{"schema_version":1,"source":"synthetic","evidence_kind":"synthetic","session_id":"environment-fixture","sensors":[{"sensor_id":"room_illuminance","quantity":"illuminance","unit":"lx","status":"fresh","value":185.4,"age_s":0.8,"expected_interval_s":2.0,"ttl_s":10.0}]}
```

`SMARTSPACE_ENVIRONMENT_FIXTURE` activa solo en modo simulator un escenario explícito:
darkness, low, high, rising, falling, step, invalid, loss_recovery. Los eventos son
deterministas; oscuridad=0 es una muestra válida. loss_recovery incluye silencio,
caducidad y recuperación. Al terminar el escenario, continúa el tiempo virtual y la
medición caduca. Pausa y velocidad del simulador se respetan sin cambiar su generador
espacial. En modo live/replay, activar fixtures es error de arranque: no se mezclan.

## Grabación y replay

Se amplía el conjunto permitido de topics de capture v1; no cambia ninguna versión,
estructura de registro o archivo original. Modos legacy/frames/both conservados;
nuevos environment y combined (frames+environment). `--environment-topic` repetible
permite varios topics exactos. El límite de cabecera es 64 topics de telemetría,
sin comandos, comodines o inscripción automática en el registro del backend.

JsonlWriter/Recorder preservan bytes Base64, orden, UTC/monotónico de recepción, flags,
conexiones y eventos. La captura no necesita FastAPI ni el módulo de estado ambiental.
El replay CLI genérico tampoco depende del backend. `EnvironmentReplay` se usa para
la evaluación ambiental de la aplicación y es independiente de `OccupancyReplay`.

En replay combinado ambas evaluaciones avanzan con el offset monotónico de la captura,
incluido el silencio mediante el tick fuente existente. El driver ambiental ingiere
los bytes originales y sus flags, no los tiempos acelerados de llegada del broker.
El consumidor de replay observa MQTT para evidencia pero no vuelve a ingerir lux.
Los mensajes ambientales no se pasan al evaluador de ocupación. No se modifica P3.1.
El plano/diagnóstico radar conserva su reloj de recepción anterior; esta diferencia
preexistente se documentó en P3.2 y no se altera en este incremento.

PlaybackClock añade pausa/reanudación y cambio de velocidad del planificador, sin
contaminar el reloj fuente. Métodos Python de ReplaySession: pause(), resume(),
set_speed(). No se añade UI ni endpoints de control ambiental. La CLI conserva
`--speed` inicial. Reinicio: evaluación `EnvironmentReplay.reset()` o nueva instancia
de aplicación/replay; limpia historial, contadores y deduplicación. En EOF y pausa el
reloj ambiental permanece congelado. Si la captura incluye el cierre/desconexión
del grabador, ese evento deja el estado DISCONNECTED y conserva last_valid; no
significa desconexión física del sensor. No se completa TTL virtual con tiempo real.

Fixture versionada: [captura combinada sintética](../tests/fixtures/environment/p33a-combined.synthetic.mqtt.jsonl).
161 frames a 10 Hz y tres mediciones ambientales en 0, 2 y 15 s, duración 16 s.
Pruebas verifican expiración a 12 s, recuperación a 15 s, edad final 1 s y ocupación
independiente. Hashes/bytes originales permanecen iguales. Capturas anteriores pasan
las regresiones existentes. Tests offline a 0,5×/1×/10×/100×, pruebas MQTT en broker
propio y cambio 10×→100× con pausa. `20.000` muestras virtuales a 2 s comprueban memoria
acotada durante unas 11,1 h virtuales; no equivalen a 11 h de ensayo físico.

## Preparación física P3.3b

Verificados GPIO del YAML activo: UART LD2450 usa TX17/RX16. GPIO21 y GPIO22 no están
asignados en ese archivo; confirmar también la placa/cableado real antes de conectar.
Propuesta: I²C SDA21/SCL22, GND común, 3,3 V previa comprobación de la breakout concreta,
dirección 0x10, adquisición inicial 2 s y TTL 10 s. No cambia UART ni frecuencia radar.

Se revisaron `sensor.py`, `veml7700.cpp` y `const.py` de la instalación `.venv`: versión
2026.6.5 confirmada. SHA256 sensor.py:
`8d3f96e334a41eab3dc874dd060cca43fd290408eba4a0395c59a2f342823d6c`;
cpp: `6aa3d56383e4ca80ac6e88206b1241d625f3d1c317fe159ef3413e2c50223367`.
La documentación oficial confirma I²C, dirección 0x10 y modo automático. En baja luz
el ajuste de ganancia/integración puede tardar varios segundos: 2 s es intervalo
configurado, no garantía de cadencia física. TTL 10 s permanece provisional.
[ESPHome VEML7700](https://esphome.io/components/sensor/veml7700/),
[Vishay, hoja de datos](https://www.vishay.com/docs/84286/veml7700.pdf).

[Propuesta YAML separada](veml7700-p33b.proposed.yaml), no incluida en firmware activo,
no compilada ni flasheada. Un pequeño publicador on_raw_value genera contrato, sesión
y seq de callbacks válidos. La lectura ALS nativa no proporciona toda esa envoltura.
No se publica el reloj del callback como supuesto instante físico de exposición;
measured_monotonic_us se omite. La sesión ambiental es propia. El publicador usa la
conexión existente, QoS1/retain=false, sin alterar código radar. P3.3b deberá validar
compilación, errores de encolado, periodicidad real, reconexión y pérdidas I²C antes de
integrarlo; el resultado true de enqueue no prueba recepción en el backend.

## Motor energético futuro, fuera de P3.3a

P4 consumirá ocupación operativa, lux vigente/edad/disponibilidad/sensor y estado de
los equipos. Habitación ocupada no implica demanda de iluminación; desocupación no
implica cero lux; lux desconocido no equivale a oscuridad. La propia luminaria puede
alterar la lectura y una comparación simple con umbral puede oscilar. Se estudiarán
estado actual de luz, histéresis, retardos, políticas ante fallos y control manual.
Decisión energética y actuación serán capas distintas (MQTT, Node-RED, Home Assistant,
Zigbee2MQTT u otros). Aquí no hay reglas, IA, bases de datos, fusión ni órdenes.

## Pruebas y rendimiento

Ver [progreso y resultados](progress-p33a.md) y [evidencia numérica](environment-performance-p33a.json).
Las pruebas cubren los 36 casos solicitados: INVALID está en diagnóstico, y NOT_CONFIGURED
es el registro vacío. Pausa/velocidad/reinicio se prueban en reloj/driver y en sesión
MQTT; no implican controles nuevos en frontend. Sin sensor físico no se verifica
precisión, rango útil ni detección real de desconexión I²C.

Comparación local contra HEAD inicial, dos pasadas alternadas antes/después, mismo
Python/backend y 60 informes radar sintéticos a 11,24 Hz; después se añaden 3 mediciones
ambientales a ~0,51 Hz. WebSocket configurado 10 Hz. Se muestrean 50 estados y 10
consultas por endpoint. Tracemalloc activo: los tiempos incluyen su instrumentación.

| Métrica | Antes 1 / 2 | Después 1 / 2 |
|---|---:|---:|
| Informes radar aceptados | 60 / 60 | 60 / 60 |
| Mediana callback radar (ms) | 2,028 / 1,649 | 1,872 / 1,653 |
| Mediana callback ambiente (ms) | no aplicable | 0,324 / 0,395 |
| Mediana intervalo WS (ms) | 109,341 / 107,441 | 109,348 / 106,277 |
| p95 intervalo WS (ms) | 112,178 / 112,544 | 119,436 / 112,326 |
| Mediana HTTP ocupación (ms) | 10,244 / 10,404 | 10,635 / 10,819 |
| Mediana HTTP ambiente (ms) | no aplicable | 10,782 / 10,023 |
| Pico memoria trazada (bytes) | 401719 / 383883 | 430215 / 428434 |

Ocupación final OCCUPIED en todas las pasadas. No se observa degradación sostenida de
cadencia o pérdida de informes en este banco. Hay variabilidad de p95 y ~0,4 ms añadidos
a HTTP ocupación; no demuestra significación estadística ni certifica rendimiento Pi5.
Memoria es asignación Python trazada durante el ensayo, no RSS total ni prueba de fugas.
Microbenchmark adicional: 3×1500 callbacks, publicación+ocupación, 100 consultas por API,
con números completos en el JSON. La prueba larga virtual verifica límites estructurales;
queda pendiente un ensayo prolongado de tiempo real en el hardware destino.

## Comandos PowerShell de validación manual

Todos los siguientes escenarios son locales/sintéticos o replay aislado. No apuntan al
broker de producción ni flashean nada. Abrir una terminal adicional para consultar API.

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
$env:SMARTSPACE_SOURCE = 'simulator'
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
$env:SMARTSPACE_ENVIRONMENT_CONFIG = '[]'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/environment' | ConvertTo-Json -Depth 20
Invoke-RestMethod 'http://127.0.0.1:8000/api/occupancy' | ConvertTo-Json -Depth 20
```

Esperar sensors=[] y status=not_configured. Cerrar servidor con Ctrl+C. Para sensor
configurado pero sin datos (WAITING), reiniciar con:

```powershell
$env:SMARTSPACE_ENVIRONMENT_CONFIG = Get-Content .\config\environment.example.json -Raw
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Para escenario ambiental explícito, detener y reiniciar:

```powershell
$env:SMARTSPACE_ENVIRONMENT_FIXTURE = 'loss_recovery'
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
# Consultar /api/environment antes de 12 s, entre 12 y 15 s y despues de 15 s.
# Debe indicar source=synthetic; valor null durante STALE.
# Probar tambien darkness para comprobar value=0 y source=synthetic.
```

Replay combinado aislado, tras detener el servidor anterior:

```powershell
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
$env:SMARTSPACE_ENVIRONMENT_CONFIG = Get-Content .\config\environment.example.json -Raw
& $python -m mqtt_capture.replay --input .\tests\fixtures\environment\p33a-combined.synthetic.mqtt.jsonl --dry-run --virtual-clock
& $python -m mqtt_capture.replay_app --input .\tests\fixtures\environment\p33a-combined.synthetic.mqtt.jsonl --mosquitto $mosquitto --acquisition frames --speed 1 --http-port 8001 --start-delay 0 --manual-start
# Abrir http://127.0.0.1:8001 y usar el boton existente de inicio.
# Consultar http://127.0.0.1:8001/api/environment: source=replay, evidence_kind=synthetic.
# Al terminar, edad=1 s y valor=150.5 lx quedan congelados hasta cerrar/reiniciar.
# Repetir con --speed 10 o 100 en una instancia nueva.
```

Regresión completa (las variables auxiliares habilitan también las pruebas previas):

```powershell
$env:SMARTSPACE_SOURCE = 'simulator'
Remove-Item Env:SMARTSPACE_ENVIRONMENT_FIXTURE -ErrorAction SilentlyContinue
Remove-Item Env:SMARTSPACE_ENVIRONMENT_CONFIG -ErrorAction SilentlyContinue
$env:SMARTSPACE_TEST_MOSQUITTO = $mosquitto
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
$env:SMARTSPACE_XTENSA_CXX = 'C:\Users\danie\.platformio\packages\toolchain-xtensa-esp-elf\bin\xtensa-esp32-elf-g++.exe'
& $python -m pytest -q
& $python -m pytest -m mqtt -q
node --test tests/*.test.mjs
git diff --check
$evidence = Join-Path $PWD ('outputs\p33a-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
& $python -m tests.occupancy_dashboard_browser --launch-lab --url http://127.0.0.1:8123 --output $evidence
```

No se necesitan nuevas dependencias. El benchmark reproducible está en
`tests/environment_live_benchmark.py` (argumentos: repositorio, mosquitto, JSON de salida),
y el microbenchmark en `tests/environment_benchmark.py` (argumento: repositorio).

## Limitaciones y siguiente incremento

P3.3a se detiene aquí a la espera de validación del usuario. P3.3b propuesto:
verificar breakout/alimentación y cableado, validar el YAML sobre 2026.6.5, integrar
la publicación con contadores de errores, observar rango/cadencia reales, comprobar
cero/baja/alta luz y recuperación I²C/MQTT, ajustar TTL con evidencia, medir impacto
real sobre radar y revisar posición/reflejos. No se ha iniciado P3.3b ni P3.3c.
Las restricciones conservadoras sin metadatos, los 64 boot IDs y el almacenamiento
acotado son límites explícitos; el sistema no promete conocer edad física ni pérdidas
cuando el origen no las proporciona. Persistencia, dashboard ambiental, controles
energéticos y actuaciones quedan fuera de este incremento.
