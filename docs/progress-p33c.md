# P3.3c — Progreso y cierre técnico

## Estado inicial

05-12-2026. Leídos `AGENTS.md`, frontend P1.3/P3.2, módulo ambiental P3.3a, ejemplos
API, JSON Schema de mensajes, adquisición, fixtures, replay y documentación anterior.
Git limpio en el repositorio original, HEAD `4a06b569487e3b244ba8126ac79f7501cb780a45`. La consulta Git dentro del sandbox no reconocía
el worktree; se verificó correctamente con acceso al repositorio original. Se guardó
una copia de los archivos que se iban a editar y sus SHA256; cada aplicación de cambios
comprobó el hash previo para evitar sobrescribir cambios concurrentes.

La respuesta real sin sensores previamente validada por el usuario es correcta y se
conserva exactamente en JSON. Hay una nueva prueba para su forma completa, salvo el
instante monotónico variable. No se conectó el agente al broker de producción.
P3.3c se adelanta a P3.3b porque el hardware llegará después; no hay sensor físico.

## Decisiones técnicas

- Panel ambiental aislado del plano y del motor de ocupación. Una tarjeta por sensor.
- Lux cero válido, valores caducados/históricos separados y fallo de API explícito.
- Historial existente del backend, reemplazo de instantáneas y puntos originales.
  Sin acumulación por consulta, interpolación ni persistencia. Capacidad y cobertura
  visibles; selector 1/5/15 min, 5 min inicial.
- Comparación temporal mediante cabecera común y bases temporales iguales, con
  observaciones de ocupación HTTP acotadas. Las fixtures de relojes distintos no se
  alinean. El replay combinado sí comparte referencia comprobada.
- Sondeo ambiental serial ~1 Hz, timeout 2 s y límite de confirmación API 3,5 s.
  No se replica el TTL ni el estado de disponibilidad del backend.
- Productor sintético optativo reutilizando fixtures P3.3a y validación real. Endpoint
  restringido al productor en memoria; ningún cliente MQTT ni publicación de órdenes.
- Cabeceras de identidad aditivas para reset. `/api/runtime` previo se conserva salvo
  la capacidad `environment_simulation: true` en arranque sintético explícito.
- Cálculo de discontinuidades lineal; DOM estable y ningún redibujado del plano
  provocado por el panel ambiental. Sin dependencias nuevas.

Diseño, contratos, operación, capturas y comandos exactos:
[environment-dashboard-p33c.md](environment-dashboard-p33c.md).

## Archivos de implementación modificados

- `backend/app/main.py`: identidad de evaluación/reloj, integración del productor,
  capacidad runtime optativa y endpoint de simulación cerrado por modo.
- `frontend/index.html`: contenedores ambiental y temporal.
- `frontend/css/styles.css`: tarjetas, gráficos, controles y orden móvil.
- `frontend/js/app.js`: montaje, contexto runtime y ciclo de vida.
- `frontend/js/occupancy-ui.mjs`: entrega de instantánea/fallo mediante callback.
- `frontend/js/occupancy.mjs`: lectura aditiva de cabecera de reloj común.
- `README.md`: estado y hoja de ruta, P3.3c adelantada respecto a P3.3b.

Archivos nuevos:

- `backend/app/environment/simulation.py`
- `frontend/js/environment.mjs`
- `frontend/js/environment-ui.mjs`
- `tests/environment.test.mjs`
- `tests/test_environment_dashboard.py`
- `tests/environment_dashboard_lab.py`
- `tests/environment_dashboard_browser.py`
- `tests/environment_dashboard_integration.py`
- `docs/environment-dashboard-p33c.md`
- `docs/progress-p33c.md`
- `docs/environment-performance-p33c.json`
- `docs/assets/environment-p33c/`: capturas y JSON de comprobaciones/benchmark.

No se modificaron pruebas anteriores, núcleo `backend/app/occupancy`, adquisición,
normalización, firmware activo, configuración de habitación ni capturas originales.
Las pruebas antiguas de C++ únicamente compilan su unidad de prueba, sin flasheo.
Revisión final: `git diff --check` satisfactorio; diff vacío para todas esas áreas
protegidas. Siete archivos existentes modificados y 49 archivos nuevos, de los que
38 son capturas y evidencia JSON bajo `docs/assets/environment-p33c/`.

## Pruebas y resultados

| Grupo | Resultado final |
|---|---:|
| Python sin broker | 382 superadas, sin omisiones |
| MQTT con broker propio aislado | 23 superadas, sin omisiones en el conjunto ejecutado |
| JavaScript | 131 superadas |
| Total automatizado Python/MQTT/JS | **536 superadas** |
| Navegador ambiental / errores / responsive | 29 comprobaciones |
| Navegador contra fuente sintética real | 9 comprobaciones |
| Navegador contra ReplaySession real a 1×/10× | 4 comprobaciones |
| Navegador P3.2 anterior sin modificar | 46 comprobaciones |
| Total navegador | **88 comprobaciones, 0 excepciones JavaScript** |
| Resoluciones | 1920×1080, 1366×768, 768×1024, 390×844 |

21 pruebas Python y 39 JavaScript nuevas respecto a P3.3a. No se rebajó ninguna
aserción anterior. Se ejecutó la regresión final completa Python/JavaScript después
de integrar todas las modificaciones funcionales. MQTT se ejecutó como 22 pruebas
superadas + una inicialmente omitida por ruta de captura ausente; se ejecutó esa
prueba separadamente con la ruta correcta y pasó. La omisión inicial Python de una
captura legacy desapareció al configurar la ruta en la regresión final.

Cobertura solicitada:

| Requisitos | Evidencia |
|---|---|
| Sin sensores, waiting, fresh, cero, decimales, stale, invalid, disconnected, recovery | Tests API/serie y capturas de navegador |
| Fallo HTTP, JSON malformado, timeout, respuestas antiguas | Test de sondeo serial previo + pruebas ambientales y navegador |
| Múltiples sensores, vacío, acotación, duplicados, discontinuidades | Nuevas pruebas JS y backend, contratos P3.3a |
| Sesiones, procedencia live/synthetic/replay, pausa, velocidad, reset | Cabeceras, serie JS, drivers previos, MQTT y navegador |
| Independencia radar/ocupación/ambiente | Backend P3.3a, nuevas pruebas y escenarios occupied/stale y vacant/fresh |
| Controles vedados en real, ausencia de datos inventados | Tests 409 en real/replay/simulador sin fixture y registro real vacío |
| Plano, trayectorias, filtros, frontend anterior | 46 comprobaciones originales P3.2 + nuevas verificaciones DOM |

Los datos de replay de la aplicación completa son la fixture combinada sintética
P3.3a, con 161 frames a 10 Hz y tres mediciones ambientales en 0, 2 y 15 s.
El JSON ambiental final es idéntico a 1× y 10×, con 150,5 lx y edad virtual de 1 s.
Las pruebas previas cubren también replay radar solo, ambiental solo, velocidades
0,5×/100×, pausa y cambio de velocidad. Las capturas físicas locales preexistentes
se usaron exclusivamente como entradas de regresión; no validan VEML7700.

## Rendimiento

Referencia frontend P3.3a conservada antes de editar. Banco local idéntico de radar,
12 s tras calentamiento, mismo navegador y backend. Medias WS 108,612/107,875 ms;
manejador WS 0,689/0,685 ms; 48/60 consultas HTTP, las 12 adicionales ambientales.
Tareas navegador 0,498/0,538 s; layout 0,0895/0,0963 s. Heap final 6,18/6,24 MB
sin GC forzado: no es una medición de memoria retenida. Los números corresponden al
cierre del cálculo lineal de gráficos; el texto final de ayuda/validación añade dos
nodos por sensor sin cambiar el flujo de render. Resultado satisfactorio para este
ensayo local; no acredita el rendimiento de Raspberry Pi.

20.000 muestras virtuales a 2 s mantienen el historial configurado de 16 entradas;
20.000 consultas HTTP de serie no duplican muestras. La comparación está limitada
a 2.000 observaciones y 900 s. No se realizó un ensayo prolongado de varias horas
reales; ese ensayo en hardware destino queda pendiente. Datos completos en
[environment-performance-p33c.json](environment-performance-p33c.json).

## Incidencias resueltas

- Cinco pruebas iniciales detectaron el nuevo campo `environment_simulation: false`
  en runtime normal. Se corrigió el código para no añadirlo fuera del modo explícito;
  las pruebas anteriores permanecieron intactas y pasaron.
- El nuevo test visual esperaba 120,75 lx al final de replay; los bytes de la fixture
  P3.3a contienen 150,5 lx. Se corrigió la expectativa del test nuevo y se repitió.
- Se detectaron rutas de captura/compiler no configuradas en la primera ejecución;
  se declararon las rutas locales ya existentes para completar todas las regresiones.
- Se conserva el aviso previo Starlette/httpx. No se cambian dependencias para
  resolver una deprecación ajena al incremento.
- Los perfiles de navegador nuevos P3.3c se crean bajo el directorio de evidencia y
  se eliminan al cerrar; solo se terminan procesos lanzados por el propio banco.

## Límites, recomendaciones y cierre

Pendiente validación manual del usuario y validación física P3.3b. No existe prueba
de precisión/cadencia real VEML7700, exposición sincronizada, errores I²C o rendimiento
Pi5. El historial es finito en memoria; la ventana de 15 min puede tener cobertura
parcial. Las fixtures ambientales y la ocupación simulada no comparten reloj.
No se añaden controles nuevos de replay a la UI, ni decisiones energéticas.

P3.3b propuesto: un VEML7700 inicialmente; verificar placa/cableado y dirección 0x10,
SDA21/SCL22, intervalo 2 s/TTL 10 s provisionales; registrar el sensor mediante
`environment.example.json`; probar luz baja/alta/cero físico, fallos y recuperación.
Los dos módulos previsiblemente comparten dirección; no conectarlos simultáneamente
sin una solución I²C específica verificada. La propuesta YAML anterior permanece
documental, sin incluirla ni compilarla como firmware activo en este incremento.

No hubo commit, push, despliegue, conexión al broker de producción, actuación física,
modificación del motor de ocupación ni avance a P3.3b/P4. **Desarrollo P3.3c detenido
al concluir este incremento, a la espera de validación del usuario.**
