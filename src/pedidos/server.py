"""Servidor TCP asíncrono conectado a persistencia SQLite mediante IPC."""

import asyncio
import logging
import signal

from queue import Full
from functools import partial
from pedidos.persistence.bridge import enviar_solicitud, recibir_respuestas
from pedidos.config import ServerConfig
from pedidos.protocol.messages import ProtocolError, decode_message, response, validate_request
from pedidos.protocol.streams import close_writer, read_frame, write_message

logger = logging.getLogger(__name__)


async def dispatch_request(
    request, proceso=None, solicitudes=None, pendientes=None
):
    """Traduce solicitudes TCP a operaciones de persistencia IPC.

    Args:
        request (dict): Solicitud validada por el protocolo.
        proceso (multiprocessing.Process | None): Hijo de persistencia.
        solicitudes (multiprocessing.queues.Queue | None): Cola de entrada.
        pendientes (dict[str, asyncio.Future] | None): Esperas del puente IPC.

    Returns:
        dict: Datos de salud, creación o consulta del pedido.

    Raises:
        ProtocolError: Si falta persistencia o falla la operación solicitada.
        asyncio.CancelledError: Si se cancela la atención del cliente.
    """
    comando = request["command"]
    request_id = request["request_id"]

    if proceso is None or solicitudes is None or pendientes is None:
        if comando == "sistema.salud":
            return {
                "status": "ok",
                "transport": "tcp",
                "persistence": "pendiente",
            }

        raise ProtocolError(
            "DEPENDENCY_UNAVAILABLE",
            "La persistencia no está conectada",
            request_id=request_id,
        )

    if comando == "sistema.salud":
        operacion = "catalogo.listar"
        payload = {}

    elif comando == "pedido.crear":
        operacion = comando
        payload = {
            "canal": request["actor"]["channel"],
            "remitente_id": request["actor"]["sender_id"],
            "texto": request["payload"]["text"],
            "clave_idempotencia": request["idempotency_key"],
        }

    elif comando == "pedido.consultar":
        operacion = comando
        payload = {
            "pedido_id": request["payload"]["order_id"],
            "canal": request["actor"]["channel"],
            "remitente_id": request["actor"]["sender_id"],
        }

    else:
        raise ProtocolError(
            "UNKNOWN_COMMAND",
            "Comando no disponible",
            request_id=request_id,
        )

    try:
        resultado = await enviar_solicitud(
            proceso, solicitudes, pendientes, operacion, payload
        )
    except Full as error:
        raise ProtocolError(
            "BUSY",
            "La persistencia está ocupada",
            request_id=request_id,
            retryable=True,
        ) from error
    except TimeoutError as error:
        raise ProtocolError(
            "OPERATION_TIMEOUT",
            "Se agotó la espera de persistencia",
            request_id=request_id,
            retryable=True,
        ) from error
    except ConnectionError as error:
        raise ProtocolError(
            "DEPENDENCY_UNAVAILABLE",
            "La persistencia no está disponible",
            request_id=request_id,
            retryable=True,
        ) from error

    if not resultado["ok"]:
        error = resultado["error"]
        raise ProtocolError(
            error["code"],
            error["message"],
            request_id=request_id,
            retryable=error["retryable"],
        )

    if comando == "sistema.salud":
        return {
            "status": "ok",
            "transport": "tcp",
            "persistence": "ready",
        }

    return resultado["data"]


class TCPServer:
    def __init__(self, config: ServerConfig, handler=dispatch_request):
        """Guarda configuración y handler y prepara registros de tareas y conexiones.

        No abre sockets. El handler asíncrono puede sustituirse en tests;
        run_server lo conecta con las operaciones de persistencia.

        Args:
            config (ServerConfig): Dirección, puerto y límites del servidor.
            handler (Callable): Función asíncrona que recibe una solicitud y devuelve sus datos.

        Returns:
            None: Inicializa los registros internos sin abrir sockets.
        """
        self.config = config
        self.handler = handler
        self._server = None
        self._tasks = set()
        self._writers = set()

    @property
    def address(self):
        """Devuelve la dirección efectiva del primer socket después de start.

        Returns:
            tuple: Dirección del primer socket del servidor iniciado.
        """
        return self._server.sockets[0].getsockname()

    @property
    def active_connections(self):
        """Devuelve cuántos clientes están admitidos y aún no liberaron su writer.

        Returns:
            int: Cantidad actual de conexiones admitidas.
        """
        return len(self._writers)

    async def start(self):
        """Abre el listener con asyncio.start_server y devuelve esta instancia.

        Configura el límite de lectura por conexión. Si no puede enlazar la
        dirección o el puerto, propaga el error al llamador.

        Returns:
            TCPServer: Esta instancia, con su listener activo.

        Raises:
            OSError: Si no puede abrir o enlazar el socket de escucha.
        """
        self._server = await asyncio.start_server(
            self._connected, self.config.host, self.config.port,
            limit=self.config.max_frame_bytes,
        )
        return self

    def _connected(self, reader, writer):
        """Crea y registra una tarea por conexión y la retira cuando termina.

        Args:
            reader (asyncio.StreamReader): Stream de entrada del cliente.
            writer (asyncio.StreamWriter): Stream de salida del cliente.

        Returns:
            None: Registra la tarea de atención del cliente.
        """
        task = asyncio.create_task(self._handle(reader, writer))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _handle(self, reader, writer):
        """Atiende mensajes secuenciales de un cliente sin bloquear a los demás.

        Aplica el límite de conexiones, valida tramas y solicitudes y espera al
        handler con timeout. Responde errores controlados y libera el writer y
        su registro al desconectar, cancelar o finalizar la atención.

        Args:
            reader (asyncio.StreamReader): Stream de entrada del cliente.
            writer (asyncio.StreamWriter): Stream de salida del cliente.

        Returns:
            None: Al finalizar libera el writer y su registro.

        Raises:
            asyncio.CancelledError: Si se cancela la tarea; se ejecuta la limpieza de la conexión.
        """
        admitted = False
        try:
            if len(self._writers) >= self.config.max_connections:
                await write_message(writer, response(None, error=ProtocolError("BUSY", "Límite de conexiones alcanzado", retryable=True)))
                return
            self._writers.add(writer)
            admitted = True
            while True:
                request_id = None
                close = False
                try:
                    frame = await asyncio.wait_for(read_frame(reader, self.config.max_frame_bytes), self.config.idle_timeout)
                    if frame is None:
                        break
                    request = validate_request(decode_message(frame))
                    request_id = request["request_id"]
                    data = await asyncio.wait_for(self.handler(request), self.config.request_timeout)
                    message = response(request_id, data=data)
                except ProtocolError as exc:
                    message = response(exc.request_id or request_id, error=exc)
                    close = exc.close
                except TimeoutError:
                    message = response(request_id, error=ProtocolError("OPERATION_TIMEOUT", "Tiempo de espera agotado", retryable=True))
                    close = True
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Error interno atendiendo una solicitud")
                    message = response(request_id, error=ProtocolError("INTERNAL_ERROR", "Error interno del servidor"))
                    close = True
                await write_message(writer, message, max_bytes=self.config.max_frame_bytes)
                if close:
                    break
        except (OSError, TimeoutError, ProtocolError):
            # Conexión cortada, salida excesiva o cliente que no lee: liberar recursos.
            logger.debug("Conexión finalizada por error de transporte", exc_info=True)
        finally:
            try:
                await close_writer(writer)
            finally:
                if admitted:
                    self._writers.discard(writer)

    async def close(self):
        """Detiene nuevas conexiones, cancela clientes y espera sus cierres.

        Espera las tareas antes del cierre final del listener para no dejarlo
        aguardando conexiones que aún siguen abiertas. No gestiona otros servicios.

        Returns:
            None: Listener detenido y tareas de clientes finalizadas.
        """
        if self._server is not None:
            self._server.close()
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
            self._tasks.difference_update(tasks)
        if self._server is not None:
            await self._server.wait_closed()


async def run_server(config, proceso, solicitudes, respuestas):
    """Ejecuta el servidor TCP conectado al proceso de persistencia.

    Args:
        config (ServerConfig): Configuración del servidor.
        proceso (multiprocessing.Process): Hijo de persistencia iniciado.
        solicitudes (multiprocessing.queues.Queue): Cola de operaciones.
        respuestas (multiprocessing.queues.Queue): Cola de resultados.

    Returns:
        None: Finaliza al recibir una señal de cierre.

    Raises:
        OSError: Si falla el inicio del servidor.
        ConnectionError: Si se pierde el proceso de persistencia.
        RuntimeError: Si el lector termina inesperadamente.
        asyncio.CancelledError: Si se cancela la ejecución.
    """
    pendientes = {}
    handler = partial(
        dispatch_request,
        proceso=proceso,
        solicitudes=solicitudes,
        pendientes=pendientes,
    )
    server = TCPServer(config, handler)
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed = []
    tareas = []
    
    try:
        lector = asyncio.create_task(
            recibir_respuestas(proceso, respuestas, pendientes)
        )
        espera_cierre = asyncio.create_task(stopped.wait())
        tareas.extend([lector, espera_cierre])
        
        await server.start()

        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stopped.set)
                installed.append(sig)
            except NotImplementedError:
                pass
        
        logger.warning(
            "Servidor TCP escuchando en %s:%s", *server.address[:2]
        )
        
        terminados, _ = await asyncio.wait(
            tareas,
            return_when=asyncio.FIRST_COMPLETED,
        )
        
        if lector in terminados:
            await lector
            raise RuntimeError("El lector de persistencia terminó")
        
    finally:
        try:
            await server.close()
        finally:
            for tarea in tareas:
                tarea.cancel()
            await asyncio.gather(*tareas, return_exceptions=True)
            
            for sig in installed:
                loop.remove_signal_handler(sig)