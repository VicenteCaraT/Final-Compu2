# Plan de M1: núcleo TCP, CLI y persistencia por IPC

**Inicio:** 29 de noviembre de 2026.

**Fecha objetivo:** 2 de diciembre de 2026.

**Alcance:** issues #5 a #9. IA real corresponde a M2; WhatsApp a M3.

## Condición de entrada y estado

La aprobación docente y el cierre de contratos de M0 siguen sin constancia en el repositorio. El alumno solicitó empezar M1; se prepara una base técnica revisable sin registrar por ello aprobación del tema. Si los docentes cambian el alcance, se ajustarán código, contratos y planificación.

## Orden de trabajo

| Paso | Issue | Trabajo | Evidencia para darlo por terminado |
|---|---|---|---|
| 1 | #5 | Estructura Python, configuración y CLI con argparse | Instalación local, ayudas y configuración válida/errónea verificadas; primer commit técnico |
| 2 | #6 | Framing JSON por línea, servidor asyncio y cliente TCP | Tres clientes simultáneos; mensajes parciales/agrupados, desconexiones y errores controlados |
| 3 | #7 | Esquema SQLite y catálogo de aproximadamente 20 productos | Carga repetible, unicidad, transacciones y persistencia tras reinicio |
| 4 | #8 | Proceso hijo, colas IPC y coordinación de respuestas | Crear/consultar por TCP con SQLite solo en el hijo; errores por cola llena, timeout y caída del proceso |
| 5 | #9 | Dockerfile y Compose del núcleo y Redis | Arranque reproducible y persistencia en volumen; agregar worker/adaptador únicamente cuando existan |

Los pasos 2 y 3 dependen del paso 1 y pueden desarrollarse por separado; la integración IPC requiere ambos. Este plan los implementará en secuencia para facilitar la comprensión y los commits.

## Distribución de sesiones

- 29/11: estructura y CLI; revisión de comandos y preparación de framing.
- 30/11: servidor TCP, cliente y comprobación de concurrencia.
- 01/12: SQLite, catálogo y primera integración por IPC.
- 02/12: completar IPC, revisar errores e integrar contenedores.

Son objetivos sujetos a disponibilidad y revisión, no duraciones garantizadas. IPC es el punto de mayor riesgo; si requiere más tiempo, se revisará el cronograma antes de ampliar el alcance. La entrega del 8/12 se prioriza sobre mejoras.

## Estructura inicial

```text
Final-Compu2/
├── pyproject.toml
├── .env.example
├── INSTALL.md
├── INFO.md
├── README.md
├── doc/
└── src/pedidos/
    ├── __init__.py
    ├── __main__.py
    ├── cli.py
    ├── config.py
    ├── protocol/
    ├── domain/
    ├── persistence/
    ├── tasks/
    └── adapters/
```

Los subpaquetes identifican responsabilidades futuras; sus funciones se incorporarán en las issues correspondientes. No se presentan como componentes implementados.

## Resultado del paso 1

La CLI tendrá comandos `servidor` y `cliente`, con host y puerto configurables. El servidor también recibirá la ruta SQLite; el cliente, identificador de terminal y timeout. La opción `--mostrar-config` permitirá inspeccionar la configuración sin efectos externos.

La precedencia será argumentos CLI, entorno y valores predeterminados. Se validarán puertos, campos vacíos y timeouts. El `__main__` tendrá una guarda de entrada para que importar el paquete no ejecute servicios y para preparar el uso posterior de `spawn`.

En esta etapa ejecutar sin `--mostrar-config` informará que la red corresponde a #6, con salida 2. No se simularán conexiones ni pedidos guardados.

## Verificación del paso 1

Se construyó e instaló el paquete editable en un entorno virtual temporal con Python 3.12.3 y setuptools disponibles localmente, sin descargar dependencias. Se comprobaron 21 ejecuciones de la CLI: ayudas, valores predeterminados, precedencia CLI/entorno, puerto fuera de rango, timeout cero/no finito, campos vacíos, opciones desconocidas, configuración de entorno inválida y ejecución mediante `python -m pedidos`.

Resultado: las 21 comprobaciones pasaron. No se probaron todavía sockets, SQLite, IPC ni contenedores. El comando de instalación estándar de INSTALL.md puede descargar la herramienta de construcción cuando no esté disponible.

## Resultado del paso 2

Implementados servidor TCP asíncrono, cliente y framing JSON por LF. Se incorporan salud, envío y consulta; estas dos últimas operaciones informan persistencia pendiente hasta #8. La suite de transporte tiene 20 pruebas aprobadas y se comprobó la CLI en procesos separados, incluido SIGTERM. Ver [verificación TCP](verificacion_tcp.md).

## Resultado de los pasos 3 y 4

SQLite y el catálogo inicial están implementados. La integración de #8 conecta la CLI y TCP con un proceso hijo creado mediante `spawn`, dos colas acotadas y un mapa de futures correlacionados por `operation_id`. Solo el hijo abre SQLite durante la ejecución del servidor.

Se verificaron creación transaccional, reintentos idempotentes, conflicto por contenido distinto, consulta por propietario y persistencia tras reinicio. El cierre por SIGTERM al padre y Ctrl+C al grupo termina sin traceback; el hijo ignora SIGINT y recibe el centinela de cierre. La suite completa tiene 92 tests aprobados. Ver [verificación de IPC](verificacion_ipc.md).

El PR #27 de #8 está mergeado. Dockerfile y Compose se incorporan en el paso 5; la aprobación docente sigue pendiente de registro.

## Resultado del paso 5

Implementados Dockerfile y Compose para núcleo y Redis, con checks de salud y volúmenes nombrados. La imagen ejecuta el núcleo sin privilegios y no copia credenciales locales. No se publican puertos al host y no se incorporan workers o adaptadores sin punto de entrada.

Se verificaron arranque, conectividad, idempotencia y cierre normal. Ambos contenedores se recrearon y los datos de SQLite y Redis se recuperaron de sus volúmenes. Ver [verificación de Docker](verificacion_docker.md). El PR #28 de #9 está mergeado: los pasos técnicos de M1 están integrados. La aprobación docente del tema y del alcance sigue pendiente y se revisará en la consulta del 1/12.

## Comprobaciones de cierre de M1

- Enviar y consultar un pedido desde la CLI a través del servidor TCP.
- Verificar que el pedido permanece después de reiniciar el núcleo.
- Mostrar en el sistema operativo el servidor y su proceso de persistencia.
- Explicar cómo se asocia cada respuesta IPC con su solicitud.
- Demostrar clientes concurrentes, límites y desconexiones sin esperas indefinidas.
- Ejecutar el núcleo mediante Compose con volumen SQLite.
- Mantener commits incrementales y actualizar las issues con evidencia real.

La interpretación todavía no se ejecutará. En M1 un pedido permanecerá en `recibido`; no se generará una extracción ficticia para aparentar el flujo de M2.

## Para practicar la defensa después del paso 1

1. Explicar cómo `argparse` convierte y valida los valores.
2. Cambiar el puerto mediante un argumento y mediante una variable de entorno.
3. Explicar por qué `--mostrar-config` no inicia el servidor.
4. Ubicar el punto de entrada y diferenciar configuración, transporte y reglas del dominio.
