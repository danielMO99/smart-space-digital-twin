# P1.3c — Trayectorias recientes e inspección espacial

Implementación del 29 de noviembre de 2026 sobre P1.3b (`8451969`). Validación automática local completada; la revisión manual con objetivos físicos sigue pendiente porque el radar está desconectado. No se ha calibrado, filtrado, interpolado ni predicho ninguna posición. No se ha realizado commit, push, despliegue o conexión al broker de producción.

## Uso y presentación

La sección «Inspección espacial» permite mostrar el histórico (activado inicialmente), elegir 5, 10, 15 o 30 segundos (10 por defecto), mostrar solo puntos y limpiar. Cada slot conserva su color; tres niveles de opacidad distinguen muestras recientes y antiguas. Los círculos numerados siguen representando exclusivamente el estado vigente; los puntos pequeños y trazos son historia. Ocultar trayectorias no detiene la recepción ni borra el histórico.

Los filtros de slots ocultan también sus trayectorias, conservando los datos y tarjetas. Las posiciones exteriores se conservan para el recuento y la inspección, pero no se dibujan ni se proyectan sobre el borde. Una salida y posterior entrada cortan el trazo. Las referencias opcionales están agrupadas en un desplegable: frontal +Y local, origen, cuadrícula global, coordenadas originales y medidas derivadas.

Un slot no es una identidad persistente. Puede ser reasignado a otro objetivo incluso sin discontinuidad observable. Los segmentos solo conectan observaciones consecutivas aceptadas; no acreditan identidad ni recorrido físico entre ellas. El modo de puntos permite ver exclusivamente los vértices recibidos. No hay suavizado ni puntos calculados entre observaciones.

## Histórico, discontinuidades y relojes

`spatial.mjs` mantiene tres buffers en memoria del navegador. Retención máxima: 30 s y 600 muestras por slot (1800 en total). La ventana seleccionada filtra ese buffer; no cambia adquisición ni frecuencia WS. Al superar la capacidad se descarta lo más antiguo y se informa en pantalla. Una tasa superior a 20 observaciones/s por slot puede alcanzar el límite antes de 30 s. No hay disco, base de datos ni almacenamiento entre recargas.

| Situación | Comportamiento |
|---|---|
| Frames | Identidad `boot_id + seq`; redistribuciones del mismo informe no añaden muestras ni rejuvenecen las anteriores. |
| Identidad insegura | No se añade al histórico; incluye secuencias fuera del rango entero seguro de JavaScript. El marcador vigente conserva el contrato previo. |
| Ausencia de un slot, telemetría no vigente, corte WS | Interrumpir continuidad; los marcadores/inspector se invalidan según P1.3a y el histórico envejece por separado. |
| Silencio entre observaciones >2 s | Nuevo tramo, sin unión con el anterior. Es una política de presentación, no un nuevo umbral diagnóstico. |
| Salto de secuencia | Nuevo tramo. Política conservadora: incluso si el salto se debe a descarte/decimación de estados WS, no se reconstruyen informes omitidos. |
| Nuevo boot, retroceso de seq/rx_us, cambio de fuente/captura/sesión detectable | Vaciar histórico e identidad anterior. |
| Reinicio de replay | Vaciar ante retorno a waiting/delay o retroceso de identidad/reloj. |
| Limpieza manual | Vaciar muestras, conservando la deduplicación del último informe para no recrearlo desde una copia WS. |
| Simulación | Usar timestamp del estado para deduplicar; un retroceso abre sesión nueva. Pausa/reanudación separan tramos. |
| Legacy | No dispone de identidad atómica: conservar solo cambios de coordenadas y cortar por ausencia, desconexión o silencio. Una medición nueva idéntica no puede distinguirse de una redistribución; no se afirma sincronía entre campos. |

La ventana usa siempre `performance.now()` de recepción del navegador. En replay, 10 s significan 10 s de observación real del navegador, no 10 s del archivo. Se muestra por separado el intervalo de `rx_us` representado, cuando existe. A mayor velocidad puede haber más saltos y menos segmentos continuos: no se inventan las muestras que el WS no entrega. El valor de velocidad radial conserva sus unidades originales; no se multiplica por la velocidad del replay.

Durante una pausa del flujo no se duplican estados congelados, el histórico expira y la reanudación no une a través del silencio. El replay existente ofrece inicio y velocidad de arranque, **no una API ni botones de pausa/reanudación**. No se ha añadido ese control. Las pruebas de pausa abarcan los controles reales del simulador, interrupciones/repeticiones del flujo y una fase pausada en la fixture de navegador; no acreditan un control de pausa del reproductor que no existe. Cambiar la velocidad de un ensayo real requiere arrancar otra instancia aislada con `--speed`.

## Geometría y significado de las medidas

Se conserva sin cambios la transformación backend: para coordenadas locales en metros, `gx = ox + cos(θ)·x − sin(θ)·y`, `gy = oy + sin(θ)·x + cos(θ)·y`; θ es rotación antihoraria. El frontend sigue usando `geometry.mjs` para proyectar globales al SVG, con Y hacia arriba y escala idéntica en ambos ejes.

Las bases del radar son lateral `(+cos θ, +sin θ)` y frontal `(-sin θ, +cos θ)`. Para el desplazamiento global respecto al radar:

- Distancia planar: norma euclídea, en metros; no distancia 3D verificada.
- Lateral: producto escalar con +X local, positivo hacia ese eje; no error de medición.
- Frontal: producto escalar con +Y local.
- Ángulo: `atan2(lateral, frontal)` en grados, positivo hacia +X local; no disponible en el origen.
- Locales originales: únicamente `acquisition.report.slots[].x_mm/y_mm` de un informe vigente. Simulación, legacy o informes sin originales indican «No disponible»; no se reconstruyen ni etiquetan proyecciones derivadas como originales.

El eje es una referencia geométrica, no un cono de cobertura. La habitación, la instalación y las posiciones no cambian. Las pruebas comprueban signos, unidades, origen y rotación; el banco genera globales mediante el `process_frame` real y contrasta DOM con originales y distancia. No hay una referencia física sincronizada para estimar precisión ni corregir la desviación lateral observada por el usuario. Eso sigue siendo P2.

## Validación funcional y visual

| Batería | Resultado |
|---|---|
| Python existente, incluidas capturas locales y compilación C++ opcional | 215 pasadas; 12 MQTT excluidas en esta ejecución. |
| MQTT con Mosquitto propio y capturas locales | 12 pasadas. |
| JavaScript | 44 pasadas: 26 existentes y 18 nuevas. |
| Regresión de navegador P1.3b | 40 comprobaciones, sin excepciones JS. |
| Banco espacial | Duplicados, limpieza, 0/1/2/3 slots y 1+3, desaparición/reaparición, filtros, exteriores, boot/reinicio, fuentes, pausa, velocidades 0,5/2/10, expiración, fallos HTTP/WS y recuperación superados. |
| Responsive | 1920×1080, 1366×768, 768×1024 y 390×844, sin desbordamiento horizontal y con escalas SVG X/Y iguales. |
| Integración backend y navegador | Simulación, MQTT frames, MQTT legacy, replay físico 10×, fixture sintética 0,5× y replay legacy de procedencia desconocida 50×; todos con histórico observado, 18 paths y sin excepciones. |
| Memoria acotada | 10 000 informes con tres slots: máximo 600 muestras/slot; expiración temporal y limpieza verificadas. |

Las capturas del banco espacial son **fixtures sintéticas**, incluso cuando la interfaz ejercita rótulos de «Directo» o «Captura real». La evidencia de replay de archivos reales está separada en `outputs/p13c/integration/real/`. El warning conocido de Starlette/httpx permanece; no se cambian dependencias por este incremento.

## Rendimiento

Se reutilizan grupos SVG y 18 paths de histórico (tres grupos de edad, líneas y puntos, para tres slots). Se actualizan atributos, sin reconstruir el árbol por frame. La limpieza temporal usa el watchdog existente de 500 ms; no se añaden timers ni consultas de diagnóstico. La frecuencia WS configurada sigue en 10 Hz.

La comparación utiliza Edge headless, 1366×768, tres slots y el mismo banco HTTP/WS a aproximadamente 10 Hz. Se alternan tres pasadas de P1.3b y tres de P1.3c, con calentamiento suficiente para llenar la ventana inicial de 10 s y 12 s de medición por pasada. Una pasada adicional usa ventana de 30 s. Resultados guardados en `outputs/p13c/performance/`.

| Métrica | P1.3b | P1.3c · 10 s | P1.3c · 30 s |
|---|---:|---:|---:|
| Callback WS medio (ms) | 0.526 | 1.656 | 3.315 |
| Callback WS p95 (ms) | 0.900 | 2.500 | 5.000 |
| Callback WS máximo (ms) | 1.200 | 3.100 | 7.000 |
| Intervalo WS mediano (ms) | 109.250 | 108.900 | 109.400 |
| Intervalo WS p95 (ms) | 116.600 | 115.700 | 113.800 |
| Tiempo de tareas por 12 s (s; mediana) | 0.522 | 0.848 | 1.226 |
| Nodos DOM | 415 | 516 | 516 |

El coste adicional es medible, con unos 1,13 ms más por callback en la ventana inicial, pero la cadencia no empeora en este ensayo. Incluso la ventana de 30 s queda en 5 ms de callback p95. El árbol conserva 516 nodos con ambas ventanas, frente a 415 del frontend anterior; los nodos añadidos son controles/referencias y paths fijos. Son medidas locales de corta duración, no una certificación de FPS ni de hardware móvil. Los snapshots de heap se incluyen como datos brutos, afectados por el recolector; el límite de memoria se garantiza por los buffers acotados y sus pruebas, no por inferir ausencia de fugas a partir de dos snapshots.

## Repetir las pruebas locales

Desde el repositorio original:

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
$env:SMARTSPACE_XTENSA_CXX = 'C:\Users\danie\.platformio\packages\toolchain-xtensa-esp-elf\bin\xtensa-esp32-elf-g++.exe'
& $python -m pytest -q
node --test tests/frontend.test.mjs tests/diagnostics.test.mjs tests/runtime.test.mjs tests/design.test.mjs tests/spatial.test.mjs
$env:SMARTSPACE_TEST_MOSQUITTO = $mosquitto
& $python -m pytest -q -m mqtt
git diff --check
```

Sin las capturas/compilador locales, las pruebas opcionales se omiten explícitamente. No incluir esos recursos privados en Git. Banco espacial determinista sin MQTT, en dos terminales:

```powershell
# Terminal 1, desde la raíz del repositorio
& .\.venv-p0\Scripts\python.exe -m tests.spatial_lab --port 8020
# Terminal 2, misma raíz
& .\.venv-p0\Scripts\python.exe tests/spatial_browser.py --url http://127.0.0.1:8020 --output outputs/p13c/visual/recheck
# Medición con tres slots; admite --window 30
& .\.venv-p0\Scripts\python.exe tests/spatial_browser.py --url http://127.0.0.1:8020 --output outputs/p13c/performance/recheck --benchmark
```

El runner usa Edge instalado, perfil temporal y CDP, y admite `--browser RUTA`. Para comparar versiones, servir una copia intacta del frontend P1.3b mediante `--frontend RUTA --port 8021`, y ejecutar el mismo runner con esa URL y ventana por defecto. `/__lab` existe solo en la aplicación de pruebas. Ctrl+C detiene el servidor.

## Validación manual pendiente — simulación y replay aislado

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$env:SMARTSPACE_SOURCE = 'simulator'
$env:SMARTSPACE_WS_HZ = '10'
& .\.venv-p0\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir http://127.0.0.1:8000/ y recargar con Ctrl+F5. Probar 1/2/3 slots, ventanas, puntos, limpieza, filtros, pausa/reanudación y referencias. El inspector debe indicar originales locales no disponibles en simulación. Dejar pausa más de 30 s: el histórico desaparece. Los controles son nativos y utilizables por teclado. Revisar también la vista móvil. Ctrl+C antes de cambiar de modo.

Replay sintético con broker propio (no producción):

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
$run = Join-Path $PWD ('outputs\p13c\manual-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $run | Out-Null
& $python -m mqtt_capture.import_frames --input tests/fixtures/frame_reports/display.synthetic.jsonl --output "$run/display.import.jsonl" --evidence-kind synthetic
& $python -m mqtt_capture.replay_app --input "$run/display.import.jsonl" --mosquitto $mosquitto --acquisition frames --allow-unknown-retain --speed 0.5 --field-ttl 5 --manual-start --http-port 8001
```

Abrir http://127.0.0.1:8001/ e iniciar. La fixture tiene pocos informes: las redistribuciones no deben dibujar puntos nuevos. Probar slots 1+3, periodo de silencio y caducidad. TTL=5 es solo el ensayo visual de esta fixture lenta; el predeterminado sigue en 2 s. Ctrl+C cierra aplicación y broker propio. Para otra velocidad, repetir el último comando con `--speed 2` o `10`.

Replay real ya disponible, después de detener el anterior y usando las variables de la misma terminal:

```powershell
& $python -m mqtt_capture.import_frames --input captures/ld2450-controlled-test-v1.jsonl --output "$run/real.import.jsonl" --evidence-kind physical_capture
& $python -m mqtt_capture.replay_app --input "$run/real.import.jsonl" --mosquitto $mosquitto --acquisition frames --allow-unknown-retain --speed 10 --manual-start --http-port 8001
```

Es una captura reproducida, no adquisición física actual. Los originales se leen sin modificarlos; el permiso de retain desconocido corresponde a la importación y se publica sin retain. No se recuperan metadatos ausentes del archivo fuente.

## Validación con radar físico — solo cuando se reconecte

Comando para el usuario en su banco ya configurado; no ejecutado por el asistente:

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$env:SMARTSPACE_SOURCE = 'ld2450'
$env:SMARTSPACE_ACQUISITION = 'frames'
$env:SMARTSPACE_WS_HZ = '10'
& .\.venv-p0\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir la aplicación local, caminar frente al radar, activar eje/origen y puntos, y observar coordenadas locales, globales, lateral y ángulo. Registrar la trayectoria sin interpretar el lateral como error físico ni ajustar geometría. Verificar desapariciones y varios slots; la identidad de personas no está garantizada. Documentar esa validación antes de commit/push. No continuar a P2.

## Archivos y evidencia

Modificados: `README.md`, `frontend/index.html`, `frontend/css/styles.css`, `frontend/js/app.js`.

Nuevos: `frontend/js/spatial.mjs`, `frontend/js/spatial-ui.mjs`, `tests/spatial.test.mjs`, `tests/spatial_lab.py`, `tests/spatial_browser.py`, `docs/spatial-inspection-p13c.md`, `docs/progress-p13c.md`.

Backend, adquisición, diagnóstico, firmware, contratos, configuración, `geometry.mjs`, `runtime.mjs` y capturas originales permanecen sin cambios. Los ensayos de integración reutilizan bancos/fixtures existentes; los controladores auxiliares y evidencia están en el directorio local de trabajo de Codex. No se incorporan imágenes de validación a Git ni al README.

Candidatas para una publicación posterior: [escritorio sintético](../outputs/p13c/visual/replay-synthetic.png) y [móvil sintético](../outputs/p13c/visual/mobile-replay-synthetic.png). Ambas proceden del banco visual, no de adquisición física. Pie propuesto: «Trayectorias e inspección espacial con datos sintéticos de prueba; los slots no representan identidades persistentes». Son imágenes de página completa: revisar encuadre o enlazar una vista ampliable antes de incorporarlas al README. Estos enlaces apuntan a evidencia local excluida de Git; copiar solo las imágenes elegidas a una carpeta versionable cuando se decida publicarlas.

La documentación se entrega dentro de `docs/` del repositorio original y con copia en `outputs/p13c/` del trabajo de Codex. Los logs, capturas y resultados se guardan en `outputs/p13c/`, excluido de Git. La prueba de rendimiento local no certifica móviles físicos, Raspberry ni ejecución de varios días. P1.3c termina aquí; calibración y precisión física siguen pendientes.

