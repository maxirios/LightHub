"""Simula un nodo del Root: publica telemetría y responde a comandos sin hardware.

Uso (con el broker arriba y los usuarios creados):
    MQTT_HOST=localhost MQTT_USER=gateway MQTT_PASS=... python3 tools/simular_nodo.py
"""
import json
import os
import random
import time

import paho.mqtt.client as mqtt

HW = os.environ.get("SIM_HW_ID", "mac-001122334455")
HOST = os.environ.get("MQTT_HOST", "localhost")
PORT = int(os.environ.get("MQTT_PORT", "1883"))
USER = os.environ.get("MQTT_USER", "gateway")
PASS = os.environ.get("MQTT_PASS", "")


def al_conectar(cli, _u, _f, rc, _p):
    if rc.is_failure:
        raise SystemExit(f"No conectó: {rc}")
    cli.subscribe(f"hw/{HW}/command", qos=1)
    print(f"Simulando {HW} en {HOST}:{PORT}")


def al_comando(cli, _u, msg):
    print("Comando recibido:", msg.payload.decode())
    cli.publish(f"hw/{HW}/ack", json.dumps({"ok": True}), qos=1)


cli = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"sim-{HW}")
cli.username_pw_set(USER, PASS)
cli.on_connect = al_conectar
cli.on_message = al_comando
cli.connect(HOST, PORT, keepalive=30)
cli.loop_start()

try:
    while True:
        datos = {
            "temp": round(random.uniform(20, 24), 1),
            "hum": random.randint(40, 55),
            "co2": random.randint(450, 900),
            "presencia": random.random() < 0.3,
        }
        cli.publish(f"hw/{HW}/telemetria", json.dumps(datos), qos=1)
        time.sleep(5)
except KeyboardInterrupt:
    cli.loop_stop()
    cli.disconnect()
