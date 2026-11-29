"""Argumentos y configuración de los puntos de entrada del proyecto."""

import argparse
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import sys

from pedidos.config import (
    ClientConfig,
    DEFAULT_CLIENT_TIMEOUT,
    DEFAULT_DB_PATH,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_SENDER_ID,
    ServerConfig,
)


def _port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el puerto debe ser un entero") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("el puerto debe estar entre 1 y 65535")
    return port


def _timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el timeout debe ser un número") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("el timeout debe ser finito y mayor que cero")
    return timeout


def _nonempty(value: str) -> str:
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("el valor no puede estar vacío")
    return value


def _db_path(value: str) -> Path:
    return Path(_nonempty(value)).expanduser()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pedidos",
        description="Sistema de pedidos — Computación II.",
        epilog="Etapa inicial: configuración disponible; transporte TCP pendiente (#6).",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="role", required=True)
    for role, help_text in (
        ("servidor", "Configurar el servidor de pedidos."),
        ("cliente", "Configurar el cliente de consola."),
    ):
        command = commands.add_parser(role, help=help_text, allow_abbrev=False)
        command.add_argument(
            "--host", type=_nonempty,
            default=os.environ.get("PEDIDOS_HOST", DEFAULT_HOST),
            help="Host TCP (PEDIDOS_HOST; por defecto: 127.0.0.1).",
        )
        command.add_argument(
            "--port", type=_port,
            default=os.environ.get("PEDIDOS_PORT", str(DEFAULT_PORT)),
            help="Puerto TCP (PEDIDOS_PORT; por defecto: 9000).",
        )
        command.add_argument(
            "--mostrar-config", action="store_true",
            help="Mostrar configuración efectiva en JSON, sin iniciar servicios.",
        )
        if role == "servidor":
            command.add_argument(
                "--db-path", type=_db_path,
                default=os.environ.get("PEDIDOS_DB_PATH", DEFAULT_DB_PATH),
                help="Archivo SQLite (PEDIDOS_DB_PATH; por defecto: data/pedidos.sqlite3).",
            )
        else:
            command.add_argument(
                "--sender-id", type=_nonempty,
                default=os.environ.get("PEDIDOS_SENDER_ID", DEFAULT_SENDER_ID),
                help="Terminal interna (PEDIDOS_SENDER_ID; por defecto: terminal-1).",
            )
            command.add_argument(
                "--timeout", type=_timeout,
                default=os.environ.get("PEDIDOS_CLIENT_TIMEOUT", str(DEFAULT_CLIENT_TIMEOUT)),
                help="Espera máxima en segundos (PEDIDOS_CLIENT_TIMEOUT; por defecto: 10).",
            )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.role == "servidor":
        config = ServerConfig(args.host, args.port, args.db_path)
    else:
        config = ClientConfig(args.host, args.port, args.sender_id, args.timeout)

    if args.mostrar_config:
        print(json.dumps({"role": args.role, **asdict(config)}, ensure_ascii=False, default=str))
        return 0

    print(
        "El transporte TCP todavía no está implementado (issue #6). "
        "Usá --mostrar-config para revisar la configuración.",
        file=sys.stderr,
    )
    return 2
