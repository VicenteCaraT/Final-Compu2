"""Framing por LF con límite en bytes y cierre acotado de conexiones."""

import asyncio

from pedidos.protocol.messages import MAX_FRAME_BYTES, ProtocolError, encode_message


async def read_frame(reader, max_bytes=MAX_FRAME_BYTES):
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
    writer.write(encode_message(message, max_bytes))
    await asyncio.wait_for(writer.drain(), timeout)


async def close_writer(writer, timeout=1.0):
    writer.close()
    try:
        await asyncio.wait_for(writer.wait_closed(), timeout)
    except (OSError, TimeoutError):
        writer.transport.abort()
    except asyncio.CancelledError:
        writer.transport.abort()
        raise
