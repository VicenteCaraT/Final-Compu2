"""Proceso real de SQLite con spawn y colas IPC acotadas."""

import multiprocessing
import os
from pathlib import Path
from queue import Full
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from pedidos.persistence.process import ejecutar_persistencia


class PersistenceProcessTests(unittest.TestCase):
    def setUp(self):
        """Arranca un hijo con spawn y colas acotadas y espera su señal ready.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            Exception: Si falla la preparación de recursos; unittest ejecuta la limpieza registrada.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="persistencia-ipc-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "datos" / "pedidos.sqlite3"
        contexto = multiprocessing.get_context("spawn")
        self.solicitudes = contexto.Queue(maxsize=4)
        self.respuestas = contexto.Queue(maxsize=4)
        self.proceso = contexto.Process(
            target=ejecutar_persistencia,
            args=(self.ruta, self.solicitudes, self.respuestas),
        )
        self.addCleanup(self.cerrar)
        self.proceso.start()
        self.inicio = self.respuestas.get(timeout=5)
        self.assertEqual(
            self.inicio,
            {"operation_id": None, "ok": True,
             "data": {"status": "ready"}, "error": None},
        )

    def cerrar(self):
        """Termina el hijo con centinela o fuerza su cierre y libera colas del test.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si quedan recursos activos después del cierre esperado.
        """
        try:
            if self.proceso.pid is not None:
                if self.proceso.is_alive():
                    try:
                        self.solicitudes.put_nowait(None)
                    except Full:
                        pass
                self.proceso.join(timeout=2)
                if self.proceso.is_alive():
                    self.proceso.terminate()
                    self.proceso.join(timeout=2)
                if self.proceso.is_alive():
                    self.proceso.kill()
                    self.proceso.join(timeout=2)
                self.assertFalse(self.proceso.is_alive(), "No debe quedar un hijo huérfano")
        finally:
            for cola in (self.solicitudes, self.respuestas):
                # Si un test falla, no esperar al feeder de una cola sin consumidor.
                cola.cancel_join_thread()
                cola.close()
            if self.proceso.pid is None or not self.proceso.is_alive():
                self.proceso.close()

    def enviar(self, operacion="catalogo.listar"):
        """Encola una operación con UUID nuevo y devuelve su identificador esperado.

        Args:
            operacion (str): Operación interna que se enviará al hijo.

        Returns:
            str: UUID de la solicitud encolada.

        Raises:
            queue.Full: Si la cola de solicitudes no admite el mensaje dentro del plazo.
        """
        operation_id = str(uuid4())
        self.solicitudes.put(
            {"operation_id": operation_id, "operation": operacion, "payload": {}},
            timeout=2,
        )
        return operation_id

    def test_arranca_en_otro_proceso_y_prepara_la_base(self):
        """Comprueba un PID distinto y un catálogo serializable, completo y ordenado.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        self.assertNotEqual(self.proceso.pid, os.getpid())
        self.assertTrue(self.proceso.is_alive())
        self.assertTrue(self.ruta.is_file())
        operation_id = self.enviar()
        respuesta = self.respuestas.get(timeout=2)
        self.assertEqual(respuesta["operation_id"], operation_id)
        self.assertTrue(respuesta["ok"])
        self.assertIsNone(respuesta["error"])
        productos = respuesta["data"]["productos"]
        self.assertEqual(len(productos), 20)
        self.assertTrue(all(isinstance(producto, dict) for producto in productos))
        self.assertEqual(
            [producto["id"] for producto in productos],
            sorted(producto["id"] for producto in productos),
        )

    def test_procesa_varias_solicitudes_y_conserva_sus_identificadores(self):
        """Comprueba respuestas independientes y correlacionadas para varias solicitudes IPC.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        ids = [self.enviar() for _ in range(3)]
        respuestas = [self.respuestas.get(timeout=2) for _ in ids]
        self.assertEqual([respuesta["operation_id"] for respuesta in respuestas], ids)
        for respuesta in respuestas:
            self.assertEqual(set(respuesta), {"operation_id", "ok", "data", "error"})
            self.assertTrue(respuesta["ok"])
            self.assertEqual(len(respuesta["data"]["productos"]), 20)
            self.assertIsNone(respuesta["error"])
        self.assertTrue(self.proceso.is_alive())

    def test_operacion_desconocida_responde_error_y_no_detiene_al_hijo(self):
        """Verifica que una operación desconocida no impida atender la solicitud siguiente.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        operation_id = self.enviar("no.existe")
        respuesta = self.respuestas.get(timeout=2)
        self.assertEqual(respuesta["operation_id"], operation_id)
        self.assertFalse(respuesta["ok"])
        self.assertIsNone(respuesta["data"])
        self.assertEqual(respuesta["error"]["code"], "UNKNOWN_COMMAND")
        self.assertFalse(respuesta["error"]["retryable"])
        siguiente = self.enviar()
        respuesta = self.respuestas.get(timeout=2)
        self.assertEqual(respuesta["operation_id"], siguiente)
        self.assertTrue(respuesta["ok"])

    def test_centinela_cierra_el_proceso_y_los_datos_permanecen(self):
        """Comprueba salida normal por centinela y persistencia del catálogo después del cierre.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        self.solicitudes.put(None, timeout=2)
        self.proceso.join(timeout=5)
        self.assertFalse(self.proceso.is_alive())
        self.assertEqual(self.proceso.exitcode, 0)
        # La lectura de verificación ocurre después de terminar el hijo.
        conexion = sqlite3.connect(self.ruta)
        try:
            productos = conexion.execute("SELECT COUNT(*) FROM productos").fetchone()[0]
            aliases = conexion.execute("SELECT COUNT(*) FROM alias_productos").fetchone()[0]
            self.assertEqual(productos, 20)
            self.assertEqual(aliases, 10)
        finally:
            conexion.close()


if __name__ == "__main__":
    unittest.main()
