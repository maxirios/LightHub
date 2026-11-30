import json
from fastapi.testclient import TestClient

from app.estado import Estado, hw_id_valido
from app.main import crear_app
from app.mqtt_client import Puente
from app.config import Config

HW = "mac-001122334455"


class PuenteFalso:
    def __init__(self):
        self.publicados = []

    def publicar_comando(self, hw_id, payload):
        self.publicados.append((hw_id, payload))
        return f"hw/{hw_id}/command"


class ClienteFalso:
    def __init__(self):
        self.publicados = []
        self.suscripciones = []

    def publish(self, topico, payload, qos=0):
        self.publicados.append((topico, payload, qos))

    def subscribe(self, lista):
        self.suscripciones.append(lista)


def test_hw_id_valido():
    assert hw_id_valido(HW)
    assert not hw_id_valido("mac-001122334455X")
    assert not hw_id_valido("MAC-001122334455")
    assert not hw_id_valido("../etc")


def test_estado_telemetria_y_ack():
    e = Estado()
    e.actualizar_telemetria(HW, {"temp": 22.5})
    e.registrar_ack(HW, {"ok": True})
    nodos = e.listar()
    assert nodos[0]["valores"] == {"temp": 22.5}
    assert nodos[0]["ultimo_ack"] == {"ok": True}


def test_puente_procesa_telemetria_y_notifica():
    e = Estado()
    avisos = []
    p = Puente(Config(), e, on_cambio=lambda t, h, n: avisos.append((t, h)), cliente=ClienteFalso())
    p.procesar_mensaje(f"hw/{HW}/telemetria", b'{"co2": 610}')
    assert e.listar()[0]["valores"] == {"co2": 610}
    assert avisos == [("telemetria", HW)]


def test_puente_ignora_basura():
    e = Estado()
    p = Puente(Config(), e, cliente=ClienteFalso())
    p.procesar_mensaje("hw/otro/telemetria", b"{}")       # hw_id inválido
    p.procesar_mensaje(f"hw/{HW}/telemetria", b"no json")  # JSON inválido
    p.procesar_mensaje(f"hw/{HW}/telemetria", b"[1, 2]")   # no es objeto
    p.procesar_mensaje(f"hw/{HW}/alerts/x", b"{}")         # tópico no usado aún
    assert e.listar() == []


def test_puente_publica_comando_en_topico_del_nodo():
    cli = ClienteFalso()
    p = Puente(Config(), Estado(), cliente=cli)
    topico = p.publicar_comando(HW, {"accion": "rele", "id": 2})
    assert topico == f"hw/{HW}/command"
    assert json.loads(cli.publicados[0][1]) == {"accion": "rele", "id": 2}
    assert cli.publicados[0][2] == 1


def test_api_lista_nodos():
    app = crear_app(puente=PuenteFalso())
    app.state.estado.actualizar_telemetria(HW, {"hum": 48})
    with TestClient(app) as c:
        r = c.get("/api/nodos")
    assert r.status_code == 200
    assert r.json()[0]["valores"] == {"hum": 48}


def test_api_comando_valida_y_publica():
    falso = PuenteFalso()
    app = crear_app(puente=falso)
    with TestClient(app) as c:
        ok = c.post(f"/api/nodos/{HW}/command", json={"payload": {"accion": "rele"}})
        malo = c.post("/api/nodos/MAC-001122334455/command", json={"payload": {}})
    assert ok.status_code == 202
    assert falso.publicados == [(HW, {"accion": "rele"})]
    assert malo.status_code == 400


def test_api_comando_sin_mqtt_responde_503():
    app = crear_app(puente=PuenteFalso())
    app.state.puente = None
    with TestClient(app) as c:
        r = c.post(f"/api/nodos/{HW}/command", json={"payload": {}})
    assert r.status_code == 503


def test_websocket_envia_snapshot():
    app = crear_app(puente=PuenteFalso())
    app.state.estado.actualizar_telemetria(HW, {"temp": 21})
    with TestClient(app) as c:
        with c.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
    assert msg["tipo"] == "snapshot"
    assert msg["nodos"][0]["hw_id"] == HW
