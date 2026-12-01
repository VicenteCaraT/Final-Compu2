# Diseño y contratos del sistema de pedidos

**Estado:** diseño propuesto, pendiente de revisión docente.  
**Relacionado con:** issue #2 y [propuesta final](propuesta_final.md).  
**Fecha:** 29 de noviembre de 2026.

Este documento mantiene los formatos necesarios para implementar el sistema. La aprobación docente sigue pendiente. Los contratos de las funcionalidades futuras se distinguen del estado implementado que se resume a continuación.

## Estado de implementación del transporte

`sistema.salud`, `pedido.crear` y `pedido.consultar` están implementados por TCP con persistencia real mediante IPC. Crear devuelve `order_id`, `status` y `revision`; consultar devuelve además `text` y `created_at`. Los pedidos permanecen en `recibido`. `catalogo.listar` existe como operación IPC interna, no como comando TCP. Celery, validación, corrección, confirmación y notificaciones siguen pendientes; las tablas siguientes describen su contrato objetivo. Las pruebas y su ejecución se explican en [INSTALL.md](../INSTALL.md).

## 1. Responsabilidades y límites

El servidor es el único responsable de las reglas de negocio. Los clientes CLI y el adaptador de WhatsApp utilizan el mismo protocolo TCP. Los workers solo extraen información; no confirman, calculan precios ni abren SQLite.

Un proceso hijo del servidor será propietario de SQLite y atenderá operaciones mediante dos colas acotadas. No se compartirán conexiones SQLite entre procesos. Se propone arrancar ese hijo con contexto `spawn` explícito y funciones de entrada importables, protegido por la guarda de entrada correspondiente.

El núcleo TCP se utilizará en localhost o en la red privada de Compose. Este protocolo inicial no autentica usuarios: los campos de origen se consideran aportados por clientes internos confiables. En WhatsApp, el adaptador verificará la autenticidad del evento y extraerá de él al remitente. Exponer el núcleo directamente a internet requeriría autenticación y protección del transporte fuera del alcance inicial.

## 2. Transporte TCP y formato común

- UTF-8, un objeto JSON por línea, terminado en un byte LF (`\n`). No se usará JSON con formato de varias líneas en el transporte.
- Máximo inicial: 65.536 bytes por trama, incluido el LF. La longitud se comprobará sobre bytes antes de deserializar.
- Los saltos de línea de un mensaje se escaparán dentro del string JSON.
- Cada conexión procesará solicitudes secuencialmente; distintas conexiones se atenderán concurrentemente. El adaptador serializará el uso de una misma conexión o abrirá conexiones independientes.
- El receptor reconstruirá tramas aunque TCP las divida o agrupe. Un EOF con una trama incompleta no ejecutará esa operación.
- `request_id` será un UUID generado por el cliente para correlacionar la respuesta. No es una clave persistente de idempotencia.
- `version` será el entero `1`. Se rechazarán versiones no soportadas.
- Un JSON inválido recibirá un error con `request_id: null`; un rechazo previo a la lectura por capacidad o timeout también carecerá de identificador; una trama excesiva producirá cierre de la conexión tras un error acotado si es posible.

Ejemplo de solicitud, mostrado con formato legible; en la red ocupará una sola línea:

```json
{
  "version": 1,
  "request_id": "11111111-1111-4111-8111-111111111111",
  "command": "pedido.crear",
  "actor": {"channel": "cli", "sender_id": "terminal-1"},
  "idempotency_key": "22222222-2222-4222-8222-222222222222",
  "payload": {"text": "Dos bolsas de cemento de 50 kg"}
}
```

Respuesta satisfactoria:

```json
{
  "version": 1,
  "request_id": "11111111-1111-4111-8111-111111111111",
  "ok": true,
  "data": {"order_id": "33333333-3333-4333-8333-333333333333", "status": "recibido", "revision": 1},
  "error": null
}
```

Respuesta de error:

```json
{
  "version": 1,
  "request_id": "11111111-1111-4111-8111-111111111111",
  "ok": false,
  "data": null,
  "error": {"code": "INVALID_PAYLOAD", "message": "La cantidad debe ser positiva", "retryable": false}
}
```

Los errores no incluirán trazas internas, tokens ni prompts con datos de terceros. Los campos desconocidos se rechazarán para detectar incompatibilidades temprano.

## 3. Comandos del protocolo

Todos incluyen el actor y el identificador de solicitud. Los comandos de escritura incluyen `idempotency_key`; las lecturas no la requieren.

| Comando | Payload | Resultado |
|---|---|---|
| `sistema.salud` | Objeto vacío | Estado del transporte y disponibilidad de persistencia |
| `catalogo.listar` | Objeto vacío | Catálogo precargado con códigos, nombres, unidades, alias y precios |
| `pedido.crear` | `text` | Identificador del pedido y estado registrado, sin esperar la IA |
| `pedido.consultar` | `order_id` | Estado, revisión, ítems, problemas pendientes y total si es válido |
| `pedido.corregir` | `order_id`, `expected_revision`, `items` | Propuesta completa revalidada y nueva revisión |
| `pedido.confirmar` | `order_id`, `expected_revision` | Pedido confirmado o error por estado/problemas/revisión |
| `notificacion.pendientes` | `limit`, entre 1 y 50 | Hasta ese límite de revisiones listas para notificar del canal WhatsApp |
| `notificacion.marcar` | `order_id`, `revision`, `notification_type` | Registro de intento exitoso de envío de esa notificación |

`pedido.corregir` reemplazará la lista completa de ítems propuestos, con un máximo de 20. Cada ítem tendrá `product_id`, `quantity` y `unit`. Esto evita un protocolo adicional de edición parcial. El usuario también podrá quitar una mención no deseada mediante la lista corregida.

Las consultas y mutaciones de un pedido comprobarán que el actor coincide con el propietario registrado. Los comandos `notificacion.*` serán de uso interno del adaptador; el límite de confianza es la red privada, no una autorización fuerte basada en el texto `channel`.

## 4. Estados y transiciones

| Estado | Significado |
|---|---|
| `recibido` | La solicitud está guardada; puede estar pendiente de publicación o en la cola Celery |
| `procesando` | Se observó el inicio de la tarea de extracción |
| `pendiente_revision` | Existe una propuesta para revisar, incluso si faltan datos o hay productos desconocidos |
| `confirmado` | El propietario confirmó una propuesta válida, guardada en una transacción |
| `fallido` | Falló el procesamiento técnico o se agotó el tiempo definido |

```mermaid
stateDiagram-v2
    [*] --> recibido
    recibido --> procesando: tarea iniciada
    recibido --> pendiente_revision: resultado listo antes de observar inicio
    recibido --> fallido: publicación o procesamiento fallido
    procesando --> pendiente_revision: extracción validada
    procesando --> fallido: error o timeout
    pendiente_revision --> pendiente_revision: corrección validada
    pendiente_revision --> confirmado: confirmación explícita y válida
```

Los problemas de negocio, como producto desconocido o cantidad faltante, no equivalen a un fallo técnico: quedan en `pendiente_revision` y bloquean la confirmación. Un JSON del modelo que no respeta el contrato produce `fallido`.

`confirmado` y `fallido` son terminales para esta versión. Para reintentar un pedido fallido, el usuario crea otro pedido con una nueva clave, conservando el anterior para diagnóstico. No se corregirán pedidos que todavía están en procesamiento.

La `revision` comienza en 1 y aumenta con cada cambio persistido de estado o contenido. Corrección y confirmación compararán `expected_revision` dentro de la transacción. Una revisión desactualizada generará `REVISION_CONFLICT` y requerirá consultar de nuevo.

Repetir la confirmación de un pedido ya confirmado del mismo propietario devolverá la confirmación existente, sin duplicación y sin aplicar de nuevo efectos.

## 5. Catálogo, cantidades e importes

El catálogo será precargado y permanecerá fijo durante la demostración. No habrá gestión de stock ni descuentos.

| Dato | Contrato propuesto |
|---|---|
| Producto | Código estable, nombre, alias, unidad de venta, precio unitario y activo |
| Unidad | `unidad`, `bolsa`, `caja` o `metro` |
| Cantidad | String decimal positivo, hasta tres posiciones decimales; enteros para unidad, bolsa y caja |
| Precio unitario | Entero en centavos de ARS |
| Subtotal | Cantidad por precio, usando aritmética decimal y redondeo a centavos con `ROUND_HALF_UP` por línea |
| Total | Suma de subtotales ya redondeados, en centavos |

No se usarán floats binarios para cálculos monetarios. No se convertirán automáticamente cajas a unidades ni kilos a bolsas. Un tamaño como "50 kg" identifica la variante del producto; la cantidad vendida puede ser "2 bolsas".

La normalización de nombres ignorará mayúsculas, espacios repetidos y tildes para buscar nombres/alias. Solo se aceptará una coincidencia única explícita; cero coincidencias será desconocido y varias serán ambiguas. No se introducirá búsqueda semántica ni aproximada en la primera versión.

Ejemplo de ítem validado:

```json
{
  "line_id": 1,
  "product_id": "CEM-50",
  "quantity": "2",
  "unit": "bolsa",
  "unit_price_cents": 1200000,
  "subtotal_cents": 2400000,
  "issues": []
}
```

Los precios del ejemplo son ficticios. Si hay líneas sin resolver, el total definitivo será `null` y no se permitirá confirmar.

## 6. Contrato de extracción de IA

Entrada: texto original de hasta 2.000 caracteres. Salida: objeto con una lista `items`, máximo 20 elementos, y una lista `unparsed_fragments` para texto relevante no resuelto.

Cada elemento contendrá `mention` (string), `quantity` (string decimal o `null`) y `unit` (unidad admitida o `null`). El modelo no devolverá precios, totales, comandos ni confirmaciones. La mención deberá conservar atributos que distinguen variantes.

```json
{
  "items": [
    {"mention": "cemento de 50 kg", "quantity": "2", "unit": "bolsa"},
    {"mention": "cinta aisladora", "quantity": "3", "unit": null}
  ],
  "unparsed_fragments": []
}
```

La unidad faltante solo se completará si el producto se resuelve de forma única y su unidad de venta lo permite. No se inferirá una cantidad ausente. Una salida vacía, fragmentos no interpretados o cantidades inválidas se mostrarán para revisión, sin aceptación silenciosa.

El adaptador del modelo comprobará tipos y límites y rechazará campos adicionales. El servidor volverá a validar los datos antes de persistirlos. Las salidas estructuradas ayudan con el formato y no garantizan exactitud semántica.

## 7. Contratos internos: IPC y tareas

### IPC local

Solicitud: `operation_id`, `operation`, `payload`. Respuesta: `operation_id`, `ok`, `data`, `error`. Solo se enviarán estructuras serializables creadas por el programa; no conexiones SQLite, futures ni objetos de red.

Operaciones previstas: listar catálogo; crear/recuperar solicitud idempotente; asociar tarea; actualizar resultado condicional; consultar; corregir; confirmar; listar y marcar notificaciones.

Un único despachador consumirá respuestas y resolverá futures del event loop por `operation_id`. La espera bloqueante ocurrirá fuera del event loop. Actualmente se descartan las respuestas tardías que ya no tienen una espera pendiente; su registro diagnóstico queda como mejora.

Un timeout no garantiza que una escritura no haya ocurrido. Los reintentos reutilizarán la misma clave de operación de negocio y el cliente consultará el estado cuando el resultado sea incierto. No se usará `Queue.empty()` ni `qsize()` para decidir si una operación puede ejecutarse.

### Tarea Celery

Entrada: `order_id`, `task_id` y `text`. Salida: extracción estructurada. El trabajador no modifica pedidos; el coordinador del servidor aplica el resultado mediante IPC solo si la tarea coincide con la asociada al pedido y el estado sigue admitiendo ese resultado.

Se almacenará el `task_id` antes de publicar, usando un identificador generado por el servidor. Una repetición de ejecución no implicará una segunda aplicación del resultado. Esta protección no garantiza que el proveedor de IA reciba una única llamada.

SQLite y Redis no compartirán una transacción. Si guardar funciona y publicar falla con certeza, se registrará `fallido`. Si el resultado de publicación es incierto, se conservará la referencia y se consultará hasta un límite. Un resultado tardío no reabrirá un pedido terminal.

Después de un reinicio se identificarán y reportarán pedidos no terminales; la reconciliación automática completa queda fuera del alcance. No se declarará ejecución exactamente una vez ni se añadirá un sistema de outbox en esta versión.

## 8. Idempotencia y origen

- La clave persistente de una escritura será `(channel, sender_id, idempotency_key)`.
- En CLI se generará un UUID por acción; un reintento de la misma acción conservará esa clave aunque cambie `request_id`.
- En WhatsApp se utilizará el identificador externo del mensaje entrante. También los mensajes de corrección o confirmación llevarán su propio identificador.
- La base conservará la operación, su entrada normalizada y la referencia del resultado. Reutilizar una clave con entrada distinta producirá `IDEMPOTENCY_CONFLICT`.
- Un reenvío idéntico devolverá el resultado de la acción ya aplicada; una consulta independiente mostrará el estado actual del pedido.
- Una nueva clave con texto idéntico representa una solicitud nueva.
- Unicidad y cambios del dominio se resolverán en la misma transacción; la memoria del worker o la expiración de Redis no serán el mecanismo de deduplicación.

En WhatsApp se notificará cada revisión relevante mediante `(order_id, revision, notification_type)`. Si la API aceptó el envío pero el adaptador no pudo guardar la marca, un reintento puede repetir el mensaje. Se documentará esa limitación sin duplicar el pedido ni su confirmación.

## 9. Errores previstos

| Código | Significado |
|---|---|
| `INVALID_JSON` / `INVALID_REQUEST` | JSON o sobre inválido |
| `UNSUPPORTED_VERSION` / `UNKNOWN_COMMAND` | Protocolo no soportado |
| `MESSAGE_TOO_LARGE` / `INVALID_PAYLOAD` | Límites o campos inválidos |
| `ORDER_NOT_FOUND` | Pedido inexistente o ajeno al actor; no revelar su contenido |
| `INVALID_STATE` / `UNRESOLVED_ITEMS` | Operación incompatible o revisión incompleta |
| `REVISION_CONFLICT` / `IDEMPOTENCY_CONFLICT` | Conflicto de edición o de clave de escritura |
| `BUSY` | Límite de capacidad alcanzado |
| `DEPENDENCY_UNAVAILABLE` / `OPERATION_TIMEOUT` | Persistencia, Redis o red no disponibles en plazo |
| `AI_INVALID_OUTPUT` / `AI_UNAVAILABLE` | Salida de IA inválida o fallo del servicio |
| `INTERNAL_ERROR` | Fallo no previsto, registrado sin exposición de detalles internos |

`retryable` será una indicación para reintentar con espera y límite; no autoriza crear una clave nueva para una escritura cuyo resultado es incierto.

## 10. Parámetros iniciales a validar con mediciones

| Parámetro | Valor propuesto |
|---|---:|
| Puerto TCP de desarrollo | 9000 |
| Trama máxima | 65.536 bytes, incluido LF |
| Texto del pedido | 2.000 caracteres |
| Ítems por pedido | 20 |
| Conexiones simultáneas | 20 |
| Capacidad de cada cola IPC | 100 |
| Operación IPC | 2 segundos |
| Inactividad de conexión TCP | 60 segundos |
| Espera de respuesta CLI | 10 segundos |
| Consulta periódica de resultados | 1 segundo, máximo 100 pedidos no terminales |
| Timeout de llamada al modelo | 60 segundos |
| Límite duro de tarea Celery | 75 segundos |
| Tiempo total de interpretación, incluida espera en cola | 180 segundos |
| Concurrencia de workers | 1 inicialmente; medir antes de subir |
| Apagado del núcleo | Hasta 10 segundos; el trabajo externo puede quedar interrumpido |

Son valores de diseño, no rendimiento comprobado. Las operaciones bloqueantes también tendrán timeouts propios: cancelar un `await` no detiene por sí solo un hilo. El adaptador de webhook utilizará un presupuesto total breve y acotado independiente del procesamiento; se fijará al comprobar Meta y no sumará esperas ilimitadas de red/IPC.

## 11. Relación con el material de clase

- Framing: `compu2_um_2026/clase_13_sockets_tcp/framing.py`.
- Capacidad de colas y cierre: `clase_21_asyncio_avanzado/cola.py`.
- Procesos y colas: clases 8 y 9.
- Reintentos e idempotencia: `clase_24_celery_2/proyecto/tareas.py`.
- Aceptación y consulta posterior: `clase_24_celery_2/proyecto/api.py`. El estado de negocio se consultará en SQLite; `PENDING` de Celery no prueba que un identificador exista.

Los caminos anteriores son referencias a la biblioteca hermana de la materia. Se adaptarán los conceptos; no se copiará una plataforma genérica de tareas como sustituto del problema del final.
