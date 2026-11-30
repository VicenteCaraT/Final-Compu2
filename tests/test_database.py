"""Persistencia e integridad de SQLite en archivos temporales, sin servicios externos."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pedidos.persistence import database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        """Crea una base temporal con su esquema y registra el cierre y la limpieza.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            Exception: Si falla la preparación de recursos; unittest ejecuta la limpieza registrada.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="pedidos-test-")
        self.addCleanup(carpeta.cleanup)
        self.ruta = Path(carpeta.name) / "datos" / "pedidos.sqlite3"
        self.conexion = database.conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        database.inicializar(self.conexion)

    def cargar_datos(self):
        """Carga productos y después alias sobre la conexión de esta prueba.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.
        """
        database.cargar_catalogo(self.conexion)
        database.cargar_aliases(self.conexion)

    def contar(self, tabla):
        # Los nombres provienen únicamente de los tests, no de entrada del usuario.
        """Cuenta filas de una tabla indicada internamente por el test.

        Args:
            tabla (str): Nombre de tabla constante controlado por el test.

        Returns:
            int: Número de filas de la tabla.
        """
        return self.conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]

    def crear_pedido(self, pedido_id="pedido-1"):
        """Inserta un pedido de prueba sin confirmar la transacción del llamador.

        Args:
            pedido_id (str): Identificador del pedido de prueba que se insertará.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.
        """
        self.conexion.execute(
            """INSERT INTO pedidos (id, canal, remitente_id, mensaje_original)
               VALUES (?, ?, ?, ?)""",
            (pedido_id, "cli", "terminal-1", "Dos bolsas de cemento"),
        )

    def test_reinicio_sin_duplicar_ni_sobrescribir(self):
        """Verifica que reabrir e inicializar conserve pedidos y precios sin duplicar semillas.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        self.cargar_datos()
        with self.conexion:
            self.conexion.execute(
                "UPDATE productos SET precio_centavos = ? WHERE id = ?",
                (123, "CEM-50"),
            )
            self.crear_pedido()
        self.conexion.close()

        # Conexión nueva sobre el mismo archivo: simula otro arranque del proceso.
        self.conexion = database.conectar(self.ruta)
        self.addCleanup(self.conexion.close)
        database.inicializar(self.conexion)
        self.cargar_datos()

        self.assertEqual(self.contar("productos"), 20)
        self.assertEqual(self.contar("alias_productos"), 10)
        self.assertEqual(self.contar("pedidos"), 1)
        precio = self.conexion.execute(
            "SELECT precio_centavos FROM productos WHERE id = ?", ("CEM-50",)
        ).fetchone()["precio_centavos"]
        self.assertEqual(precio, 123)
        self.assertEqual(self.conexion.execute("PRAGMA foreign_keys").fetchone()[0], 1)

    def test_carga_catalogo_revierte_todo_si_un_producto_falla(self):
        """Comprueba rollback completo de una carga inválida y reutilización de la conexión.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        productos = [
            ("VALIDO", "Producto válido", "unidad", 100),
            ("INVALIDO", "Unidad inválida", "litro", 100),
        ]
        with patch.object(database, "PRODUCTOS_INICIALES", productos):
            with self.assertRaises(sqlite3.IntegrityError):
                database.cargar_catalogo(self.conexion)
        self.assertEqual(self.contar("productos"), 0)
        self.assertFalse(self.conexion.in_transaction)
        # La conexión queda utilizable después del rollback.
        database.cargar_catalogo(self.conexion)
        self.assertEqual(self.contar("productos"), 20)

    def test_carga_aliases_revierte_si_un_producto_no_existe(self):
        """Comprueba rollback por clave foránea y conservación de candidatos ambiguos.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        database.cargar_catalogo(self.conexion)
        aliases = [("nuevo", "CEM-50"), ("invalido", "NO-EXISTE")]
        with patch.object(database, "ALIASES_INICIALES", aliases):
            with self.assertRaises(sqlite3.IntegrityError):
                database.cargar_aliases(self.conexion)
        self.assertEqual(self.contar("alias_productos"), 0)
        self.assertEqual(self.contar("productos"), 20)
        self.assertFalse(self.conexion.in_transaction)
        database.cargar_aliases(self.conexion)
        self.assertEqual(self.contar("alias_productos"), 10)
        candidatos = self.conexion.execute(
            "SELECT producto_id FROM alias_productos WHERE alias_normalizado = ?",
            ("cable",),
        ).fetchall()
        self.assertEqual({fila["producto_id"] for fila in candidatos},
                         {"CABLE-15", "CABLE-25", "CABLE-4"})

    def test_inicializacion_fallida_no_deja_tablas_parciales(self):
        """Simula SQL defectuoso y verifica que no queden tablas creadas parcialmente.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        database.cargar_catalogo(self.conexion)
        esquema_invalido = (
            "CREATE TABLE tabla_parcial (id INTEGER);"
            "INSERT INTO tabla_inexistente VALUES (1);"
        )
        # Sustituye la lectura solo durante esta prueba, sin editar schema.sql.
        with patch.object(database.Path, "read_text", return_value=esquema_invalido):
            with self.assertRaises(sqlite3.Error):
                database.inicializar(self.conexion)
        parcial = self.conexion.execute(
            "SELECT name FROM sqlite_master WHERE name = ?", ("tabla_parcial",)
        ).fetchone()
        self.assertIsNone(parcial)
        self.assertEqual(self.contar("productos"), 20)
        self.assertFalse(self.conexion.in_transaction)

    def test_inicializacion_y_cargas_respetan_transacciones_del_llamador(self):
        """Verifica que inicializar o cargar no confirme ni revierta trabajo pendiente ajeno.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        for funcion in (database.inicializar, database.cargar_catalogo,
                        database.cargar_aliases):
            with self.subTest(funcion=funcion.__name__):
                self.crear_pedido("sin-confirmar")
                try:
                    with self.assertRaises(sqlite3.ProgrammingError):
                        funcion(self.conexion)
                    self.assertTrue(self.conexion.in_transaction)
                    self.assertEqual(self.contar("pedidos"), 1)
                finally:
                    self.conexion.rollback()
                self.assertEqual(self.contar("pedidos"), 0)

    def test_items_resueltos_pendientes_y_relaciones(self):
        """Comprueba ítems pendientes, referencias, unicidad y alcance de los borrados en cascada.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        self.cargar_datos()
        self.crear_pedido()
        insertar = """INSERT INTO items_pedido
            (pedido_id, linea, mencion_original, producto_id, cantidad,
             unidad, precio_unitario_centavos)
            VALUES (?, ?, ?, ?, ?, ?, ?)"""
        self.conexion.execute(
            insertar, ("pedido-1", 1, "cemento", "CEM-50", "2", "bolsa", 1200000)
        )
        self.conexion.execute(
            insertar, ("pedido-1", 2, "cable", None, None, None, None)
        )
        casos_invalidos = [
            ("pedido-inexistente", 1, "cable", None, None, None, None),
            ("pedido-1", 3, "desconocido", "NO-EXISTE", "1", "unidad", 100),
            ("pedido-1", 1, "duplicado", None, None, None, None),
        ]
        for caso in casos_invalidos:
            with self.subTest(caso=caso), self.assertRaises(sqlite3.IntegrityError):
                self.conexion.execute(insertar, caso)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conexion.execute("DELETE FROM productos WHERE id = ?", ("CEM-50",))
        self.conexion.execute("DELETE FROM pedidos WHERE id = ?", ("pedido-1",))
        self.assertEqual(self.contar("items_pedido"), 0)
        self.assertEqual(self.contar("productos"), 20)
        # Los alias pertenecen al producto; borrar uno elimina solo sus alias.
        self.conexion.execute("DELETE FROM productos WHERE id = ?", ("CEM-50",))
        restantes = self.conexion.execute(
            "SELECT COUNT(*) FROM alias_productos WHERE producto_id = ?", ("CEM-50",)
        ).fetchone()[0]
        self.assertEqual(restantes, 0)
        self.assertEqual(self.conexion.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_clave_de_operacion_unica_por_canal_y_remitente(self):
        """Verifica la unicidad SQL por canal, remitente y clave, sin simular la lógica de reintento.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        insertar = """INSERT INTO operaciones
            (canal, remitente_id, clave_idempotencia, comando,
             contenido_hash, resultado_json) VALUES (?, ?, ?, ?, ?, ?)"""
        operacion = ("cli", "terminal-1", "accion-1", "pedido.crear", "a" * 64, '{}')
        self.conexion.execute(insertar, operacion)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conexion.execute(insertar, operacion)
        with self.assertRaises(sqlite3.IntegrityError):
            self.conexion.execute(insertar, (*operacion[:4], "b" * 64, '{}'))
        self.conexion.execute(insertar, ("cli", "terminal-2", *operacion[2:]))
        self.conexion.execute(insertar, ("whatsapp", "terminal-1", *operacion[2:]))
        self.assertEqual(self.contar("operaciones"), 3)
        # Se comprueba la restricción SQL; la recuperación del resultado y el
        # conflicto de contenido se implementarán en la lógica de negocio.


if __name__ == "__main__":
    unittest.main()
