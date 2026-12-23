# Политика конфиденциальности / Privacy Policy — ZPhone

*Дата вступления в силу / Effective date: 23.12.2026*

---

## Русский

**ZPhone** (`org.zphone.android`, а также десктопные версии для Linux и Windows) — открытый SIP/ZRTP софтфон с лицензией GNU AGPL-3.0.

### 1. Сбор и передача персональных данных
- **ZPhone не собирает, не хранит на внешних серверах и не продаёт персональные данные пользователей.**
- Приложение **не содержит** рекламных SDK, трекеров аналитики или телеметрии.
- Все учётные данные SIP-аккаунтов, контакты, история звонков, сообщения (SIP MESSAGE) и настройки хранятся **исключительно локально** на устройстве пользователя (в локальной базе SQLite).

### 2. Сетевые подключения
Приложение устанавливает сетевые соединения только для выполнения своих основных функций:
- **SIP / RTP / SRTP / ZRTP / STUN / ICE** — напрямую к SIP-серверам и собеседникам, указанным самим пользователем.
- **Проверка обновлений (по выбору пользователя, отключаема в настройках)** — запрос к публичному GitHub API (`api.github.com/repos/liberioroberto0-stack/zphone/releases/latest`) для получения номера последней версии.
- **Проверка отзыва лицензии (при включённой проверке обновлений)** — загрузка публичного списка отозванных SHA-256 хешей (`raw.githubusercontent.com/.../revoked_devices.json`). Локальный идентификатор устройства (`ANDROID_ID`) **не отправляется** на сервер; сравнение SHA-256 выполняется исключительно локально на устройстве.

### 3. Разрешения устройства (Android)
- **Микрофон (`RECORD_AUDIO`), настройки аудио и Bluetooth** — для передачи голоса и работы гарнитуры во время VoIP-звонков.
- **Камера (`CAMERA`)** — исключительно для видеозвонков по инициативе пользователя.
- **Уведомления, вибрация, фоновая служба звонков (`FOREGROUND_SERVICE_PHONE_CALL`, `USE_FULL_SCREEN_INTENT`)** — для приёма входящих звонков и поддержания активного разговора.
- **Интернет и состояние сети** — для SIP-сигнализации и аудио/видеопотоков.

### 4. Контакты
По вопросам конфиденциальности и безопасности обращайтесь через GitHub Issues:
https://github.com/liberioroberto0-stack/zphone/issues

---

## English

**ZPhone** (`org.zphone.android`, as well as Linux and Windows desktop versions) is an open-source SIP/ZRTP softphone licensed under GNU AGPL-3.0.

### 1. Data Collection and Sharing
- **ZPhone does not collect, upload to third-party servers, or sell user personal data.**
- The app contains **no ads, no analytics SDKs, and no telemetry**.
- All SIP account credentials, contacts, call history, SIP messages, and settings are stored **locally on the user's device** (SQLite database).

### 2. Network Connections
ZPhone initiates network requests strictly for its core functionality:
- **SIP / RTP / SRTP / ZRTP / STUN / ICE** — directly to the SIP servers and peers configured by the user.
- **Optional Update Check (toggleable in Settings)** — queries the public GitHub Releases API (`api.github.com/repos/liberioroberto0-stack/zphone/releases/latest`) to check for newer versions.
- **Optional License Revocation Check (when update check is enabled)** — fetches the public revocation list (`raw.githubusercontent.com/.../revoked_devices.json`). Your device identifier (`ANDROID_ID`) is **never transmitted**; SHA-256 matching is performed strictly on-device.

### 3. Android Permissions
- **Microphone (`RECORD_AUDIO`), Audio Settings, Bluetooth** — two-way VoIP voice calls and headset routing.
- **Camera (`CAMERA`)** — user-initiated VoIP video calls only.
- **Notifications, Vibration, Phone Call Foreground Service (`FOREGROUND_SERVICE_PHONE_CALL`, `USE_FULL_SCREEN_INTENT`)** — receiving incoming calls and maintaining active VoIP calls.
- **Internet & Network State** — SIP signaling and RTP/SRTP/ZRTP media transport.

### 4. Contact
For privacy or security questions, please open an issue at:
https://github.com/liberioroberto0-stack/zphone/issues
