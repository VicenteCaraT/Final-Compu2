# Guía para la consulta docente

**Consulta prevista:** martes 1 de diciembre de 2026.

**Mesa prevista:** martes 15 de diciembre de 2026.

**Objetivo:** acordar problema, alcance y arquitectura, revisar el prototipo y confirmar las condiciones para llegar a la mesa. La aprobación docente sigue pendiente de registro.

La propuesta formal está en [propuesta_final.md](propuesta_final.md). Esta guía sirve para preparar la exposición y la demostración; no sustituye el registro de la respuesta del profesor.

## 1. Orden de presentación: entre 8 y 10 minutos

| Tiempo orientativo | Qué presentar | Material |
|---|---|---|
| 1 minuto | Problema de la ferretería y ejemplo de pedido ambiguo | Secciones 2 y 3 de esta guía |
| 2 minutos | Arquitectura, responsabilidades y mecanismos de comunicación | Diagrama de la propuesta y sección 4 |
| 1 minuto | Estado real: implementado, evaluado y pendiente | Tabla de la sección 5 |
| 2 a 3 minutos | Demo de creación, consulta, idempotencia y persistencia | Sección 6 |
| 2 a 3 minutos | Justificaciones, alcance de WhatsApp y fechas | Secciones 7 y 8 |

El tiempo es una sugerencia para ordenar la consulta, no una duración exigida por la cátedra.

## 2. Apertura sugerida

> Estoy preparando un sistema para una ferretería que recibe pedidos escritos informalmente. La propuesta es usar IA para extraer productos, cantidades y unidades, validar esos datos contra un catálogo y permitir que el usuario revise y confirme el pedido.
>
> El núcleo tiene un cliente por consola y un servidor TCP asíncrono. La persistencia está aislada en un proceso que se comunica mediante colas IPC. La interpretación se ejecutará en workers Celery con Redis, de modo que recibir un pedido no obligue a esperar la respuesta del modelo.
>
> Adelanté un prototipo técnico para comprobar TCP, persistencia e IPC y poder discutir las decisiones sobre código concreto. Ya puedo mostrar creación, consulta, reintentos sin duplicar y persistencia con Docker. Quiero revisar con usted la arquitectura y ajustar el alcance antes de seguir con la integración de tareas e IA.

## 3. Problema y resultado esperado

**Situación:** un comercio recibe mensajes con nombres informales, cantidades, unidades y variantes incompletas. Una persona tiene que transcribirlos, resolver qué producto se pidió y preguntar lo que falta. Se usa este caso como escenario del proyecto; no se presentan métricas ni una validación comercial con una ferretería real.

**Ejemplo:** «Dos bolsas de cemento de 50 kg y tres cintas aisladoras».

**Resultado previsto:** una propuesta con dos bolsas del cemento correspondiente y una aclaración sobre el color de las cintas si existen variantes. La IA extrae menciones; el programa resuelve productos y precios usando el catálogo. Un usuario confirma explícitamente después de revisar.

El catálogo inicial contiene 20 productos, unidades y precios de ejemplo, además de alias que pueden corresponder a varias variantes. La demo actual conserva el texto y crea el pedido; el resultado estructurado completo todavía es el objetivo de M2.

## 4. Arquitectura y requisitos de la materia

Abrir el diagrama de [la propuesta](propuesta_final.md#4-arquitectura-propuesta). Recorrerlo desde el cliente hasta el almacenamiento y después explicar la interpretación propuesta:

1. La CLI envía JSON delimitado por salto de línea a un socket TCP.
2. El servidor atiende conexiones concurrentes mediante `asyncio`.
3. Envía operaciones cortas de almacenamiento por una cola local al hijo de persistencia.
4. El hijo opera sobre SQLite y devuelve respuestas por otra cola; `operation_id` permite resolver la espera correcta.
5. En M2, el servidor publicará tareas de interpretación en Redis y los workers Celery llamarán a Gemini. El servidor aplicará y guardará sus resultados mediante IPC.
6. Si se acuerda WhatsApp, un adaptador FastAPI traducirá webhooks a comandos del mismo núcleo TCP.

| Requisito obligatorio | Aplicación concreta | Estado |
|---|---|---|
| Sockets con múltiples clientes | Servidor TCP común para CLI y futuro adaptador | Implementado; concurrencia probada |
| IPC | Dos colas acotadas entre servidor e hijo SQLite | Implementado |
| I/O asíncrona | Conexiones con `asyncio`; esperas bloqueantes de colas fuera del event loop | Implementado |
| Cola de tareas distribuidas | Celery ejecutará interpretación, Redis será broker y backend | Pendiente de implementar; Redis desplegado |
| Parseo de argumentos | `argparse`: servidor, cliente, conexión, envío y consulta | Implementado |

**Adicionales disponibles:** SQLite, Docker y Compose, manejo de señales y Git incremental. La cola de tareas distribuidas sigue siendo necesaria para completar los requisitos obligatorios.

**Concurrencia:** varias conexiones progresan intercaladas mientras esperan I/O. **Procesos:** servidor y persistencia son procesos separados, y SQLite serializa las operaciones. **Distribución prevista:** los workers Celery podrán ejecutarse fuera del proceso y del equipo del servidor. No se presenta `asyncio` como paralelismo de CPU.

## 5. Estado para comunicar con precisión

| Componente | Evidencia y límite actual |
|---|---|
| TCP, CLI e IPC | Creación, consulta por propietario declarado, límites, errores y correlación implementados |
| SQLite | Catálogo, pedidos e idempotencia transaccional; datos recuperados después de reiniciar |
| Docker y Compose | Núcleo y Redis `healthy`, sin puertos publicados al host, volúmenes comprobados al recrear contenedores |
| Tests | 92 tests Python aprobados en la última ejecución; pruebas de infraestructura Docker realizadas por separado |
| Gemini | API externa elegida; dos extracciones reales guardadas como evidencia. Todavía no integrado al flujo de pedidos |
| Celery | Requisito de M2 pendiente; no hay worker ni interpretación en segundo plano funcionando |
| Validación y confirmación | Diseñadas; falta implementar resolución de productos, corrección, totales y confirmación |
| WhatsApp | Intento real bloqueado por Meta: error 131031 y cuenta restringida; no hay intercambio de mensajes funcionando |

Los pedidos de la demo permanecen en `recibido`, revisión 1. La restricción por remitente no constituye autenticación: el núcleo confía en clientes internos y no se publica en internet.

Evidencia de Gemini: [evaluación](evaluacion_api.md) y [salidas guardadas](resultado_gemini.json). Son dos casos con salida estructurada válida; no son una medición general de precisión. Mostrar esta evidencia no requiere llamar a la API durante la consulta.

## 6. Demo breve y repetible

### Preparar antes de la consulta

Desde la raíz de `Final-Compu2`, preparar un proyecto Compose separado para la presentación:

```bash
docker compose -p consulta-compu2 up --build -d --wait
docker compose -p consulta-compu2 ps
```

Hacer la construcción antes del Meet para no depender de descargas durante la exposición. El proyecto tiene sus propios volúmenes, separados de la ejecución predeterminada. Tener abiertas la propuesta y dos terminales. Comprobar que el Markdown renderiza el diagrama y que no se muestran archivos con credenciales.

### Durante la consulta

**A. Mostrar servicios y salud:**

```bash
docker compose -p consulta-compu2 ps
docker compose -p consulta-compu2 exec nucleo pedidos cliente --host 127.0.0.1 salud
```

Explicar: `healthy` indica que los checks responden; salud realiza el recorrido TCP → IPC → SQLite y devuelve `persistence: "ready"`.

**B. Crear un pedido:**

```bash
docker compose -p consulta-compu2 exec nucleo pedidos cliente --host 127.0.0.1 enviar "Dos bolsas de cemento" --idempotency-key consulta-2026-12-01
```

Copiar `data.order_id`. El `request_id` corresponde a la solicitud TCP y cambia entre solicitudes. El `order_id` identifica el pedido durable.

**C. Consultar y repetir el envío:**

```bash
docker compose -p consulta-compu2 exec nucleo pedidos cliente --host 127.0.0.1 consultar UUID_DEL_PEDIDO
docker compose -p consulta-compu2 exec nucleo pedidos cliente --host 127.0.0.1 enviar "Dos bolsas de cemento" --idempotency-key consulta-2026-12-01
```

Reemplazar `UUID_DEL_PEDIDO` por el identificador copiado. El reintento debe devolver el mismo pedido. Si ya se ensayó con esa clave y texto, recuperar el pedido anterior es el comportamiento esperado. Una compra nueva utiliza otra clave.

**D. Mostrar persistencia tras reemplazar los contenedores:**

```bash
docker compose -p consulta-compu2 down
docker compose -p consulta-compu2 up -d --wait --no-build
docker compose -p consulta-compu2 exec nucleo pedidos cliente --host 127.0.0.1 consultar UUID_DEL_PEDIDO
```

Los volúmenes nombrados permanecen y la consulta recupera el pedido. Si el tiempo de la consulta es breve, mostrar creación y consulta y dejar esta comprobación como evidencia preparada.

**Opcional, si el profesor pide procesos:** `docker compose -p consulta-compu2 top`. Ubicar núcleo, proceso hijo y Redis. La concurrencia de clientes está cubierta por tests de TCP; no atribuir esa evidencia a un único cliente de salud.

### Respaldo si Docker no está disponible

En dos terminales, desde la raíz:

```bash
# Terminal A
PYTHONPATH=src python3 -m pedidos servidor --port 9100 --db-path data/consulta-docente.sqlite3
```

```bash
# Terminal B
PYTHONPATH=src python3 -m pedidos cliente --port 9100 salud
PYTHONPATH=src python3 -m pedidos cliente --port 9100 enviar "Dos bolsas de cemento" --idempotency-key consulta-local-1
```

Esta base local es distinta de la del volumen Docker. Mostrar también los documentos de verificación de [IPC](verificacion_ipc.md) y [Docker](verificacion_docker.md) si no se puede completar una demostración en vivo.

## 7. Justificaciones que conviene poder dar

**¿Por qué TCP si después habrá WhatsApp?** El adaptador de WhatsApp y la CLI usan una misma frontera para enviar pedidos y consultar estados. Las reglas quedan en el núcleo y el protocolo permite explicar framing, correlación, límites y conexiones concurrentes. HTTP sería una alternativa; pedir opinión docente sobre esta elección.

**¿Por qué un proceso para SQLite?** Aísla la conexión y concentra el acceso al almacenamiento, mientras el servidor coordina la red. Añade IPC y un punto de fallo que ya se manejan con límites y cierre. Un hilo dedicado sería más simple a esta escala; SQLite no exige multiproceso y no se afirma una mejora de rendimiento.

**¿Para qué dos tipos de cola?** `multiprocessing.Queue` comunica procesos locales para almacenamiento. Celery y Redis distribuirán las interpretaciones, que pueden demorar y ejecutarse en otros servicios.

**¿Por qué IA?** Para extraer menciones, cantidades y unidades de redacciones variadas. El catálogo y las reglas determinan productos, precios y validez. La confirmación la realiza el usuario. No se propone un agente autónomo.

**¿Qué ocurre si hay un reintento?** La misma clave, remitente y contenido recuperan la creación ya persistida. Un timeout puede ocurrir después de que se guardó el pedido; por eso no se genera una clave nueva al reintentar la misma acción.

**¿Qué pasa si falla Gemini?** La política prevista para M2 es timeout acotado, error persistido y servidor disponible para otros clientes. Todavía falta implementarla y probarla en el flujo completo.

**¿Cómo se usó IA para desarrollar?** Explicar el uso real como apoyo para diseño, revisión y pruebas, y poder ubicar y modificar el código. Los requisitos permiten esa asistencia y evalúan comprensión y autonomía sobre lo entregado.

## 8. Decisiones que hay que obtener del profesor

1. ¿Acepta el problema, la arquitectura y la justificación del socket común y del proceso de persistencia?
2. ¿Se acuerda como alcance base el flujo completo por CLI: recepción → Celery/Gemini → validación → revisión/corrección → confirmación?
3. Meta restringió la cuenta de prueba y solicita verificación de un negocio que el alumno no tiene. ¿Puede WhatsApp quedar como ampliación opcional y presentarse el núcleo completo por CLI? Si exige otro canal, ¿cuál y con qué alcance?
4. ¿Considera suficiente la extracción acotada mediante API externa y catálogo de 20 productos, manteniendo precios y confirmación en el dominio?
5. Para la mesa del 15/12, ¿cuándo revisará y aprobará la versión completa? Los requisitos exigen código completo y aprobado una semana antes: el 8/12 es la fecha máxima de referencia, no solo una fecha para enviar un enlace.

Si hay cambios, anotar exactamente qué entra y qué queda fuera, qué se debe demostrar y cuándo se revisará. La aceptación verbal debe registrarse después de la consulta; no completar esa constancia de antemano.

## 9. Pendientes concretos antes del Meet

- Ensayar la apertura y la demo con los mismos comandos.
- Abrir la propuesta renderizada, el informe de diseño y esta guía.
- Tener el enlace del repositorio y la evidencia guardada de Gemini.
- Poder localizar `server.py`, `persistence/bridge.py`, `persistence/process.py` y `persistence/repository.py`.
- Revisar la regularidad de la materia, requisito de acceso al final, si todavía no se comprobó.
- Llevar una forma de registrar la respuesta docente y la próxima fecha de revisión.

Después de la consulta, actualizar [seguimiento de M0](seguimiento_m0.md), el alcance en la propuesta, las issues #1/#2/#4 y el plan de implementación según lo efectivamente acordado.
