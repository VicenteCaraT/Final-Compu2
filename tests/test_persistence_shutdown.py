"""Cierre normal, forzado y fallido del proceso de persistencia."""

from pathlib import Path
from queue import Full
import tempfile
import unittest
from unittest.mock import Mock, patch

from pedidos.persistence import controller


def ignorar_centinela(ruta, solicitudes, respuestas):
    """Anuncia ready pero ignora solicitudes de cierre para probar el fallback.

    Args:
        ruta (str): Ruta recibida, sin uso en este escenario.
        solicitudes (multiprocessing.queues.Queue): Cola cuyos elementos ignora.
        respuestas (multiprocessing.queues.Queue): Cola del aviso de arranque.

    Returns:
        None: No retorna normalmente; el test debe terminar el proceso.
    """
    respuestas.put(
        {"operation_id": None, "ok": True,
         "data": {"status": "ready"}, "error": None},
        timeout=1,
    )
    while True:
        solicitudes.get()


class PersistenceShutdownTests(unittest.TestCase):
    def setUp(self):
        """Prepara una ruta SQLite aislada para cada caso.

        Returns:
            None: Registra la limpieza de la carpeta temporal.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="shutdown-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "pedidos.sqlite3"

    def limpiar(self, proceso, solicitudes, respuestas):
        """Limpia los recursos del test aunque el controlador ya los haya cerrado.

        Args:
            proceso (multiprocessing.Process): Hijo creado por la prueba.
            solicitudes (multiprocessing.queues.Queue): Cola de entrada del hijo.
            respuestas (multiprocessing.queues.Queue): Cola de salida del hijo.

        Returns:
            None: Recursos liberados con esperas acotadas.
        """
        try:
            try:
                vivo = proceso.is_alive()
            except ValueError:
                vivo = False
            if vivo:
                proceso.terminate()
                proceso.join(timeout=2)
                if proceso.is_alive():
                    proceso.kill()
                    proceso.join(timeout=2)
        finally:
            for cola in (solicitudes, respuestas):
                cola.cancel_join_thread()
                cola.close()
            try:
                if not proceso.is_alive():
                    proceso.close()
            except ValueError:
                pass

    def iniciar(self, target=None):
        """Arranca un hijo real y registra su limpieza de respaldo.

        Args:
            target (Callable | None): Función alternativa para simular un fallo.

        Returns:
            tuple: Proceso, solicitudes y respuestas listos para operar.
        """
        funcion = target or controller.ejecutar_persistencia
        with patch.object(controller, "ejecutar_persistencia", funcion):
            recursos = controller.iniciar_persistencia(self.ruta, capacidad=4)
        self.addCleanup(self.limpiar, *recursos)
        return recursos

    def verificar_recursos_cerrados(self, proceso, solicitudes, respuestas):
        """Comprueba mediante la API pública que los handles ya están cerrados.

        Args:
            proceso (multiprocessing.Process): Proceso después del cierre.
            solicitudes (multiprocessing.queues.Queue): Cola de entrada cerrada.
            respuestas (multiprocessing.queues.Queue): Cola de salida cerrada.

        Returns:
            None: Finaliza si todos los recursos rechazan nuevos usos.

        Raises:
            AssertionError: Si algún handle todavía permite operar.
        """
        with self.assertRaises(ValueError):
            proceso.is_alive()
        for cola in (solicitudes, respuestas):
            with self.assertRaises(ValueError):
                cola.put_nowait("cerrada")

    def test_cierre_por_centinela_devuelve_true_y_libera_recursos(self):
        """Verifica la terminación normal del hijo listo para recibir operaciones.

        Returns:
            None: Comprueba éxito y liberación de proceso y colas.

        Raises:
            AssertionError: Si el cierre falla o queda un handle abierto.
        """
        recursos = self.iniciar()
        self.assertTrue(controller.cerrar_persistencia(*recursos))
        self.verificar_recursos_cerrados(*recursos)

    def test_hijo_ya_finalizado_se_puede_liberar(self):
        """Verifica el cierre de recursos si el hijo terminó antes de la llamada.

        Returns:
            None: Confirma que se conserva el resultado de salida normal.

        Raises:
            AssertionError: Si se pierde el resultado o quedan recursos abiertos.
        """
        proceso, solicitudes, respuestas = self.iniciar()
        solicitudes.put(None, timeout=1)
        proceso.join(timeout=3)
        self.assertFalse(proceso.is_alive())
        self.assertEqual(proceso.exitcode, 0)
        self.assertTrue(controller.cerrar_persistencia(proceso, solicitudes, respuestas))
        self.verificar_recursos_cerrados(proceso, solicitudes, respuestas)

    def test_hijo_que_ignora_centinela_es_terminado_y_devuelve_false(self):
        """Comprueba la terminación forzada de un hijo real que no coopera.

        Returns:
            None: Verifica el fallo informado y la liberación de recursos.

        Raises:
            AssertionError: Si informa éxito o deja al hijo activo.
        """
        recursos = self.iniciar(ignorar_centinela)
        self.assertFalse(controller.cerrar_persistencia(*recursos))
        self.verificar_recursos_cerrados(*recursos)

    def test_cola_llena_y_terminate_insuficiente_escalan_a_kill(self):
        """Simula cola llena y necesidad de kill sin señales a procesos reales.

        Returns:
            None: Comprueba el fallback y cierre de los handles simulados.

        Raises:
            AssertionError: Si no escala el cierre o no libera los recursos.
        """
        proceso = Mock()
        proceso.is_alive.side_effect = [True, True, True, False, False]
        proceso.exitcode = -9
        solicitudes, respuestas = Mock(), Mock()
        solicitudes.put.side_effect = Full
        self.assertFalse(controller.cerrar_persistencia(proceso, solicitudes, respuestas))
        proceso.terminate.assert_called_once()
        proceso.kill.assert_called_once()
        proceso.close.assert_called_once()
        for cola in (solicitudes, respuestas):
            cola.cancel_join_thread.assert_called_once()
            cola.close.assert_called_once()

    def test_cierre_imposible_informa_error_y_libera_las_colas(self):
        """Simula un hijo que continúa activo incluso después de kill.

        Returns:
            None: Comprueba el error y la limpieza de las colas.

        Raises:
            AssertionError: Si se oculta el fallo o se cierra un proceso aún activo.
        """
        proceso = Mock()
        proceso.is_alive.return_value = True
        solicitudes, respuestas = Mock(), Mock()
        with self.assertRaises(RuntimeError):
            controller.cerrar_persistencia(proceso, solicitudes, respuestas)
        proceso.kill.assert_called_once()
        proceso.close.assert_not_called()
        for cola in (solicitudes, respuestas):
            cola.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
