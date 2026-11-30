# Decisiones de diseño del sistema de pedidos

**Estado:** actualizado para la consulta del 1/12/2026, con aprobación docente pendiente. M1 ya implementa TCP, CLI, persistencia por IPC y Docker; las decisiones de Celery, validación y canales externos siguen sujetas a integración y revisión. Gemini fue evaluado por separado y la cuenta de prueba de Meta está restringida.

## Problema y alcance

Se propone convertir pedidos informales de una ferretería en propuestas revisables mediante IA. El catálogo tendrá aproximadamente 20 productos y la confirmación será explícita. Primero se completará el flujo CLI y luego el adaptador de WhatsApp, sujeto a acceso al entorno de Meta.

La arquitectura general está en [doc/propuesta_final.md](doc/propuesta_final.md); sus contratos están en [doc/diseno_y_contratos.md](doc/diseno_y_contratos.md).

## TCP como acceso común

La CLI y el adaptador de WhatsApp serán clientes del mismo servidor TCP. Este límite mantiene una única implementación del negocio y permite demostrar conexiones concurrentes sin internet. FastAPI se utilizará únicamente para el webhook y las responsabilidades propias del canal.

Una API HTTP común sería una alternativa razonable para producción. Se propone TCP porque necesitamos controlar y explicar framing, conexión, errores y concurrencia, y porque constituye una frontera concreta entre adaptadores y dominio. Esta justificación se revisará con el profesor para evitar un socket meramente decorativo.

## Asyncio para conexiones y espera de resultados

El servidor espera principalmente I/O: clientes, respuestas de persistencia y resultados de tareas. Un event loop con corrutinas evita mantener un hilo por conexión. La extracción no se ejecutará en el manejador TCP.

Las APIs bloqueantes de colas locales y Celery se aislarán mediante hilos auxiliares con límites. Ni `asyncio` ni los hilos auxiliares convierten automáticamente la inferencia en procesamiento paralelo.

## Proceso de persistencia y SQLite

SQLite es suficiente para una instancia y un catálogo pequeño. Un proceso dedicado será el único propietario de su conexión; recibirá operaciones mediante IPC y mantendrá las escrituras serializadas y transaccionales.

Un hilo dedicado sería más simple para esta escala, y una base cliente-servidor facilitaría varios coordinadores. El proceso se propone para aislar almacenamiento y explicitar propietario, protocolo y cierre; añade costo de IPC y un punto de fallo que debemos manejar. No se afirma que SQLite exija multiproceso ni que esta alternativa sea más rápida.

No se compartirá un diccionario mutable como fuente de verdad. Las restricciones únicas y transacciones de SQLite protegerán idempotencia y confirmaciones; el aislamiento por proceso no reemplaza esas reglas.

## Dos tipos de cola

Las colas de `multiprocessing` comunican procesos locales con operaciones cortas de almacenamiento. Celery con Redis distribuye interpretaciones más lentas y limita la cantidad de tareas activas. No se usarán como mecanismos intercambiables.

Los workers podrán ejecutarse en otra máquina, pero inicialmente se desplegarán con Compose. No se agregarán pipelines de agentes ni orquestadores adicionales.

## Datos monetarios y revisiones

Los precios se almacenarán en centavos y las cantidades viajarán como strings decimales. Se calcularán subtotales con aritmética decimal y una regla de redondeo explícita. Las propuestas guardarán sus precios aplicados; un catálogo fijo simplifica el alcance inicial.

Las correcciones incluirán una revisión esperada. Así una transacción podrá detectar dos ediciones concurrentes. La confirmación será idempotente y nunca dependerá de una afirmación del modelo.

## IA local frente a API

| Alternativa | Ventajas para el proyecto | Costos y dependencias a comprobar |
|---|---|---|
| Modelo local | Sin credencial de API para inferencia; posible demo sin internet una vez instalado | Descarga, memoria, latencia en CPU y calidad en español |
| API de un proveedor | Menor instalación de inferencia en el equipo del alumno | Credencial, conexión, cuota/costo y dependencia del proveedor |

**Decisión del alumno:** utilizar una API externa. Se evaluó Gemini y se eligió `gemini-3.5-flash-lite` como modelo inicial, disponible para esta cuenta y probado con los casos claro y ambiguo. Los resultados se registran en [doc/evaluacion_api.md](doc/evaluacion_api.md). Dos pruebas satisfactorias no demuestran calidad general; la evaluación integral corresponde a M4.

Se inspeccionó el entorno de esta sesión: Ryzen 7 4700U de 8 CPU lógicas y aproximadamente 18 GiB de RAM total. No se encontró `ollama` ni `nvidia-smi` en PATH. Esto no demuestra ausencia de toda GPU ni garantiza que sea el equipo definitivo de la demo; solo orienta la evaluación. No se ejecutaron benchmarks ni se descargaron modelos.

El contrato de extracción es independiente del proveedor y admite nulos para información faltante. Se configura una sola integración real: Gemini mediante API HTTPS, con clave en `.env`, modelo explícito, timeout de 60 segundos y concurrencia inicial 1. La prueba usa JSON Schema y un límite de 2.048 tokens de salida. La integración con Celery corresponde a M2; el programa principal todavía no llama al modelo.

Ollama documenta salidas sujetas a JSON Schema y validación posterior. Eso permite evaluar una opción local, sin probar su calidad o latencia. La disponibilidad de esta función en servicios remotos debe verificarse por separado. [Documentación oficial de salidas estructuradas](https://docs.ollama.com/capabilities/structured-outputs).

## WhatsApp como adaptador y dependencia externa

La integración usará WhatsApp Business Platform. El intento de prueba en la cuenta del alumno quedó bloqueado por error 131031 y restricción que solicita verificación del negocio. No hubo intercambio de mensajes. Se consultará si puede quedar como ampliación condicionada; no se da esa postergación por aprobada. El webhook se verificará y el núcleo TCP permanecerá privado.

Los mensajes entrantes incluirán su identificador externo y remitente en el protocolo. La aceptación quedará persistida antes del acuse; los reenvíos reutilizarán esa aceptación. El adaptador enviará resúmenes y traducirá comandos simples de revisión y confirmación.

No se promete entrega exactamente una vez de respuestas salientes ni recuperación automática completa después de fallos. Se documentarán y probarán por separado deduplicación entrante, confirmación idempotente y envío de respuestas. [Documentación oficial de la plataforma](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/).

## Límites del despliegue

Una instancia de servidor, un proceso SQLite y concurrencia acotada de workers. La CLI representa terminales internas confiables; no hay cuentas de clientes comerciales ni acceso TCP público. Solo el adaptador recibirá tráfico externo y asociará mensajes autenticados de Meta con su remitente.

No se incorporarán pagos, stock, facturación, voz ni interfaz web propia antes de cerrar el alcance acordado.

## Preguntas para la revisión docente

1. ¿La frontera TCP común justifica el requisito de sockets?
2. ¿Se acepta el proceso de persistencia como uso de IPC, considerando la alternativa de un hilo?
3. ¿El alcance del modelo y el catálogo es adecuado?
4. ¿WhatsApp puede quedar condicionado a la prueba de acceso, con CLI como respaldo?
5. ¿Se mantiene la entrega del 8 de diciembre para la mesa del 15?
