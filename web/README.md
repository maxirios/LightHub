# Sistema web Aura (backend)

Backend FastAPI que cumple el rol de **backend AURA** frente al Gateway Root (contrato en `docs/mqtt-contrato.md`):

- Guarda en SQLite cada `hw/<id>/data` y responde `hw/<id>/ack` (`persistido`, `duplicado` o `rechazado`). Sin ese ack, las hojas reintentan cada muestra.
- Guarda `status`, `response` y `alerts/<tipo>`.
- Muestra todo en vivo (WebSocket) y envía comandos `{command, params, command_id}` protegidos por token.

## Puesta en marcha

```bash
cd web
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # completar MQTT_PASS y WEB_TOKEN
set -a && . ./.env && set +a
uvicorn app.main:crear_app --factory --host 0.0.0.0 --port 8000
```

Abrir http://localhost:8000 y pegar el `WEB_TOKEN` en el campo Token para poder enviar comandos.

## Probar sin hardware

Con el broker arriba (ver `broker/README.md`):

```bash
# Terminal 1
uvicorn app.main:crear_app --factory

# Terminal 2: simula el Root (usuario raiz)
MQTT_USER=raiz MQTT_PASS=<contraseña-del-root> python3 tools/simular_nodo.py
```

El nodo `mac-001122334455` aparece en la página con su estado online. El simulador imprime cada ack recibido. Al cortarlo con Ctrl+C muestra un resumen en el que `pendientes` debería ser 0.

## Pruebas

```bash
pytest
```

## API

| Método | Ruta | Descripción |
| :--- | :--- | :--- |
| GET | `/api/salud` | Estado del servicio, conexión MQTT y si los comandos están habilitados |
| GET | `/api/nodos` | Último dato, status, último comando y última alerta de cada nodo |
| GET | `/api/nodos/{hw_id}/muestras?limite=50` | Historial de muestras |
| GET | `/api/comandos?hw_id=&limite=50` | Comandos enviados y su estado (`enviado`, `transmitido`, `recibido`, `aplicado`, `rechazado`) |
| GET | `/api/alertas?limite=50` | Últimas alertas |
| POST | `/api/nodos/{hw_id}/command` | Body `{"command": "...", "params": {...}}`, header `Authorization: Bearer <WEB_TOKEN>`. Responde 202 con `command_id`; 401 con token inválido; 503 sin MQTT o sin `WEB_TOKEN` |
| WS | `/ws` | Snapshot al conectar y luego cada cambio de un nodo |

## Variables de entorno

| Variable | Por defecto | Uso |
| :--- | :--- | :--- |
| `MQTT_HOST` | `localhost` | Broker |
| `MQTT_PORT` | `1883` | |
| `MQTT_USER` / `MQTT_PASS` | (vacío) | Usuario `web` del broker |
| `MQTT_CLIENT_ID` | `aura-web` | Fijo, para que el broker guarde lo pendiente mientras la web está caída |
| `WEB_DB` | `aura.db` | Archivo SQLite |
| `WEB_TOKEN` | (vacío) | Token de comandos; vacío los deshabilita |

## Limitaciones

- La API de lectura y el WebSocket no tienen autenticación: exponer solo en la red del laboratorio.
- Sin TLS, ni en MQTT ni en HTTP.
- Correr un solo proceso: con varios workers, cada uno abriría su propia conexión MQTT con el mismo `client_id` y se desconectarían entre sí.
