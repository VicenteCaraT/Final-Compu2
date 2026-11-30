import sqlite3
from pathlib import Path
from pedidos.persistence.catalog import PRODUCTOS_INICIALES, ALIASES_INICIALES

def conectar(ruta: str | Path) -> sqlite3.Connection:
    """Abre SQLite y devuelve una conexión que el llamador debe cerrar.

    Crea la carpeta contenedora, permite acceder a filas por nombre y activa
    las claves foráneas. Espera hasta un segundo por un bloqueo de la base;
    si falla la configuración, cierra la conexión antes de propagar el error.
    """
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    
    conexion = sqlite3.connect(ruta, timeout=1.0)
    
    try:
        conexion.row_factory = sqlite3.Row
        conexion.execute("PRAGMA foreign_keys = ON")
        return conexion
    except sqlite3.Error:
        conexion.close()
        raise
    
def inicializar(conexion: sqlite3.Connection) -> None:
    """Crea las tablas de schema.sql dentro de una transacción explícita.

    Rechaza conexiones con una transacción activa para no confirmar trabajo
    ajeno. Si el SQL falla, revierte la inicialización y propaga el error.
    Puede repetirse sin borrar las tablas existentes; no cierra la conexión.
    """
    if conexion.in_transaction:
        raise sqlite3.ProgrammingError(
            "Inicializar requiere una conexión sin transacción activa"
        )
    esquema = Path(__file__).with_name("schema.sql").read_text(
        encoding="utf-8"
    )
    
    try:
        conexion.executescript("BEGIN;\n" + esquema + "\nCOMMIT;")
    except sqlite3.Error:
        conexion.rollback()
        raise
    
def cargar_catalogo(conexion: sqlite3.Connection) -> None:
    """Inserta el catálogo inicial en una sola transacción.

    Conserva productos cuyos códigos ya existen, incluidos precios modificados.
    Rechaza una transacción previa del llamador y revierte toda esta carga
    si alguna inserción falla. La conexión permanece abierta.
    """
    if conexion. in_transaction:
        raise sqlite3.ProgrammingError(
            "Cargar catalogo requiere una conexión sin transacción activa"
        )
    with conexion:
        conexion.executemany(
            """
            INSERT INTO productos (
                id, nombre, unidad, precio_centavos
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(id) DO NOTHING
            """,
            PRODUCTOS_INICIALES,
        )
        
def cargar_aliases(conexion: sqlite3.Connection) -> None:
    """Inserta asociaciones de alias sin duplicar pares ya existentes.

    Debe ejecutarse después de cargar los productos. Una referencia inexistente
    u otro error revierte esta carga completa; también rechaza transacciones
    activas del llamador. No sobrescribe asociaciones ni cierra la conexión.
    """
    if conexion. in_transaction:
        raise sqlite3.ProgrammingError(
            "cargar alias requiere una conexión sin trasacción activa"
        )
        
    with conexion:
        conexion.executemany(
            """
            INSERT INTO alias_productos (
                alias_normalizado, producto_id
            )
            VALUES (?, ?)
            ON CONFLICT(alias_normalizado, producto_id) DO NOTHING
            """,
            ALIASES_INICIALES,
        )