# Progreso P3.2 — Dashboard de ocupación e inspección temporal

## Bloque 1 — Estado inicial

HEAD `f7a8962`, con 6 archivos modificados y 13 nuevos correspondientes a P3.1, sin
commit ni staging. Se conservan todos. AGENTS.md, frontend P1.3, motor, contrato real,
historial, replay y pruebas revisados. La documentación P3.1 ya existe en `docs/`.
El usuario autoriza avanzar a P3.2 y aplazar la validación manual conjunta; la fiabilidad
física no está validada y las tareas P2 siguen aplazadas.

## Bloque 2 — Diseño e integración

Tarjeta junto al plano y panel temporal bajo él; estilo industrial oscuro existente.
Módulos de presentación y almacenamiento acotado independientes del plano, slots,
filtros y adquisición. Sin máquina de estados frontend. API a ~2 Hz, consultas seriales,
timeout y caducidad de respuesta independientes de la telemetría del radar.
Timers exclusivamente del backend, sin interpolación de reloj local.
Cabecera aditiva `X-Occupancy-Evaluation` identifica cada instancia del motor en HTTP;
el JSON y el núcleo determinista P3.1 permanecen sin cambios.

La línea temporal separa muestras HTTP de detección/telemetría y segmentos delimitados
por eventos del backend. Memoria de 2000 muestras/900 s y 256 eventos, 8 eventos visibles.
No se rellena el tramo anterior al primer evento ni se unen IDs discontinuos.
P3.3 se reserva a variables ambientales medidas; no hay sensores ficticios, lux ni reglas.
Pendiente al cerrar este bloque: pruebas, revisión visual, rendimiento y protocolo manual.

## Bloque 3 — Validación funcional y visual

- 280 pruebas Python (3 nuevas) y 14 MQTT aisladas superadas, sin omisiones.
- 92 JavaScript: 44 anteriores y 48 nuevas. Incluyen estados, timers, errores, duplicados,
  fuente/sesión, respuestas antiguas, reinicios, congelación virtual, huecos y 10.000 muestras.
- Batería de navegador: 46 comprobaciones sin excepciones. Cinco estados,
  escritorio/móvil, 13 escenarios sintéticos, replay y representaciones de P2 A/B/C.
- Una espera fija del banco tras una respuesta lenta resultó insuficiente: se cambió
  por espera acotada al siguiente sondeo válido. No requirió modificar el motor.
- Revisión reforzó el almacenamiento frontend: cronología inválida no sustituye eventos
  válidos; respuestas del mismo instante virtual sustituyen la muestra sin duplicarla.
- Backend real y navegador: pérdida breve, recuperación y VACANT tras 30 s de informes
  vacíos en simulación. Replay físico P2-C a 10×/100×: respuesta final de ocupación idéntica;
  tiempos congelados en EOF. Brokers propios exclusivamente; sin ground truth físico.
- La interfaz explica la diferencia preexistente entre reloj fuente de ocupación y reloj
  de recepción de plano/diagnóstico durante replay acelerado. No se altera ninguno.
Pendiente al cerrar este bloque: cierre de regresión visual anterior, rendimiento y documentación.

## Bloque 4 — Regresión y rendimiento

Regresión P1.3c: 15 comprobaciones y aserciones espaciales superadas. P1.3b: 40
comprobaciones superadas. Sin excepciones JavaScript. El banco Windows registró
`ConnectionResetError` al forzar el cierre de un socket; recuperación y comprobaciones
pasaron. No se oculta la incidencia ni se atribuye al motor.

Comparación alternada con la misma referencia P1.3c/P3.1, verificada contra `f7a8962`:
tres slots, diagnóstico completo, trayectorias de 10 s; dos pasadas de 12 s por versión.
112 mensajes WS en cada pasada. Mediana de intervalo: 109,0/109,3 ms antes y
108,3/109,0 ms con P3.2. Callback medio: 1,609/1,562 ms antes y 1,572/1,571 ms después.
El p95 del intervalo pasa de 112,6/111,3 a 116,6/116,1 ms. Ocupación: 24 consultas
en 12 s; HTTP medio 6,48/6,89 ms. DOM: 516 → 619 nodos, sin reconstrucción del plano.
Tareas acumuladas: 0,852/0,832 → 1,004/1,009 s por pasada. Heap final cercano a 8 MB
en ambas versiones; una medición corta no prueba ausencia de fugas ni rendimiento físico.
Tabla completa y límites metodológicos en `occupancy-dashboard-p32.md`.
Memoria acotada verificada con 10.000 muestras y 512 eventos backend; no se afirma
haber realizado una sesión física de varias horas.

## Bloque 5 — Entrega técnica y límites pendientes

Se documentan arquitectura, contrato, errores, relojes, capturas de cinco estados,
escritorio/móvil, línea temporal, resultados, comandos PowerShell y protocolo conjunto
de una persona. La documentación P3.1 ya está en `docs/` y se conserva.

Archivos modificados por P3.2 (6):

- `README.md`: estado actual y hoja de ruta ambiental.
- `backend/app/main.py`: identidad de evaluación en cabecera HTTP y no-store.
- `frontend/index.html`: contenedores del panel e inspección temporal.
- `frontend/css/styles.css`: estilos y distribución responsive.
- `frontend/js/app.js`: montaje y ciclo de vida independiente.
- `frontend/js/diagnostics.mjs`: intervalo configurable en el sondeo reutilizado.

Archivos creados por P3.2 (17):

- `frontend/js/occupancy.mjs` y `frontend/js/occupancy-ui.mjs`.
- `tests/occupancy.test.mjs` y `tests/test_occupancy_dashboard.py`.
- `tests/occupancy_dashboard_lab.py`, `tests/occupancy_dashboard_browser.py`
  y `tests/occupancy_dashboard_integration.py`.
- `docs/occupancy-dashboard-p32.md` y `docs/progress-p32.md`.
- Ocho PNG sintéticos en `docs/assets/occupancy-p32/`: cinco tarjetas de estado,
  escritorio, móvil y línea temporal. No contienen capturas físicas privadas.

Resultado técnico: 280 Python + 14 MQTT + 92 JavaScript = **386 pruebas superadas**,
además de las comprobaciones de navegador e integración descritas. Se conserva el
aviso conocido Starlette/httpx. No se modifica la lógica de decisión P3.1 ni el firmware,
adquisición, normalización, geometría o parámetros del motor.

Validación manual conjunta y fiabilidad física pendientes. Las capturas P2 carecen de
ground truth sincronizado; su reproducción verifica representación y determinismo,
no precisión de presencia. Los controles de replay previos solo permiten inicio y
velocidad inicial: pausa/reanudación/reinicio se verifican con snapshots en el banco,
y el replay real a 10×/100× mediante ejecuciones separadas. En EOF se congela el reloj.
Plano y ocupación conservan sus relojes previos diferentes durante replay acelerado.

P2 sigue aplazado: UART independiente, geometría, optimización multiobjetivo y seguimiento
de slots. P3.3 será integración de variables ambientales reales, empezando por lux,
antes del motor de decisión energética; después temperatura, humedad, aire y energía.
Ocupación independiente, paneles extensibles y OCCUPIED sin equivalencia con encendido.
La hoja de ruta contempla estado de iluminación, vigencia de sensores, umbrales,
histéresis, retardos, luz artificial sobre el sensor, control manual y respaldo ante fallos.
No se implementan esas adquisiciones o reglas en P3.2.

Desarrollo detenido al cerrar P3.2, a la espera de validación manual del usuario.
Sin commit, push, conexión de pruebas al broker de producción, despliegue ni inicio de P3.3.
