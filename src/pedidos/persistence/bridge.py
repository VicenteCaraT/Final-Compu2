import asyncio
import math
from queue import Empty, Full
from uuid import uuid4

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
        
async def enviar_solicitud(
    proceso, solicitudes, pendientes, operacion, payload, timeout=2.0
):
    """Envía una operación IPC y espera su respuesta correlacionada.

    Args:
        proceso (multiprocessing.Process): Hijo de persistencia iniciado.
        solicitudes (multiprocessing.queues.Queue): Cola de entrada del hijo.
        pendientes (dict[str, asyncio.Future]): Esperas por operation_id.
        operacion (str): Operación que debe ejecutar la persistencia.
        payload (dict): Datos necesarios para esa operación.
        timeout (float): Tiempo máximo total de envío y respuesta.

    Returns:
        dict: Respuesta completa del hijo, satisfactoria o de error.

    Raises:
        ValueError: Si el timeout no es finito y positivo.
        ConnectionError: Si el hijo no está disponible o falla el IPC.
        queue.Full: Si se alcanza la capacidad de solicitudes pendientes.
        TimeoutError: Si vence la espera total.
        asyncio.CancelledError: Si el llamador cancela la operación.
    """
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("El timeout debe ser finito y positivo")
    
    try:
        activo = proceso.is_alive()
    except ValueError:
        activo = False
    
    if not activo:
        raise ConnectionError("La persistencia no está disponible")
    
    if len(pendientes) >= 100:
        raise Full("Limite de operaciones pendientes alcanzado")

    operation_id = str(uuid4())
    futuro = asyncio.get_running_loop().create_future()
    pendientes[operation_id] = futuro
    
    solicitud = {
        "operation_id": operation_id,
        "operation": operacion,
        "payload": payload
    }
    
    try:
        async with asyncio.timeout(timeout):
            try:
                await asyncio.to_thread(
                    solicitudes.put,
                    solicitud,
                    block=True,
                    timeout=min(timeout, 1.0)
                )
            except (EOFError, OSError, ValueError) as error:
                raise ConnectionError(
                    "No se pudo wnviar la operacion a persistencia"
                ) from error
            
            return await futuro
    
    finally:
        pendientes.pop(operation_id, None)
        
        if not futuro.done():
            futuro.cancel()
        elif not futuro.cancelled():
            futuro.exception()