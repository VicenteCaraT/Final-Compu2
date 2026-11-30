from pedidos.persistence.database import (
    conectar,
    inicializar,
    cargar_catalogo,
    cargar_aliases
)

def ejecutar_persistencia(ruta, solicitudes, respuestas):
    """Atiende solicitudes IPC como propietario de SQLite en el proceso hijo.

    Inicializa tablas y datos y publica ready con operation_id=None. Luego
    consume solicitudes, lista el catálogo o responde UNKNOWN_COMMAND y conserva
    el identificador de cada operación. El centinela None termina el bucle.
    Acota a un segundo cada publicación y siempre cierra la conexión; los fallos
    no controlados finalizan el hijo para que el controlador pueda detectarlos.
    """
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
            operation_id = solicitud["operation_id"]
            
            if solicitud["operation"] == "catalogo.listar":
                filas = conexion.execute(
                    """
                    SELECT id, nombre, unidad, precio_centavos
                    FROM productos ORDER BY id
                    """
                ).fetchall()
                
                respuesta = {
                    "operation_id": operation_id,
                    "ok": True,
                    "data": {"productos": [dict(fila) for fila in filas]},
                    "error": None,
                }
            else:
                respuesta = {
                    "operation_id": operation_id,
                    "ok": False,
                    "data": None,
                    "error": {
                        "code": "UNKNOWN_COMMAND",
                        "message": "Operación de persistencia desconocida",
                        "retryable": False,
                    },
                }
            respuestas.put(respuesta, timeout=1.0)
    finally:
        conexion.close()