import hashlib
import json


def calcular_hash_solicitud(comando: str, payload: dict) -> str:
    """Calcula una huella estable del comando y sus datos.

    Args:
        comando (str): Operación solicitada.
        payload (dict): Datos de la operación, compatibles con JSON.

    Returns:
        str: Hash SHA-256 hexadecimal del contenido normalizado.

    Raises:
        TypeError: Si algún dato no puede serializarse como JSON.
        ValueError: Si contiene números no válidos o referencias circulares.
    """
    contenido = json.dumps(
        {"command": comando, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )

    return hashlib.sha256(contenido.encode("utf-8")).hexdigest()
