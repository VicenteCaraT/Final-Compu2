"""Framing por LF con límite en bytes y cierre acotado de conexiones."""

import asyncio

from pedidos.protocol.messages import MAX_FRAME_BYTES, ProtocolError, encode_message


async def read_frame(reader, max_bytes=MAX_FRAME_BYTES):
    """Lee hasta LF y comprueba el tamaño total de la trama en bytes.

    Devuelve None en EOF sin datos pendientes. Un EOF incompleto o un exceso
    de tamaño produce ProtocolError e indica cerrar la conexión. El llamador
    se encarga de aplicar el timeout de lectura.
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
    """
    writer.write(encode_message(message, max_bytes))
    await asyncio.wait_for(writer.drain(), timeout)


async def close_writer(writer, timeout=1.0):
    """Cierra un writer con espera acotada y aborta el transporte si hace falta.

    Ante error o timeout evita mantener la conexión pendiente; si recibe una
    cancelación también aborta y vuelve a propagar CancelledError.
    """
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout)
    except (OSError, TimeoutError):
        writer.transport.abort()
    except asyncio.CancelledError:
        writer.transport.abort()
        raise
