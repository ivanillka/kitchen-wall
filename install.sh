#!/usr/bin/env bash
# Kitchen Wall installer — run on the Home Assistant host (or point CFG at a mounted /config).
# Usage: ./install.sh [/config]
set -euo pipefail
CFG="${1:-/config}"
HERE="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$CFG/www/kitchen" "$CFG/packages" "$CFG/scripts"
cp -v "$HERE"/www/*      "$CFG/www/kitchen/"
cp -v "$HERE"/packages/* "$CFG/packages/"
cp -v "$HERE"/scripts/*  "$CFG/scripts/"
chmod +x "$CFG"/scripts/*.py 2>/dev/null || true

cat <<'EOF'

Done. Next:
  1) add secrets: freekiosk_api_key, grocy_api_key, openrouter_vision_key  (see README)
  2) replace placeholders: homeassistant.local, TABLET_IP, your-host.your-tailnet.ts.net, your-home.ui.nabu.casa
  3) point the tablet kiosk browser at:  https://<your-ha>/local/kitchen/wall.html?v=1
  4) Developer tools -> YAML -> reload all (or restart Home Assistant)
EOF
