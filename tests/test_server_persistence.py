"""Pruebas del enlace entre las solicitudes TCP y la persistencia IPC."""

import asyncio
from dataclasses import replace
from functools import partial
from pathlib import Path
from queue import Full
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from pedidos.client import make_request, send_request
from pedidos.config import ClientConfig, ServerConfig
from pedidos.persistence.bridge import recibir_respuestas
from pedidos.persistence.controller import iniciar_persistencia, cerrar_persistencia
from pedidos.protocol.messages import ProtocolError
from pedidos.server import TCPServer, dispatch_request


class DispatchPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_salud_sin_recursos_y_escritura_sin_dependencia(self):
        """Comprueba el diagnóstico y el rechazo de escrituras sin persistencia.

        Returns:
            None: Verifica el estado pendiente y la correlación del error.
        """
        solicitud = {"command": "sistema.salud", "request_id": "r-1"}
        self.assertEqual((await dispatch_request(solicitud))["persistence"], "pendiente")
        solicitud["command"] = "pedido.crear"
        with self.assertRaises(ProtocolError) as capturado:
            await dispatch_request(solicitud)
        self.assertEqual(capturado.exception.code, "DEPENDENCY_UNAVAILABLE")
        self.assertEqual(capturado.exception.request_id, "r-1")

    async def test_fallos_del_puente_permiten_reintento(self):
        """Comprueba los códigos públicos de saturación, timeout y desconexión.

        Returns:
            None: Verifica que los tres errores conserven request_id y retryable.
        """
        for fallo, codigo in [(Full(), "BUSY"), (TimeoutError(), "OPERATION_TIMEOUT"),
                              (ConnectionError(), "DEPENDENCY_UNAVAILABLE")]:
            with self.subTest(codigo=codigo):
                with patch("pedidos.server.enviar_solicitud", AsyncMock(side_effect=fallo)):
                    with self.assertRaises(ProtocolError) as capturado:
                        await dispatch_request(
                            {"command": "sistema.salud", "request_id": "r-2"},
                            object(), object(), {},
                        )
                self.assertEqual(capturado.exception.code, codigo)
                self.assertEqual(capturado.exception.request_id, "r-2")
                self.assertTrue(capturado.exception.retryable)

    async def test_error_del_hijo_conserva_codigo_y_mensaje(self):
        """Comprueba que un error de negocio llegue al cliente sin perder datos.

        Returns:
            None: Verifica mensaje, correlación y prohibición de reintento automático.
        """
        resultado = {"ok": False, "data": None, "error": {
            "code": "INTERNAL_ERROR", "message": "Error de almacenamiento", "retryable": False,
        }}
        with patch("pedidos.server.enviar_solicitud", AsyncMock(return_value=resultado)):
            with self.assertRaises(ProtocolError) as capturado:
                await dispatch_request({"command": "sistema.salud", "request_id": "r-3"},
                                       object(), object(), {})
        self.assertEqual(capturado.exception.code, "INTERNAL_ERROR")
        self.assertEqual(str(capturado.exception), "Error de almacenamiento")
        self.assertEqual(capturado.exception.request_id, "r-3")
        self.assertFalse(capturado.exception.retryable)

    async def test_comando_desconocido_no_se_envia_al_hijo(self):
        """Comprueba el rechazo local de un comando sin traducción definida.

        Returns:
            None: Verifica UNKNOWN_COMMAND y ausencia de solicitudes IPC.
        """
        with patch("pedidos.server.enviar_solicitud", AsyncMock()) as enviar:
            with self.assertRaises(ProtocolError) as capturado:
                await dispatch_request({"command": "otro", "request_id": "r-4"},
                                       object(), object(), {})
            enviar.assert_not_awaited()
        self.assertEqual(capturado.exception.code, "UNKNOWN_COMMAND")

    async def test_cancelacion_se_propaga(self):
        """Comprueba que cancelar una atención no se convierta en error de negocio.

        Returns:
            None: Verifica la propagación de CancelledError al servidor.
        """
        with patch("pedidos.server.enviar_solicitud", AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):
                await dispatch_request({"command": "sistema.salud", "request_id": "r-5"},
                                       object(), object(), {})


class TCPPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_tcp_sqlite_idempotencia_y_aislamiento(self):
        """Recorre sockets, puente, proceso y SQLite con solicitudes reales.

        Returns:
            None: Verifica salud, creación, reintento, conflicto y consulta por propietario.
        """
        with tempfile.TemporaryDirectory(prefix="tcp-persistence-") as carpeta:
            ruta = Path(carpeta) / "pedidos.sqlite3"
            recursos = await asyncio.to_thread(iniciar_persistencia, ruta)
            proceso, solicitudes, respuestas = recursos
            pendientes = {}
            lector = asyncio.create_task(recibir_respuestas(proceso, respuestas, pendientes))
            servidor = TCPServer(ServerConfig("127.0.0.1", 0, ruta), partial(
                dispatch_request, proceso=proceso, solicitudes=solicitudes, pendientes=pendientes,
            ))
            try:
                await servidor.start()
                cliente = ClientConfig("127.0.0.1", servidor.address[1], "terminal-1", 3.0)
                salud = await send_request(cliente, make_request(cliente, "sistema.salud", {}))
                self.assertTrue(salud["ok"])
                self.assertEqual(salud["data"]["persistence"], "ready")
                creacion = make_request(cliente, "pedido.crear", {"text": "Dos bolsas de cemento"},
                                        idempotency_key="accion-1")
                creado = await send_request(cliente, creacion)
                self.assertTrue(creado["ok"])
                self.assertEqual(creado["data"]["status"], "recibido")
                repetido = await send_request(cliente, make_request(
                    cliente, "pedido.crear", creacion["payload"], idempotency_key="accion-1",
                ))
                self.assertEqual(repetido["data"], creado["data"])
                conflicto = await send_request(cliente, make_request(
                    cliente, "pedido.crear", {"text": "Otro pedido"}, idempotency_key="accion-1",
                ))
                self.assertEqual(conflicto["error"]["code"], "IDEMPOTENCY_CONFLICT")
                self.assertFalse(conflicto["error"]["retryable"])
                consulta = {"order_id": creado["data"]["order_id"]}
                resultado = await send_request(cliente, make_request(cliente, "pedido.consultar", consulta))
                self.assertEqual(resultado["data"]["text"], creacion["payload"]["text"])
                self.assertEqual(resultado["data"]["order_id"], consulta["order_id"])
                otro = replace(cliente, sender_id="otro")
                ajeno = await send_request(otro, make_request(otro, "pedido.consultar", consulta))
                self.assertEqual(ajeno["error"]["code"], "ORDER_NOT_FOUND")
                self.assertFalse(pendientes)
            finally:
                await servidor.close()
                lector.cancel()
                await asyncio.gather(lector, return_exceptions=True)
                cerrado = await asyncio.to_thread(cerrar_persistencia, *recursos)
            self.assertTrue(cerrado)
