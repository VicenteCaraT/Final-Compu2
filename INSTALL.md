# Instalación y ejecución

## Estado actual

Servidor TCP con `asyncio`, cliente de consola, framing JSON por línea y consulta de salud disponibles. SQLite e IPC se integrarán en #7 y #8. Por ahora enviar o consultar un pedido devuelve `DEPENDENCY_UNAVAILABLE`: no se guarda ni se inventa un pedido.

## Requisitos e instalación

Python 3.11 o superior, Git y soporte de `venv`. La ejecución y las pruebas actuales usan únicamente la biblioteca estándar. `setuptools` es la herramienta de empaquetado; Redis, Celery, FastAPI y el proveedor de IA se incorporarán en sus issues.

```bash
git clone git@github.com:VicenteCaraT/Final-Compu2.git
cd Final-Compu2
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Si ya está clonado, partir de la carpeta del repositorio. No es necesario instalar paquetes en el Python del sistema. Si el soporte de `venv` falta, instalar el paquete correspondiente de la distribución.

## Probar la comunicación

En una terminal, desde el entorno activado:

```bash
pedidos servidor --host 127.0.0.1 --port 9000
```

En otra terminal, con su entorno activado:

```bash
pedidos cliente --host 127.0.0.1 --port 9000 salud
pedidos cliente --host 127.0.0.1 --port 9000 enviar "Dos bolsas de cemento de 50 kg"
pedidos cliente --host 127.0.0.1 --port 9000 consultar 11111111-1111-4111-8111-111111111111
```

`salud` devuelve JSON con `ok: true`, transporte TCP y persistencia pendiente. Los otros dos comandos prueban el transporte de solicitudes reales, pero devuelven `ok: false` porque todavía falta persistencia.

El cliente imprime la clave de idempotencia de `enviar` en stderr. Cuando se integre persistencia, un reintento de la misma acción deberá reutilizarla con `enviar "..." --idempotency-key CLAVE`. Cada solicitud tiene además su propio `request_id` para correlacionar la respuesta.

Las opciones de conexión del cliente van antes del subcomando `salud`, `enviar` o `consultar`. Las acciones de corrección/confirmación se incorporarán en #13.

El servidor se detiene con Ctrl+C o SIGTERM en Linux. Cierra el listener y cancela las conexiones activas; la espera de tareas de negocio y el cierre completo de todos los servicios se ampliarán en #17.

## Ayuda y configuración

```bash
pedidos --help
pedidos servidor --help
pedidos cliente --help
pedidos cliente enviar --help
pedidos servidor --mostrar-config
pedidos cliente --mostrar-config
pedidos servidor --idle-timeout 30 --max-connections 10 --mostrar-config
```

`--mostrar-config` no abre sockets ni SQLite. La ruta SQLite se conserva como configuración para #7/#8; el servidor TCP actual no abre ese archivo.

La precedencia es argumentos CLI, entorno y valores predeterminados. `.env` no se carga automáticamente. Bash permite cargar un archivo local revisado:

```bash
cp .env.example .env
set -a
source .env
set +a
pedidos servidor --mostrar-config
```

Para cambiar un solo valor:

```bash
PEDIDOS_PORT=9100 pedidos servidor --mostrar-config
```

## Códigos de salida

- `0`: configuración, ayuda, respuesta satisfactoria o cierre normal por señal manejada.
- `1`: error de conexión, timeout, protocolo o respuesta `ok: false` del servidor.
- `2`: argumentos inválidos o acción obligatoria ausente.
- `130`: interrupción por Ctrl+C cuando la maneja el punto de entrada como KeyboardInterrupt.

Los puertos deben estar entre 1 y 65535. Los timeouts deben ser finitos y positivos; `--max-connections` debe ser un entero positivo.

## Ejecutar y probar sin instalar

Desde la raíz del repositorio:

```bash
PYTHONPATH=src python3 -m pedidos servidor
PYTHONPATH=src python3 -m pedidos cliente salud
```

Son comandos para terminales distintas. Las pruebas se ejecutan con:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Necesitan permiso para crear sockets locales; no requieren internet ni servicios externos. Ver [verificación de TCP](doc/verificacion_tcp.md).

## Etapas siguientes

SQLite corresponde a #7, IPC a #8 y Docker Compose a #9. El flujo de interpretación y confirmación pertenece a M2. Docker, IA y WhatsApp no son necesarios para ejecutar el transporte actual.
