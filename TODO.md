# Trabajo pendiente

## Para acordar en la consulta docente

- [ ] Registrar aprobación, observaciones y alcance real en `doc/propuesta_final.md` e issue #1.
- [ ] Resolver la observación docente sobre persistencia: proceso hijo frente a acceso SQLite dentro del proceso servidor sin bloquear asyncio; conservar un uso de IPC justificado.
- [ ] Acordar una tarea real para Celery y evaluar su componente de CPU frente a I/O, evitando trabajo artificial.
- [ ] Definir una prueba de escalabilidad con el mismo conjunto de tareas y distintas cantidades de workers/concurrencia, registrando tiempo y recursos.
- [ ] Ajustar arquitectura y contratos de #2 después de acordar esas decisiones.
- [ ] Acordar el tratamiento de WhatsApp ante la restricción de Meta (#4).
- [ ] Confirmar la fecha de revisión y aprobación del código completo para la mesa del 15/12.

## Para completar el flujo del final

- [ ] Integrar Celery y Redis con publicación, consulta y persistencia de estados (#10).
- [ ] Implementar el adaptador real de Gemini, validar su salida y controlar fallos (#11).
- [ ] Resolver menciones contra catálogo, ambigüedades, cantidades, unidades y totales (#12).
- [ ] Permitir revisión, corrección y confirmación explícita por CLI (#13).
- [ ] Probar fallos, resultados repetidos, reinicio y cierre de los servicios integrados (#17).
- [ ] Evaluar un conjunto definido de pedidos y registrar mediciones sin generalizar resultados (#18).
- [ ] Mantener instalación, documentación y demostración reproducibles (#19).
- [ ] Presentar la versión completa y obtener la revisión docente en el plazo acordado (#20).
- [ ] Resolver observaciones y ensayar explicaciones y modificaciones en vivo (#21/#22).

## Integración condicionada a acuerdo y acceso externo

- [ ] Webhook FastAPI, adaptación TCP y mensajes WhatsApp (#14–#16), únicamente con el alcance acordado con el profesor. La cuenta de prueba está restringida; no se considera una integración disponible ni un recorte ya autorizado.

## Posibles versiones posteriores al alcance del final

- Recuperación automática y reconciliación completa de trabajos interrumpidos.
- Autenticación de clientes y roles para uso fuera de la red interna confiable.
- Gestión de stock, pagos y facturación.
- Interfaz visual y nuevos canales, mensajes de voz o imágenes.
- Evaluación de más proveedores o de un modelo local si existe una necesidad concreta.

Estas ampliaciones no se incorporan al compromiso del final sin revisar tiempo y alcance.
