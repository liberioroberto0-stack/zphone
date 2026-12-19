#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENGINE_DIR="$ROOT_DIR/engine"

echo "=== Сборка нативного SIP/ZRTP/Видео движка ZPhone ==="
if [ ! -f /usr/include/linphone/core.h ]; then
    echo "ОШИБКА: не найдены заголовки liblinphone-dev (/usr/include/linphone/core.h)."
    echo "Установите зависимости: ./scripts/install_deps.sh"
    exit 1
fi

make -C "$ENGINE_DIR" clean
make -C "$ENGINE_DIR"

echo "=== Успешно собрано: $ENGINE_DIR/libzphone_engine.so ==="
ls -lh "$ENGINE_DIR/libzphone_engine.so"
echo "Запуск приложения: $ROOT_DIR/run.py"
