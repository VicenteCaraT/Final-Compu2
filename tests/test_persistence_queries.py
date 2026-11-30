"""Consulta de pedidos, aislamiento por propietario y ausencia de escrituras."""

import json
from pathlib import Path
import tempfile
import unittest

from pedidos.persistence.database import conectar, inicializar
from pedidos.persistence.repository import crear_pedido, consultar_pedido


class QueryOrderTests(unittest.TestCase):
    def setUp(self):
        """Crea un pedido persistido en una base temporal aislada.

        Returns:
            None: Conexión y pedido listos para cada caso de consulta.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="query-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "pedidos.sqlite3"
        self.conexion = conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        inicializar(self.conexion)
        self.creado = crear_pedido(self.conexion, "cli", "terminal-1",
                                   "Dos bolsas de cemento", "accion-1")
        self.pedido_id = self.creado["order_id"]

    def test_devuelve_los_datos_actuales_del_pedido(self):
        """Comprueba que la consulta no reutilice el resultado inicial de creación.

        Returns:
            None: Verifica columnas públicas y estado/revisión actualizados.

        Raises:
            AssertionError: Si faltan datos o se devuelve el estado inicial obsoleto.
        """
        with self.conexion:
            self.conexion.execute(
                "UPDATE pedidos SET estado = ?, revision = ? WHERE id = ?",
                ("procesando", 2, self.pedido_id),
            )
        resultado = consultar_pedido(self.conexion, self.pedido_id, "cli", "terminal-1")
        self.assertEqual(set(resultado), {"order_id", "status", "revision", "text", "created_at"})
        self.assertEqual(resultado["order_id"], self.pedido_id)
        self.assertEqual((resultado["status"], resultado["revision"]), ("procesando", 2))
        self.assertEqual(resultado["text"], "Dos bolsas de cemento")
        self.assertIsInstance(resultado["created_at"], str)
        self.assertTrue(resultado["created_at"])
        self.assertFalse(self.conexion.in_transaction)

    def test_inexistente_ajeno_y_otro_canal_no_revelan_el_pedido(self):
        """Comprueba que solo el identificador no permita consultar pedidos ajenos.

        Returns:
            None: Verifica el mismo resultado ausente ante todos los rechazos.

        Raises:
            AssertionError: Si se devuelve información de un pedido fuera del actor.
        """
        casos = [
            ("no-existe", "cli", "terminal-1"),
            (self.pedido_id, "cli", "terminal-2"),
            (self.pedido_id, "whatsapp", "terminal-1"),
            (self.pedido_id + "' OR 1=1 --", "cli", "terminal-1"),
        ]
        for pedido_id, canal, remitente in casos:
            with self.subTest(pedido_id=pedido_id, canal=canal, remitente=remitente):
                self.assertIsNone(consultar_pedido(self.conexion, pedido_id, canal, remitente))
        self.assertIsNotNone(
            consultar_pedido(self.conexion, self.pedido_id, "cli", "terminal-1")
        )

    def test_consulta_no_confirma_ni_revierte_la_transaccion_del_llamador(self):
        """Comprueba que una lectura no cambie el control de una transacción previa.

        Returns:
            None: Verifica lectura válida, trabajo pendiente y rollback del llamador.

        Raises:
            AssertionError: Si la consulta confirma o elimina cambios ajenos.
        """
        self.conexion.execute(
            "INSERT INTO productos VALUES (?, ?, ?, ?)",
            ("PENDIENTE", "Producto temporal", "unidad", 100),
        )
        resultado = consultar_pedido(self.conexion, self.pedido_id, "cli", "terminal-1")
        self.assertEqual(resultado["order_id"], self.pedido_id)
        self.assertTrue(self.conexion.in_transaction)
        self.assertEqual(self.conexion.execute("SELECT COUNT(*) FROM productos").fetchone()[0], 1)
        self.conexion.rollback()
        self.assertEqual(self.conexion.execute("SELECT COUNT(*) FROM productos").fetchone()[0], 0)
        self.assertEqual(self.conexion.execute("SELECT COUNT(*) FROM pedidos").fetchone()[0], 1)

    def test_resultado_es_serializable_e_independiente_de_la_conexion(self):
        """Comprueba consulta tras reapertura y resultado apto para atravesar IPC.

        Returns:
            None: Verifica un diccionario JSON utilizable después de cerrar SQLite.

        Raises:
            AssertionError: Si los datos dependen de la conexión o se pierden al reabrir.
        """
        self.conexion.close()
        self.conexion = conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        resultado = consultar_pedido(self.conexion, self.pedido_id, "cli", "terminal-1")
        self.conexion.close()
        self.assertIsInstance(resultado, dict)
        self.assertEqual(json.loads(json.dumps(resultado))["order_id"], self.pedido_id)
        self.assertEqual(resultado["status"], "recibido")


if __name__ == "__main__":
    unittest.main()
