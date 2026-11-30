"""Arranque de persistencia desde CLI y recorrido real entre procesos."""

from contextlib import contextmanager, redirect_stderr
import io
import json
import os
from pathlib import Path
from queue import Empty
import selectors
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from pedidos.cli import main


class CLIPersistenceTests(unittest.TestCase):
    def test_cierre_asegurado_ante_salida_normal_error_y_ctrl_c(self):
        """Comprueba que toda salida del servidor libere los recursos recibidos.

        Returns:
            None: Verifica códigos de salida y cierre único en cada escenario.
        """
        recursos = (object(), object(), object())
        for fallo, esperado in [(None, 0), (ConnectionError("hijo perdido"), 1),
                                (KeyboardInterrupt(), 130)]:
            with self.subTest(fallo=fallo):
                with patch("pedidos.cli.iniciar_persistencia", return_value=recursos), \
                        patch("pedidos.cli.cerrar_persistencia", return_value=True) as cerrar, \
                        patch("pedidos.server.run_server", AsyncMock(side_effect=fallo)) as ejecutar, \
                        redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["servidor"]), esperado)
                    cerrar.assert_called_once_with(*recursos)
                    self.assertEqual(ejecutar.await_args.args[1:], recursos)

    def test_inicio_fallido_informa_error_sin_cerrar_recursos_inexistentes(self):
        """Comprueba el diagnóstico cuando el hijo no confirma su inicio.

        Returns:
            None: Verifica salida uno y mensaje comprensible sin traceback.
        """
        salida = io.StringIO()
        with patch("pedidos.cli.iniciar_persistencia", side_effect=Empty), \
                patch("pedidos.cli.cerrar_persistencia") as cerrar, redirect_stderr(salida):
            self.assertEqual(main(["servidor"]), 1)
            cerrar.assert_not_called()
        self.assertIn("No llegó la confirmación de inicio", salida.getvalue())

    def test_cierre_anormal_devuelve_error(self):
        """Comprueba que un cierre fallido no se informe como ejecución exitosa.

        Returns:
            None: Verifica código uno y diagnóstico de persistencia.
        """
        salida = io.StringIO()
        with patch("pedidos.cli.iniciar_persistencia", return_value=(1, 2, 3)), \
                patch("pedidos.cli.cerrar_persistencia", return_value=False), \
                patch("pedidos.server.run_server", AsyncMock()), redirect_stderr(salida):
            self.assertEqual(main(["servidor"]), 1)
        self.assertIn("El proceso de persistencia terminó con error", salida.getvalue())

    def test_mostrar_config_no_inicia_persistencia(self):
        """Comprueba que inspeccionar configuración no abra el proceso SQLite.

        Returns:
            None: Verifica salida cero sin inicialización de recursos.
        """
        from contextlib import redirect_stdout
        with patch("pedidos.cli.iniciar_persistencia") as iniciar, redirect_stdout(io.StringIO()):
            self.assertEqual(main(["servidor", "--mostrar-config"]), 0)
            iniciar.assert_not_called()


class CLIRealPersistenceTests(unittest.TestCase):
    @contextmanager
    def servidor(self, ruta, senal=signal.SIGTERM):
        """Arranca la CLI real y garantiza su cierre con una señal controlada.

        Args:
            ruta (Path): Archivo de base de datos de la prueba.
            senal (signal.Signals): Señal de cierre; SIGINT se envía al grupo completo.

        Yields:
            tuple: Puerto TCP y entorno de los procesos de prueba.

        Raises:
            AssertionError: Si el servidor no inicia o no termina limpiamente.
        """
        with socket.socket() as reserva:
            reserva.bind(("127.0.0.1", 0))
            puerto = reserva.getsockname()[1]
        entorno = os.environ.copy()
        entorno.update(PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"),
                       PYTHONDONTWRITEBYTECODE="1")
        proceso = subprocess.Popen(
            [sys.executable, "-m", "pedidos", "servidor", "--host", "127.0.0.1",
             "--port", str(puerto), "--db-path", str(ruta)],
            env=entorno, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proceso.stderr, selectors.EVENT_READ)
                self.assertTrue(selector.select(timeout=8), "El servidor no anunció su inicio")
                linea = proceso.stderr.readline()
                self.assertIn("Servidor TCP escuchando", linea)
            yield puerto, entorno
        finally:
            if proceso.poll() is None:
                if senal == signal.SIGINT:
                    os.killpg(proceso.pid, senal)
                else:
                    proceso.send_signal(senal)
            try:
                _, errores = proceso.communicate(timeout=8)
            except subprocess.TimeoutExpired:
                proceso.kill()
                proceso.communicate(timeout=3)
                self.fail("El servidor no terminó dentro del plazo de cierre")
            self.assertEqual(proceso.returncode, 0, errores)
            self.assertNotIn("resource_tracker", errores)
            self.assertNotIn("Traceback", errores)

    def cliente(self, puerto, entorno, *argumentos, esperado=0):
        """Ejecuta una invocación real del cliente y decodifica su resultado.

        Args:
            puerto (int): Puerto del servidor de prueba.
            entorno (dict): Entorno del proceso Python.
            *argumentos (str): Acción y argumentos de la CLI.
            esperado (int): Código de salida esperado.

        Returns:
            dict: Respuesta JSON recibida por el cliente.
        """
        resultado = subprocess.run(
            [sys.executable, "-m", "pedidos", "cliente", "--host", "127.0.0.1",
             "--port", str(puerto), "--sender-id", "cli-real", *argumentos],
            env=entorno, capture_output=True, text=True, timeout=6,
        )
        self.assertEqual(resultado.returncode, esperado, resultado.stderr)
        return json.loads(resultado.stdout)

    def test_creacion_reintento_y_consulta_tras_reinicio(self):
        """Comprueba datos durables y cierre del servidor con su hijo SQLite.

        Returns:
            None: Verifica salud, idempotencia y recuperación luego de reiniciar.
        """
        with tempfile.TemporaryDirectory(prefix="cli-real-") as carpeta:
            ruta = Path(carpeta) / "pedidos.sqlite3"
            with self.servidor(ruta) as (puerto, entorno):
                self.assertEqual(self.cliente(puerto, entorno, "salud")["data"]["persistence"], "ready")
                argumentos = ("enviar", "Dos bolsas de cemento", "--idempotency-key", "accion-real")
                creado = self.cliente(puerto, entorno, *argumentos)["data"]
                self.assertEqual(self.cliente(puerto, entorno, *argumentos)["data"], creado)
            with self.servidor(ruta) as (puerto, entorno):
                consulta = self.cliente(puerto, entorno, "consultar", creado["order_id"])
                self.assertEqual(consulta["data"]["text"], "Dos bolsas de cemento")
                self.assertEqual(consulta["data"]["order_id"], creado["order_id"])
                self.assertEqual(consulta["data"]["status"], "recibido")
            conexion = sqlite3.connect(ruta)
            try:
                self.assertEqual(conexion.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0], 1)
            finally:
                conexion.close()

    @unittest.skipUnless(os.name == "posix", "Requiere señales de grupo POSIX")
    def test_ctrl_c_del_grupo_cierra_sin_traceback_y_conserva_pedido(self):
        """Reproduce Ctrl+C sobre servidor e hijo y consulta tras reiniciar.

        Returns:
            None: Verifica salida cero, ausencia de traceback y persistencia del pedido.
        """
        with tempfile.TemporaryDirectory(prefix="cli-ctrl-c-") as carpeta:
            ruta = Path(carpeta) / "pedidos.sqlite3"
            with self.servidor(ruta, senal=signal.SIGINT) as (puerto, entorno):
                creado = self.cliente(
                    puerto, entorno, "enviar", "Dos bolsas de cemento",
                    "--idempotency-key", "accion-ctrl-c",
                )["data"]
            with self.servidor(ruta) as (puerto, entorno):
                consulta = self.cliente(puerto, entorno, "consultar", creado["order_id"])
                self.assertEqual(consulta["data"]["order_id"], creado["order_id"])
                self.assertEqual(consulta["data"]["text"], "Dos bolsas de cemento")
