import sqlite3
from pathlib import Path
from pedidos.persistence.catalog import PRODUCTOS_INICIALES, ALIASES_INICIALES

def conectar(ruta: str | Path) -> sqlite3.Connection:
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