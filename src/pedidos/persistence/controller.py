import multiprocessing
from pedidos.persistence.process import ejecutar_persistencia

def iniciar_persistencia(ruta, capacidad=100):
    """Inicia el proceso de persistencia y espera su confirmación.

    Args:
        ruta (str | Path): Ubicación del archivo SQLite.
        capacidad (int): Cantidad máxima de elementos por cola.

    Returns:
        tuple: Proceso iniciado, cola de solicitudes y cola de respuestas.

    Raises:
        ValueError: Si la capacidad no es un entero positivo.
        queue.Empty: Si no llega la confirmación en cinco segundos.
        RuntimeError: Si la respuesta de inicio es inválida.
        OSError: Si falla la creación de recursos o del proceso.
    """
    if type(capacidad) is not int or capacidad <= 0:
        raise ValueError("La capacidad debe ser un entero positivo")
    
    contexto = multiprocessing.get_context("spawn")
    solicitudes = contexto.Queue(maxsize=capacidad)
    respuestas = contexto.Queue(maxsize=capacidad)
    
    proceso = contexto.Process(
        target=ejecutar_persistencia,
        args=(str(ruta), solicitudes, respuestas),
        name="persistencia-sqlite",
    )
    
    try:
        proceso.start()
        inicio = respuestas.get(timeout=5.0)
        
        if inicio != {
            "operation_id": None,
            "ok": True,
            "data": {"status": "ready"},
            "error": None
        }:
            raise RuntimeError("respuesta de inicio inválida")
        
        return proceso, solicitudes, respuestas
    except BaseException:
        if proceso.pid is not None:
            if proceso.is_alive():
                proceso.terminate()
            proceso.join(timeout=2.0)

            if proceso.is_alive():
                proceso.kill()
                proceso.join(timeout=2.0)
        
        for cola in (solicitudes, respuestas):
            cola.cancel_join_thread()
            cola.close()
        
        if not proceso.is_alive():
            proceso.close()
            
        raise