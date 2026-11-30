import asyncio
from queue import Empty

async def recibir_respuestas(proceso, respuestas, pendientes):
    """Distribuye las respuestas IPC entre las solicitudes pendientes.

    Args:
        proceso (multiprocessing.Process): Hijo de persistencia iniciado.
        respuestas (multiprocessing.queues.Queue): Cola de respuestas del hijo.
        pendientes (dict[str, asyncio.Future]): Esperas por operation_id.

    Returns:
        None: Se ejecuta hasta cancelación o pérdida de la persistencia.

    Raises:
        ConnectionError: Si el hijo termina o falla la comunicación IPC.
        asyncio.CancelledError: Si se cancela el lector.
    """
    try:
        while True:
            try:
                mensaje = await asyncio.to_thread(
                    respuestas.get, True, 0.2
                )
            except Empty:
                if not proceso.is_alive():
                    raise ConnectionError(
                        "El proceso de persistencia terminó"
                    )
                continue
            except (EOFError, OSError, ValueError) as error:
                raise ConnectionError(
                    "Se perdió la comunicación con persistencia"
                ) from error
            
            futuro = pendientes.pop(mensaje["operation_id"], None)
            
            if futuro is not None and not futuro.done():
                futuro.set_result(mensaje)
    finally:
        for futuro in list(pendientes.values()):
            if not futuro.done():
                futuro.set_exception(
                    ConnectionError("El lector de persistencia terminó")
                )
        pendientes.clear()