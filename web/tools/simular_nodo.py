"""Simula el Gateway Root según el contrato AURA v4.6, sin hardware.

- Publica status online (retenido) con LWT offline.
- Publica data con ingest_id y reintenta cada muestra hasta recibir su ack.
- Responde "aplicado" a cada comando.

Uso (con el broker arriba y el usuario raiz creado):
    MQTT_HOST=localhost MQTT_USER=raiz MQTT_PASS=... python3 tools/simular_nodo.py
"""
import json
import os
import random
import signal
import threading
import time
import uuid

import paho.mqtt.client as mqtt

HW = os.environ.get("SIM_HW_ID", "mac-001122334455")
HOST = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
USER = os.environ.get("MQTT_USER", "raiz")
PASS = os.environ.get("MQTT_PASS", "")
PERIODO_S = float(os.environ.get("SIM_PERIODO_S", "5"))
REINTENTO_S = float(os.environ.get("SIM_REINTENTO_S", "10"))
CONFIRMAN = {"persistido", "duplicado", "cuarentena", "descartado", "rechazado"}

pendientes: dict[str, tuple[str, float]] = {}  # ingest_id -> (payload, último envío)
lock = threading.Lock()
stats = {"enviados": 0, "reintentos": 0, "acks": 0, "comandos": 0}


def al_conectar(cli, _u, _f, rc, _p):
    if rc.is_failure:
        raise SystemExit(f"No conectó: {rc}")
    cli.subscribe([(f"hw/{HW}/ack", 1), (f"hw/{HW}/command", 1)])
    cli.publish(f"hw/{HW}/status", json.dumps({"status": "online", "details": {"rol": "raiz"}}), qos=1, retain=True)
    print(f"Simulando Root {HW} en {HOST}:{PORT}", flush=True)


def al_mensaje(cli, _u, msg):
    datos = json.loads(msg.payload)
    if msg.topic.endswith("/ack"):
        if datos.get("resultado") in CONFIRMAN:
            with lock:
                if pendientes.pop(datos.get("ingest_id"), None) is not None:
                    stats["acks"] += 1
        print("ACK:", datos, flush=True)
    elif msg.topic.endswith("/command"):
        stats["comandos"] += 1
        print("Comando:", datos, flush=True)
        respuesta = {"status": "aplicado", "details": {"command_id": datos.get("command_id")}}
        cli.publish(f"hw/{HW}/response", json.dumps(respuesta), qos=1)


def publicar(cli, payload: str):
    cli.publish(f"hw/{HW}/data", payload, qos=1)


def main():
    cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=HW, clean_session=False)
    cli.username_pw_set(USER, PASS)
    cli.will_set(f"hw/{HW}/status", json.dumps({"status": "offline"}), qos=1, retain=True)
    cli.on_connect = al_conectar
    cli.on_message = al_mensaje
    cli.connect(HOST, PORT, keepalive=30)
    cli.loop_start()

    salir = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: salir.set())
    signal.signal(signal.SIGINT, lambda *_: salir.set())

    proxima = 0.0
    while not salir.is_set():
        ahora = time.time()
        if ahora >= proxima:
            ingest_id = str(uuid.uuid4())
            payload = json.dumps({
                "values": {
                    "temp": round(random.uniform(20, 24), 1),
                    "hum": random.randint(40, 55),
                    "co2": random.randint(450, 900),
                    "presencia": random.random() < 0.3,
                },
                "ingest_id": ingest_id,
                "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "adaptador": HW,
            })
            with lock:
                pendientes[ingest_id] = (payload, ahora)
            publicar(cli, payload)
            stats["enviados"] += 1
            proxima = ahora + PERIODO_S
        with lock:
            vencidos = [(i, p) for i, (p, t) in pendientes.items() if ahora - t >= REINTENTO_S]
            for i, p in vencidos:
                pendientes[i] = (p, ahora)
        for _, p in vencidos:
            publicar(cli, p)
            stats["reintentos"] += 1
        salir.wait(0.2)

    # Desconexión limpia: no dispara el LWT, así que se publica offline a mano.
    cli.publish(f"hw/{HW}/status", json.dumps({"status": "offline"}), qos=1, retain=True).wait_for_publish(2)
    cli.disconnect()
    cli.loop_stop()
    with lock:
        stats["pendientes"] = len(pendientes)
    print("Resumen:", json.dumps(stats), flush=True)


if __name__ == "__main__":
    main()
