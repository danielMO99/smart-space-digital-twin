# Progreso P1.3b

## Bloque 1 — Inspección y referencia

- Repositorio original: `C:\Users\danie\Desktop\smart-space-digital-twin`.
- HEAD inicial: `8171702`, P1.3a consolidada; estado Git limpio, verificado con acceso de lectura al repositorio.
- Revisados AGENTS.md, README, arquitectura, P1.2a/P1.2b/P1.3a, contratos de informes y diagnóstico, frontend y pruebas existentes.
- Trabajo y ensayos en copia aislada; referencia frontend anterior conservada para capturas y benchmark equivalentes.
- Alcance: presentación HTML/CSS/JS/SVG, pruebas y documentación. Sin cambios en firmware, adquisición, motor de diagnóstico, geometría ni capturas originales. Sin producción, despliegue, commit o push.
- Decisión: filtros afectan al plano; la tarjeta permanece con estado oculto explícito. Slots no son identidades.

Pendiente: implementación, pruebas, revisión visual, comparación de rendimiento y validación manual del usuario.

## Bloque 2 — Diseño, plano y tarjetas

- Sistema oscuro con variables CSS, turquesa principal, tres colores de slot y estados semánticos con texto/símbolos.
- Cabecera compacta, fuente/adquisición explícitas y cuatro KPI. Layout de escritorio y apilado en tablet/móvil.
- Plano conserva geometría, proyección y escala igual en ambos ejes; se amplía solo el margen SVG para etiquetas X/Y.
- Tarjetas persistentes: detección/ausencia/desconocido, coordenadas, velocidad radial, resolución informada, exterior y ocultación. Sin trayectorias ni cobertura inventada.
- Sin modificación de geometry.mjs ni config/room.json. Superadas las 21 pruebas JS previas.

## Bloque 3 — Comunicaciones, diagnóstico e histórico

- Servicio, WebSocket, API, MQTT y frescura independientes; los KPI muestran desconocidos con raya y explicación.
- Simulación no presenta métricas físicas; replay identifica tasas del ensayo y contadores ESP históricos; legacy etiqueta edad del campo válido.
- Cinco secciones técnicas desplegables y cuadrículas; se conserva la información previa y se añaden intervalos, política, memoria y referencia inicial.
- Panel montado una sola vez: actualizaciones de valores y paths SVG, sin reconstrucción de controles ni pérdida de foco/apertura.
- Gráfico ajusta el viewBox a su ancho, cinco referencias verticales y temporales, umbral visible, puntos cero y huecos desconocidos. Sin interpolación de muestras ausentes ni suavizado.
- Pendiente validación completa de navegador, rendimiento y regresión Python/MQTT.

## Bloque 4 — Regresión y verificación visual

- 215/215 Python, incluidas capturas opcionales y prueba C++ existente; 12/12 MQTT aisladas; 26/26 JavaScript.
- Aviso Starlette/httpx preexistente. Un primer comando MQTT desde carpeta incorrecta falló en imports; repetido desde la raíz, correcto.
- Edge: 40 comprobaciones de estado/layout, cero excepciones. Resoluciones 1920×1080, 1366×768, 768×1024 y 390×844; paneles técnicos abiertos y variantes móviles de simulador/replay/fallos.
- Se aumentó el texto del plano tras revisar las primeras capturas. Igual escala X/Y y ausencia de overflow verificadas.
- Teclado: foco y apertura conservados. El ensayo CDP inicial omitía el carácter Enter; corregido el ensayo, pasó sin cambiar la lógica de la interfaz.
- Contraste de texto sobre la superficie más clara: mínimo 6,77:1 en la paleta comprobada; controles deshabilitados y líneas de cuadrícula no incluidos en esa afirmación.
- Aplicación real: simulador con controles y fallos HTTP/WS; bancos frames y legacy sintéticos con broker propio; replay real 1180/1180, sintético 6/6 y legacy de origen no declarado 767, todos complete y cero errores del consumidor.
- La cuota de revisión automática interrumpió el arranque inicial el 28/11; reanudado el 29/11 con autorización vigente. No se presentó como un resultado de prueba ni se omitió su ejecución.

## Bloque 5 — Rendimiento y preparación de entrega

- Tres pasadas alternas de 12 s por versión, tres objetivos móviles, diagnóstico abierto, 61 muestras API, mismo banco y navegador.
- Cadencia: 9,165 Hz antes / 9,118 Hz después. Callback WS medio: 0,222 / 0,257 ms; p95: 0,400 / 0,400 ms.
- Trabajo del hilo principal por 12 s: 247,526 / 238,384 ms (−3,7 %). No se observa degradación significativa en este banco; no es una certificación de Raspberry ni latencia física.
- Nodos DOM finales constantes en las tres pasadas: 284 antes, 415 después. Se retienen tres tarjetas y un snapshot acotado; sin historiales crecientes nuevos.
- Documentación de decisiones, semántica, evidencia, reproducción y comando exacto de radar real en frontend-design-p13b.md.
- Pendiente en este punto: aplicar los once archivos preparados, verificar diff/hashes y cerrar. La validación manual del usuario seguirá pendiente antes de commit/push.

## Cierre — P1.3b implementada y verificada

- Aplicados once archivos al repositorio original tras confirmar HEAD y Git limpio, con verificación previa y posterior de SHA-256.
- `git diff --check` correcto. Treinta archivos de backend/adquisición/configuración/firmware/capturas y los módulos geometry/runtime comprobados en el conjunto protegido, sin cambios.
- Capturas, resultados, contraste, comparación de rendimiento, patch y manifiesto entregados en outputs/p13b; las evidencias no se versionan.
- Estado final: implementación y validación local completas. Pendiente únicamente validación manual del usuario con radar real antes de commit/push.
- Sin producción, despliegue, cambios de firmware, commit ni push. Desarrollo detenido en P1.3b.

## Revisión previa al commit — documentos y selección visual

- Confirmada la presencia de `docs/frontend-design-p13b.md` y `docs/progress-p13b.md` en el repositorio original. Las rutas de Documents/Codex eran copias de entrega; no el único destino de los informes.
- Seleccionadas como candidatas para el README las capturas `visual/after/replay-synthetic.png` y `visual/after/mobile-replay-synthetic.png`, con escritorio como principal y móvil opcional.
- Selección y pie propuesto documentados en frontend-design-p13b.md. Son fixtures de presentación sintéticas y deben identificarse como tales.
- Preparación limitada a los dos documentos para el futuro commit. Sin incorporar toda la evidencia, modificar el README, realizar commit o push. La validación manual del usuario continúa pendiente.
