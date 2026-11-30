"""Creación transaccional e idempotente de pedidos en SQLite real."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sqlite3
import tempfile
import threading
import unittest
from uuid import UUID

from pedidos.persistence.database import conectar, inicializar
from pedidos.persistence.repository import (
    ConflictoIdempotencia,
    calcular_hash_solicitud,
    crear_pedido,
)


class CreateOrderTests(unittest.TestCase):
    def setUp(self):
        """Crea una base temporal con conexión configurada y esquema completo.

        Returns:
            None: Quedan registrados el cierre y la limpieza de recursos.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="order-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "pedidos.sqlite3"
        self.conexion = conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        inicializar(self.conexion)

    def crear(self, canal="cli", remitente_id="terminal-1",
              texto="Dos bolsas de cemento", clave_idempotencia="accion-1"):
        """Crea un pedido con datos de prueba o sus variantes.

        Args:
            canal (str): Origen de la solicitud.
            remitente_id (str): Propietario del pedido.
            texto (str): Mensaje original del cliente.
            clave_idempotencia (str): Identificador de la acción de negocio.

        Returns:
            dict: Resultado nuevo o recuperado de la operación.

        Raises:
            ConflictoIdempotencia: Si la clave corresponde a otro contenido.
            sqlite3.Error: Si falla la operación de base de datos.
        """
        return crear_pedido(self.conexion, canal, remitente_id,
                            texto, clave_idempotencia)

    def contar(self, tabla):
        """Cuenta registros de una tabla elegida internamente por el test.

        Args:
            tabla (str): Nombre de tabla constante de esta prueba.

        Returns:
            int: Cantidad de registros persistidos.
        """
        return self.conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]

    def test_guarda_pedido_y_resultado_con_valores_literales(self):
        """Comprueba datos persistidos, UUID y tratamiento literal del texto.

        Returns:
            None: Verifica el pedido y la operación sin confundir texto con SQL.

        Raises:
            AssertionError: Si faltan datos o el resultado no coincide con lo guardado.
        """
        texto = "Dos bolsas de cemento; 'DROP TABLE pedidos'; envío mañana"
        resultado = self.crear(texto=texto)
        self.assertEqual(str(UUID(resultado["order_id"])), resultado["order_id"])
        self.assertEqual(resultado["status"], "recibido")
        self.assertEqual(resultado["revision"], 1)
        fila = self.conexion.execute("SELECT * FROM pedidos").fetchone()
        self.assertEqual(fila["id"], resultado["order_id"])
        self.assertEqual(fila["mensaje_original"], texto)
        self.assertEqual((fila["canal"], fila["remitente_id"]), ("cli", "terminal-1"))
        self.assertEqual((fila["estado"], fila["revision"]), ("recibido", 1))
        operacion = self.conexion.execute("SELECT * FROM operaciones").fetchone()
        self.assertEqual(operacion["comando"], "pedido.crear")
        self.assertEqual(operacion["contenido_hash"],
                         calcular_hash_solicitud("pedido.crear", {"text": texto}))
        self.assertEqual(json.loads(operacion["resultado_json"]), resultado)
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)
        self.assertFalse(self.conexion.in_transaction)

    def test_reintento_tras_reabrir_recupera_resultado_sin_reiniciar_el_pedido(self):
        """Comprueba persistencia de idempotencia y conservación del estado actual.

        Returns:
            None: Verifica el mismo resultado y ningún registro adicional.

        Raises:
            AssertionError: Si duplica el pedido o sobrescribe su evolución.
        """
        primero = self.crear()
        with self.conexion:
            self.conexion.execute(
                "UPDATE pedidos SET estado = ?, revision = ? WHERE id = ?",
                ("procesando", 2, primero["order_id"]),
            )
        self.conexion.close()
        self.conexion = conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        segundo = self.crear()
        self.assertEqual(segundo, primero)
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)
        estado = self.conexion.execute("SELECT estado, revision FROM pedidos").fetchone()
        self.assertEqual(tuple(estado), ("procesando", 2))
        self.assertFalse(self.conexion.in_transaction)

    def test_claves_canales_y_remitentes_distintos_crean_operaciones_independientes(self):
        """Comprueba el alcance de la clave de idempotencia.

        Returns:
            None: Verifica cuatro pedidos distintos con el mismo mensaje.

        Raises:
            AssertionError: Si una acción nueva se confunde con un reintento.
        """
        resultados = [self.crear(), self.crear(clave_idempotencia="accion-2"),
                      self.crear(remitente_id="terminal-2"), self.crear(canal="whatsapp")]
        self.assertEqual(len({r["order_id"] for r in resultados}), 4)
        self.assertEqual(self.contar("pedidos"), 4)
        self.assertEqual(self.contar("operaciones"), 4)

    def test_misma_clave_con_otro_texto_rechaza_el_conflicto(self):
        """Verifica que cambiar el texto no altere la operación original.

        Returns:
            None: Comprueba conflicto, conteos y conservación del mensaje inicial.

        Raises:
            AssertionError: Si el contenido nuevo se aplica o duplica registros.
        """
        primero = self.crear()
        with self.assertRaises(ConflictoIdempotencia):
            self.crear(texto="Tres bolsas de cemento")
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)
        self.assertEqual(self.crear(), primero)
        self.assertFalse(self.conexion.in_transaction)

    def test_misma_clave_con_otro_comando_rechaza_el_conflicto(self):
        """Comprueba que se revise el comando aunque la huella almacenada coincida.

        Returns:
            None: Verifica conflicto sin cambiar la operación existente.

        Raises:
            AssertionError: Si una clave de otro comando se acepta como creación.
        """
        self.crear()
        with self.conexion:
            self.conexion.execute(
                "UPDATE operaciones SET comando = ?", ("pedido.confirmar",)
            )
        with self.assertRaises(ConflictoIdempotencia):
            self.crear()
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)
        self.assertFalse(self.conexion.in_transaction)

    def test_fallo_al_guardar_operacion_revierte_tambien_el_pedido(self):
        """Fuerza un fallo entre las dos inserciones para comprobar atomicidad.

        Returns:
            None: Verifica ausencia de pedidos parciales y recuperación posterior.

        Raises:
            AssertionError: Si se conserva un pedido sin su operación de idempotencia.
        """
        self.conexion.executescript("""
            CREATE TRIGGER fallar_operacion
            BEFORE INSERT ON operaciones
            BEGIN
                SELECT RAISE(ABORT, 'Fallo controlado de prueba');
            END;
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.crear()
        self.assertEqual(self.contar("pedidos"), 0)
        self.assertEqual(self.contar("operaciones"), 0)
        self.assertFalse(self.conexion.in_transaction)
        self.conexion.execute("DROP TRIGGER fallar_operacion")
        self.crear()
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)

    def test_transaccion_del_llamador_permanece_sin_confirmar(self):
        """Verifica que una transacción previa se rechace sin modificarla.

        Returns:
            None: Comprueba que el llamador mantiene control sobre su rollback.

        Raises:
            AssertionError: Si la función confirma o revierte trabajo ajeno.
        """
        self.conexion.execute(
            "INSERT INTO productos VALUES (?, ?, ?, ?)",
            ("PENDIENTE", "Producto temporal", "unidad", 100),
        )
        with self.assertRaises(sqlite3.ProgrammingError):
            self.crear()
        self.assertTrue(self.conexion.in_transaction)
        self.assertEqual(self.contar("productos"), 1)
        self.assertEqual(self.contar("pedidos"), 0)
        self.conexion.rollback()
        self.assertEqual(self.contar("productos"), 0)

    def test_dos_conexiones_simultaneas_recuperan_el_mismo_pedido(self):
        """Comprueba exclusión de escritura durante comprobación e inserción.

        Returns:
            None: Verifica un pedido y una operación frente a dos creaciones concurrentes.

        Raises:
            AssertionError: Si las conexiones crean resultados distintos o duplicados.
        """
        barrera = threading.Barrier(2)

        def crear_desde_otra_conexion():
            """Abre una conexión en su propio hilo y compite por la misma acción.

            Returns:
                dict: Resultado de creación o recuperación del pedido.

            Raises:
                threading.BrokenBarrierError: Si el otro hilo no llega al punto de encuentro.
                sqlite3.Error: Si falla la operación de persistencia.
            """
            conexion = conectar(self.ruta)
            try:
                barrera.wait(timeout=3)
                return crear_pedido(conexion, "cli", "terminal-1",
                                    "Dos bolsas de cemento", "accion-1")
            finally:
                conexion.close()

        with ThreadPoolExecutor(max_workers=2) as executor:
            tareas = [executor.submit(crear_desde_otra_conexion) for _ in range(2)]
            resultados = [tarea.result(timeout=5) for tarea in tareas]
        self.assertEqual(resultados[0], resultados[1])
        self.assertEqual(self.contar("pedidos"), 1)
        self.assertEqual(self.contar("operaciones"), 1)


if __name__ == "__main__":
    unittest.main()
