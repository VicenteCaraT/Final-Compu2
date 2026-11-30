"""Servidor de transporte; la persistencia se integra en las issues #7 y #8."""

import asyncio
import logging
import signal

from pedidos.config import ServerConfig
from pedidos.protocol.messages import ProtocolError, decode_message, response, validate_request
from pedidos.protocol.streams import close_writer, read_frame, write_message

logger = logging.getLogger(__name__)


async def dispatch_request(request):
    """Responde la salud del transporte y declara la persistencia pendiente.

    Crear y consultar todavía producen DEPENDENCY_UNAVAILABLE; esta función
    no simula pedidos guardados mientras se desarrolla la integración IPC.

    Args:
        request (dict): Solicitud ya validada por el transporte.

    Returns:
        dict: Estado de salud del transporte con persistencia pendiente.

    Raises:
        ProtocolError: Si se solicita una operación de pedidos aún no integrada.
    """
    if request["command"] == "sistema.salud":
        return {"status": "ok", "transport": "tcp", "persistence": "pendiente"}
    raise ProtocolError(
        "DEPENDENCY_UNAVAILABLE",
        "La persistencia todavía no está integrada (issues #7 y #8); no se guardó ni consultó un pedido",
        request_id=request["request_id"],
    )


class TCPServer:
    def __init__(self, config: ServerConfig, handler=dispatch_request):
        """Guarda configuración y handler y prepara registros de tareas y conexiones.

        No abre sockets. El handler asíncrono puede sustituirse en tests o al
        integrar las operaciones de persistencia.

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


async def run_server(config):
    """Arranca el servidor y lo mantiene activo hasta una señal de cierre.

    Registra SIGINT y SIGTERM cuando el event loop lo permite. Al salir,
    cierra conexiones y retira los manejadores de señales instalados.

    Args:
        config (ServerConfig): Configuración con la que se abrirá el servidor TCP.

    Returns:
        None: Termina después de cerrar el servidor y retirar los manejadores instalados.

    Raises:
        OSError: Si no se puede iniciar el listener.
        asyncio.CancelledError: Si se cancela la ejecución; igualmente se cierra el servidor.
    """
    server = await TCPServer(config).start()
    stopped = asyncio.Event()
    loop = asyncio.get_running_loop()
    installed = []
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stopped.set)
                installed.append(sig)
            except NotImplementedError:
                # asyncio.run sigue manejando Ctrl+C en plataformas sin este soporte.
                pass
        logger.warning("Servidor TCP escuchando en %s:%s", *server.address[:2])
        await stopped.wait()
    finally:
        await server.close()
        for sig in installed:
            loop.remove_signal_handler(sig)
