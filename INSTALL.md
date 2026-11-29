# Instalación y ejecución

## Estado actual

La base de la CLI está disponible: ayuda, argumentos, variables de entorno y consulta de configuración. Todavía no se abren sockets ni SQLite. Ejecutar servidor o cliente sin `--mostrar-config` informa esa situación y termina con código 2.

## Requisitos

Python 3.11 o superior, Git y soporte de `venv`. Esta etapa usa únicamente la biblioteca estándar en ejecución. `setuptools` es la herramienta de empaquetado; Redis, Celery, FastAPI y el proveedor de IA se incorporarán en sus issues.

## Clonar e instalar

```bash
git clone git@github.com:VicenteCaraT/Final-Compu2.git
cd Final-Compu2
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Si el repositorio ya está clonado, comenzar desde su carpeta y crear el entorno. En Linux, un error de `venv` puede indicar que falta el paquete correspondiente de la distribución. No es necesario instalar paquetes en el Python del sistema.

## Revisar los comandos disponibles

```bash
pedidos --help
pedidos servidor --help
pedidos cliente --help
pedidos servidor --mostrar-config
pedidos cliente --mostrar-config
pedidos servidor --host 127.0.0.1 --port 9100 --db-path data/demo.sqlite3 --mostrar-config
```

También se admite `python -m pedidos` dentro del entorno instalado. La configuración no crea directorios, bases de datos ni procesos.

## Configuración opcional del entorno

La CLI lee variables de entorno del proceso; no carga `.env` automáticamente. En Bash se puede cargar el ejemplo así, luego de copiarlo y revisar su contenido:

```bash
cp .env.example .env
set -a
source .env
set +a
pedidos servidor --mostrar-config
```

No cargar archivos `.env` de fuentes desconocidas mediante `source`, ya que Bash interpreta su contenido. Para una prueba puntual basta con:

```bash
PEDIDOS_PORT=9100 pedidos servidor --mostrar-config
```

Los argumentos de la CLI tienen prioridad sobre el entorno; el entorno tiene prioridad sobre los valores predeterminados. Un puerto inválido o un timeout no positivo/no finito produce un error de argumentos y código de salida 2.

## Ejecutar sin instalar el paquete

Desde la raíz del repositorio:

```bash
PYTHONPATH=src python3 -m pedidos --help
PYTHONPATH=src python3 -m pedidos servidor --mostrar-config
```

## Etapas siguientes

La comunicación cliente-servidor corresponde a #6, SQLite a #7, IPC a #8 y Docker Compose a #9. Este documento se actualizará cuando cada servicio pueda ejecutarse realmente.
