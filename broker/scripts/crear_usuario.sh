#!/usr/bin/env bash
# Uso: ./scripts/crear_usuario.sh <usuario> <contraseña>
# Crea o actualiza una entrada en config/passwd usando mosquitto_passwd dentro de Docker.
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Uso: $0 <usuario> <contraseña>" >&2
    exit 1
fi

cd "$(dirname "$0")/.."
touch config/passwd

docker run --rm \
    -v "$PWD/config:/mosquitto/config" \
    eclipse-mosquitto:2 \
    mosquitto_passwd -b /mosquitto/config/passwd "$1" "$2"

# El contenedor de Mosquitto corre sin root: el archivo debe ser legible por él.
chmod 644 config/passwd

echo "Usuario '$1' actualizado en broker/config/passwd"
