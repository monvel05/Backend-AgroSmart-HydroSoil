import os
import unittest

os.environ["MONGODB_URI"] = ""

from fastapi.testclient import TestClient

from app.database import db_manager
from app.main import app


class AgroSmartApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)
        cls.email = "unittest_qa@agrosmart.local"
        cls.password = "Password123!"
        cls.dispositivo_id = "ESP32-UNITTEST-01"

        cls.client.post(
            "/api/auth/register",
            json={
                "nombre": "UnitTest QA",
                "email": cls.email,
                "password": cls.password,
                "unidad_produccion": "Parcela UnitTest",
            },
        )
        res = cls.client.post(
            "/api/auth/login",
            json={"email": cls.email, "password": cls.password},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        cls.token = data["access_token"]
        cls.agricultor_id = data["usuario"]["agricultor_id"]
        cls.headers = {"Authorization": f"Bearer {cls.token}"}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.delete(f"/api/circuitos/{cls.dispositivo_id}", headers=cls.headers)
        db_manager.delete_one("usuarios", {"email": cls.email})
        db_manager.delete_one("lecturas_sensores", {"dispositivo_id": cls.dispositivo_id})
        db_manager.delete_one("rutinas_riego", {"dispositivo_id": cls.dispositivo_id})
        db_manager.delete_one("bitacoras_sensores", {"dispositivo_id": cls.dispositivo_id})

    def test_status_and_dashboard(self) -> None:
        res_status = self.client.get("/api/status")
        self.assertEqual(res_status.status_code, 200)

        res_dash = self.client.get("/api/dashboard", headers=self.headers)
        self.assertEqual(res_dash.status_code, 200)
        self.assertIn("resumen", res_dash.json())

    def test_circuit_crud_ino_and_iot_flow(self) -> None:
        self.client.delete(f"/api/circuitos/{self.dispositivo_id}", headers=self.headers)
        res_create = self.client.post(
            "/api/circuitos",
            headers=self.headers,
            json={
                "dispositivo_id": self.dispositivo_id,
                "nombre_circuito": "Circuito UnitTest",
                "sector_id": "Invernadero UT",
                "tipo_cultivo": "rodado",
                "ip_asignada": "192.168.1.210",
                "tipo": "ESP32 UnitTest",
                "area_cobertura_m2": 180,
                "sensores": ["humedad_suelo", "dht11", "lluvia", "valvula"],
            },
        )
        self.assertIn(res_create.status_code, (200, 201), res_create.text)
        dev_token = res_create.json()["seguridad"]["token_autenticacion"]

        res_put = self.client.put(
            f"/api/circuitos/{self.dispositivo_id}",
            headers=self.headers,
            json={
                "nombre_circuito": "Circuito UnitTest Editado",
                "sector_id": "Invernadero UT 2",
                "tipo_cultivo": "hidroponico",
                "ip_asignada": "192.168.1.211",
                "area_cobertura_m2": 220,
                "sensores": ["humedad_suelo", "dht11", "lluvia", "valvula"],
            },
        )
        self.assertEqual(res_put.status_code, 200, res_put.text)

        res_ino = self.client.get(
            f"/api/circuitos/{self.dispositivo_id}/codigo-ino",
            headers=self.headers,
        )
        self.assertEqual(res_ino.status_code, 200, res_ino.text)
        ino_code = res_ino.json()["codigo_ino"]
        self.assertIn("INPUT_PULLUP", ino_code)
        self.assertIn("[POST]", ino_code)

        res_tel = self.client.post(
            "/api/iot/telemetria",
            headers={"X-Device-Token": dev_token},
            json={
                "dispositivo_id": self.dispositivo_id,
                "tipo_cultivo": "hidroponico",
                "ip_asignada": "192.168.1.211",
                "lecturas": {
                    "humedad_suelo": 58.0,
                    "temperatura_amb": 25.4,
                    "humedad_amb": 64.0,
                    "lluvia_detectada": False,
                },
                "ubicacion": {
                    "sector": "Invernadero UT 2",
                    "coordenadas": [21.8469, -102.7188],
                },
            },
        )
        self.assertEqual(res_tel.status_code, 200, res_tel.text)
        lectura = res_tel.json()["lectura_guardada"]["lecturas"]
        self.assertEqual(lectura["temperatura_amb"], 25.4)
        self.assertEqual(lectura["lluvia_detectada"], False)

        res_cmd = self.client.get(
            f"/api/iot/comando/{self.dispositivo_id}",
            headers={"X-Device-Token": dev_token},
        )
        self.assertEqual(res_cmd.status_code, 200, res_cmd.text)

    def test_irrigation_nlp_and_honeypot(self) -> None:
        res_ia = self.client.post(
            "/api/rutinas/optimizar-ia",
            headers=self.headers,
            json={
                "dispositivo_id": self.dispositivo_id,
                "sector_id": "Invernadero UT 2",
                "humedad_suelo": 40.0,
                "ph": 6.4,
                "electroconductividad": 1.6,
            },
        )
        self.assertEqual(res_ia.status_code, 200, res_ia.text)

        res_bit_sano = self.client.post(
            "/api/bitacoras",
            headers=self.headers,
            json={
                "agricultor_id": self.agricultor_id,
                "dispositivo_id": self.dispositivo_id,
                "texto_raw": "Cultivo sano, hojas verdes y buen vigor, sin plagas.",
            },
        )
        self.assertEqual(res_bit_sano.status_code, 200, res_bit_sano.text)
        self.assertEqual(res_bit_sano.json()["procesamiento_ia"]["nivel_urgencia"], "Baja")

        res_bit_plaga = self.client.post(
            "/api/bitacoras",
            headers=self.headers,
            json={
                "agricultor_id": self.agricultor_id,
                "dispositivo_id": self.dispositivo_id,
                "texto_raw": "Se observan colonias de mosca blanca en el enves de las hojas.",
            },
        )
        self.assertEqual(res_bit_plaga.status_code, 200, res_bit_plaga.text)
        self.assertIn(res_bit_plaga.json()["procesamiento_ia"]["nivel_urgencia"], ("Alta", "Crítica"))

        res_hp = self.client.get("/api/honeypot/eventos", headers=self.headers)
        self.assertEqual(res_hp.status_code, 200, res_hp.text)


if __name__ == "__main__":
    unittest.main()
