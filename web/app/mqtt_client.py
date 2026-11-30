import json
import logging
import uuid
from typing import Any, Callable

import paho.mqtt.client as mqtt

from .almacen import Almacen, alerta_tipo_valido, hw_id_valido
from .config import Config

log = logging.getLogger(__name__)

# Lo que publica el Root (contrato AURA v4.6, docs/mqtt-contrato.md)
SUSCRIPCIONES = [
    ("hw/+/data", 1),
    ("hw/+/status", 1),
    ("hw/+/response", 1),
    ("hw/+/alerts/+", 1),
]
INGEST_ID_MAX = 64

# Callback (tipo, hw_id) cuando cambia algo de un nodo. tipo: data, status, response, alert.
OnEvento = Callable[[str, str], None]


class SinConexion(Exception):
    pass


class Puente:
    """Backend MQTT: guarda lo que publica el Root, responde los ack y publica comandos."""

    def __init__(
        self,
        config: Config,
        almacen: Almacen,
        on_evento: OnEvento | None = None,
        cliente: Any | None = None,
    ) -> None:
        self._config = config
        self._almacen = almacen
        self.on_evento = on_evento
        # Sesión persistente: si la web se cae, el broker guarda los data QoS 1 pendientes.
        self._cliente = cliente or mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=config.mqtt_client_id,
            clean_session=False,
        )
        self._cliente.on_connect = self._al_conectar
        self._cliente.on_message = self._al_mensaje

    def iniciar(self) -> None:
        if self._config.mqtt_user:
            self._cliente.username_pw_set(self._config.mqtt_user, self._config.mqtt_pass)
        self._cliente.connect_async(self._config.mqtt_host, self._config.mqtt_port, keepalive=30)
        self._cliente.loop_start()

    def detener(self) -> None:
        self._cliente.disconnect()
        self._cliente.loop_stop()

    def conectado(self) -> bool:
        return self._cliente.is_connected()

    def publicar_comando(self, hw_id: str, command: str, params: dict[str, Any]) -> str:
        if not hw_id_valido(hw_id):
            raise ValueError(f"hw_id inválido: {hw_id}")
        # Sin conexión no se publica: paho lo encolaría y saldría tarde, quizás repetido.
        if not self.conectado():
            raise SinConexion("MQTT desconectado")
        command_id = str(uuid.uuid4())
        self._almacen.registrar_comando(command_id, hw_id, command, params)
        payload = {"command": command, "params": params, "command_id": command_id}
        info = self._cliente.publish(f"hw/{hw_id}/command", json.dumps(payload), qos=1)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            self._almacen.actualizar_comando(command_id, "no_enviado", {"motivo": "sin_conexion_mqtt"})
            raise SinConexion(f"publish falló (rc={info.rc})")
        return command_id

    # --- callbacks de paho (hilo propio) ---

    def _al_conectar(self, cliente, _userdata, _flags, reason_code, _props) -> None:
        if reason_code.is_failure:
            log.error("MQTT: conexión rechazada (%s)", reason_code)
            return
        log.info("MQTT conectado a %s:%s", self._config.mqtt_host, self._config.mqtt_port)
        cliente.subscribe(SUSCRIPCIONES)

    def _al_mensaje(self, _cliente, _userdata, msg) -> None:
        try:
            self.procesar_mensaje(msg.topic, msg.payload)
        except Exception:
            # Un mensaje malo no debe tumbar el hilo de red.
            log.exception("MQTT: error procesando %s", msg.topic)

    def procesar_mensaje(self, topico: str, payload: bytes) -> None:
        partes = topico.split("/")
        if len(partes) < 3 or partes[0] != "hw" or not hw_id_valido(partes[1]):
            return
        hw_id, tipo = partes[1], partes[2]

        if tipo == "alerts":
            if len(partes) != 4 or not alerta_tipo_valido(partes[3]):
                return
        elif len(partes) != 3:
            return

        try:
            datos = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            log.warning("MQTT: JSON inválido en %s", topico)
            return
        if not isinstance(datos, dict):
            log.warning("MQTT: payload no es objeto en %s", topico)
            return

        if tipo == "data":
            if not self._procesar_data(hw_id, datos):
                return
        elif tipo == "status":
            status = datos.get("status")
            if not isinstance(status, str):
                return
            self._almacen.actualizar_status(hw_id, status, datos.get("details"))
        elif tipo == "response":
            details = datos.get("details") if isinstance(datos.get("details"), dict) else {}
            command_id = details.get("command_id")
            status = datos.get("status")
            if not isinstance(command_id, str) or not isinstance(status, str):
                return
            if not self._almacen.actualizar_comando(command_id, status, details):
                log.info("MQTT: response de un comando ajeno (%s)", command_id)
                return
        elif tipo == "alerts":
            self._almacen.guardar_alerta(hw_id, partes[3], datos)
            tipo = "alert"
        else:
            return

        if self.on_evento:
            self.on_evento(tipo, hw_id)

    def _procesar_data(self, hw_id: str, datos: dict[str, Any]) -> bool:
        ingest_id = datos.get("ingest_id")
        if not isinstance(ingest_id, str) or not 0 < len(ingest_id) <= INGEST_ID_MAX:
            # Sin ingest_id no hay a qué responder: la hoja reintentará.
            log.warning("MQTT: data sin ingest_id válido de %s", hw_id)
            return False

        valores = datos.get("values")
        if not isinstance(valores, dict):
            self._ack(hw_id, ingest_id, "rechazado", "values_no_es_objeto")
            return False

        ts = datos.get("ts") if isinstance(datos.get("ts"), str) else None
        adaptador = datos.get("adaptador") if isinstance(datos.get("adaptador"), str) else None
        nueva = self._almacen.guardar_muestra(hw_id, ingest_id, valores, ts, adaptador)
        # El ack sale después del commit: si la web cae antes, no se confirma nada perdido.
        self._ack(hw_id, ingest_id, "persistido" if nueva else "duplicado")
        return nueva

    def _ack(self, hw_id: str, ingest_id: str, resultado: str, motivo: str | None = None) -> None:
        ack: dict[str, str] = {"ingest_id": ingest_id, "resultado": resultado}
        if motivo:
            ack["motivo"] = motivo
        self._cliente.publish(f"hw/{hw_id}/ack", json.dumps(ack), qos=1)
