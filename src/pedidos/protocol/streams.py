"""Framing por LF con límite en bytes y cierre acotado de conexiones."""

import asyncio

from pedidos.protocol.messages import MAX_FRAME_BYTES, ProtocolError, encode_message


async def read_frame(reader, max_bytes=MAX_FRAME_BYTES):
    """Lee hasta LF y comprueba el tamaño total de la trama en bytes.

    Devuelve None en EOF sin datos pendientes. Un EOF incompleto o un exceso
    de tamaño produce ProtocolError e indica cerrar la conexión. El llamador
    se encarga de aplicar el timeout de lectura.

    Args:
        reader (asyncio.StreamReader): Stream de entrada de la conexión.
        max_bytes (int): Máximo de bytes permitido, incluido el LF.

    Returns:
        bytes | None: Trama completa con LF, o None si el EOF no dejó datos pendientes.

    Raises:
        ProtocolError: Si la trama es excesiva o la conexión termina antes del LF.
        OSError: Si falla la lectura de la conexión.
    """
    try:
        frame = await reader.readuntil(b"\n")
    except asyncio.LimitOverrunError as exc:
        raise ProtocolError("MESSAGE_TOO_LARGE", "La trama supera el límite de bytes", close=True) from exc
    except asyncio.IncompleteReadError as exc:
        if not exc.partial:
            return None
        raise ProtocolError("INVALID_JSON", "Trama incompleta al cerrar la conexión", close=True) from exc
    if len(frame) > max_bytes:
        raise ProtocolError("MESSAGE_TOO_LARGE", "La trama supera el límite de bytes", close=True)
    return frame


async def write_message(writer, message, *, max_bytes=MAX_FRAME_BYTES, timeout=5.0):
    """Codifica y escribe una trama, esperando drain con timeout.

    El límite de bytes protege el tamaño del mensaje y drain controla la
    espera por el buffer de salida. No cierra el writer al terminar.

    Args:
        writer (asyncio.StreamWriter): Stream de salida de la conexión.
        message (object): Mensaje que se serializará como JSON.
        max_bytes (int): Tamaño máximo de la trama codificada.
        timeout (float): Segundos permitidos para esperar drain.

    Returns:
        None: La trama queda escrita y se completa el control de flujo local.

    Raises:
        ProtocolError: Si la trama supera el tamaño permitido.
        OSError: Si falla la escritura de la conexión.
        TimeoutError: Si drain no termina dentro del plazo.
    """
    writer.write(encode_message(message, max_bytes))
    await asyncio.wait_for(writer.drain(), timeout)


async def close_writer(writer, timeout=1.0):
    """Cierra un writer con espera acotada y aborta el transporte si hace falta.

    Ante error o timeout evita mantener la conexión pendiente; si recibe una
    cancelación también aborta y vuelve a propagar CancelledError.

    Args:
        writer (asyncio.StreamWriter): Stream cuya conexión se desea cerrar.
        timeout (float): Espera máxima del cierre antes de abortar el transporte.

    Returns:
        None: La conexión queda cerrada o su transporte abortado.

    Raises:
        asyncio.CancelledError: Si la corrutina es cancelada; primero se aborta el transporte.
    """
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout)
    except (OSError, TimeoutError):
        writer.transport.abort()
    except asyncio.CancelledError:
        writer.transport.abort()
        raise
