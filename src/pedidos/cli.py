"""Argumentos y configuración de los puntos de entrada del proyecto."""

import argparse
import asyncio
from dataclasses import asdict
import json
import math
import os
from pathlib import Path
import sys
from uuid import UUID, uuid4

from pedidos.protocol.messages import ProtocolError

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
    """Convierte el argumento a entero y rechaza puertos fuera del rango 1–65535."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el puerto debe ser un entero") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("el puerto debe estar entre 1 y 65535")
    return port


def _timeout(value: str) -> float:
    """Convierte segundos a float y rechaza valores no positivos, infinitos o NaN."""
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el timeout debe ser un número") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("el timeout debe ser finito y mayor que cero")
    return timeout


def _nonempty(value: str) -> str:
    """Quita espacios de los extremos y rechaza argumentos vacíos."""
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("el valor no puede estar vacío")
    return value


def _db_path(value: str) -> Path:
    """Valida una ruta no vacía y expande ~ sin crear archivos ni directorios."""
    return Path(_nonempty(value)).expanduser()


def _positive_int(value: str) -> int:
    """Valida un entero positivo para límites como la cantidad de conexiones."""
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("se requiere un entero positivo") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("se requiere un entero positivo")
    return number


def _uuid(value: str) -> str:
    """Valida el identificador recibido por consola y devuelve su forma UUID canónica."""
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("se requiere un UUID válido") from exc


def build_parser() -> argparse.ArgumentParser:
    """Construye la CLI de servidor y cliente con argparse.

    Define comandos, opciones y conversiones; los argumentos explícitos tienen
    prioridad sobre el entorno y los valores predeterminados. No inicia servicios.
    """
    parser = argparse.ArgumentParser(
        prog="pedidos",
        description="Sistema de pedidos — Computación II.",
        epilog="TCP disponible; persistencia e interpretación se incorporan en etapas posteriores.",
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
    server = commands.choices["servidor"]
    server.add_argument("--idle-timeout", type=_timeout, default=os.environ.get("PEDIDOS_IDLE_TIMEOUT", "60"), help="Espera máxima por una trama completa en segundos (por defecto: 60).")
    server.add_argument("--max-connections", type=_positive_int, default=os.environ.get("PEDIDOS_MAX_CONNECTIONS", "20"), help="Conexiones simultáneas admitidas (por defecto: 20).")
    client = commands.choices["cliente"]
    actions = client.add_subparsers(dest="action")
    actions.add_parser("salud", help="Consultar el estado del transporte TCP.")
    send = actions.add_parser("enviar", help="Enviar un texto de pedido; requiere la persistencia de #8.")
    send.add_argument("texto", type=_nonempty)
    send.add_argument("--idempotency-key", type=_nonempty, help="Conservar esta clave si se reintenta la misma acción.")
    query = actions.add_parser("consultar", help="Consultar un pedido por UUID; requiere #8.")
    query.add_argument("order_id", type=_uuid)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Ejecuta el comando solicitado y devuelve su código de salida.

    Puede mostrar configuración, arrancar el servidor o enviar una solicitud TCP.
    Devuelve 0 si funciona, 1 ante fallos operativos, 2 por argumentos inválidos
    y 130 ante KeyboardInterrupt; argparse puede terminar mediante SystemExit.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.role == "servidor":
        config = ServerConfig(args.host, args.port, args.db_path,
                              idle_timeout=args.idle_timeout, max_connections=args.max_connections)
    else:
        config = ClientConfig(args.host, args.port, args.sender_id, args.timeout)

    if args.mostrar_config:
        print(json.dumps({"role": args.role, **asdict(config)}, ensure_ascii=False, default=str))
        return 0

    try:
        if args.role == "servidor":
            from pedidos.server import run_server
            asyncio.run(run_server(config))
            return 0
        if args.action is None:
            parser.error("cliente requiere salud, enviar o consultar (o --mostrar-config)")
        from pedidos.client import make_request, send_request
        if args.action == "salud":
            request = make_request(config, "sistema.salud", {})
        elif args.action == "enviar":
            key = args.idempotency_key or str(uuid4())
            print("Clave de idempotencia: " + key, file=sys.stderr)
            request = make_request(config, "pedido.crear", {"text": args.texto}, idempotency_key=key)
        else:
            request = make_request(config, "pedido.consultar", {"order_id": args.order_id})
        result = asyncio.run(send_request(config, request))
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result["ok"] else 1
    except KeyboardInterrupt:
        return 130
    except (OSError, TimeoutError) as exc:
        print("Error de conexión o tiempo de espera: " + str(exc), file=sys.stderr)
        return 1
    except ProtocolError as exc:
        print(exc.code + ": " + str(exc), file=sys.stderr)
        return 1
