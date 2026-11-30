# Contrato MQTT del Proyecto Aura (LightHub)

Resumen del contrato MQTT AURA **v4.6** tal como lo usan el broker (`broker/`) y el sistema web (`web/`) de este repo.

- Fuente: `docs/CONTRATO_MQTT.md` del repo público [aura-firmware](https://github.com/Universidad-Nacional-de-Rafaela/aura-firmware). La copia normativa está en el repo privado `aura-app`; ante una diferencia, manda esa.
- El cliente MQTT vive en el **Gateway Root**. El Centralizador no habla MQTT: entrega sus tramas por ESP-MESH (`LOTE`) y el Root publica cada dato con el `hw_id` de la hoja que lo midió.
- En este repo, el sistema web cumple el rol de **backend**: guarda cada dato y responde el `ack`.

## Identificador de nodo

`hw_id = mac-<12 hex minúsculas>` (`aura_hw_id_de_mac` en `components/aura_protocol/include/aura_util.h:105`).

## Árbol de tópicos

| Tópico | Publica | Consume | QoS | Retain |
| :--- | :--- | :--- | :--- | :--- |
| `hw/<hw_id>/data` | Root | Web | 1 | no |
| `hw/<hw_id>/status` | Root (incluye LWT) | Web | 1 | **sí** |
| `hw/<hw_id>/response` | Root | Web | 1 | no |
| `hw/<hw_id>/alerts/<tipo>` | Root | Web | 1 | no |
| `hw/<hw_id>/ack` | Web | Root | 1 | no |
| `hw/<hw_id>/command` | Web | Root | 1 | no |

El Root solo consume `ack` y `command` (`aura_parsear_topico`, `aura_util.h:119-151`).

## Payloads

### `data` (Root → web)

```json
{"values": {"temp": 22.5, "hum": 48}, "ingest_id": "3f1c…", "ts": "2026-11-30T19:45:00Z", "adaptador": "mac-aabbccddeeff"}
```

- `values` e `ingest_id` son obligatorios. `ts` se omite si la hoja no tiene hora válida.
- Si `values` no es un objeto, el backend responde `rechazado`.

### `ack` (web → Root)

Se publica **después** de guardar la muestra:

```json
{"ingest_id": "3f1c…", "resultado": "persistido"}
```

`resultado` puede ser `persistido`, `duplicado`, `cuarentena`, `descartado` o `rechazado` (`aura_ack_confirma`, `aura_util.h:154`). `motivo` solo se incluye con `rechazado`. Sin ack, la hoja reintenta la muestra.

La web usa `persistido` (muestra nueva), `duplicado` (`ingest_id` ya guardado) y `rechazado`.

### `status` (Root → web, retenido)

```json
{"status": "online", "details": {"rol": "raiz", "nodos_en_mesh": 4}}
```

Los motivos de `offline` son `sin_tramas` y `fuera_de_la_malla`. El LWT del Root es `{"status": "offline"}` en su propio `hw/<hw_id>/status`.

### `command` (web → Root)

```json
{"command": "set_config", "params": {"aula": "a101"}, "command_id": "7b0e…"}
```

El Root resuelve `ota` y `autorizar_concentrador`. El resto lo reenvía a la hoja, con un máximo de 180 B.

### `response` (Root → web)

```json
{"status": "aplicado", "details": {"command_id": "7b0e…"}}
```

`status` puede ser `transmitido`, `recibido`, `aplicado` o `rechazado`. Solo `aplicado` confirma la ejecución. `details.motivo` explica un rechazo (`comando_muy_grande`, `nodo_no_alcanzable`, `sin_resultado_del_nodo`, …).

### `alerts/<tipo>` (Root → web)

```json
{"severity": "warning", "message": "…", "details": {"campo": "co2", "motivo": "fuera_de_rango"}, "ts": "…"}
```

`<tipo>` cumple `[a-z_]{1,24}` (`aura_alerta_tipo_valido`, `aura_util.h:162`).

## Seguridad

- Sin conexiones anónimas. Un usuario por cliente con ACL (`broker/config/acl`):
  - `raiz` publica `data`, `status`, `response` y `alerts/+`; lee `command` y `ack`.
  - `web` hace lo inverso.
- Sin TLS: solo apto para la red del laboratorio.
- Las contraseñas están en `broker/config/passwd`, ignorado por Git.
