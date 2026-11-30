# Contrato MQTT del Proyecto Aura (LightHub)

Este documento describe los tópicos y payloads que usan el broker Mosquitto (`broker/`) y el sistema web (`web/`).

El cliente MQTT vive en el **Gateway Root** (repo externo `aura-firmware`). El Centralizador no habla MQTT: entrega sus tramas por ESP-MESH y el Root las publica.

## Identificador de nodo

`hw_id = mac-<12 hex minúsculas>`, derivado de la MAC del nodo (`aura_hw_id_de_mac` en `components/aura_protocol/include/aura_util.h:105`).

## Tópicos

| Dirección | Tópico | Quién publica | Quién consume | Payload |
| :--- | :--- | :--- | :--- | :--- |
| Nodo → web | `hw/<hw_id>/telemetria` | Root | Web | JSON con los valores de telemetría |
| Nodo → web | `hw/<hw_id>/ack` | Root | Web | JSON con el resultado de un comando |
| Web → nodo | `hw/<hw_id>/command` | Web | Root | JSON con el comando |

`hw/<hw_id>/alerts/<tipo>` existe en el contrato AURA (`aura_util.h:161`), pero no lo usa el broker todavía.

> **Pendiente de confirmar:** `hw/<hw_id>/telemetria` no está fijado en este repo. Hay que validarlo contra el contrato de `aura-firmware` antes de desplegar.

## Payloads

### Telemetría (`hw/<hw_id>/telemetria`)

Objeto JSON plano. Las claves coinciden con los campos de `ui_nodo_t` (`components/ui/include/ui_bridge.h:17-49`). Las claves son opcionales.

```json
{"temp": 22.5, "hum": 48, "co2": 610, "luz_ventana": 320, "luz_aula": 410, "presencia": true}
```

### Comando (`hw/<hw_id>/command`)

El web publica el objeto `payload` que recibe en `POST /api/nodos/{hw_id}/command`, tal cual.

```json
{"accion": "rele", "id": 2, "estado": true}
```

### ACK (`hw/<hw_id>/ack`)

Lo publica el Root como respuesta a un comando. El web lo guarda como `ultimo_ack` del nodo.

## Seguridad

- Mosquitto no admite conexiones anónimas (`broker/config/mosquitto.conf`).
- Cada cliente tiene su usuario y una ACL (`broker/config/acl`):
  - `gateway` (Root): escribe telemetría y ack, lee comandos.
  - `web`: lee telemetría y ack, escribe comandos.
- Las contraseñas se guardan en `broker/config/passwd`, ignorado por Git.
