# Verificación del transporte TCP

**Issue:** #6. Fecha: 29 de noviembre de 2026.

Este documento conserva la evidencia de la etapa de transporte aislado. Desde #8, la CLI conecta el servidor con SQLite: salud informa `ready` y crear/consultar operan sobre datos persistidos. El handler sin recursos IPC se conserva para tests de transporte. Ver el comportamiento actual y las pruebas integradas en [verificación de IPC](verificacion_ipc.md).

## Comportamiento implementado

El servidor utiliza `asyncio.start_server`, una tarea por conexión y procesamiento secuencial de mensajes dentro de cada conexión. El formato es JSON UTF-8 terminado en LF, con límite de 65.536 bytes incluido el delimitador.

Los comandos disponibles son `sistema.salud`, `pedido.crear` y `pedido.consultar`. La salud comprueba el transporte y declara persistencia pendiente. Crear y consultar validan su sobre y responden `DEPENDENCY_UNAVAILABLE`; el backend real corresponde a #7/#8. No se guardan pedidos en memoria para simular persistencia.

El cliente usa `asyncio.open_connection`, limita el tiempo de conexión/escritura/lectura y verifica que la respuesta corresponda al identificador enviado. La limpieza puede añadir hasta un segundo al presupuesto de la solicitud. Un rechazo de conexión por capacidad utiliza `request_id: null`, porque todavía no se leyó una solicitud.

La espera de una trama completa está acotada por `--idle-timeout` (60 segundos inicialmente). Es un presupuesto por trama, no un contador que se reinicie por cada byte. La cantidad de conexiones admitidas se configura con `--max-connections` (20 inicialmente). Al excederla se responde `BUSY` y se cierra esa conexión.

## Pruebas automatizadas

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Resultado obtenido con Python 3.12.3 en Linux: **20 pruebas aprobadas**, ejecución de referencia de aproximadamente 0,31 segundos. No es un benchmark del rendimiento ni una garantía de duración en otros equipos.

Cobertura:

- Salud y correlación de solicitudes/respuestas.
- Tres clientes concurrentes: un handler de prueba espera un evento y otros dos reciben respuesta antes de liberarlo. No se añade un comando de demora al producto.
- Mensaje fragmentado entre escrituras y dos mensajes agrupados en una escritura.
- JSON inválido seguido de otro válido en la misma conexión y UTF-8 inválido.
- Límites con y sin LF; trama de tamaño exacto y cómputo en bytes UTF-8.
- EOF incompleto sin ejecución del handler.
- Timeout de lectura y de handler, con cancelación.
- Rechazo por capacidad y reutilización del lugar al desconectar.
- Errores honestos de persistencia pendiente.
- Cierre del servidor con una tarea activa y cancelación del handler.
- Timeout del cliente y rechazo de una respuesta con identificador distinto.
- Sobres inválidos, claves duplicadas, constantes JSON no estándar, estructura anidada incompatible y payloads inválidos.

Las pruebas usan puertos efímeros de localhost, eventos de sincronización y timeouts acotados. No requieren Meta, Redis, IA ni SQLite. El servidor permite inyectar un handler asíncrono para probar el transporte y conectar posteriormente las operaciones de dominio.

## Comprobación por CLI

Además de la suite se ejecutaron servidor y clientes en procesos independientes, con puerto local libre:

1. Arrancar `python -m pedidos servidor`.
2. Ejecutar `cliente salud`: respuesta satisfactoria.
3. Ejecutar `cliente enviar`: error de persistencia pendiente y clave de idempotencia visible.
4. Ejecutar `cliente consultar`: error de persistencia pendiente.
5. Enviar SIGTERM al proceso servidor: salida 0 sin traceback.

Esta comprobación valida los puntos de entrada reales y el manejo básico de señales. No prueba todavía el ciclo de vida de los procesos y workers futuros.

## Cierre de conexiones

El cierre detiene primero las nuevas conexiones, cancela y espera las tareas de clientes y finalmente espera el cierre del servidor. Cada writer se cierra con espera acotada; una cancelación o un error de cierre aborta su transporte y libera su registro. Esto evita esperar indefinidamente al listener mientras sus clientes siguen abiertos.

En esta etapa de #6 no se implementó el apagado de servicios adicionales. El cierre del proceso de persistencia se incorporó en #8 y se documenta en [verificación de IPC](verificacion_ipc.md); Redis y workers siguen pendientes de sus integraciones y de #17.

## Referencias

- Biblioteca de la materia: `clase_13_sockets_tcp/framing.py` y `clase_20_asyncio_red/eco_async.py`.
- [Streams de asyncio, Python 3.11](https://docs.python.org/3.11/library/asyncio-stream.html).
- [Tareas y timeouts de asyncio, Python 3.11](https://docs.python.org/3.11/library/asyncio-task.html#timeouts).
