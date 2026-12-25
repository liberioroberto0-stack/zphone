package org.zphone.android.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

object I18n {
    private const val SETTING_LANG = "app_language"
    private val _lang = MutableStateFlow("ru")
    val lang: StateFlow<String> = _lang.asStateFlow()

    fun current(): String = _lang.value

    fun load(db: ZPhoneDb) {
        val saved = db.getSetting(SETTING_LANG, "ru").trim().lowercase()
        _lang.value = if (saved.startsWith("en")) "en" else "ru"
    }

    fun setLanguage(db: ZPhoneDb, code: String) {
        val norm = if (code.trim().lowercase().startsWith("en")) "en" else "ru"
        db.setSetting(SETTING_LANG, norm)
        _lang.value = norm
    }

    private val ruToEn: Map<String, String> = mapOf(
        // Bottom tabs
        "Набор" to "Dialer",
        "Чаты" to "Chats",
        "История" to "History",
        "Контакты" to "Contacts",
        "Настройки" to "Settings",

        // Dialer / Incoming / Active call
        "Номер или IP:порт / sip:user@host" to "Number or IP:port / sip:user@host",
        "Номер, sip:user@domain или IP" to "Number, sip:user@domain or IP",
        "Без SIP-сервера: введите IP:порт (например 192.168.1.50:5060)" to "No SIP server: enter IP:port (e.g. 192.168.1.50:5060)",
        "Без SIP-сервера (прямые звонки по IP)" to "No SIP server (direct IP calls)",
        "Аудио" to "Audio",
        "Видео" to "Video",
        "Не удалось переключить видео" to "Could not switch video",
        "Чат" to "Chat",
        "Входящий звонок" to "Incoming Call",
        "Входящий видеозвонок" to "Incoming Video Call",
        "Ответить" to "Answer",
        "Отклонить" to "Decline",
        "Перевод" to "Transfer",
        "Перевод звонка" to "Call Transfer",
        "Перевести" to "Transfer",
        "Статистика звонка" to "Call Statistics",
        "Нет данных статистики" to "No statistics available",
        "Закрыть" to "Close",
        "Подтвердить SAS" to "Verify SAS",
        "Подтвердить" to "Verify",
        "Сбросить" to "Reset",
        "ZRTP подтверждён" to "ZRTP Verified",
        "ZRTP — сверьте SAS" to "ZRTP — Verify SAS",
        "Без шифрования" to "Unencrypted",
        "Отмена" to "Cancel",
        "Сохранить" to "Save",
        "Удалить" to "Delete",
        "Применить" to "Apply",
        "Понятно" to "Got it",
        "Скачать" to "Download",
        "Нет" to "None",
        "Готов к звонкам" to "Ready for calls",
        "ZPhone активен" to "ZPhone active",
        "Фоновая служба ZPhone" to "ZPhone Background Service",
        "Входящие звонки" to "Incoming Calls",
        "SIP сообщения" to "SIP Messages",

        // Chats / History / Contacts
        "SIP Сообщения" to "SIP Messages",
        "+ Чат" to "+ Chat",
        "Новый чат" to "New Chat",
        "Новый SIP-чат" to "New SIP Chat",
        "← Назад" to "← Back",
        "Открыть" to "Open",
        "Пока нет переписок" to "No conversations yet",
        "Начать" to "Start",
        "История звонков" to "Call History",
        "Очистить" to "Clear",
        "Все" to "All",
        "Пропущ." to "Missed",
        "Входящие" to "Incoming",
        "Исходящие" to "Outgoing",
        "История пуста" to "History is empty",
        "В контакты" to "Save",
        "Сохранить в контакты" to "Save to Contacts",
        "+ Контакт" to "+ Contact",
        "Добавить" to "Add",
        "Новый контакт" to "New Contact",
        "Редактировать контакт" to "Edit Contact",
        "Поиск контактов..." to "Search contacts...",
        "Контактов нет" to "No contacts yet",
        "Имя" to "Name",
        "SIP URI или IP" to "SIP URI or IP",
        "SIP URI или IP:порт" to "SIP URI or IP:port",
        "Телефон" to "Phone",

        // Settings
        "Настройки ZPhone" to "ZPhone Settings",
        "Язык интерфейса" to "Interface Language",
        "Прямые звонки по IP (P2P)" to "Direct IP Calls (P2P)",
        "Локальный SIP-порт (0 = авто)" to "Local SIP Port (0 = auto)",
        "SIP-аккаунты" to "SIP Accounts",
        "+ Аккаунт" to "+ Account",
        "Аккаунты не добавлены (работают прямые звонки по IP)." to "No accounts added (direct IP calls still work).",
        "Новый SIP-аккаунт" to "New SIP Account",
        "Редактировать аккаунт" to "Edit Account",
        "Редактировать SIP-аккаунт" to "Edit SIP Account",
        "Отображаемое имя" to "Display Name",
        "Логин (SIP User)" to "Username (SIP User)",
        "SIP пользователь" to "SIP Username",
        "Auth ID (опц.)" to "Auth ID (opt.)",
        "Пароль" to "Password",
        "Домен / Сервер" to "Domain / Server",
        "SIP-домен / сервер" to "SIP Domain / Server",
        "Порт (0 = DNS SRV)" to "Port (0 = DNS SRV)",
        "Outbound Proxy (опц.)" to "Outbound Proxy (opt.)",
        "STUN-сервер (опц.)" to "STUN Server (opt.)",
        "ICE (обход NAT)" to "ICE (NAT traversal)",
        "Аккаунт включён" to "Account enabled",
        "Транспорт:" to "Transport:",
        "Шифрование:" to "Encryption:",
        "Шифрование медиа:" to "Media encryption:",
        "Шифрование по умолчанию" to "Default Encryption",
        "Обязательное шифрование" to "Mandatory Encryption",
        "Обязательное ZRTP-шифрование" to "Mandatory ZRTP Encryption",
        "Отклонять незашифрованные звонки" to "Reject unencrypted calls",
        "Пакетизация аудио (ptime)" to "Audio Packetization (ptime)",
        "Пакетизация аудио (ptime, мс)" to "Audio Packetization (ptime, ms)",
        "Введите произвольное значение в мс или 0 = авто" to "Enter any value in ms or 0 = auto",
        "Upload (0=авто)" to "Upload (0=auto)",
        "Download (0=авто)" to "Download (0=auto)",
        "Применить ptime" to "Apply ptime",
        "Upload ptime (мс, 0=авто)" to "Upload ptime (ms, 0=auto)",
        "Download ptime (мс, 0=авто)" to "Download ptime (ms, 0=auto)",
        "Настройки Opus" to "Opus Settings",
        "Полоса пропускания:" to "Bandwidth:",
        "Авто" to "Auto",
        "Битрейт (6–510 кбит/с, 0=авто):" to "Bitrate (6–510 kbps, 0=auto):",
        "Битрейт (6–510 кбит/с, 0=авто) и режим VBR/CBR:" to "Bitrate (6–510 kbps, 0=auto) & VBR/CBR:",
        "кбит/с (6–510, 0=авто)" to "kbps (6–510, 0=auto)",
        "Битрейт кбит/с" to "Bitrate kbps",
        "Каналы (Моно экономит трафик):" to "Channels (Mono saves data):",
        "Моно" to "Mono",
        "Стерео" to "Stereo",
        "Ожидаемые потери (0–100%) и сложность (1–10, 0=авто):" to "Expected loss (0–100%) & complexity (1–10, 0=auto):",
        "Потери % (0–100)" to "Loss % (0–100)",
        "Сложность (1–10)" to "Complexity (1–10)",
        "Применить параметры Opus" to "Apply Opus Settings",
        "Режим VoIP / SILK (OPUS_APPLICATION_VOIP)" to "VoIP / SILK Mode (OPUS_APPLICATION_VOIP)",
        "Приоритет голоса (SILK), подавление лишних частот" to "Voice priority (SILK), suppresses non-speech frequencies",
        "Автоподстройка потерь по RTCP" to "Auto Packet Loss via RTCP",
        "Меняет OPUS_SET_PACKET_LOSS_PERC на лету по RTCP RR/XR" to "Adjusts OPUS_SET_PACKET_LOSS_PERC live via RTCP RR/XR",
        "Динамический DRED по RTCP" to "Dynamic DRED via RTCP",
        "Меняет OPUS_SET_DRED_DURATION на лету по RTCP RR/XR" to "Adjusts OPUS_SET_DRED_DURATION live via RTCP RR/XR",
        "FEC (useinbandfec=1)" to "FEC (useinbandfec=1)",
        "Коррекция потерь пакетов" to "In-band packet loss recovery",
        "DTX (usedtx=1)" to "DTX (usedtx=1)",
        "Экономия трафика в паузах речи" to "Save bandwidth during silence",
        "DRED (usedred=1) • Премиум" to "DRED (usedred=1) • Premium",
        "Глубина DRED (мс, 10–1040):" to "DRED Depth (ms, 10–1040):",
        "Глубина DRED (10–1040 мс)" to "DRED Depth (10–1040 ms)",
        "Глубина DRED, мс (10–1040)" to "DRED Depth, ms (10–1040)",
        "Премиум-функция Opus DRED" to "Opus DRED Premium Feature",
        "Доступно только в сборке с libopus 1.6.1" to "Available only in libopus 1.6.1 build",
        "Аудиокодеки" to "Audio Codecs",
        "Видеокодеки" to "Video Codecs",
        "Обновления программы" to "Software Updates",
        "Разрешить проверку обновлений" to "Allow update checks",
        "Запрос последней версии с GitHub" to "Check GitHub for latest release",
        "Проверить обновления" to "Check for Updates",
        "Проверка..." to "Checking...",
        "Проверка обновлений отключена" to "Update checks disabled",
        "Релизы не найдены" to "No releases found",
        "Обновить" to "Update",
        "Активация ZPhone" to "ZPhone Activation",
        "ID устройства:" to "Device ID:",
        "Ключ активации (ZPH1-...)" to "Activation Key (ZPH1-... / ZPH2-...)",
        "Ключ активации (ZPH1-... / ZPH2-...)" to "Activation Key (ZPH1-... / ZPH2-...)",
        "Активировать" to "Activate",
        "ID устройства скопирован" to "Device ID copied",
        "Активация успешна!" to "Activation successful!",
        "Активация успешна! Ограничение снято." to "Activation successful! Limit removed.",
        "Неверный ключ активации для этого устройства." to "Invalid activation key for this device.",
        "Это устройство заблокировано в списке отзыва." to "This device is blocked in the revocation list.",
        "О программе" to "About",
        "ZPhone — SIP/ZRTP софтфон" to "ZPhone — SIP/ZRTP Softphone",
        "Открыть GitHub" to "Open GitHub",
        "Создатель: Halt" to "Author: Halt",
        "SIP-прокси / Outbound Proxy (опц.)" to "SIP Proxy / Outbound Proxy (opt.)",
        "Обязательное шифрование" to "Mandatory encryption",
        "Использовать по умолчанию" to "Use as default",
        "Нет" to "None",
        "Камера" to "Camera",
        "Видео" to "Video",
        "Выход" to "Exit"
    )

    private val prefixReplacements = listOf(
        "Ваш адрес для входящих:" to "Your incoming address:",
        "Прямой IP:" to "Direct IP:",
        "Текущая версия:" to "Current version:",
        "Доступна новая версия:" to "New version available:",
        "Установлена актуальная версия" to "You are on the latest version",
        "Ошибка проверки:" to "Check failed:",
        "Не удалось проверить" to "Failed to check",
        "Ошибка вызова:" to "Call error:",
        "SIP сообщение от " to "SIP message from ",
        "Обновить до " to "Update to ",
        "Версия:" to "Version:",
        "Дата сборки:" to "Build date:",
        "Создатель:" to "Author:",
        "Кодек Opus:" to "Opus codec:",
        "Длительность:" to "Duration:",
        "Аудиокодек:" to "Audio codec:",
        "Видеокодек:" to "Video codec:",
        "RTT (задержка):" to "RTT (latency):",
        "Потери пакетов:" to "Packet loss:",
        "Аудио битрейт:" to "Audio bitrate:",
        "Видео битрейт:" to "Video bitrate:",
        "Шифрование:" to "Encryption:",
        "Статус: Активировано" to "Status: Activated",
        "Статус: Срок действия ключа истёк " to "Status: License key expired on ",
        "Статус: Ключ деактивирован" to "Status: License key revoked",
        "Статус: Ограничение" to "Status: Limit",
        "Срок действия этого ключа истёк (" to "This license key expired on (",
        "Лимит Opus DRED:" to "Opus DRED limit:",
        "Глубокое восстановление потерь" to "Deep packet loss recovery",
        "Премиум-функция (libopus 1.6.1). Без ключа активации на Opus ограничение" to "Premium feature (libopus 1.6.1). Without activation key Opus is limited to"
    )

    private val inlineReplacements = listOf(
        " (у вас " to " (current ",
        " (до " to " (until ",
        " осталось " to " remaining ",
        " онлайн" to " online",
        " буфер " to " buffer ",
        " сек при включённом Opus DRED (обычный Opus и другие кодеки без ограничений)" to " sec when Opus DRED is enabled (standard Opus & other codecs unlimited)",
        " (Opus DRED без ограничений)" to " (Opus DRED unlimited)",
        " — ограничение " to " — limit ",
        " — активировано" to " — activated",
        "Стандартный" to "Standard",
        " кбит/с" to " kbps",
        " кГц" to " kHz",
        " Гц" to " Hz",
        " кан." to " ch",
        " мс" to " ms",
        " сек" to " sec",
        "Отключён" to "Disabled"
    )

    fun tr(ru: String): String {
        if (_lang.value != "en" || ru.isEmpty()) return ru
        ruToEn[ru]?.let { return it }
        var res = ru
        for ((k, v) in prefixReplacements) {
            if (res.contains(k)) res = res.replace(k, v)
        }
        for ((k, v) in inlineReplacements) {
            if (res.contains(k)) res = res.replace(k, v)
        }
        return res
    }
}
