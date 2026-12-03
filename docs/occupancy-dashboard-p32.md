# P3.2 — Dashboard de gestión de ocupación e inspección temporal

Implementación iniciada el 02-12-2026 y validada técnicamente el 03-12-2026 sobre el
repositorio original. P3.1 se conserva sin alterar el núcleo. El usuario autoriza la
validación manual conjunta posterior de P3.1/P3.2. **La fiabilidad física sigue pendiente.**

## Alcance y diseño

La tarjeta **Gestión de ocupación** muestra una estimación operativa, sus causas y sus
tiempos. El plano sigue siendo el elemento principal: conserva proporciones, coordenadas,
slots, colores, filtros y trayectorias. Un indicador discreto informa de ocupación global
sin añadir personas ficticias. En móvil el orden es plano → ocupación → línea temporal →
objetivos/controles/inspección. No hay sensores ambientales ficticios ni controles energéticos.

Se mantienen las superficies oscuras, tipografía, foco de teclado, elementos nativos y
paleta P1.3b. Texto y símbolos acompañan a los colores; UNKNOWN no es una alarma de hardware.
Detalles y selección de ventana conservan su identidad y foco entre consultas. Solo la
decisión principal usa una región de estado; no se anuncian todos los contadores a cada tick.

![Escritorio, fixture sintética de confirmación de ausencia](assets/occupancy-p32/dashboard-1920x1080.png)

![Móvil, misma fixture sintética](assets/occupancy-p32/dashboard-390x844.png)

Las imágenes de este documento proceden de **fixtures sintéticas**, generadas con el
motor real P3.1. No acreditan presencia física. Las capturas locales P2 se evalúan aparte;
sus originales, ZIP y resultados privados no se incorporan a `docs/`.

## Arquitectura: observación, interpretación y presentación

```mermaid
flowchart LR
  A[Adquisición / simulación / replay existentes] --> B[Motor P3.1 intacto]
  B --> C[GET /api/occupancy]
  C --> D[Validador y serie temporal acotada]
  D --> E[Tarjeta / tiempos / historial / línea temporal]
  F[WS de observaciones existente] --> G[Plano / slots / trayectorias]
  H[API runtime] --> E
  E -. indicador de texto .-> G
```

- `frontend/js/occupancy.mjs`: validación del contrato consumido, etiquetas españolas,
  presentación y almacenamiento temporal acotado. No calcula una decisión alternativa.
- `frontend/js/occupancy-ui.mjs`: montaje único de DOM, actualización selectiva, integración
  de sondeo y ciclo de vida. No recibe posiciones ni escribe en marcadores, filtros o trazas.
- `app.js`: monta el panel y le entrega contexto de fuente; lo destruye en `pagehide`.
- `diagnostics.mjs`: se reutiliza el sondeo serial existente, con parámetro aditivo
  `interval` y acceso a la respuesta HTTP en `parse`. El diagnóstico conserva su segundo
  de intervalo y no depende del panel de ocupación.
- `main.py`: única extensión backend P3.2, cabecera HTTP de identidad y `Cache-Control`.
  No se modifican adquisición, normalización, geometría, temporizadores o decisiones P3.1.

Los paneles tienen contenedores y ciclos de vida independientes. Las clases `monitor-*`
proporcionan superficies reutilizables para futuros paneles medidos. No se crea un modelo
global que identifique ocupación con control de iluminación. La extensibilidad no requiere
un framework nuevo, una base de datos o sensores de ejemplo en el producto.

## Contrato usado y consulta HTTP

Se consume el JSON v1 real de P3.1: `state`, `effective_occupancy`, `observation_status`,
`source`, `session_id`, `time_basis`, `snapshot_at_ns`, recuentos, duración de estado y
ocupación, tiempo desde positivo, confirmación pendiente, configuración, contador e
historial de transiciones. El contrato completo sigue en
`docs/contracts/occupancy-v1.schema.json`; su significado no cambia.

Se añade **`X-Occupancy-Evaluation`**, UUID opaco por instancia de motor servido. La API
mantiene la misma cabecera mientras se utiliza el mismo motor y genera otra al sustituirlo
o reiniciar la aplicación. La identidad se crea bajo el bloqueo del hub junto a la toma de
snapshot; no es una identidad de persona ni se incluye en el JSON determinista. Respuestas
con `Cache-Control: no-store`; peticiones con `cache: no-store`.

Esto resuelve un caso que `boot_id` por sí solo no distingue: dos ejecuciones independientes
de la misma captura. La interfaz combina cabecera, fuente, sesión y base de reloj para
limpiar sus series. Con cabecera estable, un timestamp regresivo se rechaza como respuesta
antigua; un motor nuevo permite un nuevo origen temporal. Sin cabecera, el modo compatible
con respuestas v1 anteriores usa retroceso del reloj como señal conservadora de reinicio.

Frecuencia: demora de **500 ms después de finalizar cada petición**, aproximadamente
2 Hz con respuestas rápidas. Máximo una consulta en vuelo. Es suficiente para supervisar
retardos de 30 s sin competir con el WS de ~10 Hz; no garantiza observar en vivo todos los
estados de presencia de 0,5 s. Sus transiciones quedan en el historial backend.

Timeout HTTP de 2 s; la última respuesta deja de considerarse actual como máximo a los
3 s sin éxito. Cualquier error HTTP, JSON, contrato o timeout muestra **NO DISPONIBLE**,
recuentos desconocidos y ninguna cuenta atrás. El histórico previo queda identificado
como histórico; nunca sustituye el estado actual. Una respuesta válida restaura el panel.
Se descartan respuestas abortadas/tardías y resultados con identificador de petición menor.
Un reloj virtual quieto sigue siendo válido si la API responde: no se confunde pausa con
fallo de comunicación. No hay escritura de parámetros ni nuevos endpoints de control.

## Estados y significado visual

| Interno backend | Operativo mostrado | Presentación |
|---|---|---|
| UNKNOWN | DESCONOCIDO | Evidencia insuficiente; sin cuenta atrás |
| OCCUPANCY_PENDING | Decisión anterior o DESCONOCIDO | Azul, confirmando presencia |
| OCCUPIED | OCUPADO | Turquesa, decisión confirmada |
| VACANCY_PENDING | OCUPADO | Ámbar, confirmando ausencia |
| VACANT | DESOCUPADO | Gris, ausencia confirmada |
| API no verificable | NO DISPONIBLE | Error de consulta; no es estado del motor |

![UNKNOWN](assets/occupancy-p32/unknown-card.png)
![OCCUPANCY_PENDING](assets/occupancy-p32/presence-card.png)
![OCCUPIED](assets/occupancy-p32/occupied-card.png)
![VACANCY_PENDING](assets/occupancy-p32/absence-card.png)
![VACANT](assets/occupancy-p32/vacant-card.png)

Se muestran simultáneamente recuento del informe e interiores relevantes, estado interno,
decisión y evidencia. Cero es un informe vacío conocido. **Desconocido** corresponde a
null; **No aplicable** se usa para la duración de ocupación cuando no hay una decisión
ocupada vigente. Un error de API es distinto de ambos. No existen porcentajes de confianza.

Si hay cero objetivos en VACANCY_PENDING, se explica por qué la decisión sigue OCUPADO.
El plano no añade posiciones. Pueden permanecer **trayectorias históricas** ya observadas
hasta agotar su propia ventana, tal como funcionaba P1.3c; no son objetivos actuales.
Los exteriores permanecen en la observación original y no se convierten en interiores.

## Temporizadores y configuración

Todos los números proceden del snapshot backend. **No se interpola con tiempo del
navegador**, no se decrementa un reloj local ni se completa una transición en JavaScript.
La barra representa `(total − restante) / total`, limitada al intervalo visible [0,100].
La escala total proviene de la configuración efectiva, no de un retardo duplicado en JS.

- OCCUPANCY_PENDING: retardo de presencia y tiempo restante; mantiene decisión anterior.
- VACANCY_PENDING: retardo de ausencia; ocupación operativa OCUPADO visible.
- Recuperación: la barra desaparece al recibir el nuevo estado backend.
- UNKNOWN: no se muestra cuenta atrás, aunque P3.1 exponga el candidato inicial de ausencia.
  Se explica que aún no existe decisión de ausencia confirmada.
- Cero restante no autoriza a JavaScript a confirmar: el motor puede estar esperando un
  nuevo informe válido. Un positivo histórico no equivale a evidencia vigente.
- Duraciones: estado interno y periodo continuo de decisión ocupada, incluyendo
  VACANCY_PENDING según P3.1. No se presentan como presencia física verificada.

Formato de décimas de segundo para periodos cortos y minutos/segundos para periodos largos.
La frecuencia de actualización es la del sondeo, no la resolución del reloj. La configuración
es de solo lectura: presencia, ausencia, TTL y mínimo de objetivos. Se aclara que 0,5/30 s
son valores iniciales de desarrollo, pendientes de optimización física.

## Historial, línea temporal e inspección

Ventana inicial 60 s; opciones 5 y 15 min. Cuatro filas comparten el eje de tiempo de la API:

1. Detección: marcas de **muestras HTTP del navegador**, no todos los informes del radar.
2. Estado interno: bandas delimitadas exclusivamente por eventos del backend.
3. Ocupación operativa: bandas de los mismos eventos, usando la salida operativa registrada.
4. Telemetría: marcas muestreadas de evidencia vigente, inválida o no disponible.

![Línea temporal sintética con pérdida prolongada y recuperación, replay 10×](assets/occupancy-p32/timeline.png)

No se rellena el tramo anterior al primer evento disponible. Solo se prolonga un estado
hasta el evento siguiente si los IDs son consecutivos; el último solo alcanza el snapshot
si coincide con el contador de transiciones. Los huecos nunca se pintan como desocupación.
Un historial backend completo puede acreditar estados durante una interrupción de sondeo;
esto no convierte la fila de detección en una serie completa.

Muestras de igual instante virtual se sustituyen, no se añaden. Pausa = marcas y tiempos
quietos. Cambio de fuente, sesión o ejecución = limpieza. La interrupción de API o una
separación entre muestras mayor que `max(2 s, TTL)` marca un hueco. En replay acelerado
ese hueco puede deberse al muestreo escaso, no a fallo de adquisición. Se informa de ello
como hueco **entre muestras**, sin inventar una desconexión.

La lista muestra hasta 8 transiciones, más recientes primero: estado previo/nuevo,
instante del reloj, motivo legible y técnico, fuente y recuento interior disponible.
El timestamp UTC original, si existe, está en el título del instante; si no existe,
no se fabrica uno. Se señalan historial parcial y capacidad del motor alcanzada.
No se acumulan copias de eventos entre sondeos; datos malformados no reemplazan el
historial verificado. La lista se actualiza solo al cambiar sus eventos.

Memoria: 2.000 muestras como máximo y antigüedad máxima 900 s; 256 eventos para
visualización, aunque el backend se configure con más. Los límites son explícitos;
la API puede conservar otro límite propio. La pestaña de inspección dispone de un
slider nativo para recorrer las muestras realmente consultadas por tiempo, recuentos,
estado de evidencia e identificador del informe. No hay persistencia.

## Fuentes, replay y límites de observación

- LD2450: fuente real; nunca implica que las posiciones o presencia sean físicamente fiables.
- Simulación: etiqueta DATOS SINTÉTICOS. Pausar la simulación congela movimiento según
  el comportamiento previo, no las recepciones sintéticas ni el reloj de ocupación.
- Replay: muestra naturaleza física/sintética solo si `/api/runtime` la declara; en otro
  caso, procedencia no confirmada. Las capturas P2 locales no incorporan esa clasificación
  en su metadata original; no se modifica ni se deduce por el nombre del archivo.

Ocupación replay usa el tiempo fuente de la captura. Plano/diagnóstico conservan tiempos
de recepción del transporte anterior. A 10×/100× pueden diferir temporalmente; se explica
en la tarjeta. No se cambia silenciosamente la semántica de P3.1 o del WS para hacerlos coincidir.

La aplicación previa solo tiene inicio y velocidad de arranque de replay: **P3.2 no añade
pausa, cambio de velocidad ni reinicio en caliente**. El frontend se valida frente a
snapshots congelados, reanudados, acelerados y nuevas identidades en el banco; las pruebas
con replay real arrancan ejecuciones separadas a 10× y 100×. Reiniciar el proceso crea una
nueva identidad y limpia el histórico del navegador. En EOF el reloj se congela; una
desconexión incluida en el archivo puede haber llevado antes al motor a UNKNOWN.

La línea temporal no puede recuperar detecciones anteriores a abrir el navegador ni
eventos ya expulsados del backend. A 100× puede observar muy pocos puntos HTTP de una
captura completa, aunque sus transiciones backend sí estén disponibles. Ausencia de
muestra no significa ausencia física. No se calcula precisión sin referencia sincronizada.

## Pruebas y evidencia técnica

| Comprobación | Resultado |
|---|---|
| Python | 280 pasadas, sin omisiones; 3 nuevas de HTTP/identidad/assets |
| MQTT | 14 pasadas en brokers propios; producción excluida |
| JavaScript | 92 pasadas: 44 anteriores y 48 nuevas |
| Banco P3.2 | 46 comprobaciones de navegador, 0 excepciones JS |
| Regresión visual P1.3c | 15 comprobaciones y aserciones espaciales pasadas |
| Regresión visual P1.3b | 40 comprobaciones pasadas |
| Responsive | 1920×1080, 1366×768, 768×1024, 390×844; sin overflow horizontal |
| Escenarios P3.1 | Los 13 escenarios sintéticos representados |
| Backend real + navegador | Simulación, pérdida breve, recuperación y ausencia de 30 s verificadas |
| Capturas físicas | Representaciones de P2 A/B/C; P2-C por MQTT aislado a 10×/100× con respuesta final idéntica |

Pruebas JS: cinco estados, salida ternaria, timers/configuración, cancelación, null/cero,
exteriores, caducidad, fallo/recuperación API, respuestas tardías/malformadas, historial
vacío/duplicado/acotado, fuente/sesión/reinicio, pausa/reanudación, aceleración, huecos,
ausencia de posiciones inventadas y conservación de filtros/trayectorias. Se verifican
10.000 muestras y un historial backend mayor que el límite de presentación.

El banco de navegador comprueba foco conservado, detalles nativos, escala igual X/Y,
slots filtrados sin alterar ocupación, cero marcadores con VACANCY_PENDING y memoria
de nodos acotada. Las capturas responden al motor P3.1, no a una máquina de estados JS.
Permanece el aviso previo Starlette/httpx. En una desconexión forzada del banco P1.3c,
Windows notificó `ConnectionResetError` al cerrar un socket de pruebas; las aserciones,
la recuperación y las suites completaron correctamente, sin excepciones JavaScript.

## Rendimiento

Comparación local con frontend P1.3c y P3.1: son idénticos antes de P3.2, verificado contra
`f7a8962`; se usa una misma referencia para ambos. Dos pasadas por versión, en orden
referencia/P3.2/P3.2/referencia. Mismo banco sintético, tres slots, diagnóstico completo,
trayectorias de 10 s, calentamiento y 12 s de medición por pasada. Sin otras suites
concurrentes. Cada pasada recibió 112 mensajes WS durante la medición.

| Métrica | Referencia P1.3c/P3.1, dos pasadas | P3.2, dos pasadas |
|---|---|---|
| Callback WS medio | 1,609 / 1,562 ms | 1,572 / 1,571 ms |
| Intervalo WS mediano | 109,0 / 109,3 ms | 108,3 / 109,0 ms |
| Intervalo WS p95 | 112,6 / 111,3 ms | 116,6 / 116,1 ms |
| Tiempo acumulado de script / 12 s | 0,230 / 0,220 s | 0,239 / 0,234 s |
| Tiempo acumulado de tareas / 12 s | 0,852 / 0,832 s | 1,004 / 1,009 s |
| Tiempo acumulado de layout / 12 s | 0,169 / 0,169 s | 0,184 / 0,186 s |
| Peticiones de ocupación / 12 s | 0 / 0 | 24 / 24 |
| Duración HTTP media de ocupación | No aplicable | 6,48 / 6,89 ms |
| Nodos DOM durante medición | 516 / 516 | 619 / 619 |
| Heap JS al terminar, MB decimales | 8,07 / 8,24 | 8,04 / 8,05 |

En este banco se conserva la cadencia mediana y el coste medio del callback WS.
P3.2 añade 103 nodos y unas 0,164 s de tareas por 12 s de medición (promedio de
las diferencias entre versiones); se observa un incremento de unos 4,4 ms en el
p95 del intervalo WS. No se detectó una degradación funcional de trayectorias.
Dos pasadas cortas no permiten garantizar rendimiento en todos los dispositivos.

Se mide coste del callback WS, intervalos observados, tiempo de script/layout, peticiones
HTTP, nodos y heap. La actualización de ocupación no reconstruye el plano: añade un SVG
independiente con 15 paths fijos, y como máximo 8 filas de historial. El número de muestras
afecta al contenido de paths, no al número de nodos. Son mediciones Windows headless, no
certificación de Raspberry Pi, latencia de red ni FPS garantizados. El heap de una pasada
corta incluye asignaciones pendientes de GC; no equivale a fuga o RSS. La acotación prolongada
se comprueba con 10.000 muestras sintéticas, no se afirma un ensayo físico de varias horas.

## Comandos exactos de PowerShell

Preparación común (una terminal por proceso):

```powershell
Set-Location 'C:\Users\danie\Desktop\smart-space-digital-twin'
$python = Join-Path $PWD '.venv-p0\Scripts\python.exe'
$mosquitto = 'C:\Users\danie\Documents\Codex\2026-11-23\lee-el-archivo-agents-md-y\work\mqtt-tools\mosquitto\mosquitto.exe'
```

Simulador, valores iniciales P3.1, sin conexión física:

```powershell
$env:SMARTSPACE_SOURCE = 'simulator'
Remove-Item Env:SMARTSPACE_OCCUPANCY_CONFIG -ErrorAction SilentlyContinue
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
# Abrir http://127.0.0.1:8000 en el navegador.
```

**Modo real para la validación manual del usuario**, con su ESP32 y broker configurados
en el proyecto. Este comando no se ejecutó durante pruebas automatizadas:

```powershell
$env:SMARTSPACE_SOURCE = 'ld2450'
$env:SMARTSPACE_ACQUISITION = 'frames'
$env:SMARTSPACE_WS_HZ = '10'
Remove-Item Env:SMARTSPACE_OCCUPANCY_CONFIG -ErrorAction SilentlyContinue
& $python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

Lectura de API en otra terminal, sin cambiar parámetros:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/api/occupancy' | ConvertTo-Json -Depth 10
Invoke-RestMethod 'http://127.0.0.1:8000/api/diagnostics' | ConvertTo-Json -Depth 10
```

Replay aislado P2, nueva ejecución para cada velocidad:

```powershell
& $python -m mqtt_capture.replay_app --input .\captures\P2-E03-C.mqtt.jsonl --mosquitto $mosquitto --acquisition frames --speed 10 --http-port 8001 --start-delay 0 --manual-start
# Abrir http://127.0.0.1:8001 y pulsar Iniciar reproducción.
# Cerrar con Ctrl+C. Repetir con --speed 100 para comparar, sin mezclar sesiones.
```

Regresión automatizada, exclusivamente local/aislada:

```powershell
$env:SMARTSPACE_SOURCE = 'simulator'
$env:SMARTSPACE_TEST_MOSQUITTO = $mosquitto
$env:SMARTSPACE_REPLAY_CAPTURE = Join-Path $PWD 'captures\ld2450-2026-11-24-01.mqtt.jsonl'
$env:SMARTSPACE_FRAME_CAPTURES = Join-Path $PWD 'captures'
$env:SMARTSPACE_XTENSA_CXX = 'C:\Users\danie\.platformio\packages\toolchain-xtensa-esp-elf\bin\xtensa-esp32-elf-g++.exe'
& $python -m pytest -q
& $python -m pytest -m mqtt -q
node --test tests/frontend.test.mjs tests/diagnostics.test.mjs tests/runtime.test.mjs tests/design.test.mjs tests/spatial.test.mjs tests/occupancy.test.mjs
git diff --check
$resultados = Join-Path $PWD ('outputs\p32-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
& $python -m tests.occupancy_dashboard_browser --launch-lab --output (Join-Path $resultados 'visual')
& $python -m tests.occupancy_dashboard_integration --mosquitto $mosquitto --output (Join-Path $resultados 'integration')
& $python -m tests.occupancy_dashboard_browser --launch-lab --benchmark --output (Join-Path $resultados 'performance')
```

Para medir la referencia anterior con el mismo banco, añadir `--frontend` con una copia
intacta del frontend P1.3c/P3.1. No hace falta checkout, commit ni modificar la rama.
Los scripts crean y cierran sus servidores, navegadores y brokers propios. Los endpoints
`/__occupancy` y `__lab` existen solo en los bancos de pruebas, nunca en FastAPI de producción.

## Protocolo manual conjunto P3.1/P3.2 — una persona

Mantener instalación y geometría actuales, sin recalibrar. Seleccionar fuente real y
comprobar que el panel muestra LD2450/frames y configuración efectiva 0,5/30/2 s. Usar
ventana 5 min para el ensayo sentado y 60 s para entradas/salidas. No hacen falta dos personas.
Anotar hora de cada acción (`Get-Date -Format o`), recuentos, decisión y cualquier diferencia
con la situación física. Para comprobar ausencias sin estar mirando dentro de la sala,
salir y revisar después los eventos: no es necesario permanecer delante del equipo.

| Ensayo | Qué observar / decisión y temporizador | Plano | Línea temporal e historial |
|---|---|---|---|
| Arranque vacío | UNKNOWN inicialmente. Solo si llegan informes válidos negativos durante 30 s: VACANT. Sin cuenta atrás visible en UNKNOWN | Sin posiciones actuales | Eventos existentes desde arranque; ningún tramo previo inventado |
| Entrada | Con evidencia interior: OCCUPANCY_PENDING, después OCCUPIED tras ≥0,5 s. El sondeo puede no mostrar en vivo todo el estado breve | Solo objetivos recibidos, sin identidad persistente | Evento de candidato y confirmación; primeras muestras positivas |
| Movimiento | OCCUPIED mientras siga evidencia suficiente; sin retardo de ausencia | Movimiento y trayectorias observadas, filtros solo visuales | Banda ocupada continua según eventos, no según círculos visibles |
| Sentado 3–5 min | Velocidad cero no invalida presencia. Si hay detección vigente, OCCUPIED. Registrar cualquier pérdida del radar | Posiciones solo cuando se reciben | Comparar fila muestreada y bandas. Cero prolongado con persona presente evidencia una limitación física |
| Pérdida temporal de detección | Si ocurre con informes vacíos vigentes: VACANCY_PENDING, OCUPADO y restante desde 30 s. No forzar ni calibrar el radar para provocarla | Cero posiciones, posibles trazas antiguas | Eventos de candidato; la banda operativa continúa ocupada |
| Salida breve 5–10 s | Si el radar informa cero, cuenta atrás de ausencia; todavía OCUPADO | Sin posiciones al desaparecer detecciones | Banda interna de confirmación, sin transición prematura a VACANT |
| Regreso antes de 30 s | Un positivo relevante durante VACANCY_PENDING cancela la ausencia y vuelve a OCCUPIED | Vuelven solo posiciones realmente reportadas | Evento `positive_recovered`; barra desaparece |
| Salida prolongada >35 s | Con negativos continuados: VACANT al alcanzar 30 s desde el primer negativo. Si no llegan informes, UNKNOWN | Sin objetivos actuales | Evento `absence_confirmed` solo con evidencia válida; nunca por silencio |
| Desconectar ESP32 | Tras TTL >2 s y latencia de sondeo: UNKNOWN, recuentos desconocidos y sin cuenta atrás | Posiciones retiradas por caducidad | Se ve pérdida de evidencia. MQTT backend–broker puede seguir conectado; no es contradicción |
| Reconectar ESP32 | Nuevos informes inician reevaluación; presencia necesita 0,5 s o ausencia inicial 30 s | Solo nuevos objetivos; no posiciones heredadas | Cambio de boot limpia series; nuevos eventos disponibles de la sesión |
| Detener backend, prueba opcional | NO DISPONIBLE por fallo API, distinto de UNKNOWN comunicado por motor | WS pierde posiciones conforme a su watchdog | Histórico congelado e identificado; nueva ejecución limpia las series |

**Interpretación del resultado:** si hay una persona quieta, el radar pasa a cero durante
>30 s y el motor confirma VACANT con informes válidos, el software puede estar cumpliendo
su política y aun así la estimación física ser inadecuada. Registrar el caso como limitación
del sensor/política pendiente de optimización. Si el panel muestra DESOCUPADO por fallo API,
inventa posiciones o confirma por su cuenta con un reloj detenido, sería un defecto de software.
No usar estos ensayos sin referencia adicional para publicar porcentajes de precisión.

## Evolución ambiental y siguiente incremento

**P3.3: integrar sensores ambientales reales antes de diseñar el motor de decisión energética.**
Primero iluminancia medida en lux, con fuente, timestamp, unidades, validez, antigüedad y
fallos explícitos. Después temperatura, humedad, calidad del aire y consumo energético.
El motor de ocupación seguirá independiente; nuevos paneles mostrarán mediciones reales.

El futuro control de iluminación deberá combinar ocupación estimada, lux, estado actual
de iluminación, disponibilidad/vigencia de sensores, umbrales configurables, histéresis y
retardos. También deberá tratar el efecto de la luz artificial sobre el sensor de lux,
control manual y políticas de respaldo por dispositivo. **OCCUPIED no equivale a encender.**
P3.2 no adquiere lux ni incorpora sensores ficticios, reglas, escrituras o automatizaciones.

P2 mantiene pendientes UART independiente, calibración geométrica, optimización multiobjetivo
y seguimiento independiente de slots. No se declaran completados. El motor y el dashboard
no son un sistema de seguridad personal, evacuación ni control automático validado.

Se detiene el desarrollo al finalizar P3.2. Sin commit, push ni despliegue. P3.3 no iniciado.
