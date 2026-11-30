"""Una conexión TCP y una respuesta correlacionada por ejecución de CLI."""

import asyncio
from uuid import uuid4

from pedidos.protocol.messages import ProtocolError, decode_message, validate_request, validate_response
from pedidos.protocol.streams import close_writer, read_frame, write_message


def make_request(config, command, payload, *, idempotency_key=None):
    """Construye y valida una solicitud con UUID nuevo y el actor de la terminal.

    Incluye la clave de idempotencia recibida cuando corresponde. Devuelve el
    sobre listo para enviar; un contenido inválido produce ProtocolError.
    """
    request = {
        "version": 1,
        "request_id": str(uuid4()),
        "command": command,
        "actor": {"channel": "cli", "sender_id": config.sender_id},
        "payload": payload,
    }
    if idempotency_key is not None:
        request["idempotency_key"] = idempotency_key
    return validate_request(request)


async def send_request(config, request):
    """Envía una solicitud TCP y devuelve una respuesta validada y correlacionada.

    Acota conexión, escritura y lectura con el timeout del cliente. Cierra el
    writer incluso si falla la red, vence la espera o se cancela la corrutina;
    la limpieza puede sumar hasta un segundo al presupuesto de la solicitud.
    """
    validate_request(request)
    writer = None
    try:
        async with asyncio.timeout(config.timeout):
            reader, writer = await asyncio.open_connection(config.host, config.port)
            await write_message(writer, request, timeout=config.timeout)
            frame = await read_frame(reader)
            if frame is None:
                raise ProtocolError("INVALID_RESPONSE", "El servidor cerró sin responder")
            return validate_response(decode_message(frame), request["request_id"])
    finally:
        if writer is not None:
            await close_writer(writer)
