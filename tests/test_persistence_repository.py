"""Huella de contenido utilizada para controlar reintentos de operaciones."""

import os
import subprocess
import sys
import unittest

from pedidos.persistence.repository import calcular_hash_solicitud


class RepositoryHashTests(unittest.TestCase):
    def test_orden_de_claves_no_cambia_la_huella(self):
        """Comprueba normalización de claves, incluso dentro de objetos anidados.

        Returns:
            None: Verifica hashes iguales para el mismo contenido de objetos.

        Raises:
            AssertionError: Si el orden de las claves altera la huella.
        """
        primero = {"text": "Dos bolsas de cemento", "extra": {"b": 2, "a": 1}}
        segundo = {"extra": {"a": 1, "b": 2}, "text": "Dos bolsas de cemento"}
        self.assertEqual(
            calcular_hash_solicitud("pedido.crear", primero),
            calcular_hash_solicitud("pedido.crear", segundo),
        )

    def test_comando_y_valores_distintos_cambian_la_huella(self):
        """Verifica que la normalización no borre diferencias del contenido.

        Returns:
            None: Comprueba cambios de operación, texto y orden de una lista.

        Raises:
            AssertionError: Si contenidos diferentes producen la misma huella.
        """
        payload = {"text": "Dos bolsas de cemento"}
        original = calcular_hash_solicitud("pedido.crear", payload)
        variantes = [
            calcular_hash_solicitud("pedido.corregir", payload),
            calcular_hash_solicitud("pedido.crear", {"text": "Tres bolsas de cemento"}),
            calcular_hash_solicitud("pedido.crear", {"text": "Dos bolsas de cemento "}),
        ]
        for variante in variantes:
            self.assertNotEqual(original, variante)
        self.assertNotEqual(
            calcular_hash_solicitud("pedido.crear", {"items": ["cemento", "cable"]}),
            calcular_hash_solicitud("pedido.crear", {"items": ["cable", "cemento"]}),
        )

    def test_hash_estable_entre_interpretes_y_semillas_de_python(self):
        """Comprueba que el hash persista entre procesos y reinicios de Python.

        Returns:
            None: Verifica SHA-256 hexadecimal estable con distintas semillas.

        Raises:
            AssertionError: Si la huella cambia entre intérpretes o tiene formato inválido.
        """
        esperado = calcular_hash_solicitud("pedido.crear", {"text": "Cemento y cal"})
        self.assertRegex(esperado, r"^[0-9a-f]{64}$")
        codigo = (
            "from pedidos.persistence.repository import calcular_hash_solicitud; "
            "print(calcular_hash_solicitud('pedido.crear', {'text': 'Cemento y cal'}))"
        )
        for semilla in ("1", "2"):
            with self.subTest(semilla=semilla):
                resultado = subprocess.run(
                    [sys.executable, "-c", codigo],
                    env={**os.environ, "PYTHONHASHSEED": semilla},
                    capture_output=True, text=True, check=True, timeout=5,
                )
                self.assertEqual(resultado.stdout.strip(), esperado)

    def test_datos_no_json_y_referencias_circulares_se_rechazan(self):
        """Comprueba que entradas no reproducibles no generen una huella aceptada.

        Returns:
            None: Verifica errores para objetos, conjuntos, NaN y ciclos.

        Raises:
            AssertionError: Si se acepta un dato fuera del contrato JSON.
        """
        circular = {}
        circular["ciclo"] = circular
        casos = [
            ({"valor": object()}, TypeError),
            ({"valor": {1, 2}}, TypeError),
            ({"valor": float("nan")}, ValueError),
            ({"valor": float("inf")}, ValueError),
            (circular, ValueError),
        ]
        for payload, error in casos:
            with self.subTest(error=error.__name__), self.assertRaises(error):
                calcular_hash_solicitud("pedido.crear", payload)


if __name__ == "__main__":
    unittest.main()
