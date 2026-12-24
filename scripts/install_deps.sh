#!/usr/bin/env bash
set -euo pipefail

echo "=== Установка системных зависимостей ZPhone для Ubuntu 24.04 ==="
sudo apt update
sudo apt install -y \
    build-essential \
    pkg-config \
    liblinphone-dev \
    linphone-common \
    libmediastreamer-dev \
    libortp-dev \
    libbctoolbox-dev \
    libbzrtp-dev \
    python3-gi \
    python3-gi-cairo \
    gir1.2-gtk-4.0 \
    gir1.2-adw-1 \
    gir1.2-gstreamer-1.0 \
    gstreamer1.0-plugins-base \
    gstreamer1.0-plugins-good

echo "=== Готово! Теперь выполните: ./scripts/build.sh ==="
