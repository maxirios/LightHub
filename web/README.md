# Sistema web Aura

Backend FastAPI que se suscribe a la telemetría del broker, guarda el último estado de cada nodo, lo muestra en vivo (WebSocket) y permite enviar comandos. Contrato de tópicos en `docs/mqtt-contrato.md`.

## Puesta en marcha

```bash
cd web
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar MQTT_PASS con la contraseña del usuario web
set -a && . ./.env && set +a
uvicorn app.main:app --reload
```

Abrir http://localhost:8000.

## Probar sin hardware

Con el broker arriba (ver `broker/README.md`):

```bash
# Terminal 1
uvicorn app.main:app --reload

# Terminal 2: simula un nodo (usa el usuario gateway)
MQTT_USER=gateway MQTT_PASS=<contraseña-del-root> python3 tools/simular_nodo.py
```

El nodo `mac-001122334455` aparece en la tabla y cada comando enviado desde la web llega al simulador.

## Pruebas

```bash
pytest
```

## API

| Método | Ruta | Descripción |
| :--- | :--- | :--- |
| GET | `/api/salud` | Estado del servicio |
| GET | `/api/nodos` | Último estado de cada nodo |
| POST | `/api/nodos/{hw_id}/command` | Body `{"payload": {...}}`; publica en `hw/<hw_id>/command` (202) |
| WS | `/ws` | Snapshot al conectar y luego cada cambio de un nodo |

## Variables de entorno

| Variable | Por defecto |
| :--- | :--- |
| `MQTT_HOST` | `localhost` |
| `MQTT_PORT` | `1883` |
| `MQTT_USER` | (vacío) |
| `MQTT_PASS` | (vacío) |
