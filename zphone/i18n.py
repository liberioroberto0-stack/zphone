"""Lightweight Russian / English localization for ZPhone Desktop (GTK 4 & Qt 6)."""

from __future__ import annotations

import re
from typing import Dict

_LANG: str = "ru"


def get_language() -> str:
    return _LANG


def set_language(lang: str) -> None:
    global _LANG
    _LANG = "en" if (lang or "").strip().lower().startswith("en") else "ru"


RU_TO_EN: Dict[str, str] = {
    # Navigation / Main tabs
    "Набор": "Dialer",
    "Звонок": "Call",
    "Чаты": "Chats",
    "История": "History",
    "Контакты": "Contacts",
    "Настройки": "Settings",
    "Настройки ZPhone": "ZPhone Settings",
    "Настройки и SIP-аккаунты": "Settings & SIP Accounts",
    "О программе": "About",
    "Меню": "Menu",
    "Выход": "Quit",
    "Выход (полностью)": "Quit Completely",
    "Показать / скрыть ZPhone": "Show / Hide ZPhone",

    # Settings tabs & groups
    "SIP-аккаунты": "SIP Accounts",
    "Учётные записи SIP": "SIP Accounts",
    "Аудио и Видео": "Audio & Video",
    "Кодеки": "Codecs",
    "Безопасность и Общие": "Security & General",
    "Язык интерфейса": "Interface Language",
    "Язык программы": "Application Language",
    "Выберите язык интерфейса (перезапустите ZPhone для полного применения)": "Choose interface language (restart ZPhone to apply everywhere)",
    "Язык изменён — перезапустите ZPhone для полного применения": "Language changed — restart ZPhone to apply everywhere",

    # Accounts
    "Поддерживается несколько SIP-серверов одновременно (UDP / TCP / TLS + ZRTP).": "Multiple simultaneous SIP servers supported (UDP / TCP / TLS + ZRTP).",
    "Добавить аккаунт": "Add Account",
    "+ Добавить": "+ Add",
    "Новый SIP-аккаунт": "New SIP Account",
    "Редактировать SIP-аккаунт": "Edit SIP Account",
    "Нет настроенных SIP-аккаунтов": "No SIP accounts configured",
    "Нажмите «Добавить аккаунт», чтобы подключиться к вашему SIP-серверу": "Click 'Add Account' to connect to your SIP server",
    "Активный SIP-аккаунт": "Active SIP Account",
    "SIP: нет аккаунтов": "SIP: no accounts",
    "SIP: не подключён": "SIP: disconnected",
    "Не зарегистрирован": "Not registered",
    "Подключён": "Connected",
    "Подключение...": "Connecting...",
    "Отключён": "Disabled",
    "Ошибка": "Error",
    "Переподключить": "Reconnect",
    "Переподключить SIP": "Reconnect SIP",
    "Отображаемое имя": "Display Name",
    "Отображаемое имя:": "Display Name:",
    "Имя пользователя (SIP User)": "Username (SIP User)",
    "SIP пользователь:": "SIP User:",
    "Auth ID (опционально)": "Auth ID (optional)",
    "Auth ID (опц.):": "Auth ID (opt.):",
    "Пароль": "Password",
    "Пароль:": "Password:",
    "SIP-домен / сервер (напр. sip.example.com)": "SIP Domain / Server (e.g. sip.example.com)",
    "SIP-домен / сервер:": "SIP Domain / Server:",
    "Порт сервера": "Server Port",
    "Порт (0 = DNS SRV):": "Port (0 = DNS SRV):",
    "0 — DNS SRV (если SRV нет, то 5060/5061)": "0 — DNS SRV (fallback 5060/5061)",
    "Транспорт SIP": "SIP Transport",
    "Транспорт:": "Transport:",
    "Outbound Proxy (опц., sip:proxy.example.com)": "Outbound Proxy (opt., sip:proxy.example.com)",
    "sip:proxy.example.com (опционально)": "sip:proxy.example.com (optional)",
    "STUN-сервер (напр. stun.l.google.com:19302)": "STUN Server (e.g. stun.l.google.com:19302)",
    "STUN-сервер:": "STUN Server:",
    "Глобальный STUN-сервер": "Global STUN Server",
    "Глобальный STUN:": "Global STUN:",
    "Глобальный ICE (RFC 5245)": "Global ICE (RFC 5245)",
    "Включить ICE (обход NAT)": "Enable ICE (NAT traversal)",
    "Шифрование медиа": "Media Encryption",
    "Шифрование медиа:": "Media Encryption:",
    "Шифрование по умолчанию": "Default Encryption",
    "Шифрование по умолчанию:": "Default Encryption:",
    "Обязательное шифрование": "Mandatory Encryption",
    "Обязательное шифрование (отклонять незашифрованные звонки)": "Mandatory encryption (reject unencrypted calls)",
    "Требовать шифрование обязательно": "Require encryption",
    "Запрещать незашифрованные звонки": "Reject unencrypted calls",
    "Отклонять звонки, если не удалось согласовать ZRTP/SRTP": "Reject calls if ZRTP/SRTP cannot be negotiated",
    "Время регистрации (сек)": "Registration Expiry (sec)",
    "Регистрация (сек):": "Registration (sec):",
    "Аккаунт включён": "Account enabled",
    "Использовать по умолчанию": "Use as default",
    "Сохранить и подключить": "Save & Connect",
    "Сохранить": "Save",
    "Отмена": "Cancel",
    "Закрыть": "Close",
    "Удалить": "Delete",
    "Редактировать": "Edit",
    "Понятно": "Got it",
    "Открыть": "Open",
    "Скрыть": "Hide",
    "SIP-прокси / Outbound Proxy (опц., напр. proxy.example.com:5060)": "SIP Proxy / Outbound Proxy (opt., e.g. proxy.example.com:5060)",
    "SIP-прокси (Outbound Proxy):": "SIP Proxy (Outbound Proxy):",
    "proxy.example.com:5060 (опционально)": "proxy.example.com:5060 (optional)",
    "Не удалось ответить на входящий звонок": "Failed to answer incoming call",
    "Камера": "Camera",
    "Выключить / включить камеру": "Mute / unmute camera",
    "Мелодия звонка (.wav):": "Ringtone (.wav):",
    "По умолчанию (встроенная мелодия .wav)": "Default (built-in .wav ringtone)",
    "Обзор...": "Browse...",
    "Выберите мелодию звонка": "Choose ringtone",
    "Вы": "You",
    "Подключён": "Connected",
    "Подключение...": "Connecting...",
    "Ошибка": "Error",
    "Отключён": "Disabled",
    "Очистить": "Clear",
    "Копировать": "Copy",
    "Копировать ID": "Copy ID",
    "Основные данные": "Basic Details",
    "Шифрование ZRTP и NAT": "ZRTP Encryption & NAT",
    "Шифрование, NAT и сеть": "Encryption, NAT & Network",
    "Глобальные настройки шифрования по умолчанию для всех звонков.": "Global default encryption settings for all calls.",
    "ZRTP (рекомендуется — E2E с SAS-кодом)": "ZRTP (recommended — E2E with SAS)",
    "Без шифрования": "No encryption",
    "Без шифрования (ожидание ZRTP/SRTP...)": "No encryption (waiting for ZRTP/SRTP...)",

    # Audio & Video
    "Аудиоустройства (PipeWire / PulseAudio / ALSA)": "Audio Devices (PipeWire / PulseAudio / ALSA)",
    "Микрофон": "Microphone",
    "Микрофон:": "Microphone:",
    "Динамики / Наушники": "Speakers / Headphones",
    "Динамики / наушники:": "Speakers / Headphones:",
    "Устройство звонка (рингтон)": "Ringer Device",
    "Устройство звонка:": "Ringer Device:",
    "По умолчанию": "Default",
    "Камера и видео": "Camera & Video",
    "Веб-камера (V4L2)": "Webcam (V4L2)",
    "Веб-камера:": "Webcam:",
    "Камера не обнаружена": "No camera detected",
    "Проверка веб-камеры": "Webcam Test",
    "Запустить предпросмотр видеопотока": "Start camera preview",
    "Включить предпросмотр": "Start Preview",
    "Остановить предпросмотр": "Stop Preview",
    "Включить предпросмотр камеры": "Start Camera Preview",
    "Остановить предпросмотр камеры": "Stop Camera Preview",

    # Codecs & Opus
    "Аудиокодеки": "Audio Codecs",
    "<b>Аудиокодеки</b>": "<b>Audio Codecs</b>",
    "Включите или отключите аудиокодеки, используемые при согласовании SIP/SDP.": "Enable or disable audio codecs offered during SIP/SDP negotiation.",
    "Аудиокодеки не найдены": "No audio codecs found",
    "Видеокодеки": "Video Codecs",
    "<b>Видеокодеки</b>": "<b>Video Codecs</b>",
    "Включите или отключите видеокодеки для видеозвонков.": "Enable or disable video codecs for video calls.",
    "Видеокодеки не найдены": "No video codecs found",
    "Пакетизация аудио (ptime)": "Audio Packetization (ptime)",
    "<b>Пакетизация аудио (ptime)</b>": "<b>Audio Packetization (ptime)</b>",
    "Произвольная длительность RTP-пакета в мс (0 — автоматически).": "Custom RTP packet duration in ms (0 = auto).",
    "Исходящий ptime (Upload, мс)": "Upload ptime (ms)",
    "Исходящий ptime (Upload, мс):": "Upload ptime (ms):",
    "Входящий ptime (Download / SDP, мс)": "Download / SDP ptime (ms)",
    "Входящий ptime (Download, мс):": "Download ptime (ms):",
    "0 — по умолчанию кодека": "0 — codec default",
    "0 — не задавать": "0 — auto",
    "0 (авто)": "0 (auto)",
    "Настройки Opus": "Opus Settings",
    "<b>Настройки Opus</b>": "<b>Opus Settings</b>",
    "Полоса пропускания, битрейт, потери, сложность, FEC, DTX и DRED.": "Bandwidth, bitrate, packet loss, complexity, FEC, DTX, and DRED.",
    "Полоса пропускания Opus": "Opus Bandwidth",
    "Полоса Opus:": "Opus Bandwidth:",
    "Авто": "Auto",
    "Авто (9)": "Auto (9)",
    "Opus NB (Narrowband — 8 кГц)": "Opus NB (Narrowband — 8 kHz)",
    "Opus WB (Wideband — 16 кГц)": "Opus WB (Wideband — 16 kHz)",
    "Opus SWB (Super-Wideband — 24 кГц)": "Opus SWB (Super-Wideband — 24 kHz)",
    "Opus FB (Fullband — 48 кГц)": "Opus FB (Fullband — 48 kHz)",
    "Битрейт (OPUS_SET_BITRATE, кбит/с)": "Bitrate (OPUS_SET_BITRATE, kbps)",
    "Битрейт (6–510 кбит/с, 0=авто):": "Bitrate (6–510 kbps, 0=auto):",
    "0 — авто, либо произвольно 6–510 кбит/с": "0 — auto, or custom 6–510 kbps",
    "Ожидаемые потери (OPUS_SET_PACKET_LOSS_PERC, %)": "Expected Packet Loss (OPUS_SET_PACKET_LOSS_PERC, %)",
    "Ожидаемые потери (0–100%):": "Expected Packet Loss (0–100%):",
    "Произвольно 0–100%": "Custom 0–100%",
    "Сложность энкодера (OPUS_SET_COMPLEXITY)": "Encoder Complexity (OPUS_SET_COMPLEXITY)",
    "Сложность (1–10, 0=авто):": "Complexity (1–10, 0=auto):",
    "0 — авто (9), либо произвольно 1–10": "0 — auto (9), or custom 1–10",
    "Режим VoIP / SILK (OPUS_APPLICATION_VOIP)": "VoIP / SILK Mode (OPUS_APPLICATION_VOIP)",
    "Режим VoIP / SILK (OPUS_APPLICATION_VOIP) — приоритет голоса": "VoIP / SILK Mode (OPUS_APPLICATION_VOIP) — voice priority",
    "Приоритет голоса (SILK), подавление лишних частот": "Voice priority (SILK), suppresses non-speech frequencies",
    "Автоподстройка потерь (OPUS_SET_PACKET_LOSS_PERC) по RTCP": "Auto Packet Loss (OPUS_SET_PACKET_LOSS_PERC) via RTCP",
    "Автоподстройка потерь по RTCP": "Auto Packet Loss via RTCP",
    "Меняет OPUS_SET_PACKET_LOSS_PERC на лету по потерям RTCP RR/XR": "Adjusts OPUS_SET_PACKET_LOSS_PERC live from RTCP RR/XR",
    "Меняет OPUS_SET_PACKET_LOSS_PERC на лету по RTCP RR/XR": "Adjusts OPUS_SET_PACKET_LOSS_PERC live from RTCP RR/XR",
    "Динамическая подстройка DRED (OPUS_SET_DRED_DURATION) по RTCP": "Dynamic DRED (OPUS_SET_DRED_DURATION) via RTCP",
    "Динамический DRED по RTCP": "Dynamic DRED via RTCP",
    "Меняет OPUS_SET_DRED_DURATION на лету по потерям RTCP RR/XR": "Adjusts OPUS_SET_DRED_DURATION live from RTCP RR/XR",
    "Меняет OPUS_SET_DRED_DURATION на лету по RTCP RR/XR": "Adjusts OPUS_SET_DRED_DURATION live from RTCP RR/XR",
    "Лимит Opus DRED": "Opus DRED Limit",
    "SIP: не подключён": "SIP: disconnected",
    "SIP: нет аккаунтов": "SIP: no accounts",
    "Демо-режим": "Demo mode",
    "Запись остановлена": "Recording stopped",
    "Не удалось начать запись": "Could not start recording",
    "Не удалось остановить запись": "Could not stop recording",
    "ZRTP SAS подтверждён и сохранён в кэше": "ZRTP SAS verified and cached",
    "Подтверждение ZRTP SAS сброшено": "ZRTP SAS verification cleared",
    "Проверка отключена": "Checks disabled",
    "Установка отменена пользователем": "Installation cancelled by user",
    "Обновление установлено! Перезапуск ZPhone...": "Update installed! Restarting ZPhone...",
    "Запуск установщика обновления...": "Launching update installer...",
    "Запуск установки обновления...": "Starting update installation...",
    "Применение портативного обновления...": "Applying portable update...",
    "Скачанный файл обновления не найден": "Downloaded update file not found",
    "Загрузка прервалась неполностью": "Download was interrupted",
    "Размер обновления не совпадает с данными релиза": "Update size does not match the release metadata",
    "Контрольная сумма обновления не совпадает с данными релиза": "Update checksum does not match the release metadata",
    "В архиве обновления неверная структура": "The update archive has an invalid layout",
    "В архиве обновления отсутствует ZPhone.exe": "The update archive does not contain ZPhone.exe",
    "В релизе не найден установочный файл для вашей ОС": "No installer package found for your OS in this release",
    "Не удалось совершить звонок — проверьте SIP-аккаунт и адрес.": "Failed to place call — check your SIP account and address.",
    "Введите SIP URI или номер для перевода:": "Enter SIP URI or number to transfer to:",
    "SIP-адрес или номер:": "SIP address or number:",
    "0 (авто)": "0 (auto)",
    " мс": " ms",
    "FEC (useinbandfec=1) — коррекция потерь пакетов": "FEC (useinbandfec=1) — in-band packet loss correction",
    "Встроенная коррекция потерянных пакетов": "Built-in packet loss recovery",
    "DTX (usedtx=1) — экономия трафика в паузах": "DTX (usedtx=1) — save bandwidth during silence",
    "Прерывистая передача (экономия трафика в паузах)": "Discontinuous transmission (saves bandwidth in silence)",
    "DRED (usedred=1) • Премиум": "DRED (usedred=1) • Premium",
    "DRED (usedred=1) — доступно в сборке с libopus 1.6.1": "DRED (usedred=1) — available in libopus 1.6.1 build",
    "DRED (usedred=1) • Премиум — глубокое восстановление потерь (активировано)": "DRED (usedred=1) • Premium — deep packet loss recovery (activated)",
    "Глубокое восстановление потерь (libopus 1.6.1) — активировано": "Deep packet loss recovery (libopus 1.6.1) — activated",
    "Доступно в сборке с кастомным SDK libopus 1.6.1": "Available in custom libopus 1.6.1 SDK build",
    "Глубина DRED (OPUS_SET_DRED_DURATION, мс)": "DRED Depth (OPUS_SET_DRED_DURATION, ms)",
    "Глубина DRED (10–1040 мс):": "DRED Depth (10–1040 ms):",
    "Произвольно 10–1040 мс": "Custom 10–1040 ms",
    "Премиум-функция Opus DRED": "Opus DRED Premium Feature",

    # General / Tray / Updates / License / About
    "Интерфейс, трей и записи": "Interface, Tray & Recordings",
    "Сворачивать в системный трей при закрытии окна": "Minimize to system tray when closing window",
    "Приложение продолжит принимать звонки и SIP MESSAGE в фоне": "App will keep receiving calls and SIP MESSAGE in background",
    "Системные уведомления и звуки": "System notifications & sounds",
    "Показывать уведомления о входящих звонках и сообщениях": "Show notifications for incoming calls and messages",
    "Папка для записей звонков": "Call Recordings Folder",
    "Папка записей:": "Recordings Folder:",
    "Файл рингтона (опц., WAV/OGG/MP3)": "Ringtone File (opt., WAV/OGG/MP3)",
    "Активация ZPhone": "ZPhone Activation",
    "<b>Активация ZPhone</b>": "<b>ZPhone Activation</b>",
    "ID устройства": "Device ID",
    "Статус": "Status",
    "Активировать": "Activate",
    "Ключ активации (ZPH1-...)": "Activation Key (ZPH1-... / ZPH2-...)",
    "Ключ активации (ZPH1-... / ZPH2-...)": "Activation Key (ZPH1-... / ZPH2-...)",
    "Активировано (Opus DRED без ограничений)": "Activated (Opus DRED unlimited)",
    "Активировано (без ограничения длительности)": "Activated (unlimited call duration)",
    "Статус: Активировано (Opus DRED без ограничений)": "Status: Activated (Opus DRED unlimited)",
    "Статус: Активировано (без ограничения длительности)": "Status: Activated (unlimited)",
    "Неверный ключ активации для этого устройства": "Invalid activation key for this device",
    "Это устройство заблокировано в списке отзыва": "This device is blocked in the revocation list",
    "Обновления программы": "Software Updates",
    "Разрешить проверку обновлений": "Allow update checks",
    "Разрешить проверку обновлений с GitHub": "Allow checking for updates on GitHub",
    "Запрашивать последнюю версию с GitHub": "Check GitHub for latest release",
    "Проверка версии": "Version Check",
    "Нажмите кнопку, чтобы проверить наличие новой версии": "Click to check for a newer version",
    "Проверить обновления": "Check for Updates",
    "Проверка...": "Checking...",
    "Проверка обновлений отключена": "Update checks disabled",
    "Проверка отключена": "Check disabled",
    "Обновить": "Update",
    "Релизы не найдены": "No releases found",
    "Установка обновления (введите пароль в окне системы)...": "Installing update (enter password in system prompt)...",
    "Запуск установки обновления...": "Starting update installation...",
    "Запуск установщика обновления...": "Launching update installer...",
    "Применение портативного обновления...": "Applying portable update...",
    "Обновление установлено! Перезапуск ZPhone...": "Update installed! Restarting ZPhone...",
    "Установка отменена пользователем": "Installation cancelled by user",
    "Скачанный файл обновления не найден": "Downloaded update file not found",
    "Загрузка прервалась неполностью": "Download interrupted before completion",
    "В релизе не найден установочный файл для вашей ОС": "No installer asset found for your OS in this release",
    "Версия": "Version",
    "Версия:": "Version:",
    "Дата сборки": "Build Date",
    "Дата сборки:": "Build Date:",
    "Создатель": "Author",
    "Создатель:": "Author:",
    "Кодек Opus": "Opus Codec",
    "Кодек Opus:": "Opus Codec:",
    "Стандартный (linphone-sdk)": "Standard (linphone-sdk)",
    "Стандартный (системный liblinphone)": "Standard (system liblinphone)",
    "Репозиторий GitHub": "GitHub Repository",
    "Репозиторий:": "Repository:",
    "Открыть GitHub": "Open GitHub",
    "Современный SIP/ZRTP софтфон для аудио, видеозвонков и SIP MESSAGE": "Modern SIP/ZRTP softphone for audio, video calls, and SIP MESSAGE",
    "Современный SIP/ZRTP софтфон для аудио, видеозвонков и SIP MESSAGE.": "Modern SIP/ZRTP softphone for audio, video calls, and SIP MESSAGE.",

    # Dialer / Call / Stats / Transfer
    "Номер или sip:user@domain": "Number or sip:user@domain",
    "Аудиозвонок": "Audio Call",
    "Видеозвонок": "Video Call",
    "Не удалось переключить видео": "Could not switch video",
    "Быстрый набор": "Quick Dial",
    "<b>Быстрый набор</b>": "<b>Quick Dial</b>",
    "★ Быстрый набор ▸": "★ Quick Dial ▸",
    "★ Быстрый набор ◂": "★ Quick Dial ◂",
    "Показать или скрыть панель быстрого набора": "Show or hide Quick Dial panel",
    "Добавьте контакты на вкладке «Контакты»": "Add contacts in the Contacts tab",
    "Стереть символ": "Backspace",
    "Нет активных звонков": "No active calls",
    "Наберите номер на вкладке «Набор» или выберите контакт для аудио/видеозвонка по SIP / ZRTP.": "Dial a number in the Dialer tab or pick a contact for a SIP / ZRTP audio or video call.",
    "Ожидание": "Idle",
    "Входящий звонок": "Incoming Call",
    "Входящий звонок...": "Incoming call...",
    "Входящий аудиозвонок": "Incoming audio call",
    "Входящий видеозвонок": "Incoming video call",
    "Набор номера...": "Dialing...",
    "Соединение...": "Connecting...",
    "Гудки...": "Ringing...",
    "Раннее медиа...": "Early media...",
    "Подключено": "Connected",
    "Разговор": "In Call",
    "Постановка на удержание...": "Pausing...",
    "На удержании": "On Hold",
    "Возобновление...": "Resuming...",
    "Удержано собеседником": "Held by remote",
    "Обновление медиа...": "Updating media...",
    "Завершён": "Ended",
    "Ошибка звонка": "Call Error",
    "Ответить": "Answer",
    "Отклонить": "Decline",
    "Видео": "Video",
    "Микр.": "Mute",
    "Выключить микрофон": "Mute microphone",
    "Включить / выключить видео": "Toggle video",
    "Отключить отправку камеры": "Disable camera transmission",
    "Удержание (Hold)": "Hold",
    "Клавиатура DTMF": "DTMF Keypad",
    "Запись": "Record",
    "Запись звонка": "Record call",
    "● Запись": "● Rec",
    "Запись остановлена": "Recording stopped",
    "Перевод": "Transfer",
    "Перевод звонка": "Call Transfer",
    "Перевод звонка (Transfer)": "Call Transfer",
    "Слепой перевод (Blind Transfer) на SIP URI или номер:": "Blind Transfer to SIP URI or number:",
    "Введите SIP URI или номер для перевода:": "Enter SIP URI or number to transfer to:",
    "Сопровождаемый перевод (соединить с другим звонком):": "Attended Transfer (connect with another call):",
    "Перевести сейчас": "Transfer Now",
    "Инфо": "Info",
    "Сброс": "Hang Up",
    "Завершить звонок": "End Call",
    "Статистика звонка": "Call Statistics",
    "Статистика текущего звонка": "Current Call Statistics",
    "<b>Шифрование</b>": "<b>Encryption</b>",
    "Шифрование: ожидание...": "Encryption: waiting...",
    "<b>ZRTP подтверждён</b>": "<b>ZRTP Verified</b>",
    "<b>ZRTP активен — сверьте код SAS</b>": "<b>ZRTP Active — Verify SAS</b>",
    "<b>Без шифрования</b>": "<b>Unencrypted</b>",
    "Защищённое соединение": "Encrypted connection",
    "Назовите код собеседнику для проверки": "Read the SAS code to verify with peer",
    "Медиапоток зашифрован": "Media stream encrypted",
    "Ожидание ZRTP / SRTP...": "Waiting for ZRTP / SRTP...",
    "Подтвердить SAS": "Verify SAS",
    "Сбросить": "Reset",
    "ZRTP SAS подтверждён": "ZRTP SAS verified",
    "ZRTP SAS подтверждён и сохранён в кэше": "ZRTP SAS verified and cached",
    "Подтверждение ZRTP SAS сброшено": "ZRTP SAS verification cleared",
    "Тест вх.": "Test Call",
    "Тест входящего видеозвонка (демо)": "Test incoming video call (demo)",
    "Демо-режим": "Demo Mode",
    "Демо-режим активен — звонки и SIP MESSAGE эмулируются локально": "Demo mode active — calls and SIP MESSAGE are emulated locally",
    "Нет SIP-аккаунта": "No SIP Account",
    "Не удалось инициировать звонок — проверьте SIP-аккаунт и адрес": "Failed to place call — check SIP account and address",
    "Не удалось совершить звонок — проверьте SIP-аккаунт и адрес.": "Failed to place call — check SIP account and address.",

    # Chat / History / Contacts
    "+ Новый чат": "+ New Chat",
    "Новый SIP-чат": "New SIP Chat",
    "SIP Сообщения": "SIP Messages",
    "SIP-сообщение": "SIP Message",
    "Введите SIP MESSAGE...": "Type SIP MESSAGE...",
    "Отправить": "Send",
    "Выберите диалог": "Select a conversation",
    "Выберите диалог слева или нажмите «+» для отправки SIP MESSAGE.": "Select a conversation on the left or click '+' to send a SIP MESSAGE.",
    "Укажите SIP-адрес или номер получателя:": "Enter recipient SIP URI or number:",
    "sip:user@domain или 102": "sip:user@domain or 102",
    "Поиск чатов...": "Search chats...",
    "Удалить переписку": "Delete conversation",
    "Вы": "You",
    "Все": "All",
    "Пропущенные": "Missed",
    "Входящие": "Incoming",
    "Исходящие": "Outgoing",
    "С видео": "Video",
    "Пропущен": "Missed",
    "Отклонён": "Declined",
    "История звонков пуста": "Call history is empty",
    "Совершённые и принятые звонки появятся здесь автоматически": "Placed and received calls will appear here automatically",
    "Перезвонить": "Call Back",
    "Открыть чат": "Open Chat",
    "Написать SIP-сообщение": "Send SIP Message",
    "+ В контакты": "+ Contact",
    "Добавить в контакты": "Add to Contacts",
    "Удалить запись": "Delete Entry",
    "Добавить контакт": "Add Contact",
    "Новый контакт": "New Contact",
    "Редактировать контакт": "Edit Contact",
    "Нет контактов": "No contacts",
    "Контакты не найдены": "No contacts found",
    "Нажмите «Добавить контакт», чтобы сохранить SIP-адрес собеседника": "Click 'Add Contact' to save a peer's SIP address",
    "Поиск контактов...": "Search contacts...",
    "Поиск по имени или SIP URI...": "Search by name or SIP URI...",
    "Избранное": "Favorites",
    "Избранные": "Favorites",
    "Избранный контакт": "Favorite contact",
    "Имя": "Name",
    "Имя:": "Name:",
    "SIP-адрес или номер:": "SIP URI or number:",
    "Телефон / внутренний номер": "Phone / Extension",
    "Телефон:": "Phone:",
    "Организация": "Organization",
    "Организация:": "Organization:",
    "Заметки": "Notes",
    "Заметки:": "Notes:",
}

_PREFIX_REPLACEMENTS = [
    ("Доступна новая версия:", "New version available:"),
    ("Установлена актуальная версия (", "You are on the latest version ("),
    ("Ошибка проверки обновлений:", "Update check failed:"),
    ("Ошибка скачивания:", "Download failed:"),
    ("Ошибка установки пакета:", "Package install failed:"),
    ("Ошибка запуска установки:", "Failed to start install:"),
    ("Ошибка запуска установщика:", "Failed to launch installer:"),
    ("Ошибка распаковки обновления:", "Failed to extract update:"),
    ("Ошибка подготовки портативного обновления:", "Failed to prepare the portable update:"),
    ("Обновить до ", "Update to "),
    ("Скачивание:", "Downloading:"),
    ("Скачивание ", "Downloading "),
    ("Текущая версия:", "Current version:"),
    ("<b>Обновления программы</b> (текущая:", "<b>Software Updates</b> (current:"),
    ("Собеседник:", "Peer:"),
    ("Состояние:", "State:"),
    ("Длительность:", "Duration:"),
    ("Аудиокодек:", "Audio codec:"),
    ("Видеокодек:", "Video codec:"),
    ("RTT (задержка):", "RTT (latency):"),
    ("Потери пакетов:", "Packet loss:"),
    ("Битрейт:", "Bitrate:"),
    ("Шифрование:", "Encryption:"),
    ("<b>Шифрование:", "<b>Encryption:"),
    ("Лимит Opus DRED: осталось", "Opus DRED limit: remaining"),
    ("Звонок (", "Call ("),
    ("Чаты (", "Chats ("),
    ("SIP сообщение от ", "SIP message from "),
    ("Запись начата:", "Recording started:"),
    ("Звонок переведён на ", "Call transferred to "),
    ("Сопровождаемый перевод на ", "Attended transfer to "),
    ("Соединить с ", "Connect with "),
    ("Статус: Ограничение ", "Status: Limit "),
    ("Статус: Срок действия ключа истёк ", "Status: License key expired on "),
    ("Статус: Ключ деактивирован", "Status: License key revoked"),
    ("Статус: Активировано", "Status: Activated"),
    ("Срок действия этого ключа истёк (", "This license key expired on ("),
    ("Срок действия ключа истёк ", "License key expired on "),
    ("Ключ деактивирован", "License key revoked"),
    ("Активировано (", "Activated ("),
    ("Ограничение ", "Limit "),
    ("Звонок завершён: лимит Opus DRED (", "Call ended: Opus DRED limit ("),
    ("Звонок завершён: без ключа активации Opus DRED ограничен ", "Call ended: without an activation key Opus DRED is limited to "),
    ("Автоустановка не поддерживается для файла: ", "Auto-install is not supported for file: "),
    ("Не найден pkexec/apt-get. Установите вручную: ", "pkexec/apt-get not found. Install manually: "),
    ("Архив скачан: ", "Archive downloaded: "),
    ("Премиум-функция (libopus 1.6.1). Без ключа активации на Opus ограничение ", "Premium feature (libopus 1.6.1). Without a key, Opus calls are limited to "),
    ("DRED (usedred=1) • Премиум (без ключа активации на Opus ограничение ", "DRED (usedred=1) • Premium (without a key, Opus limit "),
    ("ZRTP подтверждён (", "ZRTP verified ("),
    ("ZRTP — сверьте SAS (", "ZRTP — verify SAS ("),
    ("ID устройства:", "Device ID:"),
    ("Звонков:", "Calls:"),
    ("Сообщений:", "Messages:"),
]

_INLINE_REPLACEMENTS = [
    (" (у вас ", " (current "),
    (" (до ", " (until "),
    (" (Opus DRED без ограничений)", " (Opus DRED unlimited)"),
    (" — ограничение ", " — limit "),
    (" без ключа активации", " without an activation key"),
    ("Обычный Opus (без DRED) и другие кодеки работают без ограничений.", "Standard Opus (without DRED) and other codecs are unlimited."),
    (" сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)", " sec when Opus DRED is enabled (standard Opus & other codecs unlimited)"),
    (" (SAS подтверждён)", " (SAS verified)"),
    ("•  ● ЗАПИСЬ", "•  ● REC"),
    ("• ● ЗАПИСЬ", "• ● REC"),
    (" кбит/с", " kbps"),
    (" кГц", " kHz"),
    (" Гц", " Hz"),
    (" кан.", " ch"),
    (" мс", " ms"),
    (" МБ)", " MB)"),
    (" сек)", " sec)"),
    (" сек.", " sec."),
    (" сек</b>", " sec</b>"),
    (" сек", " sec"),
    (" онлайн", " online"),
]


def tr(text: str) -> str:
    if _LANG != "en" or not text:
        return text
    exact = RU_TO_EN.get(text)
    if exact is not None:
        return exact
    res = text
    for ru_p, en_p in _PREFIX_REPLACEMENTS:
        if ru_p in res:
            res = res.replace(ru_p, en_p)
    for ru_i, en_i in _INLINE_REPLACEMENTS:
        if ru_i in res:
            res = res.replace(ru_i, en_i)
    return res


def translate_gtk_tree(widget) -> None:
    """Recursively translate visible text on a GTK 4 / Libadwaita widget tree when lang == 'en'."""
    if _LANG != "en" or widget is None:
        return
    try:
        # Window / Page / Group / Row titles & subtitles
        for getter, setter in (
            ("get_title", "set_title"),
            ("get_subtitle", "set_subtitle"),
            ("get_description", "set_description"),
            ("get_label", "set_label"),
            ("get_tooltip_text", "set_tooltip_text"),
            ("get_placeholder_text", "set_placeholder_text"),
        ):
            if hasattr(widget, getter) and hasattr(widget, setter):
                try:
                    val = getattr(widget, getter)()
                    if isinstance(val, str) and val:
                        new_val = tr(val)
                        if new_val != val:
                            getattr(widget, setter)(new_val)
                except Exception:
                    pass

        # Adw.ViewStack pages
        if hasattr(widget, "get_pages"):
            try:
                pages = widget.get_pages()
                n = pages.get_n_items() if hasattr(pages, "get_n_items") else 0
                for idx in range(n):
                    pg = pages.get_item(idx)
                    if pg is not None and hasattr(pg, "get_title") and hasattr(pg, "set_title"):
                        t = pg.get_title()
                        if t:
                            nt = tr(t)
                            if nt != t:
                                pg.set_title(nt)
            except Exception:
                pass

        # Recurse children
        if hasattr(widget, "get_first_child"):
            ch = widget.get_first_child()
            while ch is not None:
                translate_gtk_tree(ch)
                ch = ch.get_next_sibling()
        if hasattr(widget, "get_content"):
            try:
                c = widget.get_content()
                if c is not None and c is not widget:
                    translate_gtk_tree(c)
            except Exception:
                pass
    except Exception:
        pass


def _translate_single_qt_widget(widget) -> None:
    if hasattr(widget, "windowTitle") and hasattr(widget, "setWindowTitle"):
        t = widget.windowTitle()
        if t:
            nt = tr(t)
            if nt != t:
                widget.setWindowTitle(nt)
    if hasattr(widget, "text") and hasattr(widget, "setText"):
        cls_name = type(widget).__name__
        if cls_name not in ("QLineEdit", "QTextEdit", "QPlainTextEdit"):
            t = widget.text()
            if isinstance(t, str) and t:
                nt = tr(t)
                if nt != t:
                    widget.setText(nt)
    if hasattr(widget, "placeholderText") and hasattr(widget, "setPlaceholderText"):
        t = widget.placeholderText()
        if t:
            nt = tr(t)
            if nt != t:
                widget.setPlaceholderText(nt)
    if hasattr(widget, "toolTip") and hasattr(widget, "setToolTip"):
        t = widget.toolTip()
        if t:
            nt = tr(t)
            if nt != t:
                widget.setToolTip(nt)
    if hasattr(widget, "tabText") and hasattr(widget, "setTabText") and hasattr(widget, "count"):
        for i in range(widget.count()):
            t = widget.tabText(i)
            if t:
                nt = tr(t)
                if nt != t:
                    widget.setTabText(i, nt)
    if hasattr(widget, "itemText") and hasattr(widget, "setItemText") and hasattr(widget, "count"):
        for i in range(widget.count()):
            t = widget.itemText(i)
            if t:
                nt = tr(t)
                if nt != t:
                    widget.setItemText(i, nt)
    if hasattr(widget, "specialValueText") and hasattr(widget, "setSpecialValueText"):
        t = widget.specialValueText()
        if t:
            nt = tr(t)
            if nt != t:
                widget.setSpecialValueText(nt)
    if hasattr(widget, "suffix") and hasattr(widget, "setSuffix"):
        t = widget.suffix()
        if t:
            nt = tr(t)
            if nt != t:
                widget.setSuffix(nt)


def translate_qt_tree(widget) -> None:
    """Translate visible text on a Qt 6 / PySide6 widget tree in a single flat pass when lang == 'en'."""
    if _LANG != "en" or widget is None:
        return
    try:
        _translate_single_qt_widget(widget)
        if hasattr(widget, "findChildren"):
            from PySide6.QtGui import QAction
            from PySide6.QtWidgets import QWidget

            for ch in widget.findChildren(QWidget):
                if ch is not widget:
                    _translate_single_qt_widget(ch)
            for act in widget.findChildren(QAction):
                t = act.text()
                if t:
                    nt = tr(t)
                    if nt != t:
                        act.setText(nt)
    except Exception:
        pass
