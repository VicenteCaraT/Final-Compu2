import sqlite3
from pathlib import Path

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