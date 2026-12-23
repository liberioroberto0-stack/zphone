"""Offline ECDSA P-256 (SHA256withECDSA) license manager for Linux & Windows.

Uses the exact same key format (ZPH1-<base64url DER>) and public key as Android,
so scripts/zphone_keygen.py works across Android, Linux, and Windows.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import platform
import subprocess
import tempfile
import urllib.request
import uuid
from pathlib import Path
from typing import Optional, Tuple

from . import LICENSE_PUBLIC_KEY_B64, OPUS_CALL_LIMIT_SEC

KEY_PREFIX = "ZPH1-"
KEY_PREFIX_V2 = "ZPH2-"
SETTING_LICENSE_KEY = "license_activation_key"
SETTING_REVOKED_HASHES = "license_revoked_hashes"
REVOCATION_URL = "https://raw.githubusercontent.com/liberioroberto0-stack/zphone/main/revoked_devices.json"


def _read_machine_seed() -> str:
    sys_name = platform.system()
    if sys_name == "Linux":
        for p in (Path("/etc/machine-id"), Path("/var/lib/dbus/machine-id")):
            try:
                txt = p.read_text(encoding="utf-8").strip()
                if txt:
                    return txt
            except Exception:
                pass
    elif sys_name == "Windows":
        try:
            import winreg  # type: ignore

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\Microsoft\Cryptography",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "MachineGuid")
                if val:
                    return str(val).strip()
        except Exception:
            pass
    return f"{platform.node()}-{uuid.getnode():012x}"


def get_raw_device_id() -> str:
    seed = _read_machine_seed()
    digest = hashlib.sha256(f"ZPHONE-DESKTOP:{seed}".encode("utf-8")).hexdigest().upper()
    return digest[:16]


def get_formatted_device_id() -> str:
    raw = get_raw_device_id()
    return "-".join(raw[i : i + 4] for i in range(0, len(raw), 4))


def has_call_time_limit() -> bool:
    return OPUS_CALL_LIMIT_SEC > 0


def get_call_limit_seconds() -> int:
    return OPUS_CALL_LIMIT_SEC


def _verify_with_cryptography(pub_der: bytes, payload: bytes, sig_der: bytes) -> Optional[bool]:
    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        pub = serialization.load_der_public_key(pub_der)
        if not isinstance(pub, ec.EllipticCurvePublicKey):
            return False
        pub.verify(sig_der, payload, ec.ECDSA(hashes.SHA256()))
        return True
    except ImportError:
        return None
    except Exception:
        return False


def _verify_with_openssl(pub_der: bytes, payload: bytes, sig_der: bytes) -> bool:
    try:
        with tempfile.TemporaryDirectory() as tmp:
            pub_path = Path(tmp) / "pub.der"
            sig_path = Path(tmp) / "sig.der"
            pub_path.write_bytes(pub_der)
            sig_path.write_bytes(sig_der)
            res = subprocess.run(
                [
                    "openssl",
                    "dgst",
                    "-sha256",
                    "-keyform",
                    "DER",
                    "-verify",
                    str(pub_path),
                    "-signature",
                    str(sig_path),
                ],
                input=payload,
                capture_output=True,
                timeout=5,
            )
            return res.returncode == 0
    except Exception:
        return False


def parse_key_expiry(raw_license_key: str) -> Optional[datetime.date]:
    """Return expiry date for ZPH2-YYYYMMDD-... keys, or None for perpetual ZPH1 keys."""
    cleaned = "".join(raw_license_key.strip().split())
    if not cleaned.startswith(KEY_PREFIX_V2):
        return None
    parts = cleaned.split("-", 2)
    if len(parts) != 3 or len(parts[1]) != 8 or not parts[1].isdigit():
        return None
    try:
        return datetime.date(int(parts[1][0:4]), int(parts[1][4:6]), int(parts[1][6:8]))
    except ValueError:
        return None


def verify_key_for_device(raw_device_id: str, raw_license_key: str, check_expiry: bool = True) -> bool:
    if not LICENSE_PUBLIC_KEY_B64:
        return False
    cleaned = "".join(raw_license_key.strip().split())
    if cleaned.startswith(KEY_PREFIX):
        b64 = cleaned[len(KEY_PREFIX) :]
        payload = f"ZPHONE-UNLOCK:{raw_device_id.upper()}".encode("utf-8")
    elif cleaned.startswith(KEY_PREFIX_V2):
        parts = cleaned.split("-", 2)
        if len(parts) != 3 or len(parts[1]) != 8 or not parts[1].isdigit():
            return False
        exp_str, b64 = parts[1], parts[2]
        exp_date = parse_key_expiry(cleaned)
        if exp_date is None:
            return False
        if check_expiry and datetime.date.today() > exp_date:
            return False
        payload = f"ZPHONE-UNLOCK:{raw_device_id.upper()}:{exp_str}".encode("utf-8")
    else:
        return False

    if len(b64) < 40:
        return False
    pad = "=" * ((4 - len(b64) % 4) % 4)
    try:
        sig_der = base64.urlsafe_b64decode(b64 + pad)
        pub_der = base64.b64decode(LICENSE_PUBLIC_KEY_B64)
    except Exception:
        return False

    res = _verify_with_cryptography(pub_der, payload, sig_der)
    if res is not None:
        return res
    return _verify_with_openssl(pub_der, payload, sig_der)


def format_key_expiry(raw_license_key: str) -> str:
    exp = parse_key_expiry(raw_license_key)
    return exp.strftime("%d.%m.%Y") if exp is not None else ""


def is_key_expired_for_device(raw_device_id: str, raw_license_key: str) -> bool:
    """Return True if raw_license_key is a valid ZPH2 key for this device whose date has passed."""
    exp = parse_key_expiry(raw_license_key)
    if exp is None or datetime.date.today() <= exp:
        return False
    return verify_key_for_device(raw_device_id, raw_license_key, check_expiry=False)


def get_expiry_label(storage) -> str:
    saved = storage.get_setting(SETTING_LICENSE_KEY, "")
    return format_key_expiry(saved)


def is_expired(storage) -> bool:
    if not has_call_time_limit():
        return False
    saved = storage.get_setting(SETTING_LICENSE_KEY, "")
    if not saved:
        return False
    return is_key_expired_for_device(get_raw_device_id(), saved)


def get_device_id_sha256(raw_device_id: Optional[str] = None) -> str:
    raw = (raw_device_id or get_raw_device_id()).strip().upper()
    norm = "".join(ch for ch in raw if ch.isalnum())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest().lower()


def is_revoked(storage) -> bool:
    try:
        raw_json = storage.get_setting(SETTING_REVOKED_HASHES, "[]")
        hashes = json.loads(raw_json) if raw_json else []
        if not isinstance(hashes, list):
            return False
        my_hash = get_device_id_sha256()
        return any(isinstance(h, str) and h.strip().lower() == my_hash for h in hashes)
    except Exception:
        return False


def refresh_revocation_list(storage, timeout: int = 6) -> bool:
    """Fetch SHA-256 revoked device hashes from GitHub and cache in SQLite."""
    try:
        req = urllib.request.Request(
            REVOCATION_URL,
            headers={"User-Agent": "ZPhone-LicenseCheck"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        arr = data.get("revoked_sha256")
        if not isinstance(arr, list):
            return False
        cleaned = [str(x).strip().lower() for x in arr if isinstance(x, str) and len(x.strip()) == 64]
        storage.set_setting(SETTING_REVOKED_HASHES, json.dumps(cleaned))
        return True
    except Exception:
        return False


def is_unlocked(storage) -> bool:
    if not has_call_time_limit():
        return True
    if is_revoked(storage):
        return False
    saved = storage.get_setting(SETTING_LICENSE_KEY, "")
    if not saved:
        return False
    return verify_key_for_device(get_raw_device_id(), saved)


def activate(storage, raw_license_key: str) -> bool:
    if is_revoked(storage):
        return False
    cleaned = "".join(raw_license_key.strip().split())
    if not verify_key_for_device(get_raw_device_id(), cleaned):
        return False
    storage.set_setting(SETTING_LICENSE_KEY, cleaned)
    return True
