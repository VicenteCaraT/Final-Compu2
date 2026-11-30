import hashlib
import json
import sqlite3
from uuid import uuid4


def calcular_hash_solicitud(comando: str, payload: dict) -> str:
    """Calcula una huella estable del comando y sus datos.

    Args:
        comando (str): Operación solicitada.
        payload (dict): Datos de la operación, compatibles con JSON.

    Returns:
        str: Hash SHA-256 hexadecimal del contenido normalizado.

    Raises:
        TypeError: Si algún dato no puede serializarse como JSON.
        ValueError: Si contiene números no válidos o referencias circulares.
    """
    contenido = json.dumps(
        {"command": comando, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()

class ConflictoIdempotencia(ValueError):
    """Indica que una clave se reutilizó con otro comando o contenido."""
    
def crear_pedido(
    conexion, canal, remitente_id, texto, clave_idempotencia
):
    """Crea un pedido o recupera el resultado de una operación anterior.
    Args:
        conexion (sqlite3.Connection): Conexión configurada, sin transacción.
        canal (str): Canal de origen validado.
        remitente_id (str): Propietario del pedido.
        texto (str): Mensaje original ya validado por el protocolo.
        clave_idempotencia (str): Clave conservada entre reintentos.
    Returns:
        dict: Identificador, estado y revisión inicial del pedido.
    Raises:
        sqlite3.ProgrammingError: Si existe una transacción activa.
        ConflictoIdempotencia: Si la clave corresponde a otro contenido.
        sqlite3.Error: Si falla la operación; se revierten sus cambios.
    """
    if conexion.in_transaction:
        raise sqlite3.ProgrammingError(
            "Crear pedido requiere una conexion sin transacción activa"
        )        
    comando = "pedido.crear"
    huella = calcular_hash_solicitud(comando, {"text": texto})
    with conexion:
        conexion.execute("BEGIN IMMEDIATE")            
        anterior = conexion.execute(
            """
            SELECT comando, contenido_hash, resultado_json
            FROM operaciones
            WHERE canal = ?
            AND remitente_id = ?
            AND clave_idempotencia = ?
            """,
            (canal, remitente_id, clave_idempotencia),
        ).fetchone()            
        if anterior is not None:
            if(
                anterior["comando"] != comando
                or anterior["contenido_hash"] != huella
            ):
                raise ConflictoIdempotencia(
                    "La clave de idempotencia tiene otro contenido"
                )                    
            return json.loads(anterior["resultado_json"])            
        pedido_id = str(uuid4())            
        conexion.execute(
            """
            INSERT INTO pedidos (
                id, canal, remitente_id, mensaje_original
            )
            VALUES (?, ?, ?, ?)
            """,
            (pedido_id, canal, remitente_id, texto),
        )            
        resultado = {
            "order_id": pedido_id,
            "status": "recibido",
            "revision": 1,
        }            
        conexion.execute(
            """
            INSERT INTO operaciones (
                canal, remitente_id, clave_idempotencia,
                comando, contenido_hash, resultado_json
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                canal,
                remitente_id,
                clave_idempotencia,
                comando,
                huella,
                json.dumps(resultado)
            ),
        )            
        return resultado
    
    
def consultar_pedido(conexion, pedido_id, canal, remitente_id):
    """Consulta los datos generales de un pedido de un propietario.

    Args:
        conexion (sqlite3.Connection): Conexión configurada para filas por nombre.
        pedido_id (str): Identificador del pedido solicitado.
        canal (str): Canal desde el que se realiza la consulta.
        remitente_id (str): Propietario que solicita el pedido.

    Returns:
        dict | None: Datos del pedido, o None si no existe o pertenece a otro.

    Raises:
        sqlite3.Error: Si falla la consulta a SQLite.
    """
    fila = conexion.execute(
        """
        SELECT
            id AS order_id,
            estado AS status,
            revision,
            mensaje_original AS text,
            creado_en AS created_at
        FROM pedidos
        WHERE id = ?
          AND canal = ?
          AND remitente_id = ?
        """,
        (pedido_id, canal, remitente_id)
    ).fetchone()

    return dict(fila) if fila is not None else None