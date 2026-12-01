# Decisiones de diseño

La [propuesta](doc/propuesta_final.md) describe el problema, la arquitectura y las responsabilidades; los [contratos](doc/diseno_y_contratos.md) detallan el protocolo. La aprobación docente del tema y del alcance sigue pendiente.

## Acceso común mediante TCP

La CLI y el futuro adaptador de WhatsApp utilizan el mismo núcleo para enviar pedidos y consultar estados. Así se concentra el negocio y se ejercitan framing, correlación, límites y conexiones concurrentes. HTTP sería una alternativa razonable; la frontera TCP se presenta para revisión docente.

## Asyncio y operaciones bloqueantes

El servidor espera principalmente I/O. Las corrutinas permiten atender varias conexiones sin dedicar un hilo a cada una. Las esperas bloqueantes de las colas se ejecutan mediante `asyncio.to_thread`; se aplicará el mismo criterio a las llamadas de Celery. Los hilos auxiliares evitan bloquear el event loop, pero no convierten la inferencia en paralelismo de CPU.

## SQLite y proceso de persistencia

Una instancia y un catálogo pequeño justifican SQLite. Un proceso hijo, iniciado con `spawn`, es propietario de la conexión y atiende operaciones serializadas mediante dos colas acotadas. Las transacciones guardan conjuntamente el pedido y la operación idempotente; las restricciones únicas impiden duplicados.

Un hilo dedicado sería más simple para esta escala. Se elige el proceso por aislamiento y responsabilidad única, aceptando el costo de IPC y la necesidad de gestionar su fallo y cierre. SQLite no exige multiproceso ni se afirma que este diseño sea más rápido. Una base cliente-servidor sería una alternativa si se necesitaran varios coordinadores.

## IPC local y tareas distribuidas

Las colas de `multiprocessing` resuelven operaciones cortas de almacenamiento entre procesos locales. Celery y Redis ejecutarán interpretaciones más lentas en workers independientes. Los workers devolverán extracciones; el servidor validará y guardará por IPC. La aceptación no esperará la interpretación.

El trabajo pendiente incluye asociar tareas, controlar estados, tiempos y fallos y evitar aplicar resultados repetidos. No se promete ejecución exactamente una vez ni recuperación automática completa entre SQLite y Redis.

## Datos y confirmación

Los precios se almacenan en centavos; las cantidades viajarán como strings decimales y los cálculos utilizarán aritmética decimal. El catálogo aporta precios e identificadores. La revisión esperada permitirá detectar ediciones concurrentes. La confirmación será explícita e idempotente, con validación transaccional; esas operaciones todavía están pendientes de implementación.

## IA mediante API externa

Se eligió Gemini para evitar instalar y evaluar un modelo local en el equipo. Esto introduce conexión, credenciales, cuota/costo y dependencia del proveedor. El modelo inicial evaluado es `gemini-3.5-flash-lite`, configurable mediante entorno.

La evaluación del 29/11/2026 produjo dos extracciones con estructura válida: «Dos bolsas de cemento de 50 kg» en 1,362 segundos y «Tres cintas aisladoras» en 1,894 segundos. La [evidencia JSON](doc/resultado_gemini.json) conserva las salidas. Son dos casos aislados y no miden precisión general. El programa principal todavía no llama al modelo.

La prueba utiliza JSON Schema, timeout de 60 segundos y hasta 2.048 tokens de salida. El contrato admite datos faltantes y mantiene precios y confirmación fuera del modelo. Su estructura y su significado se validarán por separado. Las instrucciones para repetir la prueba están en [INSTALL.md](INSTALL.md#evaluación-aislada-de-gemini).

## WhatsApp y límites del alcance

La API oficial de Meta se propone mediante un adaptador FastAPI que use el mismo protocolo TCP. La prueba quedó bloqueada por `131031: Business Account locked` y una restricción de cuenta que solicita verificar el negocio. No se logró intercambiar mensajes. Se pide al profesor acordar su postergación; todavía no existe autorización de ese recorte.

El núcleo permanece en una red interna confiable y no autentica los campos de actor que envía la CLI. Los reenvíos entrantes de WhatsApp usarían el identificador del mensaje para deduplicar; el envío de respuestas no garantiza entrega exactamente una vez. Stock, pagos, facturación, voz e interfaz web propia quedan fuera del alcance inicial.

## Despliegue y cierre

Compose ejecuta núcleo y Redis sin puertos publicados al host y mantiene SQLite y Redis en volúmenes. El núcleo se ejecuta con UID/GID 10001 y un proceso init. Redis está disponible, pero todavía no participa en el negocio.

El padre coordina el cierre de conexiones, lector IPC e hijo SQLite. El hijo ignora SIGINT para que Ctrl+C al grupo no interrumpa su espera en la cola y pueda recibir el centinela `None`. Las esperas de cierre son acotadas; el controlador puede forzar la salida si el hijo no responde.
