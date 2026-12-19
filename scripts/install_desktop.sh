#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APPS_DIR="$HOME/.local/share/applications"
ICONS_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"

mkdir -p "$APPS_DIR" "$ICONS_DIR"
cp "$ROOT_DIR/assets/zphone.svg" "$ICONS_DIR/zphone.svg"

cat > "$APPS_DIR/org.zphone.Softphone.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ZPhone
GenericName=SIP/ZRTP Softphone
Comment=Современный Linux SIP/ZRTP софтфон с видео и SIP MESSAGE
Exec=python3 $ROOT_DIR/run.py
Icon=zphone
Terminal=false
Categories=Network;Telephony;AudioVideo;
StartupWMClass=org.zphone.Softphone
EOF

update-desktop-database "$APPS_DIR" 2>/dev/null || true
echo "=== Ярлык установлен: $APPS_DIR/org.zphone.Softphone.desktop ==="
