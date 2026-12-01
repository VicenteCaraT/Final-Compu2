# Propuesta de final: sistema de pedidos de ferretería con IA

Propuesta de final de Computación II, pendiente de aprobación docente.

## 1. Problema

Una ferretería recibe pedidos informales con nombres distintos para un mismo producto, cantidades incompletas o variantes ambiguas. Transcribirlos exige consultar el catálogo y pedir aclaraciones, con riesgo de errores.

**Ejemplo:** «Dos bolsas de cemento de 50 kg y tres cintas aisladoras». El cemento puede identificarse; las cintas requieren aclarar el color si existen varias opciones.

## 2. Solución propuesta

Una aplicación en Python que recibe el texto, lo guarda y devuelve un identificador. Una tarea en segundo plano utiliza IA para extraer menciones, cantidades y unidades. El servidor valida contra un catálogo de 20 productos y presenta un pedido que el usuario puede corregir y confirmar.

La IA extrae información; el programa determina productos, precios y totales. La confirmación corresponde al usuario.

## 3. Componentes y justificación

| Componente | Función y motivo de elección |
|---|---|
| **CLI y `argparse`** | Enviar, consultar y configurar la aplicación mediante comandos; permiten demostrar el flujo sin depender de WhatsApp. |
| **Sockets TCP y JSON por línea** | Conectar varios clientes con un núcleo común. El protocolo define comandos, límites y correlación de respuestas; el futuro adaptador usaría esa misma frontera. |
| **Servidor `asyncio`** | Coordinar conexiones concurrentes mientras esperan I/O. Las llamadas bloqueantes se llevan a hilos auxiliares para mantener disponible el event loop. |
| **Proceso de persistencia e IPC** | Un hijo administra SQLite; recibe operaciones por una cola y responde por otra. Aísla el almacenamiento de la atención de red. |
| **SQLite** | Conservar catálogo y pedidos con transacciones y restricciones; suficiente para una instancia pequeña. |
| **Celery y Redis** | Ejecutar interpretaciones fuera del manejador TCP. Redis transporta tareas y resultados; los workers pueden funcionar en otros procesos o equipos. |
| **API externa de Gemini** | Extraer información de redacciones variadas sin instalar un modelo local. Requiere conexión y manejo de tiempos y errores. |
| **Docker Compose** | Coordinar servicios y checks de salud; conservar datos en volúmenes al reemplazar contenedores. |

Un hilo dedicado sería una alternativa más simple para SQLite. El proceso se elige por aislamiento y responsabilidad única, aceptando el costo de IPC; SQLite no exige multiproceso.

## 4. Arquitectura objetivo

```mermaid
flowchart TD
    C[Cliente CLI] <-->|TCP: JSON por línea| S[Servidor asyncio]
    S <-->|IPC: dos colas locales| P[Proceso de persistencia]
    P <--> DB[(SQLite)]
    S <-->|Publicación y consulta de resultados| R[(Redis)]
    R -->|Tareas| W[Workers Celery]
    W <-->|HTTPS| G[API de Gemini]
    W -->|Resultados| R
    A[Adaptador WhatsApp: condicionado] -.->|Cliente TCP| S
```

El worker devuelve la extracción; el servidor valida y guarda mediante IPC. El worker no accede directamente a SQLite.

**Concurrencia:** varios clientes progresan mientras esperan I/O. **Procesos independientes:** servidor y persistencia se ejecutan separados; SQLite serializa operaciones. **Distribución prevista:** Celery permite interpretar pedidos fuera del servidor, con concurrencia limitada. La aceptación no espera a la IA.

## 5. Requisitos y avance real

**Obligatorios implementados:** sockets con múltiples clientes, IPC, I/O asíncrona y parseo de argumentos. **Obligatorio pendiente:** integrar Celery como cola de tareas distribuidas; Redis ya está desplegado.

- **Funciona:** creación y consulta, catálogo, idempotencia, cierre coordinado y Docker. Los pedidos permanecen en `recibido`.
- **Verificado:** 92 tests Python en la última ejecución y pruebas separadas de persistencia al recrear contenedores.
- **Evaluado:** Gemini respondió correctamente en estructura a dos casos aislados; todavía no está integrado.
- **Falta:** Celery, extracción integrada, validación de productos, corrección, totales y confirmación.

## 6. Consistencia y alcance

Cada solicitud TCP, operación IPC y pedido tiene su propio identificador. Una clave de idempotencia evita duplicar la misma creación al reintentar. Las colas y esperas tienen límites.

Se plantea un núcleo en red interna confiable, catálogo pequeño y revisión humana. Stock, pagos, facturación, voz e imágenes quedan fuera del alcance inicial.

WhatsApp se propone mediante FastAPI y la API oficial de Meta. La cuenta de prueba está restringida y no hubo intercambio de mensajes. Se solicita acordar su postergación y priorizar el flujo completo por consola.

## 7. Presentación y acuerdos pendientes

**Demo:** salud → crear → consultar → reintentar sin duplicar → recuperar tras recrear contenedores. Los comandos están en [INSTALL.md](../INSTALL.md).

**Consultar:** aprobación de arquitectura y alcance, justificación de TCP e IPC, tratamiento de WhatsApp y fecha de revisión. Para rendir el 15/12 se requiere código completo y aprobado una semana antes; acordar una revisión con margen para cumplir el 8/12.

## 8. Acuerdos docentes

| Dato | Registro |
|---|---|
| Fecha y docente | Pendiente |
| Aprobación y observaciones de arquitectura | Pendiente |
| Alcance acordado y tratamiento de WhatsApp | Pendiente |
| Fecha de revisión de la versión completa | Pendiente |

Las decisiones de diseño se justifican en [INFO.md](../INFO.md); el protocolo, los estados y los formatos se detallan en [diseño y contratos](diseno_y_contratos.md). Todo cambio de requisitos se registrará en Git.
