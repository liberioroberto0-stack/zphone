#!/usr/bin/env python3
"""ZPhone offline license key generator (ECDSA P-256 / SHA256withECDSA).

Generates an offline activation key bound to a specific Android Device ID
to unlock the 45-second call duration limit in special ZPhone builds.

Usage:
    python3 scripts/zphone_keygen.py A1B2-C3D4-E5F6-0718
    python3 scripts/zphone_keygen.py --key /path/to/private.pem A1B2-C3D4-E5F6-0718
    python3 scripts/zphone_keygen.py --verify A1B2-C3D4-E5F6-0718 ZPH1-...
"""

from __future__ import annotations

import argparse
import base64
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DEFAULT_PRIVATE_KEY = Path("/home/dimm/projects/zphone-keys/zphone_license_private.pem")
KEY_PREFIX = "ZPH1-"


def normalize_device_id(raw: str) -> str:
    return "".join(ch for ch in raw.strip().upper() if ch.isalnum())


def build_payload(device_id: str) -> bytes:
    norm = normalize_device_id(device_id)
    if len(norm) < 8:
        raise ValueError(f"Invalid Device ID (too short): {device_id!r}")
    return f"ZPHONE-UNLOCK:{norm}".encode("utf-8")


def sign_device_id(private_key_path: Path, device_id: str) -> str:
    if not private_key_path.exists():
        raise FileNotFoundError(
            f"Private key not found at {private_key_path}. "
            "Pass --key <path> or set ZPHONE_LICENSE_KEY."
        )
    payload = build_payload(device_id)
    proc = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(private_key_path)],
        input=payload,
        capture_output=True,
        check=True,
    )
    sig_der = proc.stdout
    b64 = base64.urlsafe_b64encode(sig_der).decode("ascii").rstrip("=")
    return f"{KEY_PREFIX}{b64}"


def verify_license_key(private_key_path: Path, device_id: str, license_key: str) -> bool:
    cleaned = "".join(license_key.strip().split())
    if not cleaned.startswith(KEY_PREFIX):
        return False
    b64 = cleaned[len(KEY_PREFIX):]
    pad = "=" * ((4 - len(b64) % 4) % 4)
    try:
        sig_der = base64.urlsafe_b64decode(b64 + pad)
    except Exception:
        return False

    payload = build_payload(device_id)
    with tempfile.TemporaryDirectory() as tmp:
        pub_pem = Path(tmp) / "pub.pem"
        sig_file = Path(tmp) / "sig.der"
        sig_file.write_bytes(sig_der)
        subprocess.run(
            ["openssl", "ec", "-in", str(private_key_path), "-pubout", "-out", str(pub_pem)],
            capture_output=True,
            check=True,
        )
        res = subprocess.run(
            ["openssl", "dgst", "-sha256", "-verify", str(pub_pem), "-signature", str(sig_file)],
            input=payload,
            capture_output=True,
        )
        return res.returncode == 0


def main() -> int:
    parser = argparse.ArgumentParser(description="ZPhone offline activation key generator")
    parser.add_argument(
        "--key",
        type=Path,
        default=Path(os.environ.get("ZPHONE_LICENSE_KEY", str(DEFAULT_PRIVATE_KEY))),
        help=f"Path to ECDSA P-256 private key PEM (default: {DEFAULT_PRIVATE_KEY})",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify an existing activation key instead of generating one",
    )
    parser.add_argument("device_id", help="Android Device ID shown in ZPhone (e.g. A1B2-C3D4-E5F6-0718)")
    parser.add_argument("license_key", nargs="?", help="Activation key to verify (with --verify)")
    args = parser.parse_args()

    if args.verify:
        if not args.license_key:
            print("Error: --verify requires <device_id> <license_key>", file=sys.stderr)
            return 2
        ok = verify_license_key(args.key, args.device_id, args.license_key)
        print("VALID" if ok else "INVALID")
        return 0 if ok else 1

    norm_id = normalize_device_id(args.device_id)
    key_str = sign_device_id(args.key, norm_id)
    print(f"Device ID:      {norm_id}")
    print(f"Activation Key: {key_str}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
