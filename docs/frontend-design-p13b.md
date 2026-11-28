# P1.3b — Rediseño visual y experiencia de usuario

## Alcance y punto de partida

Trabajo iniciado sobre `81717020a1e02b58bff8ccb74d7a93abb88a9a50` (P1.3a), con Git limpio. El usuario había validado directo frames y simulador. La implementación y los ensayos se prepararon en una copia aislada antes de aplicarlos al repositorio original. Validación local final: 29/11/2026, zona Europe/Madrid.

Se conserva HTML/CSS/JavaScript/SVG nativo, un productor y un worker. Sin dependencias nuevas, cambios de contratos, firmware, capturas originales, adquisición, motor de diagnóstico, geometría, calibración, trayectorias ni seguimiento. No se ha conectado al broker de producción ni desplegado en Raspberry Pi. No se ha hecho commit ni push. El alcance termina en P1.3b.

## Decisiones visuales

- Fondo azul oscuro, superficies diferenciadas, bordes discretos y tipografía del sistema. Variables CSS para colores, superficies, espaciado principal, radio y escala de KPI.
- Turquesa principal; slots 1/2/3 en turquesa, ámbar y violeta. Texto y símbolos acompañan los estados semánticos; el color nunca es el único indicador.
- Cabecera compacta con identidad, diagnóstico general, WebSocket, fuente y adquisición. Cuatro KPI para detecciones actuales, MQTT recibida, edad del último válido y distribución WebSocket observada/configurada.
- Plano prioritario a la izquierda, tarjetas/controles a la derecha, comunicaciones y diagnóstico debajo. A partir de 800 px la distribución se apila; no se impone desplazamiento horizontal.
- Tarjetas compactas persistentes por slot, con X/Y, velocidad radial, resolución y visibilidad. Los filtros ocultan el punto, conservando su tarjeta con «Oculto por filtro». Este cambio respecto a P1.3a permite explicar por qué un objetivo detectado no aparece.
- Controles originales del simulador y replay conservados, visibles solo para su fuente explícita. No hay cambio de fuente en caliente.

El plano mantiene las dimensiones 4 × 5 m y radar (2, 0.6) m de la configuración, sin fijarlas de nuevo en el código de dibujo. `geometry.mjs` y `config/room.json` permanecen intactos. Se amplían únicamente los márgenes del viewBox para las etiquetas, el tamaño de los textos/marcadores y el área disponible; `preserveAspectRatio` conserva la misma escala X/Y. No se añade campo de visión ni cobertura ficticia. Los puntos exteriores no se desplazan al borde.

## Significado de datos y estados

| Situación | Presentación |
|---|---|
| Frames vigente vacío | 0 / 3; slots ausentes en el informe válido; no confirma habitación vacía |
| Sin telemetría, caducidad o desconexión | Recuento —; posiciones retiradas y desconocidas |
| Legacy sin posiciones | —, sin afirmar un informe completo vacío ni sincronía X/Y |
| Slot detectado exterior | Coordenadas originales, «Fuera de habitación · No representado» |
| Filtro desactivado | Medidas y recuento conservados, tarjeta visible, punto oculto |
| Velocidad nula | «Desconocida», distinta de +0.00 m/s |
| Resolución disponible | Campo comunicado en mm; no precisión ni incertidumbre física |
| Simulador | Identificación de datos sintéticos; MQTT y métricas físicas no aplicables |
| Replay | Procedencia real, sintética o desconocida; tasas de recepción/distribución del ensayo y ESP32 histórico |
| API de diagnóstico no disponible | KPI diagnósticos desconocidos y panel previo oculto; WS puede seguir recibiendo posiciones |
| WS interrumpido | Posiciones retiradas sin deducir salud MQTT ni ocupación; consulta HTTP independiente |

La edad procede de `freshness.last_valid_age_s`: no es latencia extremo a extremo. En legacy la etiqueta dice «campo válido». `frequency.ws_observed_hz` mide distribuciones de StateHub, no confirmaciones de entrega ni FPS del navegador. No se inventa una frecuencia del simulador cuando la API no la ofrece. Fuente y controles siguen dependiendo de `/api/runtime`, no de `simulation_enabled` ni del número de objetivos.

Servicio backend, transporte WS, disponibilidad HTTP de diagnóstico, MQTT backend–broker y frescura de adquisición tienen estados separados. La conexión del consumidor al broker no demuestra conectividad del ESP32. El frontend no recalcula el diagnóstico general ni modifica sus umbrales.

## Diagnóstico, histórico y ciclo de vida

El panel se monta una sola vez. Se actualizan textos y atributos de los nodos existentes: conserva foco y apertura de los desplegables entre respuestas. Permanecen las 14 filas informativas anteriores en «Datos técnicos adicionales». Las métricas principales se destacan; secciones técnicas separadas:

1. Integridad de los informes.
2. Diagnósticos acumulados del ESP32.
3. Incrementos observados.
4. Información de sesión.
5. Datos técnicos adicionales, incluidos intervalos, política, memoria, referencia inicial y estado del servicio.

El máximo histórico del callback se presenta en µs, sin tratarlo como incremento de errores. No se elimina información anterior. El gráfico ocupa el ancho disponible con un viewBox adaptado por ResizeObserver: cinco referencias verticales, referencias −60/−45/−30/−15/ahora y umbral mínimo solo para frames. Utiliza exclusivamente muestras de `acquisition.history`; mantiene cero como valor válido y corta el trazo en valores desconocidos, saltos >2 s o tiempos no crecientes. No reconstruye muestras, no suaviza y no introduce un historial adicional. Los puntos y segmentos se actualizan mediante paths SVG de tamaño acotado.

Se conserva la cadencia de representación de cada mensaje WS válido, el watchdog de transporte, backoff de reconexión y sondeos seriales independientes de P1.3a. No se añaden intervalos. El nuevo ResizeObserver se desconecta al cerrar la página. Textos de estado idénticos no se reescriben repetidamente; coordenadas y tarjetas quedan fuera de regiones aria-live. Controles nativos, enlace para saltar al contenido, foco visible y preferencias de movimiento reducido.

## Validación automatizada

| Comprobación | Resultado |
|---|---|
| Suite Python | 215 correctas, 12 MQTT excluidas de esta ejecución; capturas opcionales y prueba C++ incluidas |
| Suite MQTT aislada | 12 correctas, 215 excluidas; 61,53 s |
| Suite JavaScript | 26 correctas: 21 anteriores y 5 nuevas |
| Navegador con fixtures de presentación | 40 comprobaciones, cero excepciones JavaScript |
| Responsive | 1920×1080, 1366×768, 768×1024, 390×844; sin desbordamiento horizontal |
| Desplegables | Foco, identidad del nodo y apertura conservados entre consultas; Enter verificado |
| Geometría SVG | Igual escala X/Y comprobada en las cuatro resoluciones |

Se conserva el aviso preexistente de Starlette/httpx, sin cambiar dependencias. El primer lanzamiento MQTT desde una carpeta incorrecta falló al importar módulos; se repitió desde la raíz y pasaron las 12 pruebas. El primer ensayo de Enter omitía el carácter de entrada en CDP: el foco y nodo ya se conservaban, pero no se activaba el desplegable. Se corrigió el ensayo y pasó. La revisión automática de permisos interrumpió el arranque inicial por cuota el 28/11; se reanudó el 29/11 sin omitir pruebas.

### Integración real de la aplicación, siempre aislada

Además de las fixtures visuales, se ejecutó el frontend contra los endpoints reales y el banco MQTT de P1.3a:

| Escenario | Evidencia |
|---|---|
| Directo frames, banco sintético | 0/1/2/3 slots, 1+3, exterior, stale, MQTT disconnected y recuperación; cero excepciones |
| Directo legacy, banco sintético | 1/2/3, ausencia desconocida, velocidad desconocida frente a cero, exterior, desconexión y recuperación |
| Simulador | Pausa/reanudación, cantidad 2, velocidad 2×, filtro inmediato, fallo/recuperación de runtime y diagnóstico, cierre/silencio/recuperación WS |
| Replay de captura real | 1180/1180 recibidos, complete, cero errores del consumidor, hasta tres slots |
| Replay sintético | 6/6 recibidos, complete, cero errores; 0–3 y caducidad |
| Replay legacy sin procedencia declarada | 767 recibidos, complete, cero errores; etiqueta desconocida; fallo inicial de /api/room y recuperación |

Los datos de directo frames/legacy de estos ensayos son **sintéticos** y usan un broker propio. El replay real es reproducción de una captura previa: no prueba adquisición física actual. Las fixtures visuales también son sintéticas, incluso cuando ejercitan la etiqueta «captura real». Solo la carpeta `integration/real` utiliza la captura real importada. No se modificó ningún original.

### Evidencia visual local

Las capturas PNG y JSON de inspección se guardan en `outputs/p13b/`, excluidos de Git. Los PNG de comparación conservan el ancho de viewport solicitado y la altura completa de la página; requieren desplazamiento vertical normal. Son capturas de navegador, no maquetas.

| Vista | Antes | Después |
|---|---|---|
| Escritorio 1920×1080 | [P1.3a](../outputs/p13b/visual/before/frames-1920x1080.png) | [P1.3b](../outputs/p13b/visual/after/frames-1920x1080.png) |
| Escritorio 1366×768 | [P1.3a](../outputs/p13b/visual/before/frames-1366x768.png) | [P1.3b](../outputs/p13b/visual/after/frames-1366x768.png) |
| Tablet 768×1024 | [P1.3a](../outputs/p13b/visual/before/frames-768x1024.png) | [P1.3b](../outputs/p13b/visual/after/frames-768x1024.png) |
| Móvil 390×844 | [P1.3a](../outputs/p13b/visual/before/frames-390x844.png) | [P1.3b](../outputs/p13b/visual/after/frames-390x844.png) |

También se incluyen `partial.png`, `nulls.png`, `api-error.png`, `ws-error.png`, `service-error.png`, `outside.png`, `slots-1-3.png`, `filter.png`, estados de fuente y sus variantes móviles. `expanded-*` comprueba contadores abiertos en las cuatro resoluciones. `visual/after/results.json` conserva las 40 muestras de DOM y comprobaciones de anchura. `integration/` conserva los seis escenarios de aplicación.

## Comparación de rendimiento

Edge headless con perfil nuevo, GPU deshabilitada, viewport 1366×768, tres objetivos sintéticos móviles a objetivo 10 Hz, API con 61 muestras y diagnóstico abierto. Tres pasadas alternas de 12 s por versión tras calentamiento, sin ejecutar las suites simultáneamente. Mismos endpoints de prueba, secuencia, reloj del emisor y condiciones de navegador; solo cambia el frontend.

| Métrica | P1.3a | P1.3b |
|---|---:|---:|
| Mensajes medidos | 330.000 | 327.000 |
| Callback WS medio | 0.222 ms | 0.257 ms |
| Callback WS p95 | 0.400 ms | 0.400 ms |
| Cadencia recibida | 9.165 Hz | 9.118 Hz |
| Intervalo mediano | 109.100 ms | 109.400 ms |
| Intervalo p95 | 116.600 ms | 117.000 ms |
| Trabajo total por 12 s | 247.526 ms | 238.384 ms |
| Script por 12 s | 36.371 ms | 39.105 ms |
| Layout por 12 s | 57.634 ms | 55.557 ms |
| Estilos por 12 s | 18.087 ms | 10.605 ms |

Trabajo total: -3.7 %. El coste de script aumenta ligeramente, mientras layout/estilos y trabajo total se reducen. No se observa una degradación significativa de fluidez en este banco. La cadencia recibida no es FPS ni latencia física; el callback mide parseo/presentación síncrona, y TaskDuration incluye tareas del hilo principal, sin constituir un perfil completo de GPU.

El DOM final tiene [284, 284, 284] nodos en P1.3a y [415, 415, 415] en P1.3b; el aumento corresponde a controles y contadores persistentes, no a crecimiento por mensaje. El heap de estas muestras depende del GC y no se interpreta como ensayo de fugas. La estructura retiene tres slots y una sola respuesta de diagnóstico acotada, sin añadir arrays históricos crecientes. Se mantienen en `performance/*/benchmark.json` las muestras crudas y en `performance/summary.json` el resumen. Ensayo corto de Windows: no garantiza el rendimiento en Raspberry ni en todo móvil.


## Repetición de pruebas

Desde la raíz del repositorio, con el entorno existente:

```powershell
$python = '.\.venv-p0\Scripts\python.exe'
& $python -m pytest -q
node --test tests/frontend.test.mjs tests/diagnostics.test.mjs tests/runtime.test.mjs tests/design.test.mjs
$env:SMARTSPACE_TEST_MOSQUITTO = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
& $python -m pytest -m mqtt -q
git diff --check
```

Para incluir la compilación C++ opcional en la suite local, antes de pytest establecer también `SMARTSPACE_XTENSA_CXX` al compilador instalado indicado en P1.2a. Las capturas opcionales requieren las variables anteriores también antes de la primera suite. Sin estos recursos las omisiones se notifican; no son validación física.

Banco visual determinista nuevo, sin MQTT (dos terminales):

```powershell
# Terminal 1
& .\.venv-p0\Scripts\python.exe -m tests.frontend_design_lab --port 8018
# Terminal 2
& .\.venv-p0\Scripts\python.exe tests/frontend_design_browser.py --url http://127.0.0.1:8018 --output outputs/p13b/visual/recheck
```

El runner usa Edge instalado y un perfil temporal; admite `--browser` para otro ejecutable Chromium local. `websockets` ya pertenece al entorno Uvicorn estándar. Las rutas `/__lab` solo existen en la aplicación de pruebas, nunca en el backend del producto. `--benchmark` ejecuta una pasada de 12 s después del calentamiento; `--baseline` limita la comparación visual a las vistas comunes. Para comparar otra vez, servir el frontend anterior en otro puerto mediante `--frontend RUTA` y alternar las pasadas con el mismo script. Ctrl+C detiene el banco local.

Los comandos completos de los bancos frames/legacy y replay existentes permanecen en `docs/frontend-functional-p13a.md`.

## Validación manual con radar real — comando exacto

Comando para el usuario; **no ejecutado por el asistente**. Usa la configuración del banco que ya funcionó en P1.3a. Detener antes otras instancias que usen el puerto 8000:

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$env:SMARTSPACE_SOURCE = 'ld2450'
$env:SMARTSPACE_ACQUISITION = 'frames'
$env:SMARTSPACE_WS_HZ = '10'
& '.\.venv-p0\Scripts\python.exe' -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Abrir [la aplicación local](http://127.0.0.1:8000/), recargar con Ctrl+F5 y verificar plano, fuente Directo/frames, 0–3 slots, velocidad, filtros, KPI y los cinco bloques de diagnóstico. El filtro debe conservar la tarjeta y ocultar solo el marcador. Revisar también el diseño móvil y la separación entre WebSocket, MQTT y frescura. Registrar las observaciones antes de autorizar commit/push. Ctrl+C detiene el servidor. Este comando no cambia firmware ni despliega nada.

## Archivos y límites pendientes

Modificados: `README.md`, `frontend/index.html`, `frontend/css/styles.css`, `frontend/js/app.js`, `frontend/js/diagnostics.mjs`.

Nuevos: `frontend/js/design.mjs`, `tests/design.test.mjs`, `tests/frontend_design_lab.py`, `tests/frontend_design_browser.py`, `docs/frontend-design-p13b.md`, `docs/progress-p13b.md`.

- Pendiente validación manual del usuario con radar físico antes de commit/push.
- Los ensayos no certifican precisión espacial, ocupación, latencia física, sincronía UART ni conectividad del ESP32.
- La política de retirada de posiciones por silencio WS >2 s se conserva de P1.3a; tasas configuradas por debajo de 0,5 Hz pueden mostrar intervalos sin posiciones.
- Marcadores cercanos pueden superponerse: no se separan artificialmente ni se introducen trayectorias.
- Accesibilidad verificada por controles, foco, contraste de paleta y DOM; no constituye una auditoría con todos los lectores de pantalla.
- Rendimiento local de corta duración: no certifica dispositivos móviles reales, Raspberry ni resistencia durante días.

Implementación limitada a P1.3b. No se avanza a P1.3c ni P2.

## Selección de capturas para el README — pendiente de publicación

Revisión posterior al cierre de implementación. Se seleccionan dos candidatas; no se incorpora toda la batería de validación al README ni al índice de Git.

| Uso | Captura local | Motivo |
|---|---|---|
| Principal, escritorio | [Replay sintético](../outputs/p13b/visual/after/replay-synthetic.png) | Muestra KPI, plano, tres slots, estados de comunicación y gráfico. La cabecera identifica datos sintéticos y reproducción. |
| Complementaria, móvil | [Replay sintético móvil](../outputs/p13b/visual/after/mobile-replay-synthetic.png) | Muestra la reorganización vertical del mismo escenario y la legibilidad de tarjetas y diagnóstico. |

Pie propuesto: «Smart Space Digital Twin: interfaz de monitorización con datos sintéticos de prueba. Vista de escritorio y adaptación móvil. No representa una medición física en directo».

Son capturas de la batería visual con fixtures sintéticas, no evidencia de adquisición física ni de un replay MQTT real. No muestran credenciales, direcciones de red privadas ni nombres de capturas físicas. Se prefiere esta pareja frente a las pantallas de fuente desconocida, errores o datos reales para la presentación general del proyecto.

La captura de escritorio es la recomendación principal. La móvil es opcional y muy alta: conviene enlazarla como vista ampliable en lugar de incrustar ambas a tamaño completo. Al preparar el README, copiar únicamente las imágenes elegidas a una carpeta versionable como `docs/images/p13b/` y utilizar enlaces relativos. Los enlaces actuales de esta sección apuntan a evidencia local excluida de Git; no estarán disponibles en GitHub hasta esa preparación. Esta revisión no copia imágenes a una carpeta pública ni modifica el README.
