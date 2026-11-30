# Seguimiento de la milestone de propuesta y diseño

**Actualizado:** 30 de noviembre de 2026; consulta prevista para el 1 de diciembre.\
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
| #3 — Modelo de IA | Cerrada: API Gemini elegida y dos extracciones reales registradas | La integración de aplicación corresponde a M2; aprobación global de #1 pendiente |
| #4 — WhatsApp | Intento de prueba bloqueado: error 131031, cuenta restringida y solicitud de verificación de negocio | Acordar alcance con el docente; no hay envío/recepción funcionando ni recorte autorizado |

La aprobación docente de #1 continúa pendiente y no se da por obtenida. Se adelantó M1 con CLI, transporte TCP, persistencia SQLite por IPC y Docker Compose; el PR #28 está mergeado. Esto no sustituye la revisión de arquitectura. En #3 se realizaron pruebas externas con datos ficticios y se documentaron los resultados reales, sin integrarlas todavía a la aplicación.

## Presentación para los docentes

Usar la [guía de consulta](guia_consulta_docente.md) y la propuesta; consultar especialmente la justificación del proceso de persistencia, la frontera TCP común y el alcance condicionado de WhatsApp. El alumno enviará o presentará el material; no se enviarán mensajes a docentes automáticamente.

| Dato | Registro |
|---|---|
| Fecha de presentación | Prevista para el 1/12/2026; realización y resultado pendientes |
| Docente consultado | Pendiente |
| Aprobación y observaciones | Pendiente |
| Alcance acordado de WhatsApp | Pendiente |
| Fecha de revisión y aprobación del código completo | Pendiente; confirmar margen para cumplir la semana previa a la mesa del 15/12 |

## Fechas y siguiente paso

La fecha objetivo de M0 es el 29 de noviembre. La entrega propuesta es el 8 de diciembre y la mesa el 15 de diciembre de 2026. Si la respuesta docente se demora, se ajustarán las fechas de implementación y el alcance con evidencia, sin dar aprobación por supuesta.

El siguiente paso es presentar el estado real, revisar contratos y arquitectura y registrar la respuesta docente. Gemini ya fue elegido y evaluado; Meta bloqueó la cuenta de prueba. M1 está implementada y M2 todavía no comenzó su integración. Acordar WhatsApp y el plazo de revisión antes de ampliar el alcance.
