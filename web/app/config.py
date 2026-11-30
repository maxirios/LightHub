import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    mqtt_host: str = "localhost"
    mqtt_port: int = 1883
    mqtt_user: str = ""
    mqtt_pass: str = ""
    mqtt_client_id: str = "aura-web"  # fijo: la sesión persistente depende de él
    db: str = "aura.db"
    web_token: str = ""  # vacío = comandos deshabilitados

    @classmethod
    def desde_entorno(cls) -> "Config":
        return cls(
            mqtt_host=os.environ.get("MQTT_HOST", "localhost"),
            mqtt_port=int(os.environ.get("MQTT_PORT", "1883")),
            mqtt_user=os.environ.get("MQTT_USER", ""),
            mqtt_pass=os.environ.get("MQTT_PASS", ""),
            mqtt_client_id=os.environ.get("MQTT_CLIENT_ID", "aura-web"),
            db=os.environ.get("WEB_DB", "aura.db"),
            web_token=os.environ.get("WEB_TOKEN", ""),
        )
