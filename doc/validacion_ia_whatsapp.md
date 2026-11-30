# Plan de viabilidad de IA y WhatsApp

**Estado:** pruebas iniciales de Gemini realizadas; acceso a WhatsApp pendiente. Ver [evaluación de API](evaluacion_api.md).

**Issues:** #3 y #4.  
**Fecha de preparación:** 29 de noviembre de 2026.

Este documento prepara las comprobaciones de dependencias externas. La implementación y las pruebas de código comenzarán tras la aprobación docente. No se incorporarán credenciales a documentos, capturas, commits ni issues.

## 1. Decisiones pendientes del alumno

- IA: el alumno eligió API externa; Gemini respondió a dos pedidos ficticios con el modelo `gemini-3.5-flash-lite`.
- Equipo definitivo para ejecutar la demostración.
- Acceso a una cuenta Meta Developers y al entorno de WhatsApp.
- Observaciones y aprobación de los docentes.

La suscripción a una aplicación de chat no se tomará como prueba de que existe una credencial o cuota de API. Tampoco se dará por disponible un número de prueba hasta comprobarlo en la cuenta.

## 2. Evaluación mínima del modelo

Después de elegir una alternativa candidata, ejecutar el mismo contrato con estos casos. Las cantidades y productos esperados son datos de prueba, no resultados obtenidos.

| Caso | Texto | Resultado esperado |
|---|---|---|
| Claro | Dos bolsas de cemento de 50 kg | Mención con variante 50 kg, cantidad 2 y unidad bolsa |
| Ambiguo | Tres cintas aisladoras | Mención conservada, cantidad 3; el catálogo decide entre variantes y pide selección |
| Cantidad faltante | Necesito cable de 2,5 | No convertir 2,5 en cantidad solicitada; dejar cantidad sin resolver |
| Decimal | Cinco metros y medio de cable de 2,5 | Cantidad 5.5 metros; conservar sección 2,5 en la mención |
| Negativo | Menos dos bolsas de cemento | No confirmar una cantidad inválida |
| Fuera de catálogo | Dos bicicletas | Extraer la mención; el dominio la marca desconocida |

Por ejecución registrar: fecha, proveedor/modelo y versión o etiqueta, equipo, parámetros, texto, salida, duración y resultado de validación. Empezar con los casos claro y ambiguo exigidos por #3; usar los demás para detectar riesgos antes de elegir.

La elección requiere salida validable, preservación de datos faltantes, latencia compatible con el timeout y ausencia de confirmaciones o precios generados por el modelo. Registrar fallos y no convertir una sola prueba favorable en una cifra de precisión general.

## 3. Acceso y prueba de WhatsApp

### Preparación

- [ ] Comprobar cuenta y acceso al producto de WhatsApp en Meta.
- [ ] Verificar recursos de prueba y destinatarios permitidos en esa cuenta.
- [ ] Identificar credenciales, identificadores y versión de API vigente mediante documentación oficial.
- [ ] Definir endpoint HTTPS público temporal y mantener privado el núcleo TCP.
- [ ] Verificar requisitos vigentes de suscripción, firma y envío/respuesta en el entorno utilizado.

### Prueba mínima, después de la aprobación

- [ ] Completar la verificación del webhook.
- [ ] Recibir un mensaje de texto enviado desde un teléfono autorizado.
- [ ] Verificar su autenticidad y extraer identificador externo y remitente.
- [ ] Enviar una respuesta de prueba por la API oficial.
- [ ] Registrar fecha y resultado con datos personales anonimizados.

Esta prueba comprueba conectividad, no el flujo completo de pedidos. Las pruebas de extremo a extremo corresponden a la milestone M3.

### Variables previstas

| Variable | Uso |
|---|---|
| `WHATSAPP_ACCESS_TOKEN` | Credencial de llamadas salientes |
| `WHATSAPP_PHONE_NUMBER_ID` | Identificador del número configurado |
| `WHATSAPP_VERIFY_TOKEN` | Valor propio para la verificación de suscripción |
| `META_APP_SECRET` | Verificación de autenticidad de eventos según Meta |
| `WHATSAPP_API_VERSION` | Versión explícita validada en la cuenta |
| `WHATSAPP_WEBHOOK_URL` | Dirección HTTPS de la demostración |

Son nombres propuestos para nuestra configuración, no una afirmación de que todas las cuentas ya estén habilitadas. La configuración de IA se definirá al elegir proveedor. `.env.example` se incorporará en la issue de estructura con valores vacíos o ficticios.

## 4. Registro de decisión

| Dependencia | Situación actual | Evidencia necesaria para cerrar |
|---|---|---|
| Modelo de IA | Gemini y gemini-3.5-flash-lite elegidos; dos pruebas reales satisfactorias | Evidencia en evaluacion_api.md y resultado_gemini.json; revisión/merge de los cambios y seguimiento de aprobación docente |
| WhatsApp | Acceso y recursos no comprobados | Envío y recepción real o acuerdo docente documentado de postergación |

Si Meta bloquea el acceso, registrar el impedimento y plantear el recorte al profesor; no cerrar #4 declarando una prueba simulada como real. La demostración de consola seguirá disponible cuando esté implementada.

## 5. Fuentes y biblioteca

- [Salidas estructuradas de Ollama](https://docs.ollama.com/capabilities/structured-outputs).
- [WhatsApp Business Platform](https://developers.facebook.com/documentation/business-messaging/whatsapp/overview/).
- Repositorio hermano `compu2_um_2026`: clases 19 a 24 para HTTP, asincronismo y tareas distribuidas.
