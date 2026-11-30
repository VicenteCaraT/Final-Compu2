"""Sobre JSON y validación de los comandos disponibles en el transporte."""

import json
from uuid import UUID

MAX_FRAME_BYTES = 65_536
MAX_TEXT_LENGTH = 2_000


class ProtocolError(Exception):
    def __init__(self, code, message, *, request_id=None, retryable=False, close=False):
        """Crea un error con código, correlación, posibilidad de reintento y cierre.

        Args:
            code (str): Código estable que identifica el error.
            message (str): Descripción del error para el cliente.
            request_id (str | None): Identificador de la solicitud, si pudo obtenerse.
            retryable (bool): Indica si es razonable reintentar la operación.
            close (bool): Indica si el servidor debe cerrar la conexión después de responder.

        Returns:
            None: Inicializa los atributos del error.
        """
        super().__init__(message)
        self.code = code
        self.request_id = request_id
        self.retryable = retryable
        self.close = close


def response(request_id, *, data=None, error=None):
    """Construye el sobre común de respuesta satisfactoria o error.

    Relaciona la respuesta con request_id y conserva data y error mutuamente
    excluyentes, evitando exponer al cliente el objeto de excepción completo.

    Args:
        request_id (str | None): Identificador de la solicitud o None en rechazos previos a su lectura.
        data (dict | None): Datos que se incluirán si no hay error.
        error (ProtocolError | None): Error que se convertirá al formato público del protocolo.

    Returns:
        dict: Sobre con version, request_id, ok, data y error.
    """
    return {
        "version": 1,
        "request_id": request_id,
        "ok": error is None,
        "data": data if error is None else None,
        "error": None if error is None else {
            "code": error.code,
            "message": str(error),
            "retryable": error.retryable,
        },
    }


def encode_message(message, max_bytes=MAX_FRAME_BYTES):
    """Serializa un mensaje como JSON UTF-8 terminado en LF.

    Rechaza NaN e infinitos y comprueba el límite sobre bytes, incluido el LF.
    Una trama excesiva produce ProtocolError con indicación de cerrar.

    Args:
        message (object): Objeto compatible con JSON que se desea serializar.
        max_bytes (int): Tamaño máximo de la trama completa, incluido el LF.

    Returns:
        bytes: JSON UTF-8 terminado en un salto de línea.

    Raises:
        ProtocolError: Si la trama supera el máximo permitido.
        TypeError: Si el objeto contiene valores no serializables.
        ValueError: Si contiene números no estándar o referencias circulares.
    """
    frame = (json.dumps(message, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    if len(frame) > max_bytes:
        raise ProtocolError("MESSAGE_TOO_LARGE", "La trama supera el límite de bytes", close=True)
    return frame


def _unique_keys(pairs):
    """Reconstruye objetos JSON y rechaza claves repetidas para evitar ambigüedad.

    Args:
        pairs (list[tuple[str, object]]): Pares de un objeto durante la lectura JSON.

    Returns:
        dict: Objeto reconstruido sin claves repetidas.

    Raises:
        ValueError: Si una clave aparece más de una vez.
    """
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("clave JSON repetida")
        result[key] = value
    return result


def _reject_constant(value):
    """Rechaza constantes ajenas a JSON estándar, como NaN e Infinity.

    Args:
        value (str): Constante no estándar encontrada por el parser JSON.

    Raises:
        ValueError: Siempre: la constante no se admite en JSON estándar.
    """
    raise ValueError("constante JSON no válida")


def decode_message(frame):
    """Decodifica UTF-8 y JSON sin claves duplicadas ni constantes no estándar.

    Convierte errores de codificación, parseo o recursión en INVALID_JSON.
    La validación posterior determina si el objeto es un sobre de solicitud.

    Args:
        frame (bytes): Contenido de una trama recibida, incluido su LF si corresponde.

    Returns:
        object: Valor JSON decodificado, todavía sin validar como sobre de protocolo.

    Raises:
        ProtocolError: Si los bytes, el JSON o la profundidad de decodificación son inválidos.
    """
    try:
        return json.loads(frame.decode("utf-8"), object_pairs_hook=_unique_keys, parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise ProtocolError("INVALID_JSON", "Se requiere JSON válido en UTF-8, sin claves repetidas") from exc


def is_uuid(value):
    """Indica si el valor es un string UUID en su representación canónica.

    Args:
        value (object): Valor que se desea comprobar.

    Returns:
        bool: True si es un string UUID canónico; False en caso contrario.
    """
    if not isinstance(value, str):
        return False
    try:
        return str(UUID(value)) == value
    except ValueError:
        return False


def validate_request(message):
    """Valida sobre, actor y payload de los comandos actualmente disponibles.

    Admite salud, creación y consulta; exige idempotencia para crear y controla
    campos desconocidos y límites. Devuelve el mismo objeto si es válido o lanza
    ProtocolError, correlacionado cuando el request_id recibido es utilizable.

    Args:
        message (object): JSON decodificado que debería representar una solicitud.

    Returns:
        dict: La misma solicitud después de validar su sobre y payload.

    Raises:
        ProtocolError: Si falla el formato, versión, comando, actor o payload.
    """
    if not isinstance(message, dict):
        raise ProtocolError("INVALID_REQUEST", "El mensaje debe ser un objeto")
    request_id = message.get("request_id")
    if not is_uuid(request_id):
        raise ProtocolError("INVALID_REQUEST", "request_id debe ser un UUID canónico")

    def invalid(text):
        """Lanza INVALID_REQUEST asociado al UUID de esta solicitud ya validado.

        Args:
            text (str): Descripción del campo o requisito de sobre inválido.

        Raises:
            ProtocolError: Siempre, con INVALID_REQUEST y el request_id de la solicitud.
        """
        raise ProtocolError("INVALID_REQUEST", text, request_id=request_id)

    required = {"version", "request_id", "command", "actor", "payload"}
    if not required <= message.keys() or message.keys() - required - {"idempotency_key"}:
        invalid("Faltan campos del sobre o hay campos desconocidos")
    if type(message["version"]) is not int or message["version"] != 1:
        raise ProtocolError("UNSUPPORTED_VERSION", "La versión admitida es 1", request_id=request_id)
    actor = message["actor"]
    if not isinstance(actor, dict) or set(actor) != {"channel", "sender_id"}:
        invalid("actor requiere channel y sender_id")
    if actor["channel"] not in ("cli", "whatsapp"):
        invalid("Canal de origen inválido")
    sender = actor["sender_id"]
    if not isinstance(sender, str) or not sender.strip() or len(sender) > 200:
        invalid("sender_id debe tener entre 1 y 200 caracteres")
    command = message["command"]
    if not isinstance(command, str) or command not in {"sistema.salud", "pedido.crear", "pedido.consultar"}:
        raise ProtocolError("UNKNOWN_COMMAND", "Comando no disponible", request_id=request_id)
    payload = message["payload"]
    if not isinstance(payload, dict):
        invalid("payload debe ser un objeto")
    valid = False
    if command == "sistema.salud":
        valid = not payload
    elif command == "pedido.crear":
        key = message.get("idempotency_key")
        if not isinstance(key, str) or not key.strip() or len(key) > 200:
            invalid("Crear un pedido requiere idempotency_key de hasta 200 caracteres")
        text = payload.get("text")
        valid = set(payload) == {"text"} and isinstance(text, str) and 0 < len(text.strip()) and len(text) <= MAX_TEXT_LENGTH
    elif command == "pedido.consultar":
        valid = set(payload) == {"order_id"} and is_uuid(payload.get("order_id"))
    if not valid:
        raise ProtocolError("INVALID_PAYLOAD", "Campos o valores de payload inválidos", request_id=request_id)
    if command != "pedido.crear" and "idempotency_key" in message:
        invalid("Las lecturas no reciben idempotency_key")
    return message


def validate_response(message, request_id):
    """Comprueba estructura, tipos y correlación de una respuesta TCP.

    Permite identificador nulo solo para rechazos BUSY o timeout anteriores
    a leer la solicitud. Devuelve el mismo objeto o lanza INVALID_RESPONSE.

    Args:
        message (object): JSON decodificado recibido como respuesta.
        request_id (str): Identificador de la solicitud que originó la respuesta.

    Returns:
        dict: La misma respuesta con su estructura y correlación verificadas.

    Raises:
        ProtocolError: Si la respuesta es inconsistente o pertenece a otra solicitud.
    """
    if not isinstance(message, dict) or set(message) != {"version", "request_id", "ok", "data", "error"}:
        raise ProtocolError("INVALID_RESPONSE", "Respuesta con sobre inválido")
    if type(message["version"]) is not int or message["version"] != 1 or type(message["ok"]) is not bool:
        raise ProtocolError("INVALID_RESPONSE", "Versión o indicador de respuesta inválido")
    # Un rechazo previo a leer una solicitud (BUSY, por ejemplo) no tiene correlación.
    if message["request_id"] != request_id:
        error = message.get("error")
        if not (message["request_id"] is None and message["ok"] is False and isinstance(error, dict) and error.get("code") in {"BUSY", "OPERATION_TIMEOUT"}):
            raise ProtocolError("INVALID_RESPONSE", "La respuesta no corresponde a la solicitud")
    error = message["error"]
    if message["ok"]:
        if error is not None or not isinstance(message["data"], dict):
            raise ProtocolError("INVALID_RESPONSE", "Respuesta satisfactoria inconsistente")
    elif message["data"] is not None or not isinstance(error, dict) or set(error) != {"code", "message", "retryable"}:
        raise ProtocolError("INVALID_RESPONSE", "Respuesta de error inconsistente")
    elif not isinstance(error["code"], str) or not isinstance(error["message"], str) or type(error["retryable"]) is not bool:
        raise ProtocolError("INVALID_RESPONSE", "Tipos del error inválidos")
    return message
