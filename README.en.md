[Русский](README.md) | **English**

# ZPhone — Cross-Platform SIP / ZRTP Softphone (Linux, Windows, Android)

**ZPhone** is a modern open-source SIP softphone powered by **liblinphone** and a custom **libopus 1.6.1 (DRED + Deep PLC)** build. It supports audio and video calls, end-to-end **ZRTP (with SAS verification)**, **SIP MESSAGE**, **direct IP (P2P) calls**, deep engineering control over **Opus / ptime / codecs** with live RTCP adaptation, real-time call telemetry, bilingual UI (**Russian / English**), and SQLite storage.

Prebuilt binaries for **Linux (`.deb`)**, **Windows x64 (`Setup.exe` + `portable.zip`)**, and **Android (`.apk`)** are published on [GitHub Releases](https://github.com/liberioroberto0-stack/zphone/releases).

---

## Key Highlights

- **Custom `libopus 1.6.1` with neural DRED and Deep PLC on all 3 platforms (Linux, Windows, Android)** — recovers speech even across burst packet losses up to ~1 second (`OPUS_SET_DRED_DURATION` 10–1040 ms, decoder lookahead `seq+2..seq+6`) plus neural Deep PLC for isolated losses.
- **Live RTCP RR/XR Opus adaptation** — toggleable automatic adjustment of `OPUS_SET_PACKET_LOSS_PERC` and dynamic `OPUS_SET_DRED_DURATION` on the fly during an active call based on real network packet loss.
- **Full engineering Opus controls** — forced `OPUS_APPLICATION_VOIP` (**SILK** voice mode + `OPUS_SIGNAL_VOICE`), custom bitrate (`6–510 kbps`, `0 = auto`), **VBR / CBR**, **Mono / Stereo** (Mono by default to save bandwidth), encoder complexity (`1–10`), expected packet loss (`0–100%`), bandwidth (`NB / WB / SWB / FB`), **FEC**, and **DTX**.
- **End-to-end ZRTP (RFC 6189) with SAS verification** — works both through SIP servers and in direct serverless IP (P2P) calls.
- **Direct IP (P2P) calls alongside an active SIP account** — no need to disable your SIP server account to call `IP:port` directly.
- **Native UI on every platform + Bilingual (RU / EN)** — GTK 4 / Libadwaita (Wayland + X11) on Linux, Qt 6 on Windows, Kotlin + Jetpack Compose (Material 3) on Android; switch between Russian (default) and English in Settings.
- **Offline Opus DRED activation (ECDSA P-256)** — standard Opus (with DRED off) and all other codecs are completely unlimited; offline `ZPH1-` / time-limited `ZPH2-` keys unlock Opus DRED with no license server required.

---

## Features

### Calls & Media
- **Audio & Video calls** (Opus 1.6.1, G.722, PCMA/PCMU, G.729, GSM, Speex, VP8, H.264, etc.) with local **Picture-in-Picture (PiP)** camera preview.
- **Native Wayland & X11 video on Linux** — custom thread-safe mediastreamer2 `ZPhoneVideoSink` converts YUV420P → RGB24 directly into GTK 4 (`Gdk.MemoryTexture`) with no X11 reparenting glitches.
- **In-call controls**:
  - Hold / Resume and multi-call switching
  - **Blind Transfer** and **Attended Transfer**
  - Classic **4×4 DTMF keypad (`0–9`, `A–D`, `*`, `#`)** across all platforms
  - Toggle video & camera mid-call; front/rear camera switch on Android
  - Call recording to `.mkv` (Desktop)
  - Audio/video device selection (`ALSA: default` preferred on Linux, WASAPI on Windows, V4L2 camera test in Settings)
- **Android enhancements**:
  - Native `AudioFocus` and Android 12–15 `setCommunicationDevice` routing (auto-pauses media/radio, supports Bluetooth / BLE / USB headsets and loudspeaker)
  - Clean loudspeaker system ringtone without overlapping engine ringtone
  - **Exit** action directly in the notification shade to cleanly stop the foreground service
  - Full **Android 15 edge-to-edge** inset support for call screen and chat input

### Security & Encryption
- **ZRTP (RFC 6189)** with **SAS code** display, trust confirmation/reset, and persistent trusted-peer cache (`zrtp_secrets.db`).
- **SRTP (SDES)** and **DTLS-SRTP** support.
- **Mandatory encryption** option (reject unencrypted calls).
- **SIP over TLS**, TCP, and UDP.

### SIP Accounts, DNS SRV & Direct IP (P2P)
- **Multi-account support**: run multiple SIP accounts simultaneously, switch active account, edit or disable without deleting.
- **DNS SRV (RFC 3263)**: setting port to `0` automatically resolves domain SRV records (`_sips._tcp`, `_sip._tls`, `_sip._tcp`, `_sip._udp`).
- **Direct IP (P2P) calls**: call, video-call, ZRTP, and SIP MESSAGE directly to `192.168.x.x`, `IP:port`, or `sip:user@IP:port` while keeping your SIP account registered.
- **Outbound Proxy**, **STUN**, and **ICE (RFC 5245)** NAT traversal.

### Codecs, `ptime` & Opus 1.6.1 (DRED / Deep PLC)
- Enable/disable any audio or video codec (persisted in SQLite).
- **Custom `ptime`** (`0 = auto`) separately for **Upload** and **Download / SDP**.
- **Advanced Opus settings (numeric input fields)**:
  - Bandwidth: **Auto**, **NB (8 kHz)**, **WB (16 kHz)**, **SWB (24 kHz)**, **FB (48 kHz)** (`maxplaybackrate` / `sprop-maxcapturerate`).
  - **VoIP Voice Mode (`OPUS_APPLICATION_VOIP`)** — forces **SILK** + `OPUS_SIGNAL_VOICE`.
  - **Bitrate (`OPUS_SET_BITRATE`)**: `6–510 kbps` (`0 = auto`) + **VBR / CBR**.
  - **Channels**: **Mono / Stereo** (Mono default).
  - **Encoder Complexity (`OPUS_SET_COMPLEXITY`)**: `1–10` (`0 = auto`).
  - **Expected Packet Loss (`OPUS_SET_PACKET_LOSS_PERC`)**: `0–100%` + toggleable **live RTCP RR/XR auto-adjustment**.
  - Toggleable **FEC (`useinbandfec=1`)** and **DTX (`usedtx=1`)**.
  - **Opus DRED (`usedred=1`, `libopus 1.6.1`, premium)**: neural deep redundancy with custom **`OPUS_SET_DRED_DURATION`** (`10–1040 ms`) and toggleable **live RTCP RR/XR dynamic DRED**. Without an activation key, calls with Opus DRED enabled have a **45-second** trial limit (standard Opus with DRED off and all other codecs are unlimited).

### Real-Time Call Statistics & Active Codec Display
- Active audio codec (e.g. `OPUS 48 kHz`, `OPUS 48 kHz (DRED)`, `PCMA 8 kHz`) is displayed directly on the call screen.
- Tap/click **Info** during a call for live telemetry: audio/video codec + `FMTP`, duration, **RTT**, **Jitter**, packet loss (`↓ / ↑ %`), bitrate (`↓ / ↑ kbps`), **ICE**, encryption & **ZRTP** algorithms.

### Messaging, History, Contacts, Language & Updates
- **SIP MESSAGE (RFC 3428)**: conversation list, unread badges, delivery status, notifications.
- **Call History**: filters (all / missed / incoming / outgoing / video), ZRTP & video tags, quick redial, chat, and **Save to Contacts**.
- **Address Book**: search, favorites, collapsible **Quick Dial** panel on Desktop.
- **Interface Language**: Russian (default) and English, switchable in Settings.
- **In-App Updates**: one-click download & install on Linux (`pkexec apt-get`) and Windows (`Setup.exe /SILENT` or `portable.zip`), opens the GitHub release page in browser on Android, plus a toggle to completely disable network update checks.

---

## Installation

### Linux (Ubuntu 24.04 / Linux Mint 22, `amd64`)

1. Download `zphone_*_amd64.deb` from [Releases](https://github.com/liberioroberto0-stack/zphone/releases).
2. Install via `apt` (custom `liblinphone 5.3` + `libopus 1.6.1 (DRED)` is bundled inside the package; GTK 4, Libadwaita, and GStreamer are installed automatically):
   ```bash
   sudo apt install ./zphone_1.2.29-1_amd64.deb
   ```
3. Launch **ZPhone** from your application menu or run `zphone` in a terminal.

**Complete uninstall on Linux:**
```bash
sudo apt purge --autoremove zphone
# Optional — remove history, contacts, ZRTP cache, and recordings:
rm -rf ~/.local/share/zphone
```

### Windows 10 / 11 (x64)

Two packages are available on [Releases](https://github.com/liberioroberto0-stack/zphone/releases) (all `liblinphone` and Qt 6 DLLs bundled):
- **`ZPhone-*-win64-setup.exe`** — standard installer with shortcuts and uninstaller.
- **`ZPhone-*-win64-portable.zip`** — portable build (extract and run `ZPhone.exe`).

### Android 8.0+ (API 26+, `arm64-v8a`)

1. Download **`ZPhone-*-android.apk`** from [Releases](https://github.com/liberioroberto0-stack/zphone/releases) and install it.
2. Grant microphone, camera, and notification permissions.
3. ZPhone runs a persistent **`ForegroundService`** to keep SIP registration and the local P2P port alive in the background.
4. APKs are signed with a consistent project key so new versions install cleanly over older ones without losing settings.

---

## Building from Source

### Linux (GTK 4 / Libadwaita + C Engine)
```bash
./scripts/install_deps.sh
./scripts/build.sh
./run.py
./run.py --demo          # Local demo mode (no SIP server required)
./scripts/build_deb.sh   # Build .deb package in dist/
```

### Windows (Qt 6 / PySide6 + CMake/MSVC)
Requires Visual Studio Build Tools (C++), CMake, Python 3.12, and optionally Inno Setup 6:
```powershell
./scripts/build_windows.ps1
```

### Android (Kotlin + Jetpack Compose + Gradle)
```bash
cd android
gradle assembleRelease
```

---

## Data Storage Locations

| Platform | SQLite DB, ZRTP cache & recordings |
|---|---|
| **Linux** | `~/.local/share/zphone/` (`zphone.db`, `zrtp_secrets.db`, `recordings/`) |
| **Windows** | `%APPDATA%\ZPhone\` (`zphone.db`, `zrtp_secrets.db`, `recordings/`) |
| **Android** | Private app storage (`zphone.db`, `zrtp_secrets.db`) |

---

## Author & License

- **Author:** Halt (`Copyright (c) 2026 Halt`)
- **License:** [GNU AGPL-3.0-or-later](LICENSE) (compatible with `linphone-sdk` / `mediastreamer2` AGPL-3.0 and `libopus` BSD-3-Clause).
