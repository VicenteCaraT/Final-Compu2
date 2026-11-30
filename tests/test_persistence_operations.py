"""Creación y consulta de pedidos a través del proceso y el puente IPC."""

import asyncio
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock
from uuid import uuid4

from pedidos.persistence.bridge import enviar_solicitud, recibir_respuestas
from pedidos.persistence.controller import iniciar_persistencia, cerrar_persistencia
from pedidos.persistence.process import resolver_solicitud


def datos_creacion():
    """Construye un payload de negocio independiente para cada prueba.

    Returns:
        dict: Datos válidos de una acción de creación con clave estable.
    """
    return {"canal": "cli", "remitente_id": "terminal-1",
            "texto": "Dos bolsas de cemento", "clave_idempotencia": "accion-1"}


class PersistenceOperationTests(unittest.TestCase):
    def setUp(self):
        """Arranca un proceso SQLite aislado para cada escenario de operaciones.

        Returns:
            None: Quedan registrados el cierre del hijo y la limpieza del archivo.
        """
        carpeta = tempfile.TemporaryDirectory(prefix="operations-test-")
        self.addCleanup(carpeta.cleanup)
        self.recursos = iniciar_persistencia(Path(carpeta.name) / "pedidos.sqlite3")
        self.addCleanup(cerrar_persistencia, *self.recursos)
        self.proceso, self.solicitudes, self.respuestas = self.recursos

    def operar(self, operacion, payload):
        """Envía una solicitud y comprueba una respuesta única y correlacionada.

        Args:
            operacion (str): Operación interna que debe ejecutar el hijo.
            payload (object): Datos de negocio o contenido inválido para el test.

        Returns:
            dict: Respuesta con sobre y error de tipos válidos.

        Raises:
            AssertionError: Si el mensaje no corresponde a la solicitud o es inconsistente.
        """
        operation_id = str(uuid4())
        self.solicitudes.put(
            {"operation_id": operation_id, "operation": operacion, "payload": payload},
            timeout=1,
        )
        respuesta = self.respuestas.get(timeout=2)
        self.assertEqual(respuesta["operation_id"], operation_id)
        self.assertEqual(set(respuesta), {"operation_id", "ok", "data", "error"})
        self.assertIs(type(respuesta["ok"]), bool)
        if respuesta["ok"]:
            self.assertIsInstance(respuesta["data"], dict)
            self.assertIsNone(respuesta["error"])
        else:
            self.assertIsNone(respuesta["data"])
            self.assertIsInstance(respuesta["error"]["code"], str)
            self.assertIsInstance(respuesta["error"]["message"], str)
            self.assertIs(type(respuesta["error"]["retryable"]), bool)
        return respuesta

    def test_catalogo_creacion_reintento_y_consulta_por_propietario(self):
        """Comprueba una secuencia de operaciones sin respuestas duplicadas.

        Returns:
            None: Verifica catálogo, reintento estable y consulta autorizada.

        Raises:
            AssertionError: Si falla la correlación, idempotencia o restricción de propietario.
        """
        catalogo = self.operar("catalogo.listar", {})
        self.assertEqual(len(catalogo["data"]["productos"]), 20)
        creado = self.operar("pedido.crear", datos_creacion())
        self.assertTrue(creado["ok"])
        repetido = self.operar("pedido.crear", datos_creacion())
        self.assertEqual(creado["data"], repetido["data"])
        consulta = {"pedido_id": creado["data"]["order_id"],
                    "canal": "cli", "remitente_id": "terminal-1"}
        resultado = self.operar("pedido.consultar", consulta)
        self.assertEqual(resultado["data"]["order_id"], consulta["pedido_id"])
        self.assertEqual(resultado["data"]["text"], datos_creacion()["texto"])
        self.assertEqual(resultado["data"]["status"], "recibido")
        for cambio in ({"remitente_id": "otro"}, {"canal": "whatsapp"},
                       {"pedido_id": str(uuid4())}):
            with self.subTest(cambio=cambio):
                ausente = self.operar("pedido.consultar", {**consulta, **cambio})
                self.assertEqual(ausente["error"]["code"], "ORDER_NOT_FOUND")
        self.assertTrue(self.proceso.is_alive())

    def test_conflicto_de_contenido_no_mata_al_hijo_ni_cambia_el_pedido(self):
        """Comprueba el error específico y una consulta válida posterior.

        Returns:
            None: Verifica conflicto de idempotencia y conservación del contenido.

        Raises:
            AssertionError: Si se informa otro error o se reemplaza el pedido.
        """
        creado = self.operar("pedido.crear", datos_creacion())
        conflicto = self.operar(
            "pedido.crear", {**datos_creacion(), "texto": "Tres bolsas de cemento"}
        )
        self.assertEqual(conflicto["error"]["code"], "IDEMPOTENCY_CONFLICT")
        self.assertFalse(conflicto["error"]["retryable"])
        consulta = self.operar("pedido.consultar", {
            "pedido_id": creado["data"]["order_id"],
            "canal": "cli", "remitente_id": "terminal-1",
        })
        self.assertEqual(consulta["data"]["text"], datos_creacion()["texto"])
        self.assertTrue(self.proceso.is_alive())

    def test_payloads_invalidos_y_operacion_desconocida_no_detienen_la_atencion(self):
        """Comprueba errores controlados antes de una solicitud correcta.

        Returns:
            None: Verifica INVALID_PAYLOAD y UNKNOWN_COMMAND con mensaje útil.

        Raises:
            AssertionError: Si una entrada inválida termina el hijo o se acepta.
        """
        for operacion, payload in [("pedido.crear", {}), ("pedido.consultar", {}),
                                   ("pedido.crear", None), ("pedido.crear", "texto"),
                                   ("pedido.crear", {**datos_creacion(), "conexion": None})]:
            with self.subTest(operacion=operacion, payload=payload):
                respuesta = self.operar(operacion, payload)
                self.assertEqual(respuesta["error"]["code"], "INVALID_PAYLOAD")
        desconocida = self.operar("no.existe", {})
        self.assertEqual(desconocida["error"]["code"], "UNKNOWN_COMMAND")
        self.assertTrue(desconocida["error"]["message"])
        self.assertTrue(self.operar("pedido.crear", datos_creacion())["ok"])
        self.assertTrue(self.proceso.is_alive())


class OperationResolverTests(unittest.TestCase):
    def test_error_sql_no_expone_detalles_internos(self):
        """Comprueba sanitización de un fallo de SQLite en el límite IPC.

        Returns:
            None: Verifica error público correlacionado sin SQL privado.

        Raises:
            AssertionError: Si se filtra el detalle del almacenamiento.
        """
        conexion = Mock()
        conexion.execute.side_effect = sqlite3.OperationalError("SQL PRIVADO DE PRUEBA")
        respuesta = resolver_solicitud(conexion, {
            "operation_id": "op-1", "operation": "catalogo.listar", "payload": {},
        })
        self.assertEqual(respuesta["operation_id"], "op-1")
        self.assertFalse(respuesta["ok"])
        self.assertIsNone(respuesta["data"])
        self.assertEqual(respuesta["error"]["code"], "INTERNAL_ERROR")
        self.assertNotIn("SQL PRIVADO", respuesta["error"]["message"])

    def test_sobre_sin_identificadores_se_rechaza(self):
        """Comprueba el contrato de los campos obligatorios del sobre interno.

        Returns:
            None: Verifica el KeyError documentado para sobres incompletos.

        Raises:
            AssertionError: Si se acepta un sobre sin correlación u operación.
        """
        for solicitud in ({}, {"operation_id": "op-1"}):
            with self.subTest(solicitud=solicitud), self.assertRaises(KeyError):
                resolver_solicitud(Mock(), solicitud)


class AsyncOrderOperationTests(unittest.IsolatedAsyncioTestCase):
    async def test_creaciones_concurrentes_por_puente_recuperan_un_mismo_pedido(self):
        """Integra envíos async, lector, spawn e idempotencia de SQLite.

        Returns:
            None: Verifica resultados iguales con identificadores IPC independientes.

        Raises:
            AssertionError: Si se duplican pedidos o se cruzan respuestas.
        """
        with tempfile.TemporaryDirectory(prefix="async-orders-test-") as carpeta:
            recursos = await asyncio.to_thread(
                iniciar_persistencia, Path(carpeta) / "pedidos.sqlite3"
            )
            proceso, solicitudes, respuestas = recursos
            pendientes = {}
            lector = asyncio.create_task(recibir_respuestas(proceso, respuestas, pendientes))
            try:
                resultados = await asyncio.wait_for(asyncio.gather(*[
                    enviar_solicitud(proceso, solicitudes, pendientes,
                                     "pedido.crear", datos_creacion())
                    for _ in range(3)
                ]), 3)
                self.assertTrue(all(r["ok"] for r in resultados))
                self.assertEqual(len({r["operation_id"] for r in resultados}), 3)
                self.assertTrue(all(r["data"] == resultados[0]["data"] for r in resultados))
                consulta = await enviar_solicitud(
                    proceso, solicitudes, pendientes, "pedido.consultar",
                    {"pedido_id": resultados[0]["data"]["order_id"],
                     "canal": "cli", "remitente_id": "terminal-1"},
                )
                self.assertTrue(consulta["ok"])
                self.assertEqual(consulta["data"]["text"], datos_creacion()["texto"])
                self.assertEqual(pendientes, {})
            finally:
                lector.cancel()
                await asyncio.gather(lector, return_exceptions=True)
                await asyncio.to_thread(cerrar_persistencia, *recursos)


if __name__ == "__main__":
    unittest.main()
