# ZPhone — Linux SIP / ZRTP Softphone

Современный нативный софтфон для Linux (Ubuntu / GNOME / GTK 4 + Libadwaita) на базе движка **liblinphone 5.2** (C-модуль `libzphone_engine.so`).

## Возможности

- **Аудио- и видеозвонки** (Opus, G.711, VP8/H.264, V4L2-камеры, Picture-in-Picture для предпросмотра своей камеры).
- **Работает нативно на Wayland и X11** — собственный mediastreamer2-фильтр `ZPhoneVideoSink` передаёт RGB-кадры напрямую в GTK 4 (`Gdk.MemoryTexture`) без проблем с X11 reparenting.
- **ZRTP шифрование (RFC 6189)** с отображением **SAS-кода**, алгоритма шифрования / обмена ключами, подтверждением/сбросом SAS и сохранением кэша доверенных собеседников (`zrtp_secrets.db`). Также поддерживаются SRTP и DTLS-SRTP.
- **SIP MESSAGE (RFC 3428)** — полноценный чат с историей диалогов, статусами доставки, счётчиками непрочитанных и уведомлениями.
- **Мультиаккаунты SIP** — поддержка нескольких учётных записей (UDP / TCP / TLS, Outbound Proxy, STUN, ICE) и быстрое переключение активного аккаунта.
- **Полный набор функций звонка**:
  - Удержание (`Hold / Resume`) и переключение между несколькими звонками
  - Слепой перевод (`Blind Transfer`) и сопровождаемый перевод (`Attended Transfer`)
  - Клавиатура `DTMF` во время разговора
  - Включение/выключение видео и камеры прямо во время звонка
  - Запись разговоров (`.mkv` в `~/.local/share/zphone/recordings/`)
  - Телеметрия качества связи в реальном времени (RTT, jitter, потери пакетов, битрейт)
- **История и контакты (SQLite)** — хранение истории звонков (с фильтрами и метками ZRTP/видео/записи), истории чатов и адресной книги с избранными контактами в `~/.local/share/zphone/zphone.db`.
- **Интеграция с Linux-десктопом**:
  - Иконка в системном трее (`StatusNotifierItem` по D-Bus — работает в Ubuntu AppIndicator и KDE) и сворачивание в трей при закрытии окна
  - Системные уведомления с кнопками «Ответить» / «Отклонить» / «Открыть чат»
  - Синтезированный рингтон и звук сообщений через GStreamer (или собственный аудиофайл в настройках)

## Установка из `.deb` пакета (рекомендуется, Ubuntu 24.04)

Готовый пакет уже содержит скомпилированный нативный движок `libzphone_engine.so` и автоматически устанавливает все зависимости (`liblinphone`, `libbzrtp`, `libmediastreamer`, GTK 4, Libadwaita, GStreamer):

```bash
cd /home/dimm/projects/zphone
sudo apt install ./dist/zphone_1.0.0-1_amd64.deb
```

После установки приложение доступно в меню приложений и из терминала командой `zphone`.

> Важно: используйте именно `sudo apt install ./dist/zphone_1.0.0-1_amd64.deb` (а не просто `dpkg -i`), чтобы `apt` сам скачал и установил все зависимости. Если всё же ставите через `dpkg -i`, выполните следом `sudo apt -f install`.

Пересобрать `.deb` пакет из исходников можно командой:
```bash
./scripts/build_deb.sh
```

## Установка из исходников (для разработки)

1. Установите системные пакеты:
   ```bash
   cd /home/dimm/projects/zphone
   ./scripts/install_deps.sh
   ```
2. Соберите нативный C-движок:
   ```bash
   ./scripts/build.sh
   ```
3. Запустите приложение:
   ```bash
   ./run.py
   ```
4. (Опционально) Установите ярлык в меню приложений:
   ```bash
   ./scripts/install_desktop.sh
   ```

## Демо-режим (проверка интерфейса без установки пакетов)

Даже до сборки `libzphone_engine.so` вы можете запустить приложение в локальном демо-режиме (эмулируются исходящие/входящие видеозвонки с анимированным видеопотоком, ZRTP SAS-код и эхо SIP MESSAGE):

```bash
./run.py --demo
```

## Где хранятся данные

- База данных (аккаунты, контакты, история звонков, сообщения, настройки): `~/.local/share/zphone/zphone.db` (права `0600`)
- Кэш ZRTP-секретов: `~/.local/share/zphone/zrtp_secrets.db`
- Записи звонков: `~/.local/share/zphone/recordings/`

## Архитектура проекта

- `engine/zphone_engine.h`, `engine/zphone_engine.c` — тонкая C-обёртка вокруг `liblinphone` + потокобезопасный `MSFilter` (`ZPhoneVideoSink`) для видео.
- `zphone/storage.py` — слой хранения SQLite.
- `zphone/engine_bridge.py` — `ctypes`-мост к `libzphone_engine.so`, `DemoEngine` и центральный `PhoneController`.
- `zphone/tray.py`, `zphone/notifications.py` — D-Bus трей (`StatusNotifierItem`) и GStreamer/Gio уведомления.
- `zphone/ui/` — интерфейс на GTK 4 и Libadwaita (`dialer_view.py`, `call_view.py`, `chat_view.py`, `history_view.py`, `contacts_view.py`, `settings_dialog.py`, `main_window.py`).
