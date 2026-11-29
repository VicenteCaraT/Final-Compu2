# Final de Computación II

Propuesta de sistema de recepción y validación de pedidos de ferretería con inteligencia artificial y una integración prevista con WhatsApp.

**Estado:** servidor TCP asíncrono y cliente CLI disponibles (M1, paso 2). Persistencia e interpretación pendientes. La aprobación docente de M0 continúa sin registrar.

## Primeros comandos

La instalación está en [INSTALL.md](INSTALL.md). Para revisar la base sin instalar:

```bash
PYTHONPATH=src python3 -m pedidos --help
PYTHONPATH=src python3 -m pedidos servidor --mostrar-config
PYTHONPATH=src python3 -m pedidos cliente --port 9100 --mostrar-config
```

`--mostrar-config` no abre sockets ni SQLite. Para probar TCP, ejecutar en terminales distintas:

```bash
PYTHONPATH=src python3 -m pedidos servidor
PYTHONPATH=src python3 -m pedidos cliente salud
```

Los comandos `cliente enviar "..."` y `cliente consultar UUID` ya transmiten solicitudes; por ahora responden que la persistencia está pendiente (#7/#8). Ver [instalación y uso](INSTALL.md) y [verificación de TCP](doc/verificacion_tcp.md).

## Documentación

- [Propuesta final](doc/propuesta_final.md): problema, solución, alcance y arquitectura.
- [Diseño y contratos](doc/diseno_y_contratos.md): protocolo TCP, datos, estados, IPC e idempotencia.
- [Decisiones de diseño](INFO.md): justificación de tecnologías y alternativas.
- [Viabilidad de IA y WhatsApp](doc/validacion_ia_whatsapp.md): pruebas externas pendientes.
- [Seguimiento de M0](doc/seguimiento_m0.md): avances y condiciones para cerrar la primera milestone.

- [Plan de M1](doc/plan_m1.md): pasos de implementación y evidencia de cierre.

## Planificación

- [Milestones](https://github.com/VicenteCaraT/Final-Compu2/milestones).
- [Issues](https://github.com/VicenteCaraT/Final-Compu2/issues).

Entrega propuesta para revisión: **8 de diciembre de 2026**. Mesa prevista: **15 de diciembre de 2026**. Las fechas y el alcance se ajustarán según la aprobación docente.

## Material de referencia

El repositorio hermano `compu2_um_2026` contiene la teoría, ejemplos, ejercicios y requisitos del final. Se utilizará como biblioteca; el desarrollo propio quedará en este repositorio.
