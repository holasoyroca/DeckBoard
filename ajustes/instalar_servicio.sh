#!/bin/bash
# Instala (o desinstala con --quitar) el servicio que reaplica los ajustes en cada arranque.
# No necesita sudo: es un servicio de usuario de systemd.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
UNIT="$HOME/.config/systemd/user/deckboard-ajustes.service"

if [ "${1:-}" = "--quitar" ]; then
  systemctl --user disable --now deckboard-ajustes.service 2>/dev/null || true
  rm -f "$UNIT"
  systemctl --user daemon-reload
  echo "Servicio quitado."
  exit 0
fi

mkdir -p "$(dirname "$UNIT")"
sed "s#@SCRIPT@#$DIR/aplicar_ajustes.py#" "$DIR/deckboard-ajustes.service" > "$UNIT"
systemctl --user daemon-reload
systemctl --user enable deckboard-ajustes.service
echo "Servicio instalado: se ejecutara en cada arranque."
echo "Probarlo ahora:   systemctl --user start deckboard-ajustes.service"
echo "Ver resultado:    journalctl --user -u deckboard-ajustes.service -n 20"
