# Propuesta de final: sistema de pedidos de ferretería con IA

**Materia:** Computación II — Universidad de Mendoza, 2026.

**Estado:** propuesta pendiente de aprobación docente. El núcleo técnico ya tiene una implementación inicial; las secciones siguientes describen el sistema completo que se propone entregar y distinguen sus funcionalidades pendientes.

## 1. Problema que se busca resolver

Una ferretería puede recibir pedidos redactados de manera informal: nombres abreviados, distintas formas de mencionar un producto, cantidades expresadas en palabras o datos incompletos. Para registrarlos, una persona debe interpretar el mensaje, buscar los productos del catálogo y preguntar por las variantes que faltan.

Por ejemplo:

> Necesito dos bolsas de cemento de 50 kg y tres cintas aisladoras.

El mensaje permite identificar una cantidad de cemento, pero «cinta aisladora» puede corresponder a varios colores. Registrar automáticamente cualquier coincidencia produciría un pedido que podría ser incorrecto. Además, «50 kg» describe la presentación del cemento: no significa que el cliente haya pedido 50 bolsas.

El proyecto busca asistir esa transcripción y detectar información incompleta antes de registrar la confirmación. Se utiliza una ferretería como escenario concreto, con un catálogo inicial de 20 productos y precios de ejemplo. No se presentan mediciones comerciales de un negocio real.

## 2. Qué hará el sistema

La aplicación recibirá pedidos escritos en español, conservará el mensaje original y generará una propuesta estructurada con productos, cantidades y unidades. El usuario podrá consultar su estado, revisar los productos seleccionados, corregir la propuesta y confirmarla explícitamente.

La IA se utilizará para extraer información del texto. Las reglas del programa comprobarán que los productos existan, que las cantidades y unidades sean válidas y que no queden ambigüedades. Los precios se obtendrán del catálogo y los totales se calcularán mediante código. La IA no decidirá precios ni confirmará compras.

El primer canal será un cliente por consola. También se propone recibir mensajes desde WhatsApp mediante un adaptador que utilice el mismo núcleo, condicionado al acceso a Meta y al acuerdo docente. Así las reglas del pedido permanecerán concentradas en el servidor.

## 3. Recorrido completo de un pedido

El funcionamiento previsto será el siguiente:

1. **Recepción.** El usuario envía el texto desde la CLI. El cliente construye una solicitud con su identificación, el comando y una clave de idempotencia, y la transmite por TCP.
2. **Registro.** El servidor valida la solicitud y pide al proceso de persistencia que guarde el mensaje. Solo después de la confirmación del almacenamiento devuelve el identificador del pedido. Este acuse permite consultarlo sin esperar a la IA.
3. **Interpretación en segundo plano.** El servidor asociará una tarea al pedido y la publicará en Redis. Un worker Celery consultará la API de Gemini y devolverá una extracción estructurada.
4. **Validación.** El servidor consultará el resultado y buscará las menciones en los nombres y alias del catálogo. Una coincidencia única podrá resolverse; varias coincidencias requerirán selección. Una cantidad ausente se señalará para revisión.
5. **Presentación de la propuesta.** El usuario consultará el pedido y verá las líneas interpretadas, los problemas encontrados y el total cuando pueda calcularse de forma válida.
6. **Corrección.** Podrá elegir un producto entre variantes, completar cantidades o reemplazar la lista de ítems. El servidor validará nuevamente la propuesta y actualizará su revisión.
7. **Confirmación.** Cuando no queden problemas, el usuario confirmará. El servidor comprobará propietario declarado, estado y revisión antes de registrar el pedido confirmado en una transacción.
8. **Consulta posterior.** El pedido y su estado permanecerán en SQLite aunque se desconecte el cliente o se reinicie la aplicación.

En el ejemplo, el objetivo sería proponer dos bolsas del cemento de 50 kg y pedir que se seleccione la variante de las tres cintas. El sistema conservaría el pedido pendiente de revisión hasta resolver esa información. Actualmente se ejecutan la recepción, el registro y la consulta; las etapas de interpretación, validación, corrección y confirmación están pendientes.

## 4. Arquitectura y comunicación entre componentes

```mermaid
flowchart TD
    C[Cliente CLI] <-->|TCP: JSON por línea| S[Servidor asyncio]
    S <-->|IPC: cola de solicitudes y cola de respuestas| P[Proceso de persistencia]
    P <--> DB[(SQLite)]
    S -->|Publica tareas| B[(Redis: broker)]
    B -->|Entrega tareas| W[Workers Celery]
    W <-->|HTTPS: extracción| G[API externa de Gemini]
    W -->|Guarda resultados| R[(Redis: backend de resultados)]
    S <-->|Consulta resultados| R
    U[Usuario de WhatsApp] -.->|Mensaje| M[WhatsApp Business Platform]
    M -.->|Webhook HTTPS| A[Adaptador FastAPI]
    A -.->|Envía respuesta por HTTPS| M
    M -.->|Respuesta| U
    A -.->|Comandos TCP| S
    S -.->|Respuestas TCP| A
```

El diagrama representa la arquitectura objetivo. Redis puede cumplir los papeles de broker y backend en un mismo servicio, con bases lógicas diferenciadas. Celery y su conexión con los pedidos todavía no están implementados. Las conexiones punteadas corresponden al canal WhatsApp, cuyo alcance debe acordarse.

El servidor coordina el negocio. El hijo de persistencia concentra el acceso a SQLite. Los workers realizan la extracción y devuelven datos al servidor; no acceden directamente a la base de pedidos. Dentro del contenedor del núcleo se ejecutan tanto el servidor como su hijo de persistencia. El worker se incorporará como servicio independiente en Compose.

En la arquitectura completa, la concurrencia de red está en las corrutinas del servidor. El servidor, el hijo SQLite y los workers son procesos independientes que pueden progresar en paralelo cuando hay recursos de CPU disponibles; las operaciones SQLite se atienden secuencialmente en su propietario. Las llamadas a Gemini implican espera de I/O y la inferencia se ejecuta en el proveedor externo.

## 5. Herramientas de Computación II: utilización y justificación

### 5.1. Cliente de consola y parseo con argparse

El cliente será la interfaz para enviar mensajes, consultar pedidos y, al completar el flujo, corregirlos y confirmarlos. `argparse` permite distinguir comandos y validar argumentos como host, puerto, identificador del remitente y tiempos de espera.

Su papel es construir solicitudes válidas y mostrar respuestas. El catálogo y la validación de negocio permanecen en el servidor, de modo que agregar otro canal no obligue a duplicarlos. La consola permite desarrollar y demostrar el núcleo aun cuando una plataforma externa no esté disponible.

**Contenido de la materia:** parseo de argumentos del bloque 0.

### 5.2. Sockets TCP y atención a múltiples clientes

El socket es el punto de entrada al núcleo. Varios clientes pueden abrir conexiones para crear o consultar pedidos; un futuro adaptador de WhatsApp actuará como otro cliente del mismo protocolo.

Se intercambian objetos JSON UTF-8 terminados en un salto de línea. Esta delimitación es necesaria porque TCP entrega un flujo de bytes: un envío puede recibirse fragmentado o varios mensajes pueden llegar juntos. El receptor reconstruye las tramas, limita su tamaño y utiliza `request_id` para relacionar cada respuesta con la solicitud correspondiente.

La elección permite mantener una frontera común entre los canales y el negocio y controlar explícitamente framing, conexiones, límites y errores. HTTP sería una alternativa razonable; la justificación de TCP se plantea para revisión docente por su papel real de acceso al sistema.

**Contenido obligatorio:** sockets con múltiples clientes concurrentes, clases 13 y 14.

### 5.3. I/O asíncrona con asyncio

El servidor pasa buena parte del tiempo esperando datos de red o respuestas de otros componentes. `asyncio` permite que una corrutina suspenda su ejecución durante esas esperas y que el event loop atienda otras conexiones.

Cada conexión tiene su tarea de atención. Dentro de una conexión las solicitudes se procesan secuencialmente; distintas conexiones pueden progresar concurrentemente. Por ejemplo, un cliente podrá consultar un pedido mientras otro espera una operación de almacenamiento o, al integrar Celery, mientras se interpreta un pedido en segundo plano.

Las operaciones bloqueantes no deben ejecutarse directamente en el event loop. Las esperas de las colas locales se realizan con `asyncio.to_thread`; se aplicará el mismo criterio a las llamadas bloqueantes del cliente de Celery. El resultado se espera con un límite de tiempo.

Se elige este modelo porque el núcleo coordina principalmente I/O. La llamada al modelo quedará en el worker y no en el manejador TCP. `asyncio` permite concurrencia durante las esperas; no implica que el servidor ejecute varias operaciones de CPU en paralelo.

**Contenido obligatorio:** asincronismo de I/O, clases 18 a 21. Los hilos auxiliares se relacionan con las clases 10 y 11.

### 5.4. Multiprocessing y comunicación IPC

El servidor inicia un proceso hijo mediante el contexto `spawn`. Ese hijo abre su propia conexión SQLite y atiende las operaciones de persistencia. El servidor y el hijo tienen memoria separada y se comunican mediante dos colas de `multiprocessing`:

- La **cola de solicitudes** lleva el nombre de la operación, sus datos y un `operation_id`.
- La **cola de respuestas** devuelve ese identificador, el resultado o un error.

El servidor mantiene un mapa que asocia cada `operation_id` con un `Future` de asyncio. Un único lector consume las respuestas y resuelve la espera correcta, aunque haya varios clientes esperando operaciones distintas. Las colas tienen capacidad acotada para limitar trabajo acumulado y se controla cuánto puede esperar cada operación.

Este diseño separa la atención de conexiones del almacenamiento y establece un único propietario de SQLite. Un hilo dedicado sería más simple para esta escala y también permitiría sacar I/O bloqueante del event loop. Se propone el proceso por aislamiento y responsabilidad única, aceptando el costo de comunicación y la necesidad de controlar su inicio, fallo y cierre. SQLite no exige multiproceso ni se afirma una mejora de rendimiento por usarlo.

**Contenido obligatorio:** IPC y procesos, clases 5 a 9.

### 5.5. SQLite, transacciones y consistencia

SQLite conserva el catálogo, los alias, los mensajes recibidos y las operaciones idempotentes. También almacenará los ítems interpretados, sus revisiones y confirmaciones al completar M2. Es suficiente para una instancia del servidor y un catálogo pequeño, sin agregar otro servicio de base de datos.

Las transacciones permiten guardar conjuntamente un pedido y el resultado de su creación. Si el cliente pierde la respuesta y reintenta con la misma clave, el sistema recupera el pedido existente. Si reutiliza esa clave con otro texto, informa un conflicto. Las restricciones únicas protegen este comportamiento incluso ante solicitudes concurrentes.

La confirmación prevista también se realizará en una transacción: comprobará la revisión esperada y el estado antes de aplicar cambios. Se utilizarán precios en centavos y aritmética decimal para evitar errores de cálculo monetario.

**Contenido adicional contemplado por los requisitos:** almacenamiento en base de datos.

### 5.6. Tareas distribuidas con Celery y Redis

Interpretar un mensaje mediante una API externa puede tardar varios segundos o fallar. Celery permitirá convertir esa interpretación en una tarea que se ejecuta fuera del proceso servidor. El cliente recibirá la aceptación después de guardar el pedido y consultará el resultado posteriormente.

Redis tendrá dos responsabilidades: como **broker**, conservará los mensajes de tareas pendientes hasta que un worker los consuma; como **backend**, almacenará temporalmente los estados y resultados de Celery. SQLite seguirá siendo la fuente de verdad del estado del pedido.

El servidor generará y guardará la referencia de la tarea, publicará el trabajo y consultará sus resultados sin bloquear el event loop. Cuando termine, validará la extracción y solicitará guardarla mediante IPC. La cantidad de workers y sus tareas simultáneas tendrá límites para controlar consumo y llamadas al proveedor.

Las colas IPC y Redis cumplen funciones distintas: las primeras comunican procesos locales para operaciones cortas de almacenamiento; Celery distribuye interpretaciones entre servicios que podrían ejecutarse en otros equipos. Inicialmente estarán en el mismo equipo con Compose, pero la comunicación con los workers no dependerá de compartir memoria local.

Guardar en SQLite y publicar en Redis no forman una transacción única. Se deberán manejar fallos de publicación, resultados repetidos y tareas interrumpidas; esta versión no promete ejecución exactamente una vez ni recuperación automática completa.

**Contenido obligatorio:** cola de tareas distribuidas, clases 23 y 24. Integración pendiente.

### 5.7. Gemini como servicio externo de interpretación

El worker enviará el texto original a Gemini mediante HTTPS y solicitará una salida estructurada con menciones de productos, cantidades y unidades. El contrato admite datos faltantes: el modelo debe conservar la incertidumbre para que pueda revisarse.

Se elige una API externa para evitar instalar un modelo local y depender de su consumo de memoria y tiempo de inferencia en el equipo del alumno. A cambio, se depende de conectividad, credenciales, cuota y disponibilidad del proveedor. La llamada tendrá timeout y su salida se validará tanto en estructura como contra las reglas del catálogo.

Por ejemplo, la extracción puede devolver «cinta aisladora», cantidad 3 y unidad; el código deberá resolver sus variantes. Una respuesta con JSON válido no garantiza que la interpretación sea correcta. Las pruebas controladas permitirán comprobar el dominio sin hacer llamadas reales en cada test.

Gemini ya se evaluó con dos mensajes aislados, pero todavía no está conectado a los pedidos de la aplicación. La elección y la evidencia se resumen en [INFO.md](../INFO.md#ia-mediante-api-externa).

**Relación con la materia:** integración de servicio HTTP externo y ejecución en workers. La IA complementa el problema elegido; los mecanismos de concurrencia y comunicación siguen siendo parte central del proyecto.

### 5.8. Docker y Compose

El Dockerfile instala la aplicación y ejecuta el núcleo con un usuario sin privilegios. Compose organiza los servicios, sus variables, red, checks de salud y volúmenes. Actualmente existen el núcleo y Redis; el worker se agregará cuando tenga su punto de entrada.

SQLite se guarda en un volumen montado en `/data`, de modo que reemplazar el contenedor no elimina los pedidos. Redis también utiliza un volumen. Los servicios pueden comunicarse por sus nombres dentro de la red de Compose y sus puertos no se publican al host en el despliegue actual.

Su papel es permitir una ejecución reproducible de los componentes y comprobar su disponibilidad. Un contenedor no sustituye un mecanismo de concurrencia: dentro del núcleo siguen existiendo el servidor y el hijo de persistencia, y la comunicación entre ellos continúa siendo IPC.

**Contenido adicional:** imágenes, redes, volúmenes y Compose, clases 1 y 2.

### 5.9. Señales, límites y apagado ordenado

Las señales `SIGINT` y `SIGTERM` permiten iniciar el cierre del núcleo. El padre deja de aceptar conexiones, cancela y espera las tareas activas y detiene el lector IPC. Después envía el centinela `None` al hijo para que salga de su bucle y cierre SQLite.

El hijo ignora `SIGINT`, porque Ctrl+C en una terminal puede llegar al grupo completo de procesos. Así el padre coordina el apagado sin interrumpir al hijo mientras espera en la cola. Las esperas de cierre son acotadas y el controlador puede forzar la salida si el hijo no responde.

Además, los límites de conexiones, tamaños, colas y timeouts evitan que una entrada inválida o un componente detenido produzca una espera indefinida. El cierre de los workers y la política sobre pedidos interrumpidos se ampliarán al integrar Celery.

**Contenido adicional:** señales, sincronización, timeouts y manejo de errores, clases 6, 10–11 y 20–22.

## 6. Funcionalidades por entidad

| Entidad | Responsabilidades en el sistema completo |
|---|---|
| **Cliente CLI** | Configurar la conexión, enviar texto, consultar estado y propuesta, mostrar problemas, solicitar correcciones y confirmación. |
| **Servidor TCP** | Atender conexiones, validar el protocolo, correlacionar solicitudes, coordinar persistencia y tareas y aplicar las reglas del negocio. |
| **Proceso de persistencia** | Inicializar catálogo, ejecutar operaciones SQLite, proteger idempotencia y aplicar cambios de estado y revisiones mediante transacciones. |
| **Redis** | Transportar tareas y conservar temporalmente resultados de Celery. |
| **Workers Celery** | Solicitar la extracción a Gemini y devolver una respuesta estructurada o un error controlado. |
| **Servicio Gemini** | Extraer menciones, cantidades y unidades, conservando los datos no resueltos. |
| **Adaptador WhatsApp, condicionado** | Verificar webhooks, traducir mensajes a solicitudes TCP y enviar al remitente propuestas, aclaraciones y resultados. |

## 7. Estados, validación y reintentos

El flujo de estados previsto será:

| Estado | Qué significa para el usuario |
|---|---|
| `recibido` | El mensaje fue guardado y puede consultarse. |
| `procesando` | La tarea de interpretación comenzó. |
| `pendiente_revision` | Hay una propuesta para revisar; puede contener problemas que bloqueen su confirmación. |
| `confirmado` | El usuario confirmó una propuesta válida y el cambio quedó guardado. |
| `fallido` | El procesamiento técnico falló o agotó su tiempo. |

Una mención ambigua o una cantidad ausente será un problema para revisión; una respuesta inválida de la API será un fallo técnico. Repetir una confirmación válida no deberá duplicar sus efectos. Una corrección sobre una revisión vieja deberá rechazarse para evitar sobrescribir cambios posteriores.

Los identificadores tienen propósitos distintos: `request_id` relaciona solicitud y respuesta TCP; `operation_id` relaciona una operación IPC con su espera; `order_id` identifica el pedido durable. La clave de idempotencia identifica una acción de creación dentro del canal y remitente y debe conservarse al reintentar esa misma acción.

Un timeout no prueba que una escritura no haya ocurrido: puede haberse guardado el pedido antes de perder la respuesta. Por eso el reintento utiliza la misma clave y contenido. Los formatos y reglas concretas están en [diseño y contratos](diseno_y_contratos.md).

## 8. Alcance y situación de WhatsApp

El alcance base propuesto es completar por consola la recepción, interpretación, validación, revisión, corrección, confirmación y consulta de pedidos. Se plantea un catálogo fijo de 20 productos y una instancia del núcleo en una red interna confiable. La CLI declara el actor; esta versión no implementa un sistema de autenticación de clientes comerciales.

Como canal adicional se propone la API oficial de WhatsApp con un adaptador FastAPI. Meta enviaría eventos mediante un webhook HTTPS y el adaptador los convertiría en comandos TCP. Una consulta periódica permitiría detectar resultados disponibles y enviarlos al remitente. Los identificadores de mensajes entrantes se usarían para deduplicar reenvíos, y cada operación se asociaría al propietario del pedido.

La prueba de acceso quedó bloqueada por `131031: Business Account locked` y una restricción que solicita verificar el negocio. No se logró intercambiar mensajes. Se solicita acordar con el profesor si WhatsApp puede quedar como ampliación condicionada y priorizar el flujo completo por CLI; ese recorte todavía no está aprobado.

Quedan fuera del alcance inicial stock, pagos, facturación, voz, imágenes, interfaz web propia, agentes autónomos y recuperación automática completa de trabajos interrumpidos. El objetivo es entregar un flujo acotado que pueda explicarse, probarse y modificarse durante el examen.

## 9. Estado actual y validación prevista

Ya están implementados el cliente CLI, TCP concurrente, persistencia SQLite por IPC, catálogo, creación y consulta, idempotencia, cierre coordinado y despliegue con Docker Compose. Los pedidos actuales permanecen en `recibido`. Redis está desplegado, pero todavía no participa en la interpretación.

En la última ejecución se aprobaron 92 tests Python. Por separado se comprobaron salud, cierre y conservación de los datos al recrear los contenedores del núcleo y Redis. Gemini respondió a dos casos aislados con estructura válida; esto no demuestra precisión general ni integración con los pedidos.

Falta implementar Celery, la llamada integrada a Gemini, la resolución contra catálogo, las correcciones, los cálculos y la confirmación. Por lo tanto, el requisito obligatorio de cola de tareas distribuidas todavía está pendiente, mientras que sockets con múltiples clientes, IPC, I/O asíncrona y parseo de argumentos ya están presentes.

La validación del sistema completo incluirá pedidos claros y ambiguos, productos desconocidos, cantidades inválidas, fallos del proveedor, resultados repetidos y varios clientes simultáneos. Se comprobará que una interpretación pendiente no impida recibir otros pedidos y se medirán tiempos y resultados sobre un conjunto de prueba definido.

La demostración actual permite mostrar salud, creación, consulta, reintento sin duplicar y recuperación tras recrear contenedores. Los comandos se mantienen en [INSTALL.md](../INSTALL.md); las decisiones de diseño se resumen en [INFO.md](../INFO.md) y los pendientes en [TODO.md](../TODO.md).

## 10. Revisión y acuerdos docentes

En la consulta del 1/12/2026, según lo comunicado por el alumno, el profesor planteó revisar dos decisiones de la arquitectura:

- **Persistencia:** evaluar si el proceso hijo aporta suficiente valor para esta escala o si conviene administrar SQLite desde el proceso del servidor con acceso que no bloquee el event loop. Si se elimina el hijo, deberá revisarse cómo se satisface el requisito obligatorio de IPC.
- **Celery y escalabilidad:** fortalecer la justificación de las tareas y estudiar una carga con trabajo de CPU real que permita evaluar varios workers. Una llamada a Gemini es principalmente I/O desde el punto de vista de este sistema; no se la presentará como cómputo local intensivo. No se agregará carga artificial para aparentar escalabilidad.

Estas son observaciones para analizar, no decisiones ya implementadas. La arquitectura anterior queda sujeta a esa revisión; no se ha cambiado el código ni se da aprobación definitiva por obtenida. Antes de refactorizar se debe acordar el trabajo concreto de los workers y cómo medir su comportamiento con distintas concurrencias.

En el código actual se crea una tarea asyncio de atención por conexión, no un proceso. El único hijo SQLite se inicia una vez al arrancar el servidor y atiende a todos los clientes mediante las colas. La integración futura de Celery utilizará workers persistentes y un pool configurable; crear una tarea no significa crear un proceso nuevo por pedido.

Todo cambio de requisitos se registrará en Git mediante commits incrementales, manteniendo una única propuesta actualizada.

Para la mesa prevista del 15/12/2026, los requisitos exigen código completo y aprobado al menos una semana antes. Se debe acordar una fecha de revisión con margen para correcciones y cumplir esa condición al 8/12.

| Dato | Registro |
|---|---|
| Fecha y docente | Consulta comunicada por el alumno el 1/12/2026; nombre del docente sin consignar |
| Aprobación y observaciones de arquitectura | Observaciones recibidas sobre persistencia y justificación/escalado de Celery; aprobación definitiva sin registrar |
| Alcance acordado y tratamiento de WhatsApp | Pendiente |
| Fecha de revisión de la versión completa | Pendiente |
