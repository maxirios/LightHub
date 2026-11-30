import json
import re
import sqlite3
import threading
import time
from typing import Any

# hw_id = mac-<12 hex minúsculas>, igual que aura_hw_id_de_mac
HW_ID_RE = re.compile(r"^mac-[0-9a-f]{12}$")
# Igual que aura_alerta_tipo_valido
ALERTA_TIPO_RE = re.compile(r"^[a-z_]{1,24}$")


def hw_id_valido(hw_id: str) -> bool:
    return bool(HW_ID_RE.match(hw_id))


def alerta_tipo_valido(tipo: str) -> bool:
    return bool(ALERTA_TIPO_RE.match(tipo))


ESQUEMA = """
CREATE TABLE IF NOT EXISTS muestras (
    ingest_id   TEXT PRIMARY KEY,
    hw_id       TEXT NOT NULL,
    ts          TEXT,
    adaptador   TEXT,
    valores     TEXT NOT NULL,
    recibido_en REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS muestras_por_nodo ON muestras (hw_id, recibido_en);

CREATE TABLE IF NOT EXISTS nodos (
    hw_id    TEXT PRIMARY KEY,
    status   TEXT,
    details  TEXT,
    visto_en REAL
);

CREATE TABLE IF NOT EXISTS comandos (
    command_id     TEXT PRIMARY KEY,
    hw_id          TEXT NOT NULL,
    command        TEXT NOT NULL,
    params         TEXT NOT NULL,
    estado         TEXT NOT NULL,
    details        TEXT,
    creado_en      REAL NOT NULL,
    actualizado_en REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS comandos_por_nodo ON comandos (hw_id, creado_en);

CREATE TABLE IF NOT EXISTS alertas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    hw_id       TEXT NOT NULL,
    tipo        TEXT NOT NULL,
    payload     TEXT NOT NULL,
    recibido_en REAL NOT NULL
);
"""


def _json(texto: str | None) -> Any:
    return json.loads(texto) if texto else None


class Almacen:
    """Persistencia SQLite. La escribe el hilo MQTT y la lee la API; un lock serializa todo."""

    def __init__(self, ruta: str = ":memory:") -> None:
        self._lock = threading.Lock()
        self._db = sqlite3.connect(ruta, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        with self._lock:
            self._db.executescript(ESQUEMA)

    def cerrar(self) -> None:
        with self._lock:
            self._db.close()

    def _tocar_nodo(self, hw_id: str) -> None:
        self._db.execute(
            "INSERT INTO nodos (hw_id, visto_en) VALUES (?, ?) "
            "ON CONFLICT (hw_id) DO UPDATE SET visto_en = excluded.visto_en",
            (hw_id, time.time()),
        )

    # --- escritura (hilo MQTT) ---

    def guardar_muestra(
        self, hw_id: str, ingest_id: str, valores: dict, ts: str | None, adaptador: str | None
    ) -> bool:
        """Devuelve True si la muestra es nueva y False si el ingest_id ya estaba. Hace commit."""
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT OR IGNORE INTO muestras "
                "(ingest_id, hw_id, ts, adaptador, valores, recibido_en) VALUES (?, ?, ?, ?, ?, ?)",
                (ingest_id, hw_id, ts, adaptador, json.dumps(valores), time.time()),
            )
            self._tocar_nodo(hw_id)
            return cur.rowcount == 1

    def actualizar_status(self, hw_id: str, status: str, details: Any) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO nodos (hw_id, status, details, visto_en) VALUES (?, ?, ?, ?) "
                "ON CONFLICT (hw_id) DO UPDATE SET status = excluded.status, "
                "details = excluded.details, visto_en = excluded.visto_en",
                (hw_id, status, json.dumps(details), time.time()),
            )

    def guardar_alerta(self, hw_id: str, tipo: str, payload: dict) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO alertas (hw_id, tipo, payload, recibido_en) VALUES (?, ?, ?, ?)",
                (hw_id, tipo, json.dumps(payload), time.time()),
            )
            self._tocar_nodo(hw_id)

    def registrar_comando(self, command_id: str, hw_id: str, command: str, params: dict) -> None:
        ahora = time.time()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO comandos (command_id, hw_id, command, params, estado, creado_en, "
                "actualizado_en) VALUES (?, ?, ?, ?, 'enviado', ?, ?)",
                (command_id, hw_id, command, json.dumps(params), ahora, ahora),
            )

    def actualizar_comando(self, command_id: str, estado: str, details: Any) -> bool:
        """Devuelve False si el command_id no es de esta web."""
        with self._lock, self._db:
            cur = self._db.execute(
                "UPDATE comandos SET estado = ?, details = ?, actualizado_en = ? WHERE command_id = ?",
                (estado, json.dumps(details), time.time(), command_id),
            )
            return cur.rowcount == 1

    # --- lectura (API) ---

    @staticmethod
    def _comando(fila: sqlite3.Row | None) -> dict | None:
        if fila is None:
            return None
        return {
            "command_id": fila["command_id"],
            "hw_id": fila["hw_id"],
            "command": fila["command"],
            "params": _json(fila["params"]),
            "estado": fila["estado"],
            "details": _json(fila["details"]),
            "creado_en": fila["creado_en"],
            "actualizado_en": fila["actualizado_en"],
        }

    @staticmethod
    def _alerta(fila: sqlite3.Row | None) -> dict | None:
        if fila is None:
            return None
        return {
            "hw_id": fila["hw_id"],
            "tipo": fila["tipo"],
            "payload": _json(fila["payload"]),
            "recibido_en": fila["recibido_en"],
        }

    def _nodo(self, fila: sqlite3.Row) -> dict:
        hw_id = fila["hw_id"]
        muestra = self._db.execute(
            "SELECT valores, ts, recibido_en FROM muestras WHERE hw_id = ? "
            "ORDER BY recibido_en DESC LIMIT 1",
            (hw_id,),
        ).fetchone()
        comando = self._db.execute(
            "SELECT * FROM comandos WHERE hw_id = ? ORDER BY creado_en DESC LIMIT 1", (hw_id,)
        ).fetchone()
        alerta = self._db.execute(
            "SELECT * FROM alertas WHERE hw_id = ? ORDER BY id DESC LIMIT 1", (hw_id,)
        ).fetchone()
        return {
            "hw_id": hw_id,
            "status": fila["status"],
            "details": _json(fila["details"]),
            "visto_en": fila["visto_en"],
            "valores": _json(muestra["valores"]) if muestra else {},
            "ts": muestra["ts"] if muestra else None,
            "ultimo_comando": self._comando(comando),
            "ultima_alerta": self._alerta(alerta),
        }

    def nodos(self) -> list[dict]:
        with self._lock:
            filas = self._db.execute("SELECT * FROM nodos ORDER BY hw_id").fetchall()
            return [self._nodo(f) for f in filas]

    def nodo(self, hw_id: str) -> dict | None:
        with self._lock:
            fila = self._db.execute("SELECT * FROM nodos WHERE hw_id = ?", (hw_id,)).fetchone()
            return self._nodo(fila) if fila else None

    def muestras(self, hw_id: str, limite: int = 50) -> list[dict]:
        with self._lock:
            filas = self._db.execute(
                "SELECT * FROM muestras WHERE hw_id = ? ORDER BY recibido_en DESC LIMIT ?",
                (hw_id, limite),
            ).fetchall()
        return [
            {
                "ingest_id": f["ingest_id"],
                "ts": f["ts"],
                "adaptador": f["adaptador"],
                "valores": _json(f["valores"]),
                "recibido_en": f["recibido_en"],
            }
            for f in filas
        ]

    def contar_muestras(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM muestras").fetchone()[0]

    def comandos(self, hw_id: str | None = None, limite: int = 50) -> list[dict]:
        with self._lock:
            if hw_id:
                filas = self._db.execute(
                    "SELECT * FROM comandos WHERE hw_id = ? ORDER BY creado_en DESC LIMIT ?",
                    (hw_id, limite),
                ).fetchall()
            else:
                filas = self._db.execute(
                    "SELECT * FROM comandos ORDER BY creado_en DESC LIMIT ?", (limite,)
                ).fetchall()
            return [self._comando(f) for f in filas]

    def alertas(self, limite: int = 50) -> list[dict]:
        with self._lock:
            filas = self._db.execute(
                "SELECT * FROM alertas ORDER BY id DESC LIMIT ?", (limite,)
            ).fetchall()
            return [self._alerta(f) for f in filas]
