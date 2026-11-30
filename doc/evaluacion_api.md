# Evaluación inicial de Gemini

**Issue:** #3. Fecha: 29 de noviembre de 2026.

## Decisión

El alumno eligió API externa para reducir la instalación y evaluación de inferencia local durante el plazo del final. Se comprobó acceso a Gemini y se eligió `gemini-3.5-flash-lite` como modelo inicial después de consultar los modelos disponibles en la cuenta y ejecutar dos extracciones reales.

La aprobación docente continúa pendiente de la presentación prevista para el martes 1 de diciembre. Esta evaluación es preparatoria y no equivale a aprobar la arquitectura ni completar el sistema.

## Configuración y límites

- Proveedor: Gemini Developer API, endpoint oficial HTTPS.
- Modelo explícito: `gemini-3.5-flash-lite`; se conserva en configuración para evitar un alias que cambie sin revisión.
- Clave: `GEMINI_API_KEY` en `.env`, excluido de Git. No se imprime ni se incorpora a resultados.
- Timeout de red: 60 segundos; concurrencia de evaluación: 1.
- Máximo solicitado de salida: 2.048 tokens; una solicitud por caso, sin reintentos automáticos.
- Entrada: dos mensajes ficticios. Salida: JSON Schema con `items` y `unparsed_fragments`, más comprobación local de su estructura.

La API extrae menciones, cantidades y unidades. La resolución de variantes, precios y confirmación permanecen a cargo del código del dominio. El script no accede a pedidos de clientes ni ejecuta acciones sobre ellos.

## Resultados observados

| Caso | Entrada | Extracción resumida | Latencia |
|---|---|---|---:|
| Claro | Dos bolsas de cemento de 50 kg | cemento de 50 kg; cantidad 2; bolsa | 1,362 s |
| Ambiguo | Tres cintas aisladoras | cintas aisladoras; cantidad 3; unidad | 1,894 s |

Ambas respuestas terminaron normalmente y respetaron la estructura solicitada. No agregaron marca ni color al caso ambiguo. Esto preserva la información necesaria para que el catálogo detecte variantes y solicite selección; esa validación de negocio todavía no está integrada.

La API reportó 185 tokens totales en el primer caso y 205 en el segundo. Los datos completos están en [resultado_gemini.json](resultado_gemini.json). No se deduce de esos metadatos que el costo sea cero: facturación y cuotas dependen del proyecto del usuario.

Las latencias incluyen el viaje de red y la respuesta de la API en esta ejecución. Dos casos no permiten establecer precisión general, comportamiento bajo carga ni disponibilidad durante el examen. No se probó todavía integración con Celery, TCP o SQLite.

## Reproducir la prueba

Desde la raíz del repositorio, completar `.env` sin compartir su contenido:

```dotenv
GEMINI_API_KEY=tu_clave_real
GEMINI_MODEL=gemini-3.5-flash-lite
GEMINI_TIMEOUT_SECONDS=60
```

Ejecutar:

```bash
python3 scripts/probar_gemini.py --help
python3 scripts/probar_gemini.py --list-models
python3 scripts/probar_gemini.py
```

Solo este script de evaluación lee `.env` directamente, con líneas simples `NOMBRE=valor`, sin ejecutar su contenido ni expandir variables. La CLI principal conserva su configuración documentada en INSTALL.md. La clave se envía en una cabecera al endpoint oficial y no en la URL.

La ejecución sin `--list-models` hace dos llamadas de generación, consume la cuota/facturación de la cuenta y reemplaza `doc/resultado_gemini.json` con la nueva evidencia. Un error HTTP se informa por su código sin volcar respuestas sin filtrar. Una denegación de cuota, un modelo no disponible o una respuesta incompleta requiere revisión; el script no cambia de modelo ni reintenta silenciosamente.

## Próximos pasos

1. Revisar esta decisión junto con la arquitectura en el Meet.
2. Agregar casos con cantidades faltantes, medidas, decimales y productos desconocidos a la evaluación integral.
3. Integrar el adaptador de IA y las tareas Celery en M2, manteniendo las validaciones de negocio separadas.

## Referencias oficiales

- [Modelos de Gemini](https://ai.google.dev/gemini-api/docs/models).
- [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite).
- [Salidas estructuradas](https://ai.google.dev/gemini-api/docs/structured-output).
- [GenerateContent](https://ai.google.dev/api/generate-content).
