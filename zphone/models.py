from __future__ import annotations

import ipaddress
import re
import time
from dataclasses import dataclass, field
from typing import Optional

TRANSPORT_UDP = 0
TRANSPORT_TCP = 1
TRANSPORT_TLS = 2

TRANSPORT_LABELS = {
    TRANSPORT_UDP: "UDP",
    TRANSPORT_TCP: "TCP",
    TRANSPORT_TLS: "TLS",
}

ENC_NONE = 0
ENC_SRTP = 1
ENC_ZRTP = 2
ENC_DTLS = 3

ENC_LABELS = {
    ENC_NONE: "None",
    ENC_SRTP: "SRTP",
    ENC_ZRTP: "ZRTP",
    ENC_DTLS: "DTLS-SRTP",
}


def _sip_address(raw: str) -> str:
    value = (raw or "").strip()
    match = re.search(r"<([^>]+)>", value)
    return match.group(1).strip() if match else value


def is_direct_sip_target(raw: str) -> bool:
    address = re.sub(r"^sips?:", "", _sip_address(raw), flags=re.IGNORECASE)
    host = re.split(r"[;?]", address.rsplit("@", 1)[-1], maxsplit=1)[0]
    if host.startswith("["):
        match = re.fullmatch(r"\[([^\]]+)\](?::[0-9]+)?", host)
        if not match:
            return False
        host = match.group(1)
    elif host.count(":") == 1:
        host, port = host.rsplit(":", 1)
        if not port.isdecimal():
            return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def normalize_sip_target(raw: str, default_domain: str = "") -> str:
    address = _sip_address(raw)
    if re.match(r"^sips?:", address, re.IGNORECASE):
        scheme, body = address.split(":", 1)
        return f"{scheme.lower()}:{body}"
    if address and ("@" in address or is_direct_sip_target(address)):
        host, sep, params = address.partition(";")
        if host.count(":") > 1 and not host.startswith("[") and "@" not in host:
            return f"sip:[{host}]{sep}{params}"
        return f"sip:{address}"
    return normalize_sip_uri(address, default_domain)


def normalize_sip_uri(raw: str, default_domain: str = "") -> str:
    """Normalize a SIP address or extension into a canonical sip:user@domain form."""
    s = _sip_address(raw)
    if not s:
        return ""
    # Strip SIP URI parameters (;transport=..., ;tag=...)
    s = s.split(";", 1)[0].strip()
    if s.lower().startswith("sips:"):
        s = "sip:" + s[5:]
    elif not s.lower().startswith("sip:"):
        if "@" in s:
            s = f"sip:{s}"
        elif default_domain and not is_direct_sip_target(s):
            s = f"sip:{s}@{default_domain}"
        else:
            s = f"sip:{s}"
    # Lowercase scheme and domain part
    body = s[4:]
    if "@" in body:
        user, host = body.split("@", 1)
        return f"sip:{user}@{host.lower()}"
    return f"sip:{body}"


def extract_display_fallback(uri: str) -> str:
    """Extract a readable username or target label from a SIP URI."""
    norm = normalize_sip_uri(uri)
    if norm.startswith("sip:"):
        body = norm[4:]
        if "@" in body:
            return body.split("@", 1)[0]
        return body
    return uri or "Unknown"


def format_duration(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


@dataclass
class SipAccount:
    id: int = 0
    display_name: str = ""
    username: str = ""
    auth_user: str = ""
    password: str = ""
    domain: str = ""
    port: int = 0
    transport: int = TRANSPORT_TLS
    outbound_proxy: str = ""
    stun_server: str = ""
    ice_enabled: bool = True
    encryption: int = ENC_ZRTP
    mandatory_encryption: bool = False
    enabled: bool = True
    is_default: bool = False
    expires: int = 3600
    # Runtime status (not stored in DB)
    reg_state: str = "none"
    reg_message: str = ""

    @property
    def aor(self) -> str:
        if self.username and self.domain:
            return f"sip:{self.username}@{self.domain}"
        return self.username or self.domain or ""

    @property
    def label(self) -> str:
        if self.display_name:
            return f"{self.display_name} ({self.aor})"
        return self.aor or f"Account #{self.id}"


@dataclass
class Contact:
    id: int = 0
    name: str = ""
    sip_uri: str = ""
    phone: str = ""
    organization: str = ""
    notes: str = ""
    favorite: bool = False
    created_at: int = field(default_factory=lambda: int(time.time()))


@dataclass
class CallRecord:
    id: int = 0
    account_id: int = 0
    direction: str = "outgoing"  # "incoming" | "outgoing"
    remote_uri: str = ""
    remote_name: str = ""
    started_at: int = field(default_factory=lambda: int(time.time()))
    duration_sec: int = 0
    status: str = "answered"  # "answered" | "missed" | "declined" | "failed"
    has_video: bool = False
    encryption: str = "None"
    zrtp_verified: bool = False
    recording_path: str = ""


@dataclass
class ChatMessage:
    id: int = 0
    account_id: int = 0
    peer_uri: str = ""
    peer_name: str = ""
    direction: str = "in"  # "in" | "out"
    body: str = ""
    timestamp: int = field(default_factory=lambda: int(time.time()))
    status: str = "received"  # "received" | "in_progress" | "delivered" | "not_delivered"
    is_read: bool = False
    engine_msg_id: int = 0


@dataclass
class ConversationSummary:
    peer_uri: str
    peer_name: str
    last_body: str
    last_timestamp: int
    unread_count: int
    account_id: int = 0


@dataclass
class ActiveCall:
    call_id: int
    account_id: int
    direction: str  # "incoming" | "outgoing"
    remote_uri: str
    remote_name: str
    state: str = "idle"
    has_video: bool = False
    remote_video: bool = False
    camera_enabled: bool = True
    is_paused: bool = False
    is_recording: bool = False
    recording_path: str = ""
    encryption_mode: str = "None"
    encrypted: bool = False
    sas_token: str = ""
    sas_verified: bool = False
    cipher_algo: str = ""
    key_agreement: str = ""
    started_at: int = field(default_factory=lambda: int(time.time()))
    connected_at: Optional[int] = None
    duration_sec: int = 0
    rtt_ms: float = 0.0
    loss_rate: float = 0.0
    jitter_ms: float = 0.0
    down_kbps: float = 0.0
    up_kbps: float = 0.0
    audio_codec: str = ""
    audio_fmtp: str = ""
    video_codec: str = ""
    last_message: str = ""
    logged: bool = False


@dataclass
class AudioDevice:
    id: str
    name: str
    driver: str = ""
    can_capture: bool = False
    can_play: bool = False


@dataclass
class CodecInfo:
    mime: str
    clock_rate: int
    channels: int
    enabled: bool
    is_video: bool = False
    description: str = ""

    @property
    def key(self) -> str:
        kind = "video" if self.is_video else "audio"
        return f"{kind}:{self.mime.lower()}:{self.clock_rate}:{self.channels}"
