# Broker MQTT (Mosquitto)

Broker del Proyecto Aura. El Gateway Root publica datos, estado, respuestas y alertas; el sistema web (`web/`) los guarda, responde los `ack` y envía comandos. Contrato de tópicos en `docs/mqtt-contrato.md`.

## Puesta en marcha

```bash
cd broker

# 1. Crear los usuarios (una sola vez por usuario)
./scripts/crear_usuario.sh raiz <contraseña-del-root>
./scripts/crear_usuario.sh web <contraseña-de-la-web>

# 2. Levantar el broker
docker compose up -d
docker compose logs -f mosquitto
```

El puerto 1883 queda expuesto en el host. En el Root, apuntar `MQTT_HOST` a esta máquina y usar el usuario `raiz` con la contraseña de `MQTT_CLAVE` en su `config_local.h` (repo `aura-firmware`). No hay TLS en esta configuración; si el broker sale de la red local, hay que añadir un listener TLS.

## Prueba rápida

Con `mosquitto-clients` instalado:

```bash
# Terminal 1: escuchar datos
mosquitto_sub -h localhost -t 'hw/+/data' -u web -P <contraseña-de-la-web>

# Terminal 2: publicar como el Root
mosquitto_pub -h localhost -t 'hw/mac-001122334455/data' -q 1 \
    -u raiz -P <contraseña-del-root> \
    -m '{"values": {"temp": 22.5}, "ingest_id": "prueba-1"}'
```

Una conexión sin usuario debe ser rechazada, y la ACL debe impedir que cada usuario publique lo del otro (con MQTT v5 y QoS 1 el rechazo se ve como `Not authorized`):

```bash
mosquitto_sub -h localhost -t 'hw/#'   # debe fallar con "Connection Refused: not authorised"
mosquitto_pub -h localhost -V mqttv5 -q 1 -u web -P <contraseña-de-la-web> \
    -t 'hw/mac-001122334455/data' -m '{}'   # debe avisar "Not authorized"
```

## Archivos

- `docker-compose.yml`: servicio Mosquitto 2.
- `config/mosquitto.conf`: listener, autenticación y persistencia.
- `config/acl`: permisos por usuario.
- `config/passwd`: contraseñas (generado, ignorado por Git).
- `scripts/crear_usuario.sh`: alta de usuarios.
