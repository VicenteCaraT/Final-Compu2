import signal
import sqlite3
from pedidos.persistence.repository import (
    ConflictoIdempotencia,
    crear_pedido,
    consultar_pedido,
)
from pedidos.persistence.database import (
    conectar,
    inicializar,
    cargar_catalogo,
    cargar_aliases
)

def ejecutar_persistencia(ruta, solicitudes, respuestas):
    """Atiende solicitudes IPC como propietario de SQLite en el proceso hijo.

    Inicializa tablas y datos y publica ready con operation_id=None. Luego
    consume solicitudes, lista el catálogo y crea o consulta pedidos conservando
    el identificador de cada operación. El centinela None termina el bucle.
    Acota a un segundo cada publicación y siempre cierra la conexión; los fallos
    no controlados finalizan el hijo para que el controlador pueda detectarlos.
    Ignora SIGINT para que el padre coordine el cierre mediante el centinela.

    Args:
        ruta (str | Path): Ubicación de la base que abrirá exclusivamente el hijo.
        solicitudes (multiprocessing.queues.Queue): Cola de operaciones; None indica finalizar.
        respuestas (multiprocessing.queues.Queue): Cola para el aviso ready y las respuestas correlacionadas.

    Returns:
        None: Termina al recibir el centinela y cierra su conexión.

    Raises:
        sqlite3.Error: Si falla la inicialización de SQLite.
        OSError: Si falla el acceso a archivos o a los recursos IPC.
        queue.Full: Si la cola de respuestas sigue llena después de un segundo.
        KeyError: Si una solicitud interna no contiene los campos requeridos.
    """
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    conexion = conectar(ruta)
    
    try:
        inicializar(conexion)
        cargar_catalogo(conexion)
        cargar_aliases(conexion)
        
        respuestas.put(
            {
                "operation_id": None,
                "ok": True,
                "data": {"status": "ready"},
                "error": None,
            },
            timeout=1.0,
        )
        
        while True:
            solicitud = solicitudes.get()

            if solicitud is None:
                break

            respuesta = resolver_solicitud(conexion, solicitud)
            respuestas.put(respuesta, timeout=1.0)
    finally:
        conexion.close()

def resolver_solicitud(conexion, solicitud):
    """Ejecuta una operación y construye su respuesta IPC.

    Args:
        conexion (sqlite3.Connection): Conexión propiedad del proceso hijo.
        solicitud (dict): Sobre con operation_id, operation y payload.

    Returns:
        dict: Respuesta correlacionada, satisfactoria o de error.

    Raises:
        KeyError: Si faltan identificadores obligatorios del sobre IPC.
    """
    operation_id = solicitud["operation_id"]
    operacion = solicitud["operation"]
    payload = solicitud.get("payload", {})
    
    datos = None
    codigo = None
    mensaje = None
    
    try:
        if operacion == "catalogo.listar":
            filas = conexion.execute(
                """
                SELECT id, nombre, unidad, precio_centavos
                FROM productos ORDER BY id
                """
            ).fetchall()
            
            datos = {"productos": [dict(fila) for fila in filas]}
        
        elif operacion == "pedido.crear":
            datos = crear_pedido(conexion, **payload)
        
        elif operacion == "pedido.consultar":
            datos = consultar_pedido(conexion, **payload)
            
            if datos is None:
                codigo = "ORDER_NOT_FOUND"
                mensaje = "Pedido no encontrado"
        
        else:
            codigo = "UNKNOWN_COMMAND"
            mensaje = "Operación de persistencia desconocida"
                
    except ConflictoIdempotencia:
        codigo = "IDEMPOTENCY_CONFLICT"
        mensaje = "La clave de idempotencia tiene otro contenido"
    
    except sqlite3.Error:
        codigo = "INTERNAL_ERROR"
        mensaje = "Falló la operación de persistencia"
        
    except (KeyError, TypeError, ValueError):
        codigo = "INVALID_PAYLOAD"
        mensaje = "Datos de operación inválidos"
    
    return {
        "operation_id": operation_id,
        "ok": codigo is None,
        "data": datos if codigo is None else None,
        "error": None if codigo is None else {
            "code": codigo,
            "message": mensaje,
            "retryable": False,
        },      
    }