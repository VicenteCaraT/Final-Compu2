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
from queue import Empty

from pedidos.protocol.messages import ProtocolError

from pedidos.persistence.controller import (
    iniciar_persistencia,
    cerrar_persistencia,
)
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
    """Convierte el argumento a entero y rechaza puertos fuera del rango 1–65535.

    Args:
        value (str): Puerto recibido como texto.

    Returns:
        int: Puerto entre 1 y 65535.

    Raises:
        argparse.ArgumentTypeError: Si el valor no es un entero dentro del rango permitido.
    """
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el puerto debe ser un entero") from exc
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("el puerto debe estar entre 1 y 65535")
    return port


def _timeout(value: str) -> float:
    """Convierte segundos a float y rechaza valores no positivos, infinitos o NaN.

    Args:
        value (str): Tiempo de espera en segundos.

    Returns:
        float: Tiempo finito y mayor que cero.

    Raises:
        argparse.ArgumentTypeError: Si no representa un número finito y positivo.
    """
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("el timeout debe ser un número") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("el timeout debe ser finito y mayor que cero")
    return timeout


def _nonempty(value: str) -> str:
    """Quita espacios de los extremos y rechaza argumentos vacíos.

    Args:
        value (str): Texto que se desea validar.

    Returns:
        str: Texto sin espacios exteriores.

    Raises:
        argparse.ArgumentTypeError: Si el texto queda vacío después de quitar espacios.
    """
    value = value.strip()
    if not value:
        raise argparse.ArgumentTypeError("el valor no puede estar vacío")
    return value


def _db_path(value: str) -> Path:
    """Valida una ruta no vacía y expande ~ sin crear archivos ni directorios.

    Args:
        value (str): Ruta indicada por consola o por el entorno.

    Returns:
        Path: Ruta con el directorio personal expandido.

    Raises:
        argparse.ArgumentTypeError: Si la ruta está vacía.
        RuntimeError: Si no se puede resolver el directorio personal al expandir ~.
    """
    return Path(_nonempty(value)).expanduser()


def _positive_int(value: str) -> int:
    """Valida un entero positivo para límites como la cantidad de conexiones.

    Args:
        value (str): Valor recibido para un límite numérico.

    Returns:
        int: Entero mayor que cero.

    Raises:
        argparse.ArgumentTypeError: Si no representa un entero positivo.
    """
    try:
        number = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("se requiere un entero positivo") from exc
    if number <= 0:
        raise argparse.ArgumentTypeError("se requiere un entero positivo")
    return number


def _uuid(value: str) -> str:
    """Valida el identificador recibido por consola y devuelve su forma UUID canónica.

    Args:
        value (str): Identificador escrito en la consola.

    Returns:
        str: UUID en su representación canónica.

    Raises:
        argparse.ArgumentTypeError: Si el identificador no es un UUID válido.
    """
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("se requiere un UUID válido") from exc


def build_parser() -> argparse.ArgumentParser:
    """Construye la CLI de servidor y cliente con argparse.

    Define comandos, opciones y conversiones; los argumentos explícitos tienen
    prioridad sobre el entorno y los valores predeterminados. No inicia servicios.

    Returns:
        argparse.ArgumentParser: Parser con los comandos de servidor y cliente configurados.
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

    Args:
        argv (list[str] | None): Argumentos a procesar; None utiliza los del proceso.

    Returns:
        int: Código de salida de la operación: 0, 1 o 130.

    Raises:
        SystemExit: Si se solicita ayuda o argparse detecta argumentos inválidos; en este último caso usa código 2.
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
            
            recursos = iniciar_persistencia(config.db_path)
            
            try:
                asyncio.run(run_server(config, *recursos))
            finally:
                cierre_correcto = cerrar_persistencia(*recursos)
            if not cierre_correcto:
                raise RuntimeError(
                    "El proceso de persistencia terminó con error"
                )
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
    except (Empty, RuntimeError) as exc:
        detalle = str(exc) or "No llegó la confirmación de inicio"
        print("Error de persistencia: " + detalle, file=sys.stderr)
        return 1
