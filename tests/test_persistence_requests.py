"""Envío concurrente, límites y limpieza de solicitudes IPC asíncronas."""

import asyncio
import math
from pathlib import Path
from queue import Full, Queue
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from uuid import UUID

from pedidos.persistence.bridge import enviar_solicitud, recibir_respuestas
from pedidos.persistence.controller import iniciar_persistencia, cerrar_persistencia


class PersistenceRequestTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Prepara las colas y el registro de operaciones de cada prueba.

        Returns:
            None: Recursos listos para simular envíos y respuestas.
        """
        self.proceso = SimpleNamespace(is_alive=lambda: True)
        self.solicitudes = Queue(maxsize=10)
        self.respuestas = Queue(maxsize=10)
        self.pendientes = {}
        self.lector = None
        self.envios = []

    async def asyncTearDown(self):
        """Cancela tareas y consume sus errores para evitar esperas huérfanas.

        Returns:
            None: Tareas finalizadas y registro de pendientes vacío.
        """
        futuros = list(self.pendientes.values())
        tareas = self.envios + ([self.lector] if self.lector is not None else [])
        for tarea in tareas:
            if not tarea.done():
                tarea.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
        for futuro in futuros:
            if futuro.done() and not futuro.cancelled():
                futuro.exception()
            elif not futuro.done():
                futuro.cancel()
        self.pendientes.clear()

    def iniciar_lector(self):
        """Inicia el distribuidor de respuestas sobre las colas del escenario.

        Returns:
            asyncio.Task: Tarea del lector IPC.
        """
        self.lector = asyncio.create_task(
            recibir_respuestas(self.proceso, self.respuestas, self.pendientes)
        )
        return self.lector

    def enviar(self, payload=None, timeout=1.0):
        """Programa una solicitud de catálogo y conserva su tarea para limpieza.

        Args:
            payload (dict | None): Datos de prueba; None utiliza un objeto vacío.
            timeout (float): Presupuesto total de la solicitud.

        Returns:
            asyncio.Task: Tarea de envío y espera de la respuesta.
        """
        tarea = asyncio.create_task(
            enviar_solicitud(self.proceso, self.solicitudes, self.pendientes,
                             "catalogo.listar", {} if payload is None else payload,
                             timeout=timeout)
        )
        self.envios.append(tarea)
        return tarea

    async def leer_solicitud(self):
        """Obtiene una operación encolada sin bloquear el event loop.

        Returns:
            dict: Solicitud emitida por enviar_solicitud.

        Raises:
            queue.Empty: Si no aparece una solicitud dentro de un segundo.
        """
        return await asyncio.to_thread(self.solicitudes.get, True, 1)

    async def test_concurrentes_tienen_uuid_unico_y_respuestas_correlacionadas(self):
        """Verifica tres envíos simultáneos con respuestas en orden inverso.

        Returns:
            None: Comprueba UUID canónicos, entrega correcta y limpieza.

        Raises:
            AssertionError: Si las operaciones se pisan o reciben otros datos.
        """
        self.iniciar_lector()
        tareas = [self.enviar({"numero": n}) for n in range(3)]
        solicitudes = [await self.leer_solicitud() for _ in tareas]
        ids = [solicitud["operation_id"] for solicitud in solicitudes]
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(all(str(UUID(valor)) == valor for valor in ids))
        self.assertEqual(len(self.pendientes), 3)
        for solicitud in reversed(solicitudes):
            self.respuestas.put_nowait({
                "operation_id": solicitud["operation_id"],
                "ok": True, "data": solicitud["payload"], "error": None,
            })
        resultados = await asyncio.wait_for(asyncio.gather(*tareas), 1)
        self.assertEqual([r["data"]["numero"] for r in resultados], [0, 1, 2])
        self.assertEqual(self.pendientes, {})

    async def test_timeout_limpia_la_espera_y_descarta_su_respuesta_tardia(self):
        """Comprueba que un timeout no rompa una operación posterior.

        Returns:
            None: Verifica TimeoutError, limpieza y nueva entrega válida.

        Raises:
            AssertionError: Si queda una espera vencida o falla el lector.
        """
        vencida = self.enviar(timeout=0.05)
        solicitud_vencida = await self.leer_solicitud()
        with self.assertRaises(TimeoutError):
            await vencida
        self.assertEqual(self.pendientes, {})
        self.iniciar_lector()
        self.respuestas.put_nowait({"operation_id": solicitud_vencida["operation_id"]})
        vigente = self.enviar()
        solicitud = await self.leer_solicitud()
        self.respuestas.put_nowait({"operation_id": solicitud["operation_id"], "ok": True})
        self.assertTrue((await asyncio.wait_for(vigente, 1))["ok"])
        self.assertFalse(self.lector.done())
        self.assertEqual(self.pendientes, {})

    async def test_cancelar_envio_cancela_su_futuro_y_limpia_el_registro(self):
        """Comprueba cancelación externa después de encolar la operación.

        Returns:
            None: Verifica propagación de CancelledError y retiro de la espera.

        Raises:
            AssertionError: Si el Future o el registro permanecen activos.
        """
        tarea = self.enviar()
        solicitud = await self.leer_solicitud()
        futuro = self.pendientes[solicitud["operation_id"]]
        tarea.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await tarea
        self.assertTrue(futuro.cancelled())
        self.assertEqual(self.pendientes, {})

    async def test_cola_llena_espera_con_limite_y_no_deja_futuros(self):
        """Comprueba presión real de una cola que no tiene consumidor.

        Returns:
            None: Verifica Full después de esperar, sin retener una operación.

        Raises:
            AssertionError: Si el envío no espera o pierde la limpieza.
        """
        self.solicitudes = Queue(maxsize=1)
        self.solicitudes.put_nowait("ocupada")
        inicio = time.monotonic()
        with self.assertRaises(Full):
            await enviar_solicitud(self.proceso, self.solicitudes, self.pendientes,
                                   "catalogo.listar", {}, timeout=2)
        self.assertGreaterEqual(time.monotonic() - inicio, 0.8)
        self.assertEqual(self.pendientes, {})
        self.assertEqual(self.solicitudes.get_nowait(), "ocupada")

    async def test_hijo_muerto_o_handle_cerrado_impiden_el_envio(self):
        """Rechaza persistencia no disponible antes de registrar operaciones.

        Returns:
            None: Comprueba errores de conexión sin solicitudes encoladas.

        Raises:
            AssertionError: Si se intenta enviar a un hijo no disponible.
        """
        for vivo in (Mock(return_value=False), Mock(side_effect=ValueError("cerrado"))):
            with self.subTest(vivo=vivo):
                proceso = SimpleNamespace(is_alive=vivo)
                with self.assertRaises(ConnectionError):
                    await enviar_solicitud(proceso, self.solicitudes, self.pendientes,
                                           "catalogo.listar", {})
                self.assertEqual(self.pendientes, {})
                self.assertTrue(self.solicitudes.empty())

    async def test_timeouts_invalidos_no_registran_operaciones(self):
        """Rechaza tiempos no positivos o no finitos antes del envío.

        Returns:
            None: Comprueba ValueError y ausencia de efectos en las colas.

        Raises:
            AssertionError: Si se acepta un presupuesto inválido.
        """
        for timeout in (0, -1, math.nan, math.inf, -math.inf):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                await enviar_solicitud(self.proceso, self.solicitudes, self.pendientes,
                                       "catalogo.listar", {}, timeout=timeout)
        self.assertEqual(self.pendientes, {})
        self.assertTrue(self.solicitudes.empty())

    async def test_limite_de_pendientes_no_sobrescribe_operaciones_previas(self):
        """Comprueba el rechazo de la operación 101 sin alterar las anteriores.

        Returns:
            None: Verifica Full y conservación de las esperas registradas.

        Raises:
            AssertionError: Si se agrega otra operación o se alteran las existentes.
        """
        loop = asyncio.get_running_loop()
        self.pendientes.update({str(n): loop.create_future() for n in range(100)})
        anteriores = dict(self.pendientes)
        with self.assertRaises(Full):
            await enviar_solicitud(self.proceso, self.solicitudes, self.pendientes,
                                   "catalogo.listar", {})
        self.assertEqual(self.pendientes, anteriores)
        self.assertTrue(self.solicitudes.empty())

    async def test_fallos_de_escritura_se_convierten_en_error_de_conexion(self):
        """Comprueba errores de cola sin dejar una espera registrada.

        Returns:
            None: Verifica ConnectionError encadenado y limpieza.

        Raises:
            AssertionError: Si se oculta el origen del error o queda un Future.
        """
        for error in (EOFError(), OSError(), ValueError()):
            with self.subTest(error=type(error).__name__):
                cola = SimpleNamespace(put=Mock(side_effect=error))
                with self.assertRaises(ConnectionError) as recibido:
                    await enviar_solicitud(self.proceso, cola, self.pendientes,
                                           "catalogo.listar", {})
                self.assertIs(recibido.exception.__cause__, error)
                self.assertEqual(self.pendientes, {})

    async def test_integracion_spawn_con_varias_operaciones_y_error_del_hijo(self):
        """Ejecuta solicitudes concurrentes usando el proceso SQLite real.

        Returns:
            None: Verifica catálogo, error de dominio y cierre del registro.

        Raises:
            AssertionError: Si falla la correlación o un error se confunde con éxito.
        """
        with tempfile.TemporaryDirectory(prefix="request-test-") as carpeta:
            recursos = await asyncio.to_thread(
                iniciar_persistencia, Path(carpeta) / "pedidos.sqlite3"
            )
            self.proceso, self.solicitudes, self.respuestas = recursos
            try:
                self.iniciar_lector()
                tareas = [self.enviar() for _ in range(3)]
                desconocida = asyncio.create_task(
                    enviar_solicitud(self.proceso, self.solicitudes, self.pendientes,
                                     "no.existe", {})
                )
                self.envios.append(desconocida)
                resultados = await asyncio.wait_for(asyncio.gather(*tareas, desconocida), 3)
                for resultado in resultados[:3]:
                    self.assertTrue(resultado["ok"])
                    self.assertEqual(len(resultado["data"]["productos"]), 20)
                self.assertFalse(resultados[-1]["ok"])
                self.assertEqual(resultados[-1]["error"]["code"], "UNKNOWN_COMMAND")
                self.assertEqual(len({r["operation_id"] for r in resultados}), 4)
                self.assertEqual(self.pendientes, {})
            finally:
                for tarea in self.envios:
                    if not tarea.done():
                        tarea.cancel()
                await asyncio.gather(*self.envios, return_exceptions=True)
                if self.lector is not None:
                    self.lector.cancel()
                    await asyncio.gather(self.lector, return_exceptions=True)
                await asyncio.to_thread(cerrar_persistencia, *recursos)


if __name__ == "__main__":
    unittest.main()
