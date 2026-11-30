#!/usr/bin/env bash
# Uso: ./scripts/crear_usuario.sh <usuario> <contraseña>
# Crea o actualiza una entrada en config/passwd usando mosquitto_passwd dentro de Docker.
# El archivo queda 0600 y es del usuario del host; el compose lo copia con los permisos que
# exige Mosquitto al arrancar.
set -euo pipefail

if [ "$#" -ne 2 ]; then
    echo "Uso: $0 <usuario> <contraseña>" >&2
    exit 1
fi

cd "$(dirname "$0")/.."

docker run --rm \
    --user "$(id -u):$(id -g)" \
    -v "$PWD/config:/mosquitto/config" \
    -e AURA_USUARIO="$1" -e AURA_CLAVE="$2" \
    eclipse-mosquitto:2 \
    sh -c 'umask 077
           f=/mosquitto/config/passwd
           [ -f "$f" ] || : > "$f"
           mosquitto_passwd -b "$f" "$AURA_USUARIO" "$AURA_CLAVE"'

echo "Usuario '$1' actualizado en broker/config/passwd"
