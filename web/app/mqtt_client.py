import json
import logging
from typing import Any, Callable

import paho.mqtt.client as mqtt

from .config import Config
from .estado import Estado, hw_id_valido

log = logging.getLogger(__name__)

TOPICO_TELEMETRIA = "hw/+/telemetria"
TOPICO_ACK = "hw/+/ack"

# Callback que recibe (tipo, hw_id, nodo) cuando cambia el estado de un nodo.
OnCambio = Callable[[str, str, dict[str, Any]], None]


class Puente:
    """Conecta la web con Mosquitto: recibe telemetría/ack y publica comandos."""

    def __init__(
        self,
        config: Config,
        estado: Estado,
        on_cambio: OnCambio | None = None,
        cliente: Any | None = None,
    ) -> None:
        self._config = config
        self._estado = estado
        self._on_cambio = on_cambio
        self._cliente = cliente or mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id="aura-web"
        )
        self._cliente.on_connect = self._al_conectar
        self._cliente.on_message = self._al_mensaje

    def iniciar(self) -> None:
        if self._config.mqtt_user:
            self._cliente.username_pw_set(self._config.mqtt_user, self._config.mqtt_pass)
        self._cliente.connect_async(self._config.mqtt_host, self._config.mqtt_port, keepalive=30)
        self._cliente.loop_start()

    def detener(self) -> None:
        self._cliente.loop_stop()
        self._cliente.disconnect()

    def publicar_comando(self, hw_id: str, payload: dict[str, Any]) -> str:
        if not hw_id_valido(hw_id):
            raise ValueError(f"hw_id inválido: {hw_id}")
        topico = f"hw/{hw_id}/command"
        self._cliente.publish(topico, json.dumps(payload), qos=1)
        return topico

    # --- callbacks de paho (hilo propio) ---

    def _al_conectar(self, cliente, _userdata, _flags, reason_code, _props) -> None:
        if reason_code.is_failure:
            log.error("MQTT: conexión rechazada (%s)", reason_code)
            return
        log.info("MQTT conectado a %s:%s", self._config.mqtt_host, self._config.mqtt_port)
        cliente.subscribe([(TOPICO_TELEMETRIA, 1), (TOPICO_ACK, 1)])

    def _al_mensaje(self, _cliente, _userdata, msg) -> None:
        self.procesar_mensaje(msg.topic, msg.payload)

    def procesar_mensaje(self, topico: str, payload: bytes) -> None:
        partes = topico.split("/")
        if len(partes) != 3 or partes[0] != "hw" or not hw_id_valido(partes[1]):
            return
        hw_id, tipo = partes[1], partes[2]
        try:
            datos = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            log.warning("MQTT: JSON inválido en %s", topico)
            return
        if not isinstance(datos, dict):
            return

        if tipo == "telemetria":
            nodo = self._estado.actualizar_telemetria(hw_id, datos)
        elif tipo == "ack":
            nodo = self._estado.registrar_ack(hw_id, datos)
        else:
            return

        if self._on_cambio:
            self._on_cambio(tipo, hw_id, nodo)
