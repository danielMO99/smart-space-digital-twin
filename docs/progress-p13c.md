# Progreso P1.3c

## Bloque 1 — Punto de partida y contratos

- HEAD inicial `8451969` (P1.3b), Git limpio. Documentación y frontend revisados.
- Validación manual aportada por el usuario: simulación y directo sin telemetría satisfactorios; visualización con objetivos físicos pendiente por radar desconectado.
- El WS frames conserva el informe original en `acquisition.report`, incluidos boot_id, seq, rx_us y slots locales. No hace falta cambiar contratos ni backend.
- La transformación existente es rotación antihoraria y traslación; eje frontal local +Y, lateral +X. Las referencias usarán esa misma convención sin modificar posiciones.
- El replay actual ofrece inicio y velocidad de arranque, no pausa/reanudación por API. Se validarán interrupciones del flujo y distintas velocidades sin inventar controles de reproducción.
- Se conserva copia del frontend P1.3b para comparación. Ensayos solo locales y con brokers propios; sin producción, firmware, originales, commit o push.

Pendiente: histórico acotado, referencias, integración, pruebas y documentación final dentro del repositorio original.

## Bloque 2 — Histórico y referencias

- Histórico independiente de tres slots, conservación máxima 30 s / 600 muestras por slot; ventana inicial 10 s. Activación visual, puntos individuales y limpieza manual.
- Identidad frames boot_id + seq segura; redistribuciones ignoradas. Reinicios vacían historial; ausencia, silencio >2 s, saltos de secuencia, caducidad y exteriores separan tramos. No se inventan puntos en bordes.
- Ventana en tiempo monotónico del navegador, incluso en replay; intervalo rx_us grabado informado por separado. Pausas del flujo no duplican informes; el histórico expira durante la pausa.
- Inspección de un slot con originales locales solo cuando existen en report.slots. Distancia planar, proyección lateral y ángulo derivados de globales y orientación configurada; ninguna corrección de posiciones.
- Referencias opcionales +Y local, origen y cuadrícula global. Los controles no alteran geometría ni datos.
- Renderizado con grupos y 18 paths SVG permanentes; sin añadir timers, almacenamiento persistente ni librerías. Consulta de diagnóstico independiente.
- Pendientes pruebas unitarias, de integración, visuales y rendimiento.

## Bloque 3 — Pruebas funcionales y visuales

- 215 pruebas Python y 44 JavaScript superadas (18 nuevas de histórico/geometría).
- Banco espacial de navegador superado, sin excepciones JavaScript: cuatro resoluciones, filtros, puntos, limpieza, duplicados, reinicios, caducidad, pausa y fuentes.
- Revisión visual: plano con escala métrica intacta; inspección y controles legibles en escritorio/tableta/móvil. Las capturas de este banco son sintéticas.
- Integración con backend real superada en simulación y bancos MQTT frames/legacy, incluyendo reconexión, caducidad y objetivos exteriores.
- Pendiente completar replays, regresión visual P1.3b, MQTT con capturas locales, rendimiento y entrega en repositorio.

## Bloque 4 — Integración y rendimiento completados

- 12 pruebas MQTT pasadas, incluidas las tres que requieren capturas locales; 40 comprobaciones de regresión visual P1.3b sin excepciones.
- Seis escenarios reales de aplicación completados: simulación, bancos frames/legacy, replay físico 10×, sintético 0,5× y legacy de procedencia desconocida 50×. Todos observaron histórico y 18 paths fijos.
- Comparación alternada con tres slots: callback medio 0,526 ms (P1.3b), 1,656 ms (P1.3c/10 s), 3,315 ms (P1.3c/30 s). Intervalo WS mediano 109,250 / 108,900 / 109,400 ms. No se observa degradación significativa de cadencia en este ensayo local.
- DOM fijo: 516 nodos con ventanas de 10 y 30 s. Límites de buffers y expiración verificados con 10 000 informes; no se certifica ejecución prolongada en hardware físico.
- Revisión final de signos reforzada con rotaciones 90°, −45° y 180°; suite JavaScript final: 44 pasadas.
- La repetición visual detectó estado residual en la fixture (boot y generación del ensayo anterior). Se corrigió el runner para restablecer esos valores, pausa y congelación al iniciar; la batería final pasó con ese aislamiento, 15 snapshots de escenario/resolución y todas las aserciones espaciales, sin excepciones. No exigió cambiar código del producto.

## Bloque 5 — Entrega y parada en P1.3c

- Se incorporan 11 archivos acotados al repositorio original: cuatro existentes modificados y siete nuevos. Los dos informes residen en docs/ y tienen copia en outputs/p13c/ del trabajo de Codex.
- README actualizado hasta P1.3c; documentación con decisiones, límites, evidencia y comandos PowerShell de simulación, replay aislado y radar físico para el usuario.
- Se conserva el backend, adquisición, diagnóstico, firmware, geometría, configuración y originales. Sin staging, commit, push, despliegue ni conexión al broker de producción.
- Evidencia visual local; no se publica toda la batería ni se añaden imágenes al README. Capturas sintéticas de escritorio/móvil seleccionadas como candidatas para revisión posterior.
- Validación manual con objetivos físicos pendiente por radar desconectado. No se interpreta el lateral como error medido y no se avanza a P2.
