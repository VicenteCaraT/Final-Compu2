# Final de Computación II

Propuesta de sistema de recepción y validación de pedidos de ferretería con inteligencia artificial y una integración prevista con WhatsApp.

**Estado:** servidor TCP asíncrono, cliente CLI y persistencia SQLite mediante un proceso hijo y colas IPC disponibles (M1, paso 5). Creación y consulta de pedidos, idempotencia y cierre coordinado verificados con 92 tests. Dockerfile y Compose con núcleo, Redis y volúmenes verificados. Interpretación con IA pendiente. La aprobación docente de M0 continúa sin registrar.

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

Para guardar un pedido:

```bash
PYTHONPATH=src python3 -m pedidos cliente enviar "Dos bolsas de cemento" --idempotency-key demo-1
```

Copiar el `data.order_id` devuelto y usarlo en `cliente consultar UUID_DEL_PEDIDO`. El `request_id` identifica la solicitud, no el pedido. Repetir el mismo envío con la misma clave devuelve el pedido existente. Los pedidos permanecen en `recibido` hasta implementar M2. Ver [instalación y uso](INSTALL.md) y [verificación de IPC](doc/verificacion_ipc.md).

## Ejecutar con Docker Compose

```bash
docker compose up --build -d --wait
docker compose exec nucleo pedidos cliente --host 127.0.0.1 salud
```

El núcleo y Redis tienen checks de salud y volúmenes persistentes. Los puertos permanecen dentro de la red de Compose. Redis se utilizará al integrar Celery en M2. Ver [verificación de Docker](doc/verificacion_docker.md) para enviar pedidos, recrear contenedores y comprobar persistencia.

## Documentación

- [Guía para la consulta docente](doc/guia_consulta_docente.md): guion, demostración y decisiones de alcance pendientes.
- [Propuesta final](doc/propuesta_final.md): problema, solución, alcance y arquitectura.
- [Diseño y contratos](doc/diseno_y_contratos.md): protocolo TCP, datos, estados, IPC e idempotencia.
- [Decisiones de diseño](INFO.md): justificación de tecnologías y alternativas.
- [Viabilidad de IA y WhatsApp](doc/validacion_ia_whatsapp.md): pruebas externas pendientes.
- [Seguimiento de M0](doc/seguimiento_m0.md): avances y condiciones para cerrar la primera milestone.

- [Plan de M1](doc/plan_m1.md): pasos de implementación y evidencia de cierre.
- [Verificación de IPC](doc/verificacion_ipc.md): arquitectura, pruebas, reinicio y cierre por señales.
- [Verificación de Docker](doc/verificacion_docker.md): imagen, Compose, configuración y volúmenes.

## Planificación

- [Milestones](https://github.com/VicenteCaraT/Final-Compu2/milestones).
- [Issues](https://github.com/VicenteCaraT/Final-Compu2/issues).

Entrega propuesta para revisión: **8 de diciembre de 2026**. Mesa prevista: **15 de diciembre de 2026**. Las fechas y el alcance se ajustarán según la aprobación docente.

## Material de referencia

El repositorio hermano `compu2_um_2026` contiene la teoría, ejemplos, ejercicios y requisitos del final. Se utilizará como biblioteca; el desarrollo propio quedará en este repositorio.
