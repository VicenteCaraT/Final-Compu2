"""Configuración explícita; importar este módulo no inicia servicios."""

from dataclasses import dataclass
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9000
DEFAULT_DB_PATH = "data/pedidos.sqlite3"
DEFAULT_SENDER_ID = "terminal-1"
DEFAULT_CLIENT_TIMEOUT = 10.0


@dataclass(frozen=True)
class ServerConfig:
    host: str
    port: int
    db_path: Path
    idle_timeout: float = 60.0
    request_timeout: float = 10.0
    max_connections: int = 20
    max_frame_bytes: int = 65_536


@dataclass(frozen=True)
class ClientConfig:
    host: str
    port: int
    sender_id: str
    timeout: float
