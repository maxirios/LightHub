import re
import threading
import time
from typing import Any

# hw_id = mac-<12 hex minúsculas>, igual que aura_hw_id_de_mac
HW_ID_RE = re.compile(r"^mac-[0-9a-f]{12}$")


def hw_id_valido(hw_id: str) -> bool:
    return bool(HW_ID_RE.match(hw_id))


class Estado:
    """Último estado conocido de cada nodo. Lo escribe el hilo MQTT y lo lee la API."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._nodos: dict[str, dict[str, Any]] = {}

    def _nodo(self, hw_id: str) -> dict[str, Any]:
        return self._nodos.setdefault(
            hw_id, {"hw_id": hw_id, "valores": {}, "ultimo_ack": None, "visto_en": 0.0}
        )

    def actualizar_telemetria(self, hw_id: str, valores: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            nodo = self._nodo(hw_id)
            nodo["valores"] = valores
            nodo["visto_en"] = time.time()
            return dict(nodo)

    def registrar_ack(self, hw_id: str, ack: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            nodo = self._nodo(hw_id)
            nodo["ultimo_ack"] = ack
            nodo["visto_en"] = time.time()
            return dict(nodo)

    def listar(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(n) for n in sorted(self._nodos.values(), key=lambda n: n["hw_id"])]
