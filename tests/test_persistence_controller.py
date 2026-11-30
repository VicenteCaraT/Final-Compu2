"""Arranque controlado de persistencia y liberación de recursos ante fallos."""

import multiprocessing
from pathlib import Path
from queue import Empty
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from pedidos.persistence import controller


def inicio_invalido(ruta, solicitudes, respuestas):
    """Simula un hijo activo que anuncia un inicio incompatible.

    Args:
        ruta (str): Ruta recibida, sin uso en este escenario.
        solicitudes (multiprocessing.queues.Queue): Mantiene al hijo esperando.
        respuestas (multiprocessing.queues.Queue): Recibe el aviso inválido.

    Returns:
        None: Solo termina normalmente si recibe algo en solicitudes.
    """
    respuestas.put({"status": "incorrecto"}, timeout=1)
    solicitudes.get()


def sin_confirmacion(ruta, solicitudes, respuestas):
    """Simula un hijo que permanece activo sin confirmar su arranque.

    Args:
        ruta (str): Ruta recibida, sin uso en este escenario.
        solicitudes (multiprocessing.queues.Queue): Mantiene al hijo esperando.
        respuestas (multiprocessing.queues.Queue): No se utiliza deliberadamente.

    Returns:
        None: Solo termina normalmente si recibe algo en solicitudes.
    """
    solicitudes.get()


class PersistenceControllerTests(unittest.TestCase):
    def setUp(self):
        """Prepara una ruta temporal y registra los hijos previos al test.

        Returns:
            None: Queda registrada la limpieza de archivos e hijos de la prueba.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="controller-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "pedidos.sqlite3"
        self.previos = {p.pid for p in multiprocessing.active_children()}
        self.addCleanup(self.limpiar_hijos)

    def hijos_nuevos(self):
        """Obtiene los procesos de persistencia creados por esta prueba.

        Returns:
            list: Hijos activos que no estaban presentes al iniciar el test.
        """
        return [p for p in multiprocessing.active_children()
                if p.pid not in self.previos and p.name == "persistencia-sqlite"]

    def limpiar_hijos(self):
        """Termina hijos remanentes si una comprobación falla.

        Returns:
            None: Finaliza los procesos de esta prueba con esperas acotadas.
        """
        for proceso in self.hijos_nuevos():
            proceso.terminate()
            proceso.join(timeout=2)
            if proceso.is_alive():
                proceso.kill()
                proceso.join(timeout=2)
            if not proceso.is_alive():
                proceso.close()

    def cerrar_recursos(self, proceso, solicitudes, respuestas):
        """Libera las colas y el hijo devueltos por un arranque satisfactorio.

        Args:
            proceso (multiprocessing.Process): Hijo que pertenece al test.
            solicitudes (multiprocessing.queues.Queue): Cola de entrada.
            respuestas (multiprocessing.queues.Queue): Cola de salida.

        Returns:
            None: Recursos cerrados incluso si el hijo necesitó terminación.
        """
        try:
            if proceso.is_alive():
                solicitudes.put(None, timeout=1)
                proceso.join(timeout=2)
            if proceso.is_alive():
                proceso.terminate()
                proceso.join(timeout=2)
            if proceso.is_alive():
                proceso.kill()
                proceso.join(timeout=2)
        finally:
            for cola in (solicitudes, respuestas):
                cola.cancel_join_thread()
                cola.close()
            if not proceso.is_alive():
                proceso.close()

    def test_arranque_consume_ready_y_devuelve_recursos_utilizables(self):
        """Comprueba que el retorno ocurre después de preparar SQLite.

        Returns:
            None: Verifica una consulta correlacionada y cierre por centinela.

        Raises:
            AssertionError: Si el hijo o sus colas no están listos para operar.
        """
        proceso, solicitudes, respuestas = controller.iniciar_persistencia(
            self.ruta, capacidad=4
        )
        self.addCleanup(self.cerrar_recursos, proceso, solicitudes, respuestas)
        self.assertTrue(proceso.is_alive())
        self.assertEqual(proceso.name, "persistencia-sqlite")
        self.assertEqual(proceso._start_method, "spawn")
        operation_id = str(uuid4())
        solicitudes.put(
            {"operation_id": operation_id, "operation": "catalogo.listar", "payload": {}},
            timeout=1,
        )
        respuesta = respuestas.get(timeout=2)
        self.assertEqual(respuesta["operation_id"], operation_id)
        self.assertTrue(respuesta["ok"])
        self.assertEqual(len(respuesta["data"]["productos"]), 20)
        solicitudes.put(None, timeout=1)
        proceso.join(timeout=3)
        self.assertFalse(proceso.is_alive())
        self.assertEqual(proceso.exitcode, 0)

    def test_capacidad_invalida_no_crea_recursos(self):
        """Rechaza capacidades no enteras o no positivas antes de crear colas.

        Returns:
            None: Comprueba el error de validación y la ausencia de arranque.

        Raises:
            AssertionError: Si acepta un valor inválido o solicita un contexto.
        """
        with patch.object(controller.multiprocessing, "get_context") as contexto:
            for capacidad in (0, -1, 1.5, True, "4", None):
                with self.subTest(capacidad=capacidad), self.assertRaises(ValueError):
                    controller.iniciar_persistencia(self.ruta, capacidad)
            contexto.assert_not_called()

    def test_inicio_invalido_termina_al_hijo(self):
        """Verifica que un ready inválido no deje al hijo ejecutándose.

        Returns:
            None: Comprueba RuntimeError y ausencia de hijos huérfanos.

        Raises:
            AssertionError: Si acepta el aviso o deja un proceso activo.
        """
        with patch.object(controller, "ejecutar_persistencia", inicio_invalido):
            with self.assertRaises(RuntimeError):
                controller.iniciar_persistencia(self.ruta)
        self.assertEqual(self.hijos_nuevos(), [])

    def test_falta_de_ready_agota_espera_y_termina_al_hijo(self):
        """Comprueba el timeout real de arranque y su limpieza de procesos.

        Returns:
            None: Verifica queue.Empty y ausencia de hijos activos posteriores.

        Raises:
            AssertionError: Si la espera no falla o queda un hijo ejecutándose.
        """
        with patch.object(controller, "ejecutar_persistencia", sin_confirmacion):
            with self.assertRaises(Empty):
                controller.iniciar_persistencia(self.ruta)
        self.assertEqual(self.hijos_nuevos(), [])

    def test_fallo_de_start_cierra_las_colas_creadas(self):
        """Simula un fallo de creación del hijo después de crear las colas.

        Returns:
            None: Comprueba que se propaga el fallo y las colas quedan cerradas.

        Raises:
            AssertionError: Si se oculta el error o alguna cola continúa abierta.
        """
        contexto = multiprocessing.get_context("spawn")
        colas = []

        def crear_cola(*args, **kwargs):
            """Registra una cola real para verificar su cierre posterior.

            Args:
                *args (tuple): Argumentos posicionales de Queue.
                **kwargs (dict): Opciones de Queue, incluida maxsize.

            Returns:
                multiprocessing.queues.Queue: Cola acotada recién creada.
            """
            cola = contexto.Queue(*args, **kwargs)
            colas.append(cola)
            self.addCleanup(cola.close)
            return cola

        proceso = Mock()
        proceso.pid = None
        proceso.is_alive.return_value = False
        proceso.start.side_effect = OSError("Fallo de arranque controlado")
        falso = SimpleNamespace(Queue=crear_cola, Process=Mock(return_value=proceso))
        with patch.object(controller.multiprocessing, "get_context", return_value=falso):
            with self.assertRaises(OSError):
                controller.iniciar_persistencia(self.ruta)
        self.assertEqual(len(colas), 2)
        for cola in colas:
            with self.assertRaises(ValueError):
                cola.put_nowait("La cola debe estar cerrada")
        proceso.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
