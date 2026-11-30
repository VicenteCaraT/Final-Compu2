"""Pruebas de frontera y concurrencia con sockets reales en localhost."""

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import unittest
from uuid import uuid4

from pedidos.client import make_request, send_request
from pedidos.config import ClientConfig, ServerConfig
from pedidos.protocol.messages import ProtocolError, decode_message, encode_message, validate_request
from pedidos.protocol.streams import close_writer
from pedidos.server import TCPServer


class TCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        """Arranca un servidor TCP en puerto efímero y prepara el registro de clientes.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            Exception: Si falla la preparación de recursos; unittest ejecuta la limpieza registrada.
        """
        self.config = ServerConfig("127.0.0.1", 0, Path("unused.sqlite3"))
        self.server = await TCPServer(self.config).start()
        self.writers = []

    async def asyncTearDown(self):
        """Cierra servidor y clientes y comprueba que no queden conexiones ni tareas.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si quedan recursos activos después del cierre esperado.
        """
        await self.server.close()
        for writer in self.writers:
            await close_writer(writer)
        self.assertEqual(self.server.active_connections, 0)
        self.assertFalse(self.server._tasks)

    @property
    def client(self):
        """Construye la configuración de cliente apuntando al puerto efímero actual.

        Returns:
            ClientConfig: Configuración conectada al puerto efímero del servidor actual.
        """
        return ClientConfig("127.0.0.1", self.server.address[1], "terminal-test", 1.0)

    def request(self):
        """Genera una solicitud válida de salud con un request_id nuevo.

        Returns:
            dict: Solicitud de salud válida con UUID nuevo.
        """
        return make_request(self.client, "sistema.salud", {})

    async def connect(self):
        """Abre una conexión TCP real y registra su writer para limpiarlo al terminar.

        Returns:
            tuple: Reader y writer de la conexión TCP abierta.
        """
        reader, writer = await asyncio.open_connection(*self.server.address[:2])
        self.writers.append(writer)
        return reader, writer

    async def read(self, reader):
        """Lee una respuesta JSON por línea con un timeout de un segundo para el test.

        Args:
            reader (asyncio.StreamReader): Stream del que se leerá una respuesta.

        Returns:
            object: JSON decodificado de la línea recibida.

        Raises:
            TimeoutError: Si no llega una línea en un segundo.
            ValueError: Si la línea no contiene JSON válido.
        """
        return json.loads(await asyncio.wait_for(reader.readline(), 1))

    async def restart(self, *, handler=None, **changes):
        """Reinicia el servidor de prueba con otro handler o límites de configuración.

        Args:
            handler (Callable | None): Handler asíncrono alternativo, si se necesita.
            **changes (dict): Campos de ServerConfig que se reemplazarán para este escenario.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.
        """
        await self.server.close()
        config = replace(self.config, **changes)
        self.server = TCPServer(config) if handler is None else TCPServer(config, handler)
        await self.server.start()

    async def test_client_health_and_correlation(self):
        """Comprueba salud, estado de persistencia e identificador de la respuesta.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        request = self.request()
        result = await send_request(self.client, request)
        self.assertTrue(result["ok"])
        self.assertEqual(result["request_id"], request["request_id"])
        self.assertEqual(result["data"]["persistence"], "pendiente")

    async def test_three_clients_while_first_handler_waits(self):
        """Verifica que dos clientes respondan mientras un tercero mantiene su handler esperando.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        started = asyncio.Event()
        release = asyncio.Event()

        async def handler(request):
            """Retiene al cliente lento con un evento y responde a los demás inmediatamente.

            Args:
                request (dict): Solicitud que identifica al cliente lento o rápido.

            Returns:
                dict: Identificador del cliente atendido.
            """
            if request["actor"]["sender_id"] == "slow":
                started.set()
                await release.wait()
            return {"sender": request["actor"]["sender_id"]}

        await self.restart(handler=handler)
        slow_config = replace(self.client, sender_id="slow", timeout=2)
        slow = asyncio.create_task(send_request(slow_config, make_request(slow_config, "sistema.salud", {})))
        try:
            await asyncio.wait_for(started.wait(), 1)
            fast = await asyncio.wait_for(asyncio.gather(
                send_request(replace(self.client, sender_id="fast-1"), self.request()),
                send_request(replace(self.client, sender_id="fast-2"), self.request()),
            ), 1)
            self.assertTrue(all(x["ok"] for x in fast))
            self.assertFalse(slow.done(), "Los otros clientes deben responder antes de liberar al lento")
        finally:
            release.set()
            await slow

    async def test_fragmented_message(self):
        """Comprueba que una trama partida no se ejecute hasta recibir el delimitador.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        reader, writer = await self.connect()
        frame = encode_message(self.request())
        writer.write(frame[:17])
        await writer.drain()
        read = asyncio.create_task(reader.readline())
        try:
            await asyncio.sleep(0.02)
            self.assertFalse(read.done(), "No ejecutar una trama incompleta")
            writer.write(frame[17:])
            await writer.drain()
            self.assertTrue(json.loads(await asyncio.wait_for(read, 1))["ok"])
        finally:
            if not read.done():
                read.cancel()
                await asyncio.gather(read, return_exceptions=True)

    async def test_two_frames_in_one_write(self):
        """Verifica dos respuestas correlacionadas cuando una escritura agrupa dos mensajes.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        reader, writer = await self.connect()
        one, two = self.request(), self.request()
        writer.write(encode_message(one) + encode_message(two))
        await writer.drain()
        self.assertEqual((await self.read(reader))["request_id"], one["request_id"])
        self.assertEqual((await self.read(reader))["request_id"], two["request_id"])

    async def test_invalid_json_then_valid_message_same_connection(self):
        """Comprueba que JSON inválido produzca un error sin impedir la siguiente trama válida.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        reader, writer = await self.connect()
        writer.write(b'{bad json}\n' + encode_message(self.request()))
        await writer.drain()
        invalid = await self.read(reader)
        self.assertEqual(invalid["error"]["code"], "INVALID_JSON")
        self.assertIsNone(invalid["request_id"])
        self.assertTrue((await self.read(reader))["ok"])

    async def test_invalid_utf8(self):
        """Verifica que bytes UTF-8 inválidos reciban un error de protocolo controlado.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        reader, writer = await self.connect()
        writer.write(b'\xff\n')
        await writer.drain()
        self.assertEqual((await self.read(reader))["error"]["code"], "INVALID_JSON")

    async def test_oversized_frame_with_delimiter(self):
        """Comprueba rechazo y cierre de una trama que supera el límite contando su LF.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        await self.restart(max_frame_bytes=512)
        reader, writer = await self.connect()
        writer.write(b'x' * 512 + b'\n')
        await writer.drain()
        self.assertEqual((await self.read(reader))["error"]["code"], "MESSAGE_TOO_LARGE")
        self.assertEqual(await asyncio.wait_for(reader.read(), 1), b'')

    async def test_oversized_frame_without_delimiter(self):
        """Comprueba rechazo por tamaño aunque el cliente no haya enviado el delimitador.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        await self.restart(max_frame_bytes=512)
        reader, writer = await self.connect()
        writer.write(b'x' * 513)
        await writer.drain()
        self.assertEqual((await self.read(reader))["error"]["code"], "MESSAGE_TOO_LARGE")

    async def test_frame_boundary_counts_bytes_and_lf(self):
        """Verifica el límite exacto en bytes y el tamaño de caracteres UTF-8 multibyte.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        await self.restart(max_frame_bytes=512)
        reader, writer = await self.connect()
        request = self.request()
        frame = encode_message(request)
        # JSON acepta espacios finales: completar exactamente el límite de transporte.
        frame = frame[:-1] + b' ' * (512 - len(frame)) + b'\n'
        self.assertEqual(len(frame), 512)
        writer.write(frame)
        await writer.drain()
        self.assertTrue((await self.read(reader))["ok"])
        # La validación de envío también cuenta UTF-8, no caracteres.
        with self.assertRaises(ProtocolError):
            encode_message({"text": "á" * 300}, max_bytes=512)

    async def test_incomplete_eof_does_not_execute_handler(self):
        """Comprueba que cerrar una trama incompleta no ejecute la operación de negocio.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        calls = []

        async def handler(request):
            """Registra invocaciones para detectar una ejecución indebida de la trama incompleta.

            Args:
                request (dict): Solicitud que se registraría si el handler fuera invocado.

            Returns:
                dict: Objeto vacío si la llamada llega a ejecutarse.
            """
            calls.append(request)
            return {}

        await self.restart(handler=handler)
        reader, writer = await self.connect()
        writer.write(encode_message(self.request())[:-1])
        await writer.drain()
        writer.write_eof()
        self.assertEqual((await self.read(reader))["error"]["code"], "INVALID_JSON")
        self.assertEqual(calls, [])

    async def test_idle_timeout_closes_connection(self):
        """Verifica un error de timeout y cierre al no recibir una trama en plazo.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        await self.restart(idle_timeout=0.05)
        reader, _ = await self.connect()
        self.assertEqual((await self.read(reader))["error"]["code"], "OPERATION_TIMEOUT")
        self.assertEqual(await asyncio.wait_for(reader.read(), 1), b'')

    async def test_handler_timeout_and_cancellation(self):
        """Verifica que agotar el tiempo de operación cancele el handler pendiente.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        cancelled = asyncio.Event()

        async def handler(request):
            """Espera indefinidamente y registra en finally si fue cancelado.

            Args:
                request (dict): Solicitud recibida, sin uso en este escenario.

            Returns:
                None: La verificación o preparación finaliza sin devolver un valor.
            """
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        await self.restart(handler=handler, request_timeout=0.05)
        result = await send_request(self.client, self.request())
        self.assertEqual(result["error"]["code"], "OPERATION_TIMEOUT")
        self.assertTrue(cancelled.is_set())

    async def test_connection_limit_and_slot_release(self):
        """Comprueba BUSY por capacidad y admisión de otro cliente después de desconectar.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        await self.restart(max_connections=1)
        first_reader, first_writer = await self.connect()
        first_writer.write(encode_message(self.request()))
        await first_writer.drain()
        self.assertTrue((await self.read(first_reader))["ok"])
        rejected = await send_request(self.client, self.request())
        self.assertEqual(rejected["error"]["code"], "BUSY")
        await close_writer(first_writer)
        async with asyncio.timeout(1):
            while self.server.active_connections:
                await asyncio.sleep(0.01)
        self.assertTrue((await send_request(self.client, self.request()))["ok"])

    async def test_order_commands_do_not_fake_persistence(self):
        """Verifica que crear y consultar informen persistencia pendiente sin inventar resultados.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        for command, payload, key in [
            ("pedido.crear", {"text": "Dos bolsas de cemento"}, str(uuid4())),
            ("pedido.consultar", {"order_id": str(uuid4())}, None),
        ]:
            result = await send_request(self.client, make_request(self.client, command, payload, idempotency_key=key))
            self.assertFalse(result["ok"])
            self.assertEqual(result["error"]["code"], "DEPENDENCY_UNAVAILABLE")
            self.assertIsNone(result["data"])

    async def test_server_close_cancels_active_handler(self):
        """Comprueba que cerrar el servidor cancele un handler activo y cierre su conexión.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def handler(request):
            """Señala su inicio y registra su cancelación mientras espera un evento sin activar.

            Args:
                request (dict): Solicitud recibida, sin uso en este escenario.

            Returns:
                None: La verificación o preparación finaliza sin devolver un valor.
            """
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        await self.restart(handler=handler)
        reader, writer = await self.connect()
        writer.write(encode_message(self.request()))
        await writer.drain()
        await asyncio.wait_for(started.wait(), 1)
        await self.server.close()
        self.assertTrue(cancelled.is_set())
        self.assertEqual(await asyncio.wait_for(reader.read(), 1), b'')

    async def test_client_timeout_closes_its_socket(self):
        """Verifica que el timeout del cliente también cierre su conexión con un servidor silencioso.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        disconnected = asyncio.Event()

        async def silent(reader, writer):
            """Acepta datos sin responder y detecta el EOF enviado al cerrar el cliente.

            Args:
                reader (asyncio.StreamReader): Entrada que permite detectar el EOF del cliente.
                writer (asyncio.StreamWriter): Conexión que se cerrará en finally.

            Returns:
                None: La verificación o preparación finaliza sin devolver un valor.
            """
            try:
                await reader.read()
                disconnected.set()
            finally:
                await close_writer(writer)

        srv = await asyncio.start_server(silent, "127.0.0.1", 0)
        config = replace(self.client, port=srv.sockets[0].getsockname()[1], timeout=0.05)
        try:
            with self.assertRaises(TimeoutError):
                await send_request(config, self.request())
            await asyncio.wait_for(disconnected.wait(), 1)
        finally:
            srv.close()
            await srv.wait_closed()

    async def test_client_rejects_wrong_response_id(self):
        """Comprueba que el cliente rechace una respuesta asociada a otro request_id.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        async def wrong_id(reader, writer):
            """Devuelve una respuesta bien formada con un UUID distinto al de la solicitud.

            Args:
                reader (asyncio.StreamReader): Entrada de la solicitud del cliente.
                writer (asyncio.StreamWriter): Salida para la respuesta con identificador incorrecto.

            Returns:
                None: La verificación o preparación finaliza sin devolver un valor.
            """
            try:
                request = json.loads(await reader.readline())
                writer.write(encode_message({"version": 1, "request_id": str(uuid4()), "ok": True, "data": {}, "error": None}))
                await writer.drain()
            finally:
                await close_writer(writer)

        srv = await asyncio.start_server(wrong_id, "127.0.0.1", 0)
        try:
            with self.assertRaisesRegex(ProtocolError, "no corresponde"):
                await send_request(replace(self.client, port=srv.sockets[0].getsockname()[1]), self.request())
        finally:
            srv.close()
            await srv.wait_closed()


class MessageTests(unittest.TestCase):
    def request(self):
        """Crea un sobre válido de salud como base de las variantes de prueba.

        Returns:
            dict: Sobre válido utilizado como base de entradas defectuosas.
        """
        return make_request(ClientConfig('localhost', 9000, 'test', 1), 'sistema.salud', {})

    def test_malformed_envelopes_have_controlled_errors(self):
        """Comprueba errores de protocolo para sobres, campos y tipos incompatibles.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        bad = [None, [], {}, {**self.request(), 'version': True},
               {**self.request(), 'actor': []}, {**self.request(), 'command': []},
               {**self.request(), 'extra': 1}, {**self.request(), 'payload': []}]
        for request in bad:
            with self.subTest(request=request), self.assertRaises(ProtocolError):
                validate_request(request)

    def test_duplicate_keys_nonstandard_numbers_and_deep_json(self):
        """Verifica rechazo de claves duplicadas, NaN y estructuras anidadas incompatibles.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        for frame in [b'{"a":1,"a":2}', b'{"a":NaN}']:
            with self.subTest(frame=frame[:40]), self.assertRaises(ProtocolError):
                decode_message(frame)
        # Un array profundamente anidado tampoco es un sobre de solicitud.
        with self.assertRaises(ProtocolError):
            validate_request(decode_message(b"[" * 2000 + b"]" * 2000))

    def test_invalid_order_payload_and_missing_idempotency(self):
        """Comprueba rechazo de pedidos sin clave, identificadores inválidos y textos excesivos.

        Returns:
            None: La verificación o preparación finaliza sin devolver un valor.

        Raises:
            AssertionError: Si el comportamiento observado no coincide con el escenario verificado.
        """
        for message in [
            {**self.request(), 'command': 'pedido.crear', 'payload': {'text': 'hola'}},
            {**self.request(), 'command': 'pedido.consultar', 'payload': {'order_id': '123'}},
            {**self.request(), 'command': 'pedido.crear', 'idempotency_key': 'x', 'payload': {'text': 'x'*2001}},
        ]:
            with self.subTest(message=message), self.assertRaises(ProtocolError):
                validate_request(message)


if __name__ == '__main__':
    unittest.main()
