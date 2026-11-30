# Verificación de Docker y Compose

**Issue:** #9. **Milestone:** M1.

## Componentes actuales

- `Dockerfile`: Python 3.12 slim, instalación del paquete y ejecución del núcleo con UID/GID 10001. El directorio `/data` pertenece a ese usuario.
- `.dockerignore`: excluye credenciales locales, bases, entornos y archivos generados del contexto de construcción.
- `compose.yml`: núcleo y Redis 7.4 Alpine, cada uno con check de salud y volumen nombrado.

El núcleo sigue utilizando su proceso hijo y las colas IPC dentro del contenedor. Redis queda disponible para la integración de Celery en M2; todavía no existe un worker ni hay comunicación de negocio entre núcleo y Redis.

No hay puertos publicados al host. Los servicios comparten la red predeterminada de Compose y podrán encontrarse por sus nombres (`nucleo` y `redis`). `EXPOSE 9000` en la imagen no publica ese puerto en el host. La CLI se ejecuta con `docker compose exec`.

## Arranque y uso

Requisitos: Docker Engine activo y Docker Compose. La primera construcción necesita acceso al registro de imágenes y al índice de paquetes de Python.

Desde la raíz del repositorio:

```bash
docker compose up --build -d --wait
docker compose ps
docker compose exec nucleo pedidos cliente --host 127.0.0.1 salud
docker compose exec redis redis-cli ping
```

El núcleo debe informar `persistence: "ready"` y Redis debe responder `PONG`. `--wait` espera los checks de salud. También puede usarse `docker compose up --build` en primer plano, con clientes en otra terminal.

```bash
docker compose exec nucleo pedidos cliente --host 127.0.0.1 enviar "Dos bolsas de cemento" --idempotency-key demo-docker-1
docker compose exec nucleo pedidos cliente --host 127.0.0.1 consultar UUID_DEL_PEDIDO
```

Reemplazar `UUID_DEL_PEDIDO` por `data.order_id` del envío. Repetir el mismo envío con la misma clave y propietario debe devolver el mismo pedido.

## Configuración y servicios externos

Compose lee `.env` para interpolar `PEDIDOS_IDLE_TIMEOUT` y `PEDIDOS_MAX_CONNECTIONS`, con valores predeterminados 60 y 20. Las variables exportadas en la terminal tienen prioridad sobre `.env`. No se configura `env_file`: el archivo completo y las claves de API no se inyectan en los contenedores.

El host del núcleo se fija en `0.0.0.0`, el puerto interno en `9000` y SQLite en `/data/pedidos.sqlite3`. Los valores locales de esas tres variables en `.env` no sustituyen los de Compose. La CLI usa `--host 127.0.0.1` para conectarse desde el mismo contenedor al puerto interno.

Gemini es una API externa; no se ejecuta un modelo de IA local. Su evaluación está documentada por separado y todavía no forma parte del flujo de pedidos del contenedor. No se necesitan credenciales de Gemini o Meta para esta etapa.

## Volúmenes y persistencia

| Volumen lógico | Servicio | Datos |
|---|---|---|
| `pedidos_data` | `nucleo` | SQLite en `/data/pedidos.sqlite3` |
| `redis_data` | `redis` | Archivos de Redis en `/data`, con AOF habilitado |

Para comprobar durabilidad, crear un pedido y anotar su `order_id`. Luego:

```bash
docker compose down
docker compose up -d --wait
docker compose exec nucleo pedidos cliente --host 127.0.0.1 consultar UUID_DEL_PEDIDO
```

`down` elimina los contenedores y la red del proyecto, conservando sus volúmenes nombrados. La consulta debe recuperar el pedido anterior. Usar el mismo proyecto Compose y archivo de configuración entre ambas ejecuciones.

Para detener conservando los contenedores:

```bash
docker compose stop
```

Para revisar logs y procesos:

```bash
docker compose logs --tail 50 nucleo redis
docker compose top
```

## Disponibilidad y cierre

El check del núcleo ejecuta `cliente salud`, que recorre TCP, IPC y SQLite. El de Redis ejecuta `redis-cli ping`. Los checks tienen reintentos y timeouts. El núcleo no declara dependencia de Redis porque todavía no lo utiliza; esa dependencia se incorporará junto con Celery.

El servicio del núcleo usa `init: true` y dispone de 15 segundos de gracia de cierre. El servidor recibe SIGTERM y coordina el cierre de conexiones, lector IPC e hijo de persistencia. El comportamiento de Ctrl+C del servidor fuera de Docker se verifica en la suite de IPC.

## Evidencia realizada

Entorno: Docker 29.10.1 y Docker Compose v5.8.0, Linux.

Se ejecutó una prueba aislada con nombre de proyecto único y `--env-file /dev/null`, utilizando los valores predeterminados. Se verificó:

1. Validación con `docker compose config --quiet` y construcción de la imagen.
2. Arranque de núcleo y Redis con `up --build --wait`; ambos `healthy`.
3. Ausencia de puertos publicados al host.
4. Respuesta `PONG` y escritura de un valor en Redis.
5. Creación, consulta y reintento idempotente de un pedido real por CLI.
6. Detención de ambos contenedores con código cero.
7. Recreación de ambos contenedores, comprobando que sus identificadores cambiaron.
8. Recuperación del pedido y del valor de Redis desde los volúmenes anteriores.
9. Reintento idempotente después de la recreación y ausencia de traceback en logs del núcleo.

Al terminar se eliminaron exclusivamente el proyecto y los volúmenes temporales de esa prueba. No se usaron las bases locales del alumno. Además, la prueba inicial de la imagen verificó UID 10001 y ejecución sin `.env` en `/app`.

Estas comprobaciones de infraestructura son independientes de los 92 tests Python ya existentes. M2 todavía debe implementar tareas Celery, interpretación, revisión y confirmación. El cierre de #9 queda sujeto a revisión y merge del PR; no se registra por ello aprobación docente.
