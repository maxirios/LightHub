import json
from types import SimpleNamespace

import paho.mqtt.client as mqtt
import pytest
from fastapi.testclient import TestClient

from app.almacen import Almacen, hw_id_valido
from app.config import Config
from app.main import crear_app
from app.mqtt_client import Puente, SinConexion

HW = "mac-001122334455"
TOKEN = "secreto"


class ClienteFalso:
    def __init__(self, conectado=True):
        self.conectado = conectado
        self.publicados = []

    def publish(self, topico, payload, qos=0, retain=False):
        self.publicados.append((topico, json.loads(payload), qos))
        return SimpleNamespace(rc=mqtt.MQTT_ERR_SUCCESS)

    def is_connected(self):
        return self.conectado

    def acks(self):
        return [p for t, p, _ in self.publicados if t.endswith("/ack")]


@pytest.fixture
def entorno():
    almacen = Almacen()
    cliente = ClienteFalso()
    puente = Puente(Config(web_token=TOKEN), almacen, cliente=cliente)
    return almacen, cliente, puente


def data(ingest_id="id-1", values=None, **extra):
    cuerpo = {"ingest_id": ingest_id, "values": {"temp": 22.5} if values is None else values}
    cuerpo.update(extra)
    return json.dumps(cuerpo).encode()


# --- validaciones ---

def test_hw_id_valido():
    assert hw_id_valido(HW)
    assert not hw_id_valido("mac-001122334455X")
    assert not hw_id_valido("MAC-001122334455")
    assert not hw_id_valido("../etc")


# --- data y ack ---

def test_data_nueva_se_guarda_y_responde_persistido(entorno):
    almacen, cliente, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/data", data(ts="2026-11-30T10:00:00Z", adaptador=HW))
    assert cliente.publicados == [
        (f"hw/{HW}/ack", {"ingest_id": "id-1", "resultado": "persistido"}, 1)
    ]
    nodo = almacen.nodo(HW)
    assert nodo["valores"] == {"temp": 22.5}
    assert nodo["ts"] == "2026-11-30T10:00:00Z"


def test_data_repetida_responde_duplicado_sin_duplicar_filas(entorno):
    almacen, cliente, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/data", data())
    puente.procesar_mensaje(f"hw/{HW}/data", data())
    assert [a["resultado"] for a in cliente.acks()] == ["persistido", "duplicado"]
    assert almacen.contar_muestras() == 1


def test_values_no_objeto_responde_rechazado(entorno):
    almacen, cliente, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/data", data(values="23.1"))
    assert cliente.acks() == [
        {"ingest_id": "id-1", "resultado": "rechazado", "motivo": "values_no_es_objeto"}
    ]
    assert almacen.contar_muestras() == 0


def test_data_sin_ingest_id_no_responde(entorno):
    almacen, cliente, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/data", b'{"values": {"temp": 1}}')
    puente.procesar_mensaje(f"hw/{HW}/data", json.dumps({"ingest_id": "x" * 65, "values": {}}).encode())
    assert cliente.publicados == []
    assert almacen.contar_muestras() == 0


def test_mensajes_mal_formados_se_ignoran(entorno):
    almacen, cliente, puente = entorno
    puente.procesar_mensaje("hw/otro/data", data())             # hw_id inválido
    puente.procesar_mensaje(f"hw/{HW}/data", b"no json")         # JSON inválido
    puente.procesar_mensaje(f"hw/{HW}/data", b"[1, 2]")          # no es objeto
    puente.procesar_mensaje(f"hw/{HW}/data/extra", data())       # nivel de más
    puente.procesar_mensaje(f"hw/{HW}/telemetria", data())       # tópico fuera del contrato
    puente.procesar_mensaje(f"hw/{HW}/alerts/Mala-Alerta", b"{}")  # tipo de alerta inválido
    assert cliente.publicados == []
    assert almacen.nodos() == []


# --- status, response y alerts ---

def test_status_se_guarda(entorno):
    almacen, _, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/status", b'{"status": "offline", "details": {"motivo": "sin_tramas"}}')
    nodo = almacen.nodo(HW)
    assert nodo["status"] == "offline"
    assert nodo["details"] == {"motivo": "sin_tramas"}


def test_alerta_se_guarda(entorno):
    almacen, _, puente = entorno
    puente.procesar_mensaje(f"hw/{HW}/alerts/sensor", b'{"severity": "warning", "message": "CO2 alto"}')
    alertas = almacen.alertas()
    assert alertas[0]["tipo"] == "sensor"
    assert almacen.nodo(HW)["ultima_alerta"]["payload"]["message"] == "CO2 alto"


def test_comando_y_response(entorno):
    almacen, cliente, puente = entorno
    command_id = puente.publicar_comando(HW, "set_config", {"aula": "a101"})
    topico, payload, qos = cliente.publicados[0]
    assert topico == f"hw/{HW}/command" and qos == 1
    assert payload == {"command": "set_config", "params": {"aula": "a101"}, "command_id": command_id}
    assert almacen.comandos(HW)[0]["estado"] == "enviado"

    respuesta = {"status": "aplicado", "details": {"command_id": command_id}}
    puente.procesar_mensaje(f"hw/{HW}/response", json.dumps(respuesta).encode())
    assert almacen.comandos(HW)[0]["estado"] == "aplicado"


def test_response_de_comando_ajeno_se_ignora(entorno):
    almacen, _, puente = entorno
    eventos = []
    puente.on_evento = lambda t, h: eventos.append(t)
    puente.procesar_mensaje(f"hw/{HW}/response", b'{"status": "aplicado", "details": {"command_id": "otro"}}')
    assert eventos == []


def test_comando_sin_conexion_no_publica(entorno):
    almacen, cliente, puente = entorno
    cliente.conectado = False
    with pytest.raises(SinConexion):
        puente.publicar_comando(HW, "ota", {})
    assert cliente.publicados == []
    assert almacen.comandos() == []


def test_eventos_notifican_cambios(entorno):
    _, _, puente = entorno
    eventos = []
    puente.on_evento = lambda t, h: eventos.append((t, h))
    puente.procesar_mensaje(f"hw/{HW}/data", data())
    puente.procesar_mensaje(f"hw/{HW}/data", data())  # duplicado: sin cambio
    puente.procesar_mensaje(f"hw/{HW}/status", b'{"status": "online"}')
    puente.procesar_mensaje(f"hw/{HW}/alerts/energia", b'{"severity": "info"}')
    assert eventos == [("data", HW), ("status", HW), ("alert", HW)]


def test_persistencia_en_archivo(tmp_path):
    ruta = str(tmp_path / "aura.db")
    a = Almacen(ruta)
    a.guardar_muestra(HW, "id-1", {"temp": 1}, None, None)
    a.cerrar()
    b = Almacen(ruta)
    assert b.guardar_muestra(HW, "id-1", {"temp": 1}, None, None) is False
    assert b.contar_muestras() == 1


# --- API ---

def app_de_prueba(entorno, token=TOKEN):
    almacen, cliente, _ = entorno
    config = Config(web_token=token)
    puente = Puente(config, almacen, cliente=cliente)
    return crear_app(config=config, almacen=almacen, puente=puente)


def test_api_lista_nodos_y_muestras(entorno):
    app = app_de_prueba(entorno)
    app.state.puente.procesar_mensaje(f"hw/{HW}/data", data(values={"hum": 48}))
    with TestClient(app) as c:
        nodos = c.get("/api/nodos").json()
        muestras = c.get(f"/api/nodos/{HW}/muestras").json()
        salud = c.get("/api/salud").json()
    assert nodos[0]["valores"] == {"hum": 48}
    assert muestras[0]["ingest_id"] == "id-1"
    assert salud == {"estado": "ok", "mqtt": True, "comandos": True}


def test_api_comando_exige_token(entorno):
    app = app_de_prueba(entorno)
    cuerpo = {"command": "set_config", "params": {"aula": "a101"}}
    with TestClient(app) as c:
        sin = c.post(f"/api/nodos/{HW}/command", json=cuerpo)
        malo = c.post(f"/api/nodos/{HW}/command", json=cuerpo, headers={"Authorization": "Bearer otro"})
        ok = c.post(f"/api/nodos/{HW}/command", json=cuerpo, headers={"Authorization": f"Bearer {TOKEN}"})
        comandos = c.get("/api/comandos", params={"hw_id": HW}).json()
    assert sin.status_code == 401
    assert malo.status_code == 401
    assert ok.status_code == 202
    assert comandos[0]["command_id"] == ok.json()["command_id"]


def test_api_comando_valida_entrada(entorno):
    app = app_de_prueba(entorno)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    with TestClient(app) as c:
        hw_malo = c.post("/api/nodos/MAC-001122334455/command", json={"command": "ota"}, headers=auth)
        cmd_malo = c.post(f"/api/nodos/{HW}/command", json={"command": "Borrar Todo"}, headers=auth)
    assert hw_malo.status_code == 400
    assert cmd_malo.status_code == 422


def test_api_comando_sin_token_configurado_responde_503(entorno):
    app = app_de_prueba(entorno, token="")
    with TestClient(app) as c:
        r = c.post(f"/api/nodos/{HW}/command", json={"command": "ota"}, headers={"Authorization": "Bearer "})
    assert r.status_code == 503


def test_api_comando_sin_mqtt_responde_503(entorno):
    entorno[1].conectado = False
    app = app_de_prueba(entorno)
    with TestClient(app) as c:
        r = c.post(f"/api/nodos/{HW}/command", json={"command": "ota"}, headers={"Authorization": f"Bearer {TOKEN}"})
    assert r.status_code == 503


def test_websocket_snapshot_y_evento(entorno):
    app = app_de_prueba(entorno)
    puente = app.state.puente
    puente.procesar_mensaje(f"hw/{HW}/data", data())
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as ws:
            snap = ws.receive_json()
            puente.procesar_mensaje(f"hw/{HW}/status", b'{"status": "online"}')
            evento = ws.receive_json()
    assert snap["tipo"] == "snapshot" and snap["nodos"][0]["hw_id"] == HW
    assert evento["tipo"] == "status" and evento["nodo"]["status"] == "online"
