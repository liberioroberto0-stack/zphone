# ZPhone — кроссплатформенный SIP / ZRTP софтфон (Linux, Windows, Android)

**ZPhone** — современный софтфон с открытым исходным кодом на базе движка **liblinphone**, поддерживающий аудио- и видеозвонки, сквозное шифрование **ZRTP (с проверкой SAS)**, **SIP MESSAGE**, **прямые звонки по IP (P2P)**, тонкую настройку **Opus / ptime / кодеков**, телеметрию качества связи и хранение истории в SQLite.

Готовые сборки под **Linux (`.deb`)**, **Windows x64 (`Setup.exe` + `portable.zip`)** и **Android (`.apk`)** публикуются на странице [GitHub Releases](https://github.com/liberioroberto0-stack/zphone/releases).

---

## Основные возможности

### Звонки и медиа
- **Аудио- и видеозвонки** (Opus, G.722, PCMA/PCMU, G.729, GSM, Speex, VP8, H.264 и др.) с окном предпросмотра своей камеры **Picture-in-Picture (PiP)**.
- **Нативная работа на Wayland и X11 (Linux)** — собственный потокобезопасный mediastreamer2-фильтр `ZPhoneVideoSink` конвертирует кадры YUV420P → RGB24 и передаёт их напрямую в GTK 4 (`Gdk.MemoryTexture`) без проблем с X11 reparenting.
- **Управление звонком**:
  - Удержание (`Hold / Resume`) и переключение между несколькими активными звонками
  - Слепой (**Blind Transfer**) и сопровождаемый (**Attended Transfer**) перевод
  - Клавиатура **DTMF** во время разговора
  - Включение/выключение видео и камеры прямо во время звонка, переключение фронтальной/тыловой камеры на Android
  - Запись разговоров в `.mkv` (на десктопе)
  - Громкая связь / микрофон / выбор аудио- и видеоустройств (PulseAudio/PipeWire, WASAPI, V4L2) + тест камеры в настройках

### Шифрование и безопасность
- **ZRTP (RFC 6189)** с отображением **SAS-кода**, подтверждением/сбросом доверия и сохранением кэша доверенных собеседников (`zrtp_secrets.db`).
- Поддержка **SRTP (SDES)** и **DTLS-SRTP**.
- Опция **«Обязательное шифрование»** (отклонять незашифрованные звонки).
- Поддержка **SIP over TLS**, а также TCP и UDP.

### SIP-аккаунты, DNS SRV и прямые звонки по IP (P2P)
- **Мультиаккаунты**: одновременная работа нескольких SIP-учёток с быстрым переключением активной, редактированием и включением/отключением каждой учётки без удаления.
- **DNS SRV (RFC 3263)**: при указании порта `0` клиент автоматически запрашивает SRV-записи домена (`_sips._tcp`, `_sip._tls`, `_sip._tcp`, `_sip._udp`), а при их отсутствии использует стандартный порт.
- **Прямые звонки по IP (без SIP-сервера)**:
  - Звонки, видеозвонки, ZRTP и SIP MESSAGE напрямую на `192.168.x.x`, `IP:порт` или `sip:user@IP:порт`.
  - Работают **одновременно с активной SIP-учёткой** (прямой вызов по IP автоматически обходит outbound proxy SIP-сервера, не разрывая регистрацию).
  - На Android на экране набора отображается текущий локальный адрес телефона (`Прямой IP: sip:192.168.x.x:5060`) с кнопкой копирования, а в настройках задаётся фиксированный локальный SIP-порт.
- Поддержка **Outbound Proxy**, **STUN** и **ICE (RFC 5245)** для обхода NAT.

### Тонкая настройка кодеков, `ptime` и Opus
- Включение/отключение любых аудио- и видеокодеков с сохранением в SQLite.
- **Произвольный `ptime`** (длительность RTP-пакетов в мс, `0 = авто`): раздельно для **Upload** (исходящий) и **Download / SDP** (входящий).
- **Настройки Opus**:
  - Полоса пропускания: **Авто**, **Opus NB** (Narrowband, 8 кГц), **Opus WB** (Wideband, 16 кГц), **Opus SWB** (Super-Wideband, 24 кГц), **Opus FB** (Fullband, 48 кГц) — задаёт `maxplaybackrate` и `sprop-maxcapturerate`.
  - Отключаемый **FEC (`useinbandfec=1`)** — встроенная коррекция потерь пакетов.
  - Отключаемый **DTX (`usedtx=1`)** — экономия трафика в паузах речи.

### Статистика текущего звонка (по кнопке на экране)
Во время звонка доступна кнопка **«Инфо»**, открывающая обновляемую в реальном времени статистику:
- Используемый аудио- и видеокодек + параметры `FMTP`
- Длительность, **RTT** (задержка), **Jitter** и размер джиттер-буфера
- Потери пакетов (`↓ приём / ↑ отправка`, %)
- Битрейт аудио и видео (`↓ / ↑ кбит/с`)
- Статус **ICE**, режим шифрования и алгоритмы **ZRTP** (шифр, обмен ключами, Post-Quantum)

### Сообщения, история, контакты и обновления
- **SIP MESSAGE (RFC 3428)**: список диалогов, счётчики непрочитанных, статусы доставки, уведомления.
- **История звонков**: фильтры (все / пропущенные / входящие / исходящие / видео), метки ZRTP и видео, быстрый обратный звонок, чат и кнопка **«Сохранить в контакты»**.
- **Адресная книга**: поиск, избранные контакты, выдвижная панель **«Быстрый набор»** на десктопе.
- **Проверка обновлений**: отдельная кнопка «Проверить обновления» в настройках (запрашивает последний релиз с GitHub) и переключатель, позволяющий полностью отключить сетевые проверки.

---

## Установка

### Linux (Ubuntu 24.04 / Linux Mint 22, `amd64`)

1. Скачайте `zphone_*_amd64.deb` со страницы [Releases](https://github.com/liberioroberto0-stack/zphone/releases).
2. Установите через `apt` (все runtime-зависимости — `liblinphone11t64`, `libmediastreamer13t64`, `libbzrtp1`, GTK 4, Libadwaita, GStreamer — подтянутся автоматически):
   ```bash
   sudo apt install ./zphone_1.2.18-1_amd64.deb
   ```
3. Запуск из меню приложений (**ZPhone**) или из терминала:
   ```bash
   zphone
   ```

**Полное удаление на Linux (включая автоустановленные зависимости):**
```bash
sudo apt purge --autoremove zphone
# Опционально — удалить историю, контакты, кэш ZRTP и записи:
rm -rf ~/.local/share/zphone
```

### Windows 10 / 11 (x64)

На странице [Releases](https://github.com/liberioroberto0-stack/zphone/releases) доступны два варианта (все DLL `liblinphone` и Qt 6 уже внутри):
- **`ZPhone-*-win64-setup.exe`** — стандартный установщик с ярлыками и полным удалением через «Приложения и возможности».
- **`ZPhone-*-win64-portable.zip`** — портативная версия (распаковать и запустить `ZPhone.exe`).

### Android 8.0+ (API 26+, `arm64-v8a` / `armeabi-v7a`)

1. Скачайте **`ZPhone-*-android.apk`** со страницы [Releases](https://github.com/liberioroberto0-stack/zphone/releases) и установите на телефон.
2. Выдайте разрешения (микрофон, камера, уведомления).
3. Приложение запускает постоянный **`ForegroundService`**, который удерживает SIP-регистрацию и локальный порт для прямых звонков по IP в фоне.
4. APK подписывается постоянным ключом проекта — новые версии устанавливаются прямо поверх старых без удаления и без потери настроек.

---

## Сборка из исходников

### Linux (GTK 4 / Libadwaita + C-движок)
```bash
./scripts/install_deps.sh   # Установить liblinphone-dev, GTK4, Libadwaita, GStreamer
./scripts/build.sh          # Собрать engine/libzphone_engine.so
./run.py                    # Запустить приложение
./run.py --demo             # Локальный демо-режим (без SIP-сервера)
./scripts/build_deb.sh      # Собрать .deb пакет в dist/
```

### Windows (Qt 6 / PySide6 + CMake/MSVC)
Требуются Visual Studio Build Tools (C++), CMake, Python 3.12 и (опционально) Inno Setup 6:
```powershell
./scripts/build_windows.ps1
```
Скрипт скачает `liblinphone-sdk-win64`, соберёт `zphone_engine.dll`, упакует `ZPhone.exe` через PyInstaller и создаст `portable.zip` и `setup.exe` в `dist/`.

### Android (Kotlin + Jetpack Compose + Gradle)
```bash
cd android
gradle assembleRelease
```
Готовый APK появится в `android/app/build/outputs/apk/release/app-release.apk`.

---

## Где хранятся данные

| Платформа | База SQLite, кэш ZRTP и записи |
|---|---|
| **Linux** | `~/.local/share/zphone/` (`zphone.db`, `zrtp_secrets.db`, `recordings/`) |
| **Windows** | `%APPDATA%\ZPhone\` (`zphone.db`, `zrtp_secrets.db`, `recordings/`) |
| **Android** | Приватное хранилище приложения (`zphone.db`, `zrtp_secrets.db`) |

---

## Структура проекта

```text
zphone/
├── engine/                     # Кроссплатформенный C-движок (liblinphone + ZPhoneVideoSink)
│   ├── zphone_engine.h         # C ABI (DLL/SO exports)
│   ├── zphone_engine.c         # SIP, ZRTP, видео, аудиоустройства, кодеки, ptime, Opus, SIP MESSAGE
│   ├── Makefile                # Сборка libzphone_engine.so (Linux)
│   └── CMakeLists.txt          # Сборка zphone_engine.dll (Windows) и .so (Linux)
├── zphone/                     # Python-приложение для Linux и Windows
│   ├── models.py               # Модели данных и нормализация SIP URI
│   ├── storage.py              # SQLite хранилище (аккаунты, контакты, история, чаты, настройки)
│   ├── engine_bridge.py        # ctypes-мост к C-движку, DemoEngine и PhoneController
│   ├── updater.py              # Проверка новых релизов на GitHub
│   ├── tray.py                 # Нативный D-Bus трей StatusNotifierItem (Linux)
│   ├── notifications.py        # Уведомления и рингтон на GStreamer (Linux)
│   ├── app.py / style.css      # Точка входа и стили GTK 4 / Libadwaita
│   ├── ui/                     # Экраны GTK 4 (dialer, call, chat, history, contacts, settings)
│   └── qt_ui/                  # Нативный интерфейс Qt 6 / PySide6 для Windows
├── android/                    # Нативное Android-приложение (Kotlin + Jetpack Compose)
│   └── app/src/main/java/org/zphone/android/
│       ├── data/               # Models.kt, ZPhoneDb.kt (SQLite)
│       ├── sip/                # SipCoreManager.kt, ZPhoneService.kt (ForegroundService)
│       └── ui/                 # MainActivity.kt, Screens.kt (Material 3)
├── packaging/windows/          # Скрипт установщика Inno Setup (zphone.iss)
├── scripts/                    # Скрипты сборки (.deb, Windows, desktop, uninstall)
├── tests/                      # Модульные тесты Python
└── .github/workflows/build.yml # Автосборка Linux .deb + Windows .exe/.zip + Android .apk
```

---

## Автосборка и выпуск релизов (GitHub Actions)

Workflow [`.github/workflows/build.yml`](.github/workflows/build.yml) при каждом `git push` в `main` собирает и проверяет все три платформы (с кэшированием `liblinphone-sdk` для Windows, `pip` и `Gradle`).
При отправке тега `v*` автоматически создаётся **GitHub Release** со всеми артефактами:
```bash
git tag -a v1.2.18 -m "Release v1.2.18"
git push origin v1.2.18
```

---

## Авторство и лицензия

- **Создатель:** Halt (`Copyright (c) 2026 Halt`)
- **Лицензия:** [GNU AGPL-3.0-or-later](LICENSE) (совместима с `linphone-sdk` / `mediastreamer2` AGPL-3.0 и `libopus` BSD-3-Clause).
