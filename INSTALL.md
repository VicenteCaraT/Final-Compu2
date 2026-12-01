# Instalación y ejecución

## Estado actual

Servidor TCP con `asyncio`, cliente de consola y persistencia SQLite disponibles. Un proceso hijo inicializa la base y atiende operaciones mediante dos colas IPC. Se pueden crear y consultar pedidos propios, repetir envíos sin duplicarlos y recuperar pedidos después de reiniciar. La interpretación con IA todavía no se ejecuta: el estado permanece en `recibido`.

## Requisitos e instalación

Python 3.11 o superior, Git y soporte de `venv`. La ejecución Python y sus tests actuales usan únicamente la biblioteca estándar. `setuptools` es la herramienta de empaquetado. Redis ya está incluido en Compose; Celery, FastAPI y la integración del proveedor de IA se incorporarán en sus etapas.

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
pedidos cliente --host 127.0.0.1 --port 9000 enviar "Dos bolsas de cemento de 50 kg" --idempotency-key demo-1
```

`salud` devuelve JSON con `ok: true`, `transport: "tcp"` y `persistence: "ready"` después de una operación IPC real. El envío devuelve `data.order_id`, `status: "recibido"` y `revision: 1`. Copiar ese `order_id` y consultar:

```bash
pedidos cliente --host 127.0.0.1 --port 9000 consultar UUID_DEL_PEDIDO
```

Reemplazar `UUID_DEL_PEDIDO` por el identificador recibido, no por el `request_id`. La consulta devuelve `order_id`, `status`, `revision`, `text` y `created_at`. Un identificador inexistente o de otro remitente produce `ORDER_NOT_FOUND`. Mantener el mismo `--sender-id` entre envío y consulta; por defecto es `terminal-1`.

El cliente imprime la clave de idempotencia de `enviar` en stderr. Si no se proporciona, genera una nueva. Para reintentar la misma acción, reutilizarla con el mismo texto y remitente: `enviar "..." --idempotency-key CLAVE`. La misma clave con contenido distinto produce `IDEMPOTENCY_CONFLICT`. Una nueva compra, aunque tenga el mismo texto, debe usar otra clave. Cada solicitud tiene además su propio `request_id` para correlacionar la respuesta.

Las opciones de conexión del cliente van antes del subcomando `salud`, `enviar` o `consultar`. Las acciones de corrección/confirmación se incorporarán en #13.

El servidor se detiene con Ctrl+C o SIGTERM dirigido al padre en Linux. Cierra el listener y las conexiones, cancela el lector de respuestas y envía el centinela `None` al hijo para que cierre SQLite. El hijo ignora SIGINT para que Ctrl+C en la terminal no interrumpa su espera en la cola. El apagado de workers y servicios futuros se ampliará en #17. Para comprobar durabilidad, reiniciar el servidor con la misma ruta y repetir la consulta.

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

`--mostrar-config` no abre sockets ni SQLite. Al ejecutar `servidor`, el hijo crea la base, las tablas, el catálogo y los alias si corresponde. La ruta predeterminada es `data/pedidos.sqlite3`, relativa al directorio de ejecución; puede cambiarse con `servidor --db-path RUTA`. No ejecutar dos servidores sobre el mismo archivo: esta versión contempla un único proceso propietario de SQLite.

La precedencia es argumentos CLI, entorno y valores predeterminados. `.env` no se carga automáticamente. Bash permite cargar un archivo local revisado. Crear `.env` desde el ejemplo solo si todavía no existe; conservar las claves y valores que ya se hayan guardado:

```bash
cp -n .env.example .env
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
- `1`: error de conexión, timeout, protocolo, persistencia o respuesta `ok: false` del servidor.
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

La suite actual tiene 92 tests. Necesitan permiso para crear sockets locales, procesos hijos y archivos SQLite temporales; no requieren internet ni servicios externos. La prueba de Ctrl+C al grupo utiliza señales POSIX y se omite fuera de esas plataformas. Cubren framing, concurrencia, correlación, límites, transacciones, idempotencia, consulta por propietario, recuperación tras reinicio y cierre por SIGTERM al padre y SIGINT al grupo.

## Ejecutar con Docker Compose

Con Docker Engine activo y Compose disponible:

```bash
docker compose up --build -d --wait
docker compose ps
docker compose exec nucleo pedidos cliente --host 127.0.0.1 salud
docker compose exec nucleo pedidos cliente --host 127.0.0.1 enviar "Dos bolsas de cemento" --idempotency-key demo-docker-1
docker compose exec nucleo pedidos cliente --host 127.0.0.1 consultar UUID_DEL_PEDIDO
```

Reemplazar `UUID_DEL_PEDIDO` por `data.order_id`. El núcleo y Redis mantienen sus datos en volúmenes nombrados; no publican puertos al host. El núcleo utiliza `/data/pedidos.sqlite3`, una base separada de la ejecución local. `docker compose down` conserva los volúmenes y permite verificar la consulta después de volver a levantar los servicios.

Compose interpola del entorno o `.env` únicamente los límites `PEDIDOS_IDLE_TIMEOUT` y `PEDIDOS_MAX_CONNECTIONS`. El host, puerto y ruta SQLite internos están fijados en `compose.yml`. Las claves API no se inyectan en los servicios actuales. Gemini es externo y su integración con el flujo de pedidos está pendiente; no hace falta una clave para ejecutar este núcleo.

Para ver logs: `docker compose logs --tail 50 nucleo redis`. Para detener: `docker compose stop`. Para retirar los contenedores conservando los volúmenes: `docker compose down`.

También puede ejecutarse `docker compose up --build` en primer plano. Para comprobar el volumen, crear un pedido, anotar su `order_id`, ejecutar `docker compose down`, volver a levantar con `docker compose up -d --wait` y repetir la consulta. No se agrega `--volumes` a `down`, de modo que los datos se conservan.

Se verificaron ambos servicios `healthy`, ausencia de puertos publicados, creación y consulta por CLI, idempotencia, cierre con código cero y recuperación de los datos de SQLite y Redis al recrear ambos contenedores. Estas comprobaciones de Docker se realizaron por separado de los 92 tests Python.

## Evaluación aislada de Gemini

El script `scripts/probar_gemini.py` lee directamente los pares simples de `.env`, sin ejecutar el archivo. Requiere `GEMINI_API_KEY`, `GEMINI_MODEL` y, opcionalmente, `GEMINI_TIMEOUT_SECONDS`. La clave real no se incorpora a Git ni se muestra en pantalla.

```bash
python3 scripts/probar_gemini.py --help
python3 scripts/probar_gemini.py
```

El segundo comando realiza dos llamadas reales, consume cuota o facturación y actualiza `doc/resultado_gemini.json`. Esta es una evaluación independiente: la aplicación todavía no interpreta los pedidos con IA. La decisión y la evidencia se resumen en [INFO.md](INFO.md#ia-mediante-api-externa).

## Etapas siguientes

SQLite (#7), IPC (#8) y Docker Compose (#9) están implementados. El flujo de interpretación con Gemini, tareas Celery, revisión y confirmación pertenece a M2. El núcleo también puede ejecutarse sin Docker mediante Python; IA y WhatsApp todavía no son necesarios para crear y consultar pedidos.
