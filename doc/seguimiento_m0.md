# Seguimiento de la milestone de propuesta y diseño

**Fecha:** 29 de noviembre de 2026.  
**Estado:** documentación preparada para revisión; milestone abierta.

## Entregables preparados

- [Propuesta general](propuesta_final.md): problema, solución, entidades y arquitectura.
- [Contratos](diseno_y_contratos.md): transporte, comandos, estados, datos, IPC, idempotencia y límites.
- [Decisiones de diseño](../INFO.md): justificaciones y alternativas.
- [Plan de viabilidad](validacion_ia_whatsapp.md): comprobaciones pendientes de IA y Meta.

## Estado por issue

| Issue | Avance documental | Pendiente para cerrar |
|---|---|---|
| #1 — Aprobación docente | Propuesta y preguntas preparadas | Presentación, respuesta real, observaciones y fecha de entrega acordada |
| #2 — Contratos | Borrador completo de protocolo y dominio | Revisar con el alumno y ajustar al alcance aprobado; confirmar estabilidad de contratos |
| #3 — Modelo de IA | API externa elegida; acceso a Gemini y dos extracciones reales verificados | Revisar e incorporar la evidencia y mantener pendiente la aprobación docente de #1 |
| #4 — WhatsApp | Flujo y checklist de acceso preparados | Comprobar Meta, envío/recepción real y decisión de alcance |

La aprobación docente de #1 continúa pendiente y no se da por obtenida. Se adelantaron la base CLI y el transporte TCP en M1; esto no sustituye la revisión de arquitectura. En #3 se realizaron pruebas externas con datos ficticios y se documentaron los resultados reales, sin integrarlas todavía a la aplicación.

## Presentación para los docentes

Usar la propuesta y consultar especialmente la justificación del proceso de persistencia, la frontera TCP común y el alcance condicionado de WhatsApp. El alumno enviará o presentará el material; no se enviarán mensajes a docentes automáticamente.

| Dato | Registro |
|---|---|
| Fecha de presentación | Pendiente |
| Docente consultado | Pendiente |
| Aprobación y observaciones | Pendiente |
| Alcance acordado de WhatsApp | Pendiente |
| Entrega del 8/12 confirmada | Pendiente |

## Fechas y siguiente paso

La fecha objetivo de M0 es el 29 de noviembre. La entrega propuesta es el 8 de diciembre y la mesa el 15 de diciembre de 2026. Si la respuesta docente se demora, se ajustarán las fechas de implementación y el alcance con evidencia, sin dar aprobación por supuesta.

Primero se revisarán los contratos con el alumno y se registrará la situación docente. Después se elegirá una única integración de IA y se comprobará Meta. La implementación del núcleo corresponde a M1.
