"""Ciclo de vida del servidor conectado al lector de persistencia."""

import asyncio
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock, patch

from pedidos.config import ServerConfig
from pedidos.server import dispatch_request, run_server


class ServerLifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_cierre_por_senal_fallo_del_lector_y_error_de_inicio(self):
        """Comprueba la liberación de tareas y señales en tres rutas de salida.

        Returns:
            None: Verifica cierre TCP, cancelación del lector y propagación de errores.
        """
        for escenario in ("senal", "lector", "inicio"):
            with self.subTest(escenario=escenario):
                loop = asyncio.get_running_loop()
                servidor = Mock()
                servidor.address = ("127.0.0.1", 9999)
                servidor.start = AsyncMock()
                servidor.close = AsyncMock()
                if escenario == "inicio":
                    servidor.start.side_effect = OSError("puerto ocupado")
                lectores = []
                finalizados = []

                async def leer(*args):
                    """Espera cancelación o simula una pérdida del hijo.

                    Args:
                        *args (tuple): Recursos del lector reemplazado.

                    Returns:
                        None: La tarea termina mediante cancelación o error.

                    Raises:
                        ConnectionError: En el escenario de fallo del lector.
                        asyncio.CancelledError: Al cerrar normalmente.
                    """
                    lectores.append(asyncio.current_task())
                    try:
                        if escenario == "lector":
                            raise ConnectionError("hijo desconectado")
                        await asyncio.Future()
                    finally:
                        finalizados.append(True)

                def instalar(sig, callback):
                    """Programa la señal simulada sin modificar señales del proceso.

                    Args:
                        sig (signal.Signals): Señal solicitada por el servidor.
                        callback (Callable): Acción de cierre registrada.

                    Returns:
                        None: La acción queda programada si se simula cierre normal.
                    """
                    if escenario == "senal":
                        loop.call_soon(callback)

                proceso, solicitudes, respuestas = object(), object(), object()
                with patch("pedidos.server.TCPServer", return_value=servidor) as constructor, \
                        patch("pedidos.server.recibir_respuestas", side_effect=leer), \
                        patch.object(loop, "add_signal_handler", side_effect=instalar) as agregar, \
                        patch.object(loop, "remove_signal_handler") as quitar, \
                        patch("pedidos.server.logger"):
                    config = ServerConfig("127.0.0.1", 9999, Path("unused.sqlite3"))
                    ejecucion = run_server(config, proceso, solicitudes, respuestas)
                    if escenario == "senal":
                        await asyncio.wait_for(ejecucion, 1)
                    else:
                        error = ConnectionError if escenario == "lector" else OSError
                        with self.assertRaises(error):
                            await asyncio.wait_for(ejecucion, 1)
                    servidor.close.assert_awaited_once()
                    self.assertEqual(agregar.call_count, quitar.call_count)
                    handler = constructor.call_args.args[1]
                    self.assertIs(handler.func, dispatch_request)
                    self.assertIs(handler.keywords["proceso"], proceso)
                    self.assertIs(handler.keywords["solicitudes"], solicitudes)
                    self.assertEqual(handler.keywords["pendientes"], {})
                    self.assertTrue(all(tarea.done() for tarea in lectores))
                    self.assertEqual(len(lectores), len(finalizados))
