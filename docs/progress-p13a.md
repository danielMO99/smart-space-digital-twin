# Progreso P1.3a

## Bloque 0 — inspección y causa raíz (2026-11-28)

Git limpio en consolidate/p12a, base 32bbd15 (P1.2b ya consolidada). Leídos AGENTS, encargo, arquitectura, contratos y documentación P1.1c.4/P1.2a/P1.2b.

Causa comprobada antes de modificar: setup() usa config.simulation.enabled para la etiqueta; bootstrap() consulta simulación en cualquier modo distinto de replay; onmessage() etiqueta todo lo que no es replay como directo. simulation_enabled describe configuración, no el productor seleccionado con SMARTSPACE_SOURCE. El panel P1.2b consulta acquisition.source/mode y por eso acierta.

Pendiente: contrato operativo mínimo, controles y vigencia visual, pruebas automatizadas, navegador aislado, documentación y regresión. No commit/push ni conexión al broker de producción.

## Bloque 1 — contrato y presentación

Modificados backend/app/main.py (/api/runtime añade acquisition_mode sin cambiar /health), mqtt_capture/replay_app.py (procedencia explícita; ausente = unknown), frontend/index.html, css/styles.css, js/app.js y diagnostics.mjs. Nuevo js/runtime.mjs con modelos puros de fuente y presentación. Reutilizado el sondeo serial de diagnóstico con URL/validador opcionales; comportamiento anterior por defecto conservado.

Controles específicos ocultos hasta identificar la fuente; filtros visuales independientes. WebSocket se etiqueta como transporte, separado del diagnóstico. Se retiran posiciones al perder conexión o superar 2 s sin estados; ese límite es del navegador y no calcula salud del radar. Cero de informe vigente y falta de posición legacy se distinguen. Fuera de habitación y filtros explican diferencias con el plano.

Verificación inicial: 16 pruebas JS previas correctas. Añadidas pruebas runtime/presentación y contrato backend; pendientes ejecución, ensayos de navegador y regresión completa. No adquisición, geometría ni originales modificados.

## Bloque 2 — pruebas de contrato, presentación y regresión

Nuevos tests/runtime.test.mjs (5 pruebas) y tests/test_frontend_runtime.py (9 pruebas). 21/21 JS y 215/215 Python correctas; 12/12 MQTT correctas, incluidas capturas reales opcionales. Warning anterior de Starlette/httpx conservado, sin nuevas dependencias.

Primera ejecución: una aserción anterior exigía el JSON exacto del runtime del simulador. Se redujo la ampliación acquisition_mode al modo ld2450; contrato simulator conservado. La prueba de carga MQTT expuso una carrera del propio ensayo: accepted aumenta antes de llamar a StateHub.publish. tests/test_frame_backend_integration.py ahora espera contador y publicación, no solo el contador intermedio. No cambia adquisición ni el criterio de contenido; segunda ejecución completa MQTT correcta.

Nuevo tests/frontend_lab.py: banco visual explícitamente sintético con IsolatedBroker, conexión existente de P0.3 y puente real, ejecutando modo directo frames/legacy sin alcanzar la rama de conexión a producción. Secuencia de 4 s: 0, 1, slots 1+3, 3, uno exterior, silencio, desconexión del consumidor, recuperación. No añade endpoints al producto. Validación en navegador en curso; pendientes evidencia final, documentación y revisión de diff.

## Bloque 3 — navegador y cierre

Comprobados en Edge: directo frames/legacy con MQTT aislado, simulador, replay real y sintético, replay de procedencia no declarada, runtime desconocido, fallo HTTP de diagnóstico, cierre/silencio/reconexión WS, recuperación de carga inicial, 0–3, 1+3, exterior y filtros. Capturas PNG y muestras DOM en outputs/p13a/visual, fuera de Git. Inspección visual de las capturas realizada. El banco espera confirmación de resuscripción antes de reanudar publicación tras su desconexión deliberada y propaga fallos al cerrar el servidor, sin añadir endpoints.

Real: 1180/1180, sintético: 6/6; legacy original: 767/767 y 10 retenidos omitidos. Todos complete y cero errores. Recepción navegador en replay real 9,232 Hz, mediana 109,15 ms y p95 118,3 ms; cero excepciones JS. No es validación de precisión física.

README actualizado y decisiones, criterios, archivos, comandos Windows y límites en frontend-functional-p13a.md. 215 Python, 12 MQTT y 21 JS correctas. Las pruebas anteriores no afectadas se conservan. Warning previo de Starlette/httpx documentado. Cuatro originales verificados por SHA-256 y archivos de adquisición/firmware/geometría/fixtures sin diff. Pendiente únicamente revisión visual manual del usuario para autorizar publicación. Sin commit/push, despliegue ni avance de fase.
