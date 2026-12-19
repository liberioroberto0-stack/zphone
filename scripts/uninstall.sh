#!/usr/bin/env bash
set -euo pipefail

PURGE_DATA=0
if [ "${1:-}" = "--purge-data" ]; then
    PURGE_DATA=1
fi

echo "=== Полное удаление пакета zphone и всех автоматически установленных зависимостей ==="
sudo apt purge --autoremove -y zphone

if [ "$PURGE_DATA" -eq 1 ]; then
    echo "=== Удаление пользовательских данных (~/.local/share/zphone) ==="
    rm -rf "$HOME/.local/share/zphone"
else
    echo "Пользовательские данные (история, контакты, ZRTP-кэш) сохранены в ~/.local/share/zphone."
    echo "Чтобы удалить и их, выполните: rm -rf ~/.local/share/zphone (или запустите $0 --purge-data)"
fi

echo "=== Готово ==="
