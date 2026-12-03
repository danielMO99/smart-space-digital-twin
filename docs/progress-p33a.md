# P3.3a — Progreso

## Bloque 1: auditoría y núcleo

Repositorio original, Git limpio al inicio. Conservadas las capturas, firmware,
frontend y documentación P3.1/P3.2. Revisados contratos radar, MQTT, diagnóstico,
StateHub, ciclo de vida, OccupancyReplay y relojes RealClock/VirtualClock.
Regresión inicial: 278 Python superadas y 2 omitidas (se revisa el entorno).

Contrato ambiental alineado con `schema/version/device` del radar, metadatos de
origen opcionales. Registro cerrado, cero sensores por defecto, iluminancia lx,
validación estricta, estado por sensor, historial acotado y reloj inyectable.
Disponibilidad y validación separadas; INVALID se representa en last_message,
no sustituye FRESH/STALE ni borra última medición válida. Sin reglas energéticas.

Pendiente al cerrar este bloque: integración, pruebas, mediciones y documentación final.

## Bloque 2: integración y pruebas iniciales

API GET con no-store, watcher independiente de clientes, conexión MQTT compartida
con subscriptions exactas, escenarios sintéticos explícitos y control de procedencia.
Grabación v1 ampliada con topics ambientales exactos: bytes y formatos previos intactos.
Replay usa el reloj fuente común para ambiente/ocupación; los mensajes ambientales
se encaminan fuera del motor P3.1. La recepción MQTT de replay no duplica el estado.

77 pruebas nuevas sin broker superadas. Primera regresión detectó el acceso a msg.topic
antes del bloque de contención y una expectativa 404 de P3.2 que ya no aplica.
Se corrige el acceso y se sustituye la expectativa por API vacía + POST 405.
No se elimina la prueba ni se modifica el motor. La integración aislada detectó que
la allowlist del publicador/broker también necesitaba ampliar sus topics exactos.
Se conserva la prohibición de comandos, retain y brokers externos en replay.
ESPHome instalado confirmado como 2026.6.5; revisados sensor.py y publicación ALS.

## Bloque 3: grabación, replay y regresión

PlaybackClock conserva pausas y cambios de velocidad sin usar tiempo real en los
motores virtuales. Reinicio limpia el estado ambiental. Se comprueba replay a
0,5×, 1×, 10× y 100×, y pausa/cambio 10×→100× en una sesión MQTT real aislada.
21 pruebas MQTT de la suite completa superadas; otras 2 nuevas verifican captura
ambiental/combinada con Recorder conectado al broker y replay de sus bytes exactos.
Al cerrar Recorder se conserva el evento de desconexión: último valor histórico
permanece y el operativo es null. Se corrigió la expectativa inicial de la nueva
prueba para exigir precisamente esa semántica, sin eliminar ni debilitar regresiones.

Resultados finales:

| Grupo | Resultado |
|---|---:|
| Python sin broker (unitarias + integración local) | 361 superadas |
| MQTT aislado | 23 superadas (21 suite + 2 de captura añadidas después) |
| JavaScript | 92 superadas |
| Total | **476 superadas** |
| Navegador P3.2 | 46 comprobaciones, 0 excepciones |
| Resoluciones | 1920×1080, 1366×768, 768×1024, 390×844 |
| Diff | git diff --check satisfactorio |

Se conservan las 386 pruebas anteriores, con una expectativa de API actualizada:
P3.2 esperaba 404 en /api/environment; ahora exige lista vacía por defecto y POST 405.
81 casos Python y 9 MQTT nuevos. Las dos omisiones iniciales desaparecen usando
SMARTSPACE_XTENSA_CXX y las rutas de capturas locales del entorno documentado.
La aserción C++ previa compila su unidad de prueba; no compila ni modifica el firmware.
Continúa el aviso ya conocido Starlette/httpx, sin introducir dependencias nuevas.

Fixture de replay: 164 mensajes, 166 registros, 0 errores, 0 omitidos en dry-run.
SHA256 de captura sintética combinada:
`ce545e7f34fd2d6f94106ce42e45f1f624be80ba67d5b14454bf28b971e8fe54`.
SHA256 normalizado a velocidad 1:
`6a2ccad5f90d7248ccc45ff19a3a3a131d4d65e3c2ab61098b71fbdcef11cc9c`.
Las capturas originales no se modificaron; los tests comparan bytes/hash antes/después.

## Bloque 4: rendimiento y revisión

Dos pasadas alternadas antes/después contra HEAD inicial d6c26b4, 60 frames a 11,24 Hz
por pasada y 3 mediciones ambientales añadidas después. Los 60 frames se aceptan en
cada pasada. WS mediana 109,341/107,441 ms antes y 109,348/106,277 ms después.
Callback radar mediano 2,028/1,649 ms antes y 1,872/1,653 ms después. HTTP ocupación
~0,4 ms mayor después. El p95 WS aumenta en una pasada y no en la otra: variabilidad
local, no prueba estadística. Memoria trazada pico ~384–402 KB antes y ~428–430 KB después.
El callback ambiental mediano es 0,324/0,395 ms; API ambiental ~10–11 ms con trazado activo.

Se documentan el microbenchmark adicional y los números completos en
`environment-performance-p33a.json`. Los scripts reproducibles quedan en tests/.
20.000 muestras virtuales a 2 s verifican historial de 16 y frecuencia de 32 instantes
acotados. No son un ensayo real de 11 h ni certificación de la Raspberry Pi 5.
No se observa degradación sostenida de la cadencia radar en estos escenarios locales.

## Bloque 5: incidencias del entorno y cierre

- El sandbox bloqueaba el socket interno de TestClient en Windows. El benchmark fue
  interrumpido mediante su sesión y repetido fuera del sandbox con MQTT prohibido en
  el microbenchmark. No hubo conexión al broker de producción.
- La revisión automática rechazó detener dos PID fijos sin comprobar de nuevo su
  identidad. Se resolvió con la cancelación de la sesión propia, sin terminar procesos ajenos.
- Una lectura de archivo con encoding local produjo caracteres mal decodificados en
  replay.py; se corrigió a UTF-8 y se revisó el diff antes de las pruebas finales.
- La unidad C: llegó a 0 bytes libres durante una repetición. Se descartó esa ejecución
  fallida, se eliminaron exclusivamente temporales propios de pytest y el perfil
  headless de esta tarea (rutas verificadas), y se repitieron las baterías con éxito.
  El margen libre sigue siendo pequeño (~45 MB al cierre de esa revisión).
- La allowlist del broker y los dobles de pruebas previos requirieron compatibilidad
  explícita; se corrigió el código sin cambiar las pruebas antiguas de replay.

Documentación P3.1/P3.2 conservada. Diff confirma sin cambios en backend/app/occupancy,
frame_acquisition.py, radar_normalizer.py, mqtt_capture/occupancy.py, firmware/,
frontend/ ni config/room.json. No cambios de UART, geometría, frecuencia radar,
políticas de ocupación o diseño de interfaz. No commit/push ni despliegue.

No hay validación física VEML7700. Quedan pendientes en P3.3b la placa/cableado real,
compilación/ensayo de la propuesta YAML, cadencia real, rangos, fallos I²C y MQTT,
y medición en Pi5. Continúa pendiente la validación física exhaustiva de ocupación y P2.
La propuesta YAML es documental; no está incluida en el firmware activo.
Se detiene el desarrollo al finalizar P3.3a, a la espera de validación del usuario.

## Archivos creados y modificados

Modificados (10):

- `.env.example`
- `README.md`
- `backend/app/main.py`
- `backend/app/mqtt_consumer.py`
- `backend/app/radar_bridge.py`
- `mqtt_capture/isolated_broker.py`
- `mqtt_capture/record.py`
- `mqtt_capture/replay.py`
- `mqtt_capture/replay_app.py`
- `tests/test_occupancy_dashboard.py`

Creados (28):

- `backend/app/environment/__init__.py`
- `backend/app/environment/acquisition.py`
- `backend/app/environment/config.py`
- `backend/app/environment/fixtures.py`
- `backend/app/environment/models.py`
- `backend/app/environment/state.py`
- `backend/app/environment/validation.py`
- `config/environment.example.json`
- `docs/contracts/environment-api-v1.not-configured.json`
- `docs/contracts/environment-api-v1.synthetic.json`
- `docs/contracts/environment-api-v1.waiting.json`
- `docs/contracts/environment-measurement-v1.examples.json`
- `docs/contracts/environment-measurement-v1.schema.json`
- `docs/environment-acquisition-p33a.md`
- `docs/environment-performance-p33a.json`
- `docs/progress-p33a.md`
- `docs/veml7700-p33b.proposed.yaml`
- `mqtt_capture/environment.py`
- `mqtt_capture/environment_topics.py`
- `mqtt_capture/playback_clock.py`
- `tests/environment_benchmark.py`
- `tests/environment_capture_fixture.py`
- `tests/environment_live_benchmark.py`
- `tests/fixtures/environment/README.md`
- `tests/fixtures/environment/p33a-combined.synthetic.mqtt.jsonl`
- `tests/test_environment.py`
- `tests/test_environment_mqtt.py`
- `tests/test_environment_replay.py`


La arquitectura, contrato JSON/Schema, MQTT, configuración inicial, ejemplos API,
escenarios, evidencias, rendimiento, YAML futuro, comandos manuales y límites están
reunidos en `environment-acquisition-p33a.md` y sus archivos enlazados. La hoja de ruta
README queda actualizada a P3.3a implementada, P3.3b/P3.3c sin iniciar y P4 futuro.
