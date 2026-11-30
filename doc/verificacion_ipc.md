# Verificación de persistencia por IPC

**Issue:** #8. **Milestone:** M1. Evidencia obtenida con Python 3.12.3 en Linux.

## Alcance implementado

La CLI inicia el proceso de persistencia mediante `multiprocessing` con contexto `spawn`. Espera su confirmación `ready` antes de iniciar el servidor TCP. El hijo abre SQLite, inicializa tablas y carga el catálogo de 20 productos y sus alias sin sobrescribir registros existentes.

El núcleo permite crear pedidos, consultar los de un mismo canal y remitente y recuperar sus datos tras reiniciar. Los pedidos permanecen en `recibido`, con revisión inicial 1. La extracción con IA, las propuestas con ítems, los totales, la corrección y la confirmación corresponden a M2.

## Recorrido y responsabilidades

```text
Cliente CLI --TCP/JSON--> Servidor asyncio
                              |
                         cola solicitudes
                              |
                       Proceso hijo SQLite
                              |
                         cola respuestas
                              |
                      Lector asyncio / Future
                              |
Cliente CLI <--TCP/JSON-- Servidor asyncio
```

- El servidor valida el protocolo, traduce los payloads y atiende conexiones concurrentes.
- El hijo es el único propietario de la conexión SQLite durante la ejecución del servidor.
- Las colas transportan diccionarios serializables; no transportan conexiones, sockets ni futures.
- Un único lector distribuye los resultados mediante el mapa de futures pendientes. Las esperas bloqueantes de las colas se ejecutan con `asyncio.to_thread`.

Hay tres identificadores distintos:

| Campo | Función |
|---|---|
| `request_id` | Correlaciona una solicitud TCP con su respuesta |
| `operation_id` | Correlaciona una operación IPC con su future |
| `order_id` | Identifica el pedido durable que se consulta |

`idempotency_key` identifica la acción de creación para reintentos; se combina con canal y remitente. El pedido y el resultado de la operación se guardan en una misma transacción. Repetir la misma acción devuelve el resultado guardado; cambiar su contenido conservando la clave produce `IDEMPOTENCY_CONFLICT`.

## Operaciones internas actuales

| Operación | Payload interno | Resultado |
|---|---|---|
| `catalogo.listar` | `{}` | Lista `productos`; utilizada por salud para recorrer IPC y SQLite |
| `pedido.crear` | `canal`, `remitente_id`, `texto`, `clave_idempotencia` | `order_id`, `status`, `revision` |
| `pedido.consultar` | `pedido_id`, `canal`, `remitente_id` | `order_id`, `status`, `revision`, `text`, `created_at` |

La solicitud IPC contiene `operation_id`, `operation` y `payload`. La respuesta contiene `operation_id`, `ok`, `data` y `error`. La confirmación inicial utiliza `operation_id: null` y se consume antes de arrancar el lector normal.

La consulta filtra por pedido, canal y remitente: un pedido ajeno y uno inexistente devuelven `ORDER_NOT_FOUND`. Es una restricción por los datos del actor declarado; el protocolo interno todavía no autentica clientes.

## Límites y errores

Las dos colas tienen capacidad predeterminada de 100 mensajes y el puente admite hasta 100 operaciones pendientes. Una operación tiene un presupuesto predeterminado de dos segundos; la publicación en cola espera como máximo un segundo dentro de ese presupuesto. El arranque espera hasta cinco segundos la confirmación inicial.

| Situación | Resultado público |
|---|---|
| Cola llena o máximo de operaciones pendientes | `BUSY`, admite reintento |
| Espera IPC agotada | `OPERATION_TIMEOUT`, admite reintento |
| Proceso ausente o fallo de comunicación | `DEPENDENCY_UNAVAILABLE`, admite reintento |
| Clave reutilizada con otro contenido | `IDEMPOTENCY_CONFLICT`, sin reintento automático |
| Pedido inexistente o ajeno | `ORDER_NOT_FOUND`, sin reintento automático |
| Fallo SQL al resolver una operación | `INTERNAL_ERROR`, sin detalles SQL internos |

Un timeout no demuestra que el pedido no se haya creado. El reintento de una escritura debe conservar texto, remitente y clave. Las respuestas tardías sin future pendiente se descartan. Si el lector detecta la caída del hijo, falla las esperas pendientes y `run_server` inicia su salida.

## Verificación manual

Desde la raíz del repositorio, abrir dos terminales. Los ejemplos usan una base separada para la demostración.

Terminal A:

```bash
PYTHONPATH=src python3 -m pedidos servidor --db-path data/demo-ipc.sqlite3
```

Terminal B:

```bash
PYTHONPATH=src python3 -m pedidos cliente salud
PYTHONPATH=src python3 -m pedidos cliente enviar "Dos bolsas de cemento" --idempotency-key demo-ipc-1
```

Salud debe informar `persistence: "ready"`. El envío debe devolver `ok: true`, `status: "recibido"`, `revision: 1` y un `data.order_id`. Copiar ese identificador, no el `request_id`, para consultar:

```bash
PYTHONPATH=src python3 -m pedidos cliente consultar UUID_DEL_PEDIDO
```

Reemplazar `UUID_DEL_PEDIDO` por el UUID recibido. La respuesta debe conservar el texto y el identificador del pedido.

Repetir el mismo envío: debe devolver el mismo `order_id`. Para comprobar el conflicto:

```bash
PYTHONPATH=src python3 -m pedidos cliente enviar "Tres bolsas de cemento" --idempotency-key demo-ipc-1
```

Debe devolver `IDEMPOTENCY_CONFLICT`, sin reemplazar el texto original. Consultar con otro actor:

```bash
PYTHONPATH=src python3 -m pedidos cliente --sender-id otra-terminal consultar UUID_DEL_PEDIDO
```

Debe devolver `ORDER_NOT_FOUND`. Las opciones del cliente van antes de la acción.

Cerrar la terminal A con Ctrl+C, reiniciar con la misma ruta y repetir la consulta desde el remitente original. Debe conservar el pedido. Reutilizar esta clave en demostraciones posteriores recupera el pedido anterior; para crear otra compra, elegir una clave nueva.

Para identificar procesos en Linux:

```bash
ps -eo pid,ppid,args --forest
```

Ubicar el servidor `python3 -m pedidos servidor` y su hijo de `multiprocessing` con `spawn_main`. El nombre lógico del hijo es `persistencia-sqlite`, aunque `ps` puede mostrar el comando Python en lugar de ese nombre. Puede aparecer además el proceso auxiliar `resource_tracker`.

## Cierre coordinado

1. El padre recibe SIGINT (Ctrl+C) o SIGTERM dirigido a su PID.
2. Deja de aceptar conexiones, cancela y espera las atenciones activas.
3. Cancela y espera el lector IPC antes de cerrar las colas.
4. La CLI envía el centinela `None` al hijo y espera su salida.
5. El hijo sale del bucle, cierra SQLite y termina. El controlador libera colas y handle del proceso.

El hijo ignora SIGINT para que Ctrl+C al grupo no lo interrumpa mientras espera en la cola. Mantiene la acción de SIGTERM, utilizada como respaldo del controlador si el cierre normal no termina. El controlador tiene esperas acotadas y puede recurrir a `terminate` y `kill`; esos cierres forzados no se consideran exitosos.

## Evidencia automatizada

```bash
PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Resultado de referencia: **92 tests aprobados**, aproximadamente 14 segundos en la ejecución que verificó la corrección de Ctrl+C. No es una medición de rendimiento. Las pruebas no requieren IA, internet, Meta ni Redis; crean sockets locales, procesos y bases temporales.

| Archivos de tests | Evidencia |
|---|---|
| `test_database.py`, `test_persistence_repository.py`, `test_persistence_orders.py`, `test_persistence_queries.py` | Inicialización, catálogo, huellas, transacciones, idempotencia y consulta por propietario |
| `test_persistence_process.py`, `test_persistence_controller.py`, `test_persistence_shutdown.py` | Inicio, confirmación, errores y cierre del hijo |
| `test_persistence_bridge.py`, `test_persistence_requests.py`, `test_persistence_operations.py` | Correlación IPC, respuestas tardías, límites, timeout y fallos de dependencia |
| `test_server_persistence.py`, `test_server_lifecycle.py` | TCP real con persistencia y limpieza del servidor en diferentes rutas de salida |
| `test_cli_persistence.py` | CLI en procesos reales, reinicio durable, idempotencia, cierre por SIGTERM al padre y SIGINT al grupo |
| `test_tcp.py` | Framing, concurrencia, correlación y límites del transporte aislado |

La prueba de SIGINT crea una sesión independiente y envía la señal a su grupo completo, reproduciendo Ctrl+C sin afectar la terminal que ejecuta los tests. Comprueba salida cero, ausencia de traceback y recuperación del pedido tras reinicio. Se omite fuera de POSIX.

## Trabajo posterior

Esta evidencia prepara la revisión de #8; no registra aprobación docente ni cierre de M1. El siguiente paso es Dockerfile y Compose (#9). El apagado de workers y adaptadores futuros se ampliará al incorporar esos componentes.
