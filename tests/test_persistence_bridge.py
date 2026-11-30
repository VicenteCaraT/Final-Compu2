"""Distribución de respuestas IPC hacia futures del event loop."""

import asyncio
from pathlib import Path
from queue import Empty, Queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from pedidos.persistence.bridge import recibir_respuestas
from pedidos.persistence.controller import iniciar_persistencia, cerrar_persistencia


class PersistenceBridgeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepara una cola y un mapa de esperas aislados para cada caso.

        Returns:
            None: Quedan disponibles los recursos del lector de prueba.
        """
        self.respuestas = Queue(maxsize=10)
        self.proceso = SimpleNamespace(is_alive=lambda: True)
        self.pendientes = {}
        self.futuros = []
        self.lector = None

    async def asyncTearDown(self):
        """Cancela el lector y consume errores de futures para evitar fugas.

        Returns:
            None: Finaliza la limpieza de las esperas de esta prueba.
        """
        if self.lector is not None:
            if not self.lector.done():
                self.lector.cancel()
            await asyncio.gather(self.lector, return_exceptions=True)
        for futuro in self.futuros:
            if futuro.done() and not futuro.cancelled():
                futuro.exception()
            elif not futuro.done():
                futuro.cancel()

    def esperar(self, operation_id):
        """Registra una espera antes de enviar su respuesta simulada.

        Args:
            operation_id (str): Identificador de la operación esperada.

        Returns:
            asyncio.Future: Espera asociada a la operación.
        """
        futuro = asyncio.get_running_loop().create_future()
        self.pendientes[operation_id] = futuro
        self.futuros.append(futuro)
        return futuro

    def iniciar_lector(self):
        """Ejecuta el distribuidor como tarea del event loop de prueba.

        Returns:
            asyncio.Task: Tarea que consume la cola de respuestas.
        """
        self.lector = asyncio.create_task(
            recibir_respuestas(self.proceso, self.respuestas, self.pendientes)
        )
        return self.lector

    async def test_respuestas_fuera_de_orden_se_entregan_al_futuro_correcto(self):
        """Comprueba correlación independiente del orden de llegada.

        Returns:
            None: Verifica respuestas y eliminación de las esperas resueltas.

        Raises:
            AssertionError: Si una respuesta despierta a otra operación.
        """
        primero = self.esperar("op-1")
        segundo = self.esperar("op-2")
        self.respuestas.put_nowait({"operation_id": "op-2", "data": "segundo"})
        self.respuestas.put_nowait({"operation_id": "op-1", "data": "primero"})
        self.iniciar_lector()
        resultados = await asyncio.wait_for(asyncio.gather(primero, segundo), 1)
        self.assertEqual([r["data"] for r in resultados], ["primero", "segundo"])
        self.assertEqual(self.pendientes, {})
        self.assertFalse(self.lector.done())

    async def test_respuestas_tardias_y_futuros_finalizados_no_rompen_el_lector(self):
        """Comprueba que respuestas descartables no impidan otra entrega válida.

        Returns:
            None: Verifica cancelación, resultado previo y atención posterior.

        Raises:
            AssertionError: Si una respuesta tardía cambia una espera finalizada.
        """
        cancelado = self.esperar("cancelada")
        cancelado.cancel()
        terminado = self.esperar("terminada")
        terminado.set_result("resultado previo")
        valido = self.esperar("valida")
        for operation_id in ("desconocida", "cancelada", "terminada", "valida"):
            self.respuestas.put_nowait({"operation_id": operation_id})
        self.iniciar_lector()
        self.assertEqual((await asyncio.wait_for(valido, 1))["operation_id"], "valida")
        self.assertTrue(cancelado.cancelled())
        self.assertEqual(terminado.result(), "resultado previo")
        self.assertFalse(self.lector.done())
        self.assertEqual(self.pendientes, {})

    async def test_cancelar_lector_falla_todas_las_esperas_pendientes(self):
        """Verifica que cancelar el lector no deje solicitudes esperando sin límite.

        Returns:
            None: Comprueba errores de conexión y vaciado del registro.

        Raises:
            AssertionError: Si alguna espera no recibe el fallo de cierre.
        """
        futuros = [self.esperar("op-1"), self.esperar("op-2")]
        self.iniciar_lector()
        await asyncio.sleep(0)
        self.lector.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await self.lector
        for futuro in futuros:
            with self.assertRaises(ConnectionError):
                await futuro
        self.assertEqual(self.pendientes, {})

    async def test_hijo_finalizado_se_detecta_al_vencer_la_lectura(self):
        """Comprueba detección de caída del hijo con la cola vacía.

        Returns:
            None: Verifica el fallo del lector y de las solicitudes pendientes.

        Raises:
            AssertionError: Si la pérdida del hijo no se propaga.
        """
        self.proceso = SimpleNamespace(is_alive=lambda: False)
        futuro = self.esperar("pendiente")
        self.iniciar_lector()
        with self.assertRaises(ConnectionError):
            await asyncio.wait_for(self.lector, 1)
        with self.assertRaises(ConnectionError):
            await futuro
        self.assertEqual(self.pendientes, {})

    async def test_errores_de_cola_se_convierten_en_error_de_conexion(self):
        """Comprueba propagación controlada de EOF y errores del recurso IPC.

        Returns:
            None: Verifica el error encadenado y el cierre de cada espera.

        Raises:
            AssertionError: Si se pierde el error o queda una espera pendiente.
        """
        for error in (EOFError(), OSError(), ValueError()):
            with self.subTest(error=type(error).__name__):
                self.respuestas = Mock()
                self.respuestas.get.side_effect = error
                futuro = self.esperar("pendiente")
                self.iniciar_lector()
                with self.assertRaises(ConnectionError) as recibido:
                    await asyncio.wait_for(self.lector, 1)
                self.assertIs(recibido.exception.__cause__, error)
                with self.assertRaises(ConnectionError):
                    await futuro
                self.assertEqual(self.pendientes, {})

    async def test_esperar_la_cola_no_bloquea_el_event_loop(self):
        """Verifica que el loop pueda liberar una lectura bloqueada en otro hilo.

        Returns:
            None: Comprueba que la lectura comenzó sin retener el event loop.

        Raises:
            AssertionError: Si el hilo agota su espera antes de recibir la señal.
        """
        loop = asyncio.get_running_loop()
        inicio = asyncio.Event()
        liberar = threading.Event()
        vencido = threading.Event()

        def leer(*args):
            """Simula una lectura que necesita cooperación del event loop.

            Args:
                *args (tuple): Opciones de lectura, sin uso en este doble.

            Raises:
                queue.Empty: Siempre, después de liberar o agotar la espera.
            """
            loop.call_soon_threadsafe(inicio.set)
            if not liberar.wait(timeout=1):
                vencido.set()
            raise Empty

        self.respuestas = SimpleNamespace(get=leer)
        self.iniciar_lector()
        try:
            await asyncio.wait_for(inicio.wait(), 0.5)
            self.assertFalse(vencido.is_set())
        finally:
            liberar.set()
            self.lector.cancel()
            await asyncio.gather(self.lector, return_exceptions=True)

    async def test_integracion_con_spawn_catalogo_y_caida_real_del_hijo(self):
        """Comprueba el lector con colas reales y la pérdida de un hijo real.

        Returns:
            None: Verifica catálogo correlacionado y fallo posterior de pendientes.

        Raises:
            AssertionError: Si falla la integración o no se detecta la caída.
        """
        with tempfile.TemporaryDirectory(prefix="bridge-test-") as carpeta:
            recursos = await asyncio.to_thread(
                iniciar_persistencia, Path(carpeta) / "pedidos.sqlite3"
            )
            self.proceso, solicitudes, self.respuestas = recursos
            try:
                futuro = self.esperar("catalogo")
                self.iniciar_lector()
                await asyncio.to_thread(
                    solicitudes.put,
                    {"operation_id": "catalogo", "operation": "catalogo.listar", "payload": {}},
                    True, 1,
                )
                resultado = await asyncio.wait_for(futuro, 2)
                self.assertTrue(resultado["ok"])
                self.assertEqual(len(resultado["data"]["productos"]), 20)
                pendiente = self.esperar("interrumpida")
                self.proceso.terminate()
                await asyncio.to_thread(self.proceso.join, 2)
                with self.assertRaises(ConnectionError):
                    await asyncio.wait_for(self.lector, 2)
                with self.assertRaises(ConnectionError):
                    await pendiente
                self.assertEqual(self.pendientes, {})
            finally:
                if self.lector is not None:
                    self.lector.cancel()
                    await asyncio.gather(self.lector, return_exceptions=True)
                await asyncio.to_thread(cerrar_persistencia, *recursos)


if __name__ == "__main__":
    unittest.main()
