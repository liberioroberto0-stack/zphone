#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_NAME="zphone"
PKG_VERSION="1.2.39-1"
ARCH="$(dpkg --print-architecture)"
DIST_DIR="$ROOT_DIR/dist"
DEB_PATH="$DIST_DIR/${PKG_NAME}_${PKG_VERSION}_${ARCH}.deb"

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

STAGE="$WORK_DIR/pkg"
ENGINE_SO="$WORK_DIR/libzphone_engine.so"

echo "=== Подготовка нативного движка libzphone_engine.so ==="
CUSTOM_SDK_LIB=""
if [ -n "${ZPHONE_CUSTOM_SDK_DIR:-}" ] && [ -f "$ZPHONE_CUSTOM_SDK_DIR/include/linphone/core.h" ]; then
    echo "Используется кастомный SDK (libopus 1.6.1 + DRED): $ZPHONE_CUSTOM_SDK_DIR"
    CUSTOM_SDK_LIB="$ZPHONE_CUSTOM_SDK_DIR/lib"
    [ -d "$ZPHONE_CUSTOM_SDK_DIR/lib64" ] && [ ! -d "$CUSTOM_SDK_LIB" ] && CUSTOM_SDK_LIB="$ZPHONE_CUSTOM_SDK_DIR/lib64"
    MS_LIB="-lmediastreamer"
    [ -e "$CUSTOM_SDK_LIB/libmediastreamer2.so" ] && MS_LIB="-lmediastreamer2"
    gcc -O2 -Wall -Wextra -Wno-deprecated-declarations -fPIC -std=c11 -DZPHONE_OPUS_DRED=1 \
        -isystem "$ZPHONE_CUSTOM_SDK_DIR/include" -shared \
        -Wl,--as-needed -Wl,--no-undefined -Wl,--disable-new-dtags -Wl,-rpath,'$ORIGIN/sdklib' -Wl,-rpath-link,"$CUSTOM_SDK_LIB" \
        -o "$ENGINE_SO" \
        "$ROOT_DIR/engine/zphone_engine.c" \
        -L"$CUSTOM_SDK_LIB" -llinphone $MS_LIB -lbctoolbox -lortp -lpthread
    strip --strip-unneeded "$ENGINE_SO" 2>/dev/null || true
elif [ -f /usr/include/linphone/core.h ]; then
    make -C "$ROOT_DIR/engine" TARGET="$ENGINE_SO"
    strip --strip-unneeded "$ENGINE_SO" 2>/dev/null || true
else
    echo "liblinphone-dev не установлен в системе — скачиваем временный sysroot из репозиториев Ubuntu..."
    SYSROOT="$WORK_DIR/sysroot"
    mkdir -p "$SYSROOT/debs" "$SYSROOT/root"
    (
        cd "$SYSROOT/debs"
        apt-get download \
            liblinphone-dev libmediastreamer-dev libortp-dev libbctoolbox-dev libbellesip-dev libbzrtp-dev \
            liblinphone11t64 libmediastreamer13t64 libortp16 libbctoolbox1t64 libbzrtp1 libbellesip2t64
        for f in *.deb; do
            dpkg-deb -x "$f" "$SYSROOT/root"
        done
    )
    LIB_DIR="$SYSROOT/root/usr/lib/$(dpkg-architecture -qDEB_HOST_MULTIARCH)"
    INC_DIR="$SYSROOT/root/usr/include"
    gcc -O2 -Wall -Wextra -fPIC -std=c11 -isystem "$INC_DIR" -shared \
        -Wl,--as-needed -Wl,--no-undefined -Wl,-rpath-link,"$LIB_DIR" \
        -o "$ENGINE_SO" \
        "$ROOT_DIR/engine/zphone_engine.c" \
        -L"$LIB_DIR" -llinphone -lmediastreamer -lbctoolbox -lortp -lpthread
    strip --strip-unneeded "$ENGINE_SO" 2>/dev/null || true
fi

echo "=== Сборка структуры пакета $PKG_NAME ($PKG_VERSION, $ARCH) ==="
mkdir -p \
    "$STAGE/DEBIAN" \
    "$STAGE/usr/bin" \
    "$STAGE/usr/lib/zphone" \
    "$STAGE/usr/share/zphone" \
    "$STAGE/usr/share/applications" \
    "$STAGE/usr/share/icons/hicolor/scalable/apps" \
    "$STAGE/usr/share/doc/zphone"

# Native C engine
install -m 0755 "$ENGINE_SO" "$STAGE/usr/lib/zphone/libzphone_engine.so"
if [ -n "$CUSTOM_SDK_LIB" ] && [ -d "$CUSTOM_SDK_LIB" ]; then
    mkdir -p "$STAGE/usr/lib/zphone/sdklib"
    cp -a "$CUSTOM_SDK_LIB"/*.so* "$STAGE/usr/lib/zphone/sdklib/"
    if [ -d "$CUSTOM_SDK_LIB/mediastreamer/plugins" ]; then
        mkdir -p "$STAGE/usr/lib/zphone/sdkplugins"
        cp -a "$CUSTOM_SDK_LIB/mediastreamer/plugins/"* "$STAGE/usr/lib/zphone/sdkplugins/" 2>/dev/null || true
    fi
    if [ -f "$ZPHONE_CUSTOM_SDK_DIR/share/belr/grammars/vcard_grammar" ]; then
        cp -a "$ZPHONE_CUSTOM_SDK_DIR/share" "$STAGE/usr/lib/zphone/sdkshare"
    fi
fi

# Python package (excluding __pycache__ and *.pyc)
cp -a "$ROOT_DIR/zphone" "$STAGE/usr/share/zphone/"
find "$STAGE/usr/share/zphone" -type d -name '__pycache__' -exec rm -rf {} +
find "$STAGE/usr/share/zphone" -type f -name '*.pyc' -delete
find "$STAGE/usr/share/zphone" -type d -exec chmod 0755 {} +
find "$STAGE/usr/share/zphone" -type f -exec chmod 0644 {} +

# Executable launcher
cat > "$STAGE/usr/bin/zphone" <<'EOF'
#!/usr/bin/env bash
if [ -d /usr/lib/zphone/sdklib ]; then
    export LD_LIBRARY_PATH="/usr/lib/zphone/sdklib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
if [ -d /usr/lib/zphone/sdkshare ]; then
    export ZPHONE_SDK_RESOURCES="/usr/lib/zphone/sdkshare"
fi
if [ -d /usr/lib/zphone/sdkplugins ]; then
    export ZPHONE_SDK_PLUGINS="/usr/lib/zphone/sdkplugins"
fi
export PYTHONPATH="/usr/share/zphone${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -c 'import sys; from zphone.app import main; raise SystemExit(main(sys.argv[1:]))' "$@"
EOF
chmod 0755 "$STAGE/usr/bin/zphone"

# Desktop entry, icon & bundled ringtone
install -m 0644 "$ROOT_DIR/assets/zphone.svg" "$STAGE/usr/share/icons/hicolor/scalable/apps/zphone.svg"
mkdir -p "$STAGE/usr/share/zphone/assets"
install -m 0644 "$ROOT_DIR/assets/ringtone.wav" "$STAGE/usr/share/zphone/assets/ringtone.wav"
cat > "$STAGE/usr/share/applications/org.zphone.Softphone.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=ZPhone
GenericName=SIP/ZRTP Softphone
Comment=Современный Linux SIP/ZRTP софтфон с видео и SIP MESSAGE
Exec=/usr/bin/zphone
Icon=zphone
Terminal=false
Categories=Network;Telephony;AudioVideo;
StartupWMClass=org.zphone.Softphone
EOF
chmod 0644 "$STAGE/usr/share/applications/org.zphone.Softphone.desktop"

# Docs & copyright
install -m 0644 "$ROOT_DIR/README.md" "$STAGE/usr/share/doc/zphone/README.md"
cat > "$STAGE/usr/share/doc/zphone/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: ZPhone
License: AGPL-3.0-or-later

Files: *
Copyright: 2026 Halt
License: GPL-3.0-or-later
EOF
chmod 0644 "$STAGE/usr/share/doc/zphone/copyright"

# Calculate Installed-Size (in KiB)
INSTALLED_SIZE="$(du -sk "$STAGE/usr" | awk '{print $1}')"

if [ -n "$CUSTOM_SDK_LIB" ]; then
    LINPHONE_DEPS=" libglew2.2, libasound2t64, libpulse0, libglx0, libx11-6,
 libxext6, libxv1, libicu74, libstdc++6, libgcc-s1,"
else
    LINPHONE_DEPS=" liblinphone11t64 (>= 5.2.0),
 libmediastreamer13t64 (>= 1:5.2.0),
 libortp16 (>= 1:5.2.0),
 libbctoolbox1t64 (>= 5.2.0),
 libbzrtp1 (>= 5.2.0),"
fi
if [ ! -d "$STAGE/usr/lib/zphone/sdkshare" ]; then
    LINPHONE_DEPS="$LINPHONE_DEPS
 libbelcard1, libbellesip2t64, linphone-common,"
fi

# DEBIAN/control
cat > "$STAGE/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $PKG_VERSION
Section: net
Priority: optional
Architecture: $ARCH
Installed-Size: $INSTALLED_SIZE
Maintainer: ZPhone <zphone@local>
Depends: python3 (>= 3.10),
 python3-gi,
 python3-gi-cairo,
 python3-cryptography | openssl,
 gir1.2-gtk-4.0,
 gir1.2-adw-1,
 gir1.2-gstreamer-1.0,
 gstreamer1.0-plugins-base,
 gstreamer1.0-plugins-good,
${LINPHONE_DEPS:+$LINPHONE_DEPS
} libc6 (>= 2.34)
Recommends: gstreamer1.0-pipewire | gstreamer1.0-pulseaudio,
 gstreamer1.0-libav
Suggests: gnome-shell-extension-appindicator
Description: Modern Linux SIP/ZRTP audio & video softphone
 ZPhone is a native GTK 4 / Libadwaita SIP softphone powered by liblinphone.
 Features include audio and video calls (Wayland & X11 native), ZRTP media
 encryption with SAS verification, SIP MESSAGE chat, multi-account support,
 call hold/transfer/recording/DTMF, SQLite call and message history,
 address book, desktop notifications, and StatusNotifierItem system tray.
EOF
chmod 0644 "$STAGE/DEBIAN/control"

# DEBIAN/postinst
cat > "$STAGE/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    if command -v py3compile >/dev/null 2>&1; then
        py3compile /usr/share/zphone/zphone || true
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
    fi
fi
exit 0
EOF
chmod 0755 "$STAGE/DEBIAN/postinst"

# DEBIAN/postrm
cat > "$STAGE/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
    find /usr/share/zphone -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database -q /usr/share/applications || true
    fi
    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
    fi
fi
exit 0
EOF
chmod 0755 "$STAGE/DEBIAN/postrm"

mkdir -p "$DIST_DIR"
find "$STAGE" -type d -exec chmod 0755 {} +
dpkg-deb --root-owner-group --build "$STAGE" "$DEB_PATH"

echo "=== Пакет успешно создан ==="
ls -lh "$DEB_PATH"
echo "Установка с автоматическим подтягиванием всех зависимостей:"
echo "  sudo apt install $DEB_PATH"
