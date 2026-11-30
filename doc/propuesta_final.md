# Propuesta de proyecto final: recepción y validación de pedidos con IA y WhatsApp

**Materia:** Computación II — Universidad de Mendoza — 2026  
**Estado:** Propuesta para revisión y aprobación docente  
**Objetivo de código completo y aprobado, a confirmar con el docente:** 8 de diciembre de 2026\
**Mesa prevista:** 15 de diciembre de 2026

Documentación complementaria: [contratos de comunicación y datos](diseno_y_contratos.md), [decisiones de diseño](../INFO.md), [viabilidad de IA y WhatsApp](validacion_ia_whatsapp.md) y [seguimiento de M0](seguimiento_m0.md).

## 1. Descripción de la propuesta

Se propone desarrollar una aplicación cliente-servidor que reciba pedidos escritos en lenguaje natural desde clientes por consola y, en una segunda etapa, desde WhatsApp. Los mensajes se interpretarán mediante inteligencia artificial y se convertirán en pedidos estructurados que el usuario pueda revisar y confirmar.

El caso de uso será una ferretería con un catálogo reducido de productos. El objetivo es reducir el trabajo de transcripción e identificar información incompleta antes de registrar un pedido definitivo.

### Estado para la consulta del 1 de diciembre

Ya se adelantó un prototipo técnico con CLI, TCP concurrente, SQLite por un proceso hijo, colas IPC y despliegue con Docker Compose. Se verificaron creación, consulta, idempotencia, reinicio y cierre; la última ejecución de la suite Python aprobó 92 tests y Docker se comprobó por separado.

Gemini se eligió como API externa y se probó en dos casos aislados, sin integrarlo todavía al flujo de pedidos. Celery, la validación de negocio, la revisión y la confirmación siguen pendientes. Los pedidos actuales permanecen en `recibido`.

La cuenta de prueba de WhatsApp quedó restringida por Meta con error 131031 y solicitud de verificación de negocio. El alumno no dispone de un negocio para completar ese trámite; se solicita acordar con el profesor si el canal puede quedar como ampliación condicionada. La aprobación del tema y ese recorte todavía no están registrados.

La [guía de consulta](guia_consulta_docente.md) contiene el guion, el estado de cada requisito, los comandos de demostración y las decisiones que se necesitan del docente.

## 2. Problema que se busca resolver

Un comercio puede recibir pedidos por WhatsApp redactados de distintas maneras, con nombres informales, cantidades y descripciones incompletas. Por ejemplo:

> Necesito dos bolsas de cemento y cinco metros de cable de 2,5.

Para registrar ese pedido, una persona debe identificar los productos, verificar las cantidades, consultar el catálogo y aclarar cualquier ambigüedad. Cuando llegan varios pedidos, este trabajo puede producir demoras, errores de transcripción o selección de productos incorrectos.

El problema elegido es transformar esos mensajes en pedidos consistentes, manteniendo una instancia de revisión humana.

## 3. Solución propuesta

Ambos canales compartirán el protocolo TCP y las mismas reglas de negocio. El flujo será:

1. El usuario envía un pedido desde la consola o desde WhatsApp, cuando se habilite la integración.
2. El servidor asigna un identificador, registra la solicitud y confirma su recepción.
3. Un worker utiliza IA para extraer menciones de productos, cantidades y unidades.
4. El servidor contrasta la extracción con el catálogo y guarda el resultado validado.
5. En consola, el usuario consulta el resultado; en WhatsApp, el adaptador consulta su disponibilidad y envía el resumen al remitente.
6. Si existe información ambigua, el usuario selecciona o corrige el producto. En WhatsApp se usarán instrucciones simples con identificadores de pedido y opciones numeradas.
7. El servidor valida nuevamente y registra la confirmación explícita del usuario.

La IA interpreta el lenguaje; las reglas del programa determinan si el pedido es válido. Los identificadores de producto, precios y totales se obtienen del catálogo y se calculan mediante código convencional.

### Ejemplo de funcionamiento

**Mensaje recibido:**

> Quiero dos bolsas de cemento de 50 kilos y tres cintas aisladoras.

**Resultado propuesto:**

| Producto del catálogo | Cantidad | Situación |
|---|---:|---|
| Cemento de 50 kg | 2 | Coincidencia encontrada |
| Cinta aisladora | 3 | Requiere seleccionar una variante |

Si el catálogo contiene cinta negra y cinta blanca, el sistema mostrará ambas opciones antes de permitir la confirmación. La aplicación no incorporará productos inexistentes al pedido confirmado. Si no logra interpretar una parte del mensaje, la señalará para revisión.

## 4. Arquitectura propuesta

```mermaid
flowchart TD
    U[Usuario de WhatsApp] <--> META[WhatsApp Business Platform]
    META -->|HTTPS: eventos entrantes| A[Adaptador HTTP: FastAPI]
    A -->|HTTPS: envío de respuestas| META
    A <-->|TCP: protocolo de pedidos| S[Servidor asíncrono: asyncio]
    C[Clientes por consola] <-->|TCP: mismo protocolo de pedidos| S
    S <-->|IPC: colas acotadas de multiprocessing| P[Proceso de persistencia]
    P <--> DB[(SQLite)]
    S -->|Publicación de tareas| R[(Redis: broker)]
    R --> W[Workers Celery]
    W <-->|Solicitud de extracción y respuesta| IA[Servicio de IA]
    W --> B[(Redis: backend de resultados)]
    S <-->|Consulta de resultados| B
```

### Servidor y protocolo TCP

El servidor mantendrá múltiples conexiones y coordinará los pedidos de ambos canales. Cada conexión tendrá un manejador asíncrono. El protocolo utilizará mensajes JSON delimitados por salto de línea, identificadores para relacionar solicitudes con respuestas y límites de tamaño.

El adaptador de WhatsApp será un cliente del servidor TCP: traducirá eventos externos a comandos del dominio y sus respuestas a mensajes de WhatsApp. El socket será la frontera común de acceso al sistema, permitiendo desarrollar y probar el núcleo sin depender de Meta ni duplicar reglas de negocio.

### Persistencia e IPC

Las operaciones de almacenamiento se delegarán a un proceso local propietario de SQLite. El servidor enviará solicitudes mediante una cola y recibirá respuestas por otra. Un identificador por operación permitirá asociar cada respuesta con su solicitud.

Las colas serán acotadas para limitar la acumulación de trabajo; si se alcanza la capacidad, el servidor esperará con un límite o informará que está ocupado. Las transacciones controlarán los cambios de estado y las confirmaciones.

### Procesamiento distribuido e IA

Los workers de Celery ejecutarán la interpretación y devolverán una extracción estructurada. El servidor consultará los resultados, aplicará las reglas de validación y solicitará su almacenamiento. Los workers no accederán directamente a SQLite.

Se eligió Gemini mediante API externa, con `gemini-3.5-flash-lite` como modelo inicial evaluado. Dos extracciones reales están registradas en [evaluacion_api.md](evaluacion_api.md); todavía no se integró la interpretación con Celery ni con el flujo TCP. La integración quedará encapsulada para permitir pruebas con respuestas controladas, además de pruebas con el modelo real.

### Integración de WhatsApp

**Situación observada:** se creó la aplicación de prueba, pero Meta devolvió `131031: Business Account locked` y mostró la cuenta restringida, solicitando verificar el negocio. No se logró el intercambio de mensajes. El flujo descrito a continuación es una propuesta condicionada a acceso y acuerdo docente. Se plantea priorizar el flujo completo por CLI y consultar si WhatsApp puede quedar como ampliación.

Se propone utilizar la API oficial de WhatsApp Business Platform, comenzando por su entorno de prueba. Antes de comprometer la integración como parte obligatoria de la entrega, se comprobará el acceso a ese entorno y la posibilidad de enviar y recibir un mensaje real de prueba.

El adaptador tendrá un endpoint HTTPS accesible desde internet para recibir webhooks. En desarrollo podrá exponerse mediante un túnel temporal. Se implementarán la verificación de suscripción y la comprobación de autenticidad de las notificaciones según el mecanismo de Meta. Las credenciales se suministrarán mediante variables de entorno y no se incorporarán al repositorio.

El receptor distinguirá mensajes de texto de otros eventos, como estados de entrega. Entregará cada mensaje al núcleo con una clave de origen que incluya su identificador externo. La aceptación se persistirá antes de responder satisfactoriamente al webhook, con una espera acotada y sin aguardar a la IA. Si no se puede aceptar el evento, se devolverá un error para permitir su reintento. Un evento reenviado deberá recuperar la aceptación previa sin crear otro pedido.

Una tarea asíncrona del adaptador consultará periódicamente los pedidos pendientes y enviará los resultados al remitente mediante la API. La relación entre remitente, identificador externo y pedido se conservará a través del proceso de persistencia. Las operaciones de revisión y confirmación comprobarán esa relación.

La primera integración admitirá texto, selección de opciones numeradas y una orden explícita como `CONFIRMAR <id>`. Los formatos exactos se acordarán al definir el protocolo. No se implementará una conversación abierta ni memoria de agente.

La demostración real dependerá de la conectividad y del acceso a Meta. El núcleo por consola y las pruebas con eventos simulados permitirán verificar la aplicación sin esa dependencia; los eventos simulados se identificarán como tales. Si la configuración externa impide completar la integración en plazo, se acordará su postergación con los docentes y se actualizará el alcance en Git.

### Concurrencia, paralelismo y asincronismo

- **Concurrencia de red:** el servidor atenderá varios clientes con corrutinas de `asyncio`, sin mantener un hilo por conexión. El adaptador atenderá webhooks y realizará consultas TCP y solicitudes HTTP salientes de forma asíncrona.
- **Procesos independientes:** el servidor y el proceso de persistencia podrán avanzar independientemente; el acceso a SQLite se serializará en este último.
- **Tareas distribuidas:** Celery permitirá ejecutar pedidos simultáneamente en workers configurables, incluso en otro equipo. La concurrencia se limitará según la capacidad del servicio de IA; el paralelismo de inferencia dependerá de dicho servicio.
- **Comunicación asíncrona:** la aceptación de un pedido no esperará su interpretación. El cliente recibirá un identificador para consultar posteriormente o el adaptador le enviará el resumen cuando esté disponible.

Las llamadas bloqueantes a las colas de `multiprocessing` y al cliente de Celery se integrarán mediante hilos auxiliares, por ejemplo con `asyncio.to_thread`, para no bloquear el event loop. Las esperas tendrán límites y un mecanismo de cierre.

## 5. Funcionalidades por entidad

| Entidad | Responsabilidades |
|---|---|
| Cliente CLI | Enviar mensajes, consultar estados, revisar resultados, corregir selecciones y confirmar pedidos |
| Adaptador de WhatsApp | Verificar webhooks, traducir mensajes a comandos TCP, consultar resultados y enviar respuestas al remitente correspondiente |
| Servidor TCP | Gestionar conexiones, validar mensajes, identificar solicitudes y coordinar procesamiento y persistencia |
| Proceso de persistencia | Administrar el catálogo, guardar pedidos y referencias de origen y aplicar cambios de estado mediante transacciones |
| Workers Celery | Solicitar la extracción al modelo y devolver resultados estructurados o errores controlados |
| Servicio de IA | Extraer menciones de productos, cantidades y unidades del mensaje |
| Redis | Transportar tareas y conservar temporalmente sus resultados |

Los estados previstos serán **recibido**, **procesando**, **pendiente de revisión**, **confirmado** y **fallido**. Un resultado de IA no confirmará automáticamente un pedido: se requerirá una acción explícita del usuario y una nueva validación del servidor.

## 6. Aplicación de los contenidos de Computación II

### Requisitos obligatorios

| Requisito | Material de la materia | Uso y justificación |
|---|---|---|
| Sockets con múltiples clientes concurrentes | Clases 13 y 14 | El servidor TCP será el punto común de acceso de los clientes CLI y del adaptador; recibirá pedidos y consultas simultáneas |
| I/O asíncrona | Clases 18 a 21 | Atención concurrente de conexiones y consultas de resultados; I/O HTTP y TCP asíncrona del adaptador |
| IPC | Clases 5 a 9 | Dos colas acotadas comunicarán el servidor con el proceso de persistencia, separando almacenamiento y conexiones |
| Cola de tareas distribuidas | Clases 23 y 24 | Celery y Redis desacoplarán la interpretación del manejo de conexiones y permitirán configurar varios workers |
| Parseo de argumentos | Bloque 0: argparse y getopt | `argparse` permitirá configurar host, puerto y comandos de ejecución |

### Contenidos adicionales

| Contenido | Material de la materia | Aplicación |
|---|---|---|
| Docker y Compose | Clases 1 y 2 | Coordinar servidor, adaptador, Redis y workers; el proceso de persistencia será hijo del servidor |
| Señales | Clase 6 | Atender `SIGINT` y `SIGTERM` para iniciar el apagado ordenado |
| Threads y sincronización | Clases 10 y 11 | Integrar llamadas bloqueantes mediante hilos auxiliares y coordinar respuestas del proceso de persistencia |
| HTTP y FastAPI | Clase 19 | Recibir eventos en el webhook; enviar respuestas mediante un cliente HTTP asíncrono |
| Timeouts y manejo de errores | Clases 20 a 22 | Limitar esperas de red, IPC y tareas, y propagar errores controlados |
| Git | Bloque 0 | Registrar avances y cambios de requisitos mediante commits incrementales |
| Base de datos | Adicional contemplado en los requisitos del final | SQLite conservará catálogo, pedidos, estados y referencias de eventos; las transacciones protegerán las confirmaciones |

Las colas de `multiprocessing` resolverán IPC local entre procesos de una misma instancia. Redis transportará tareas y resultados entre servicios, con workers que podrán ejecutarse en otros equipos. Son responsabilidades distintas.

La separación del almacenamiento concentra las escrituras y evita que el servidor realice operaciones de SQLite en el event loop. Un hilo también sería una alternativa para esta escala: la elección de un proceso se presentará para revisión docente y se justificará por el aislamiento y el único responsable de la persistencia, considerando el costo adicional de comunicación.

El material de referencia será el repositorio de la materia, `compu2_um_2026`, ubicado junto a `Final-Compu2`. La propuesta se contrastará con `FINAL_REQUERIMIENTOS.md` y con los ejemplos de las unidades indicadas.

## 7. Alcance por etapas

### Etapa 1: núcleo funcional por consola

- Catálogo precargado de aproximadamente 20 productos, con unidades, precios y algunos alias.
- Pedidos escritos en español.
- Recepción concurrente desde varios clientes por consola.
- Interpretación mediante IA y validación contra el catálogo.
- Revisión y corrección de los productos seleccionados.
- Confirmación explícita del pedido.
- Persistencia y consulta por identificador.
- Docker Compose y documentación de instalación y uso.

### Etapa 2: integración prevista con WhatsApp

- Configuración del entorno de prueba de Meta y webhook HTTPS.
- Recepción de mensajes de texto y entrega al núcleo mediante TCP.
- Identificación de eventos duplicados y asociación con el remitente.
- Envío del resumen, opciones de aclaración y confirmación explícita.
- Prueba real desde un teléfono, si el acceso al entorno queda habilitado.

La etapa 1 será la base funcional y el respaldo de la demostración. Se validará temprano la configuración de Meta y se incorporará la etapa 2 sobre el mismo núcleo, sin duplicar las reglas del negocio. Ambas etapas forman parte de la propuesta a discutir con los profesores; la integración externa queda condicionada a esa comprobación inicial.

### Fuera del alcance inicial

- Pagos, facturación y actualización de stock.
- Mensajes de voz, imágenes, grupos y campañas masivas por WhatsApp.
- Interfaz web o móvil propia.
- Agentes autónomos que ejecuten acciones o elijan herramientas.
- Un sistema completo de cuentas y roles para uso comercial. El núcleo TCP permanecerá en la red local o interna de Docker; solo se expondrá el webhook con las verificaciones de Meta y la asociación de cada pedido con su remitente.
- Recuperación automática de todos los trabajos interrumpidos.

La IA realizará una extracción acotada. La complejidad principal permanecerá en la arquitectura concurrente, la comunicación y el control del flujo de pedidos.

## 8. Manejo de errores y consistencia

Se contemplarán mensajes inválidos, cantidades no positivas, unidades incompatibles, productos desconocidos, desconexiones y errores o timeouts del modelo. Para WhatsApp también se contemplarán eventos duplicados, mensajes no soportados, notificaciones inválidas y fallos o demoras de la API de envío.

Una respuesta con formato incorrecto se rechazará. Una extracción con formato correcto también deberá superar las validaciones del negocio; respetar un esquema no garantiza una interpretación correcta.

La confirmación será idempotente: repetirla sobre el mismo identificador no creará otro pedido. Los cambios de estado se realizarán mediante transacciones, verificando el estado actual.

Una restricción única sobre el canal y el identificador externo impedirá que los reenvíos del mismo mensaje de WhatsApp creen pedidos adicionales. Un mensaje nuevo con el mismo texto se considerará una solicitud distinta. Los identificadores de evento se conservarán aunque se eliminen resultados temporales de Redis.

Los reintentos de envío de respuestas tendrán límites. Un timeout de la API puede dejar incierto si el mensaje saliente fue entregado; la primera versión no prometerá entrega exactamente una vez. La deduplicación de pedidos entrantes y la idempotencia de confirmación se comprobarán independientemente de esa limitación.

El apagado dejará de aceptar solicitudes y tendrá un tiempo de espera limitado para cerrar conexiones, terminar la comunicación por IPC y cerrar SQLite. No se promete que toda tarea Celery finalice durante ese intervalo; se documentará el comportamiento de los pedidos interrumpidos y sus limitaciones.

## 9. Validación y demostración

Se preparará un conjunto de mensajes con resultados esperados para evaluar:

- Pedidos claros y alias de productos.
- Productos ambiguos o inexistentes.
- Cantidades y unidades inválidas.
- Fallos o demoras del servicio de IA.
- Confirmaciones repetidas.
- Desconexión de un cliente y consulta posterior por identificador.
- Recepción de un pedido real por WhatsApp y respuesta al remitente, cuando esté habilitado el entorno.
- Reenvío del mismo evento sin creación de pedidos adicionales.
- Rechazo de una confirmación asociada a otro remitente.
- Eventos que no sean mensajes de texto y fallos de envío de respuestas.

La demostración utilizará varios clientes simultáneamente para comprobar que un pedido en procesamiento no impide recibir otros mensajes o consultar estados.

Se registrarán el tiempo de procesamiento, el tiempo de respuesta del servidor durante los análisis y los aciertos de extracción sobre el conjunto preparado. Los resultados se presentarán como mediciones de ese conjunto, sin generalizarlos a cualquier pedido posible.

Las reglas de validación y la idempotencia se probarán con casos controlados. Las pruebas con IA real y WhatsApp real se distinguirán de las pruebas con respuestas o eventos simulados para separar errores externos de errores del sistema.

## 10. Plan de desarrollo y entregables

La aprobación docente sigue pendiente. Se adelantó un prototipo técnico por decisión del alumno para revisar decisiones sobre una base ejecutable, con commits incrementales. La consulta debe confirmar o ajustar el alcance antes de continuar las funcionalidades de M2 y decidir el tratamiento de WhatsApp.

| Etapa | Resultado esperado |
|---|---|
| Propuesta y aprobación | Descripción, arquitectura y alcance acordados con los docentes |
| Viabilidad de WhatsApp | Comprobar credenciales, webhook y envío/recepción de prueba antes de comprometer la integración externa |
| Comunicación | Cliente CLI y servidor TCP concurrente con protocolo definido |
| Persistencia e IPC | Catálogo y pedidos almacenados mediante el proceso dedicado |
| Procesamiento distribuido | Integración de Celery, Redis y extracción con IA |
| Flujo completo | Revisión, corrección, confirmación y consulta de pedidos |
| Adaptador de WhatsApp | Webhook, cliente TCP, respuestas y confirmación por mensajes |
| Integración y pruebas | Contenedores, manejo de errores, eventos duplicados y mediciones |
| Revisión y aprobación del código | Versión completa revisada y aprobada como máximo el 8 de diciembre para la mesa del 15, con fecha de revisión a acordar |
| Preparación de la defensa | Correcciones docentes y práctica de explicación y modificaciones antes del 15 de diciembre |

Los requisitos exigen la aplicación completa y aprobada al menos una semana antes de la mesa: enviar el repositorio el 8/12 no equivale por sí solo a cumplir esa condición. Se acordará una revisión con margen para correcciones. El cronograma se ajustará según la aprobación del tema. Se priorizará completar el núcleo por consola y comprobar temprano el acceso a Meta para evitar que la configuración externa impida entregar una versión funcional. Cualquier recorte de la etapa WhatsApp se acordará con los docentes y se registrará en el repositorio antes de la entrega.

El repositorio del proyecto incluirá:

- `doc/`: propuesta, diagrama y responsabilidades de los componentes.
- `README.md`: descripción y uso básico.
- `INSTALL.md`: instalación y ejecución.
- `INFO.md`: decisiones de diseño y justificación de alternativas.
- `TODO.md`: mejoras y funcionalidades pendientes.

## 11. Presentación breve para la consulta docente

> Estoy preparando un sistema para una ferretería que reciba pedidos escritos informalmente y use IA para extraer productos, cantidades y unidades. El usuario revisaría el resultado antes de confirmar. Adelanté un prototipo con CLI, servidor TCP asíncrono, persistencia SQLite en un proceso comunicado por IPC y Docker Compose; ya puedo mostrar creación, consulta y persistencia. La siguiente etapa es integrar Celery y Gemini, validar el catálogo y completar revisión y confirmación. WhatsApp quedó bloqueado por una restricción de Meta, así que quiero acordar si puede quedar como ampliación y concentrar el final en el flujo completo por consola. Quisiera revisar la justificación de cada componente, el alcance y la fecha de aprobación del código para la mesa del 15 de diciembre.

Ver el [guion de consulta y demostración](guia_consulta_docente.md) para preparar la exposición y registrar las preguntas.
