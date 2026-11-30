# Broker MQTT (Mosquitto)

Broker del Proyecto Aura. El Gateway Root publica la telemetría y recibe comandos; el sistema web (`web/`) los consume. Contrato de tópicos en `docs/mqtt-contrato.md`.

## Puesta en marcha

```bash
cd broker

# 1. Crear los usuarios (una sola vez por usuario)
./scripts/crear_usuario.sh gateway <contraseña-del-root>
./scripts/crear_usuario.sh web <contraseña-de-la-web>

# 2. Levantar el broker
docker compose up -d
docker compose logs -f mosquitto
```

El puerto 1883 queda expuesto en el host. No hay TLS en esta configuración; si el broker sale de la red local, hay que añadir un listener TLS.

## Prueba rápida

Con `mosquitto-clients` instalado:

```bash
# Terminal 1: escuchar telemetría
mosquitto_sub -h localhost -t 'hw/+/telemetria' -u web -P <contraseña-de-la-web>

# Terminal 2: publicar como gateway
mosquitto_pub -h localhost -t 'hw/mac-001122334455/telemetria' \
    -u gateway -P <contraseña-del-root> -m '{"temp": 22.5}'
```

Una conexión sin usuario debe ser rechazada:

```bash
mosquitto_sub -h localhost -t 'hw/#'   # debe fallar con "Connection Refused: not authorised"
```

## Archivos

- `docker-compose.yml`: servicio Mosquitto 2.
- `config/mosquitto.conf`: listener, autenticación y persistencia.
- `config/acl`: permisos por usuario.
- `config/passwd`: contraseñas (generado, ignorado por Git).
- `scripts/crear_usuario.sh`: alta de usuarios.
