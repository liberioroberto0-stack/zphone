from __future__ import annotations

import ctypes
import json
import math
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

try:
    from gi.repository import GLib as _GLib
except Exception:
    _GLib = None


# Pluggable main-thread timer backend (GLib on Linux GTK4, QTimer on Windows Qt6, threading fallback in tests)
_timer_once_fn: Optional[Callable[[int, Callable[[], Any]], Any]] = None
_timer_repeat_fn: Optional[Callable[[int, Callable[[], bool]], Any]] = None
_timer_cancel_fn: Optional[Callable[[Any], None]] = None


def set_timer_backend(
    once_fn: Callable[[int, Callable[[], Any]], Any],
    repeat_fn: Callable[[int, Callable[[], bool]], Any],
    cancel_fn: Callable[[Any], None],
) -> None:
    global _timer_once_fn, _timer_repeat_fn, _timer_cancel_fn
    _timer_once_fn = once_fn
    _timer_repeat_fn = repeat_fn
    _timer_cancel_fn = cancel_fn


def _schedule_once(ms: int, fn: Callable[[], Any]) -> Any:
    if _timer_once_fn is not None:
        return _timer_once_fn(ms, fn)
    if _GLib is not None:
        return _GLib.timeout_add(ms, lambda: (fn(), False)[1])
    t = threading.Timer(ms / 1000.0, fn)
    t.daemon = True
    t.start()
    return t


def _schedule_repeat(ms: int, fn: Callable[[], bool]) -> Any:
    if _timer_repeat_fn is not None:
        return _timer_repeat_fn(ms, fn)
    if _GLib is not None:
        return _GLib.timeout_add(ms, fn)
    return None


def _cancel_timer(handle: Any) -> None:
    if handle is None:
        return
    if _timer_cancel_fn is not None:
        _timer_cancel_fn(handle)
        return
    if _GLib is not None and isinstance(handle, int):
        _GLib.source_remove(handle)
        return
    if isinstance(handle, threading.Timer):
        handle.cancel()

from .models import (
    ActiveCall,
    AudioDevice,
    CallRecord,
    ChatMessage,
    CodecInfo,
    ENC_NONE,
    ENC_ZRTP,
    SipAccount,
    extract_display_fallback,
    is_direct_sip_target,
    normalize_sip_target,
    normalize_sip_uri,
)
from .storage import DEFAULT_DATA_DIR, Storage

# Video stream kinds matching zphone_engine.h
VIDEO_REMOTE = 0
VIDEO_PREVIEW = 1

# =============================================================================
# ctypes callback & struct definitions matching engine/zphone_engine.h
# =============================================================================
REG_STATE_CB = ctypes.CFUNCTYPE(
    None, ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p
)
CALL_STATE_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_void_p,
)
ENCRYPTION_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_void_p,
)
CALL_STATS_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_float,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_void_p,
)
MSG_RECEIVED_CB = ctypes.CFUNCTYPE(
    None,
    ctypes.c_int,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_char_p,
    ctypes.c_int64,
    ctypes.c_void_p,
)
MSG_STATE_CB = ctypes.CFUNCTYPE(
    None, ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p
)
DTMF_RECEIVED_CB = ctypes.CFUNCTYPE(
    None, ctypes.c_int, ctypes.c_char, ctypes.c_void_p
)


class ZPhoneCallbacksStruct(ctypes.Structure):
    _fields_ = [
        ("on_registration_state", REG_STATE_CB),
        ("on_call_state", CALL_STATE_CB),
        ("on_call_encryption", ENCRYPTION_CB),
        ("on_call_stats", CALL_STATS_CB),
        ("on_message_received", MSG_RECEIVED_CB),
        ("on_message_state", MSG_STATE_CB),
        ("on_dtmf_received", DTMF_RECEIVED_CB),
        ("user_data", ctypes.c_void_p),
    ]


def find_engine_library() -> Optional[Path]:
    """Locate compiled libzphone_engine.so (Linux) or zphone_engine.dll (Windows)."""
    env_lib = os.environ.get("ZPHONE_ENGINE_LIB", "").strip()
    if env_lib:
        p = Path(env_lib)
        if p.exists():
            return p

    root = Path(__file__).resolve().parent.parent
    if sys.platform == "win32":
        exe_dir = Path(sys.executable).resolve().parent
        meipass = Path(getattr(sys, "_MEIPASS", str(exe_dir)))
        candidates = [
            exe_dir / "zphone_engine.dll",
            exe_dir / "engine" / "zphone_engine.dll",
            meipass / "zphone_engine.dll",
            meipass / "engine" / "zphone_engine.dll",
            root / "engine" / "zphone_engine.dll",
            root / "engine" / "build" / "Release" / "zphone_engine.dll",
        ]
    else:
        candidates = [
            root / "engine" / "libzphone_engine.so",
            Path("/usr/lib/zphone/libzphone_engine.so"),
            Path("/usr/lib/x86_64-linux-gnu/zphone/libzphone_engine.so"),
            Path.home() / ".local" / "lib" / "libzphone_engine.so",
            Path("/usr/local/lib/libzphone_engine.so"),
        ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _b(s: str) -> bytes:
    return (s or "").encode("utf-8")


def _s(raw: Optional[bytes]) -> str:
    if not raw:
        return ""
    return raw.decode("utf-8", errors="replace")


# =============================================================================
# Native liblinphone C-engine wrapper
# =============================================================================
class NativeEngine:
    is_demo = False

    def __init__(self, lib_path: Path, config_dir: Path, controller: "PhoneController") -> None:
        self.lib_path = lib_path
        self.controller = controller
        self._dll_dir_handles: List[Any] = []
        if sys.platform == "win32" and hasattr(os, "add_dll_directory"):
            for d in {lib_path.parent, lib_path.parent / "bin", Path(sys.executable).resolve().parent}:
                if d.is_dir():
                    try:
                        self._dll_dir_handles.append(os.add_dll_directory(str(d)))
                    except OSError:
                        pass
        self.lib = ctypes.CDLL(str(lib_path))
        self._configure_signatures()

        # Keep strong references to callback trampolines
        self._cb_reg = REG_STATE_CB(self._on_reg)
        self._cb_call = CALL_STATE_CB(self._on_call)
        self._cb_enc = ENCRYPTION_CB(self._on_enc)
        self._cb_stats = CALL_STATS_CB(self._on_stats)
        self._cb_msg = MSG_RECEIVED_CB(self._on_msg)
        self._cb_msg_state = MSG_STATE_CB(self._on_msg_state)
        self._cb_dtmf = DTMF_RECEIVED_CB(self._on_dtmf)

        self._callbacks = ZPhoneCallbacksStruct(
            on_registration_state=self._cb_reg,
            on_call_state=self._cb_call,
            on_call_encryption=self._cb_enc,
            on_call_stats=self._cb_stats,
            on_message_received=self._cb_msg,
            on_message_state=self._cb_msg_state,
            on_dtmf_received=self._cb_dtmf,
            user_data=None,
        )

        config_dir.mkdir(parents=True, exist_ok=True)
        zrtp_db = config_dir / "zrtp_secrets.db"

        self._handle = self.lib.zphone_engine_create(
            _b(str(config_dir)),
            _b(str(zrtp_db)),
            ctypes.byref(self._callbacks),
        )
        if not self._handle:
            raise RuntimeError("Failed to initialize liblinphone core")

        # Reusable RGB24 frame buffers (up to 1080p for both remote and webcam preview)
        self._frame_bufs = {
            VIDEO_REMOTE: ctypes.create_string_buffer(1920 * 1080 * 3),
            VIDEO_PREVIEW: ctypes.create_string_buffer(1920 * 1080 * 3),
        }
        self._frame_seqs = {
            VIDEO_REMOTE: ctypes.c_uint64(0),
            VIDEO_PREVIEW: ctypes.c_uint64(0),
        }

    def _configure_signatures(self) -> None:
        L = self.lib
        L.zphone_engine_create.argtypes = [
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.POINTER(ZPhoneCallbacksStruct),
        ]
        L.zphone_engine_create.restype = ctypes.c_void_p

        L.zphone_engine_start.argtypes = [ctypes.c_void_p]
        L.zphone_engine_start.restype = ctypes.c_int

        L.zphone_engine_iterate.argtypes = [ctypes.c_void_p]
        L.zphone_engine_iterate.restype = None

        L.zphone_engine_destroy.argtypes = [ctypes.c_void_p]
        L.zphone_engine_destroy.restype = None

        L.zphone_engine_set_media_encryption.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_set_nat_policy.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        L.zphone_engine_set_ringtone.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        L.zphone_engine_set_recordings_dir.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

        L.zphone_engine_sync_account.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        L.zphone_engine_sync_account.restype = ctypes.c_int

        L.zphone_engine_remove_account.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_remove_account.restype = ctypes.c_int

        L.zphone_engine_set_default_account.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_set_default_account.restype = ctypes.c_int

        L.zphone_engine_refresh_registers.argtypes = [ctypes.c_void_p]

        L.zphone_engine_call_v2.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int
        ]
        L.zphone_engine_call_v2.restype = ctypes.c_int

        L.zphone_engine_accept_call_v2.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_accept_call_v2.restype = ctypes.c_int

        L.zphone_engine_decline_call.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_decline_call.restype = ctypes.c_int

        L.zphone_engine_hangup_call.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_hangup_call.restype = ctypes.c_int

        L.zphone_engine_pause_call.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_pause_call.restype = ctypes.c_int

        L.zphone_engine_resume_call.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_resume_call.restype = ctypes.c_int

        L.zphone_engine_set_call_video.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_set_call_video.restype = ctypes.c_int
        L.zphone_engine_is_camera_enabled.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_is_camera_enabled.restype = ctypes.c_int

        L.zphone_engine_set_camera_enabled.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_set_camera_enabled.restype = ctypes.c_int

        L.zphone_engine_send_dtmf.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char]
        L.zphone_engine_send_dtmf.restype = ctypes.c_int

        L.zphone_engine_blind_transfer.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        L.zphone_engine_blind_transfer.restype = ctypes.c_int

        L.zphone_engine_attended_transfer.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_attended_transfer.restype = ctypes.c_int

        L.zphone_engine_start_recording.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p]
        L.zphone_engine_start_recording.restype = ctypes.c_int

        L.zphone_engine_stop_recording.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_stop_recording.restype = ctypes.c_int

        L.zphone_engine_set_zrtp_verified.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_set_zrtp_verified.restype = ctypes.c_int

        L.zphone_engine_set_mic_muted.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_is_mic_muted.argtypes = [ctypes.c_void_p]
        L.zphone_engine_is_mic_muted.restype = ctypes.c_int

        L.zphone_engine_set_video_preview.argtypes = [ctypes.c_void_p, ctypes.c_int]

        L.zphone_engine_send_message.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p
        ]
        L.zphone_engine_send_message.restype = ctypes.c_int

        L.zphone_engine_get_audio_devices_json.argtypes = [ctypes.c_void_p]
        L.zphone_engine_get_audio_devices_json.restype = ctypes.c_void_p
        L.zphone_engine_set_audio_input.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        L.zphone_engine_set_audio_output.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        L.zphone_engine_set_ringer_device.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

        L.zphone_engine_get_video_devices_json.argtypes = [ctypes.c_void_p]
        L.zphone_engine_get_video_devices_json.restype = ctypes.c_void_p
        L.zphone_engine_set_video_device.argtypes = [ctypes.c_void_p, ctypes.c_char_p]

        L.zphone_engine_get_codecs_json.argtypes = [ctypes.c_void_p, ctypes.c_int]
        L.zphone_engine_get_codecs_json.restype = ctypes.c_void_p
        L.zphone_engine_set_codec_enabled.argtypes = [
            ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_int, ctypes.c_int
        ]
        L.zphone_engine_set_codec_enabled.restype = ctypes.c_int
        L.zphone_engine_set_audio_ptime.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        L.zphone_engine_set_opus_params.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int]
        if hasattr(L, "zphone_engine_set_opus_params_ex"):
            L.zphone_engine_set_opus_params_ex.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
            ]
        if hasattr(L, "zphone_engine_set_opus_params_v2"):
            L.zphone_engine_set_opus_params_v2.argtypes = [
                ctypes.c_void_p,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_int,
            ]
        if hasattr(L, "zphone_engine_has_opus_dred"):
            L.zphone_engine_has_opus_dred.argtypes = []
            L.zphone_engine_has_opus_dred.restype = ctypes.c_int
        if hasattr(L, "zphone_engine_is_call_using_opus"):
            L.zphone_engine_is_call_using_opus.argtypes = [ctypes.c_void_p, ctypes.c_int]
            L.zphone_engine_is_call_using_opus.restype = ctypes.c_int
        if hasattr(L, "zphone_engine_get_call_sender_loss_rate"):
            L.zphone_engine_get_call_sender_loss_rate.argtypes = [ctypes.c_void_p, ctypes.c_int]
            L.zphone_engine_get_call_sender_loss_rate.restype = ctypes.c_float
        if hasattr(L, "zphone_engine_get_call_record_path"):
            L.zphone_engine_get_call_record_path.argtypes = [ctypes.c_void_p, ctypes.c_int]
            L.zphone_engine_get_call_record_path.restype = ctypes.c_void_p
        if hasattr(L, "zphone_engine_get_call_codecs_json"):
            L.zphone_engine_get_call_codecs_json.argtypes = [ctypes.c_void_p, ctypes.c_int]
            L.zphone_engine_get_call_codecs_json.restype = ctypes.c_void_p

        L.zphone_engine_free_string.argtypes = [ctypes.c_void_p]

        L.zphone_engine_poll_video_frame.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_uint64),
        ]
        L.zphone_engine_poll_video_frame.restype = ctypes.c_int

    # C Callback trampolines (already on GTK main thread because iterate runs there)
    def _on_reg(self, account_id: int, state: bytes, msg: bytes, _ud) -> None:
        self.controller._handle_registration_state(account_id, _s(state), _s(msg))

    def _on_call(
        self, call_id, account_id, state, direction, remote_uri, remote_display, has_video, remote_video, msg, _ud
    ) -> None:
        self.controller._handle_call_state(
            call_id,
            account_id,
            _s(state),
            _s(direction),
            _s(remote_uri),
            _s(remote_display),
            bool(has_video),
            bool(remote_video),
            _s(msg),
        )

    def _on_enc(self, call_id, mode, encrypted, sas, verified, cipher, key_ag, _ud) -> None:
        self.controller._handle_call_encryption(
            call_id, _s(mode), bool(encrypted), _s(sas), bool(verified), _s(cipher), _s(key_ag)
        )

    def _on_stats(self, call_id, dur, rtt, loss, jitter, down, up, cipher, key_ag, _ud) -> None:
        self.controller._handle_call_stats(
            call_id, dur, rtt, loss, jitter, down, up, _s(cipher), _s(key_ag)
        )

    def _on_msg(self, account_id, from_uri, from_disp, to_uri, text, ts, _ud) -> None:
        self.controller._handle_message_received(
            account_id, _s(from_uri), _s(from_disp), _s(to_uri), _s(text), int(ts)
        )

    def _on_msg_state(self, msg_id, state, _ud) -> None:
        self.controller._handle_message_state(msg_id, _s(state))

    def _on_dtmf(self, call_id, dtmf, _ud) -> None:
        self.controller._handle_dtmf_received(call_id, _s(dtmf))

    # Public API
    def start(self) -> int:
        return int(self.lib.zphone_engine_start(self._handle))

    def iterate(self) -> None:
        if self._handle:
            self.lib.zphone_engine_iterate(self._handle)

    def destroy(self) -> None:
        if self._handle:
            self.lib.zphone_engine_destroy(self._handle)
            self._handle = None

    def set_media_encryption(self, encryption: int, mandatory: bool) -> None:
        self.lib.zphone_engine_set_media_encryption(self._handle, encryption, 1 if mandatory else 0)

    def set_nat_policy(self, stun_server: str, ice_enabled: bool) -> None:
        self.lib.zphone_engine_set_nat_policy(self._handle, _b(stun_server), 1 if ice_enabled else 0)

    def set_ringtone(self, ring_path: str) -> None:
        self.lib.zphone_engine_set_ringtone(self._handle, _b(ring_path))

    def set_recordings_dir(self, recordings_dir: str) -> None:
        self.lib.zphone_engine_set_recordings_dir(self._handle, _b(recordings_dir))

    def sync_account(self, acc: SipAccount) -> int:
        return int(
            self.lib.zphone_engine_sync_account(
                self._handle,
                acc.id,
                _b(acc.display_name),
                _b(acc.username),
                _b(acc.auth_user),
                _b(acc.password),
                _b(acc.domain),
                int(acc.port),
                int(acc.transport),
                _b(acc.outbound_proxy),
                _b(acc.stun_server),
                1 if acc.ice_enabled else 0,
                1 if acc.enabled else 0,
                int(acc.expires),
                1 if acc.is_default else 0,
            )
        )

    def remove_account(self, account_id: int) -> None:
        self.lib.zphone_engine_remove_account(self._handle, account_id)

    def set_default_account(self, account_id: int) -> None:
        self.lib.zphone_engine_set_default_account(self._handle, account_id)

    def refresh_registers(self) -> None:
        self.lib.zphone_engine_refresh_registers(self._handle)

    def call(self, account_id: int, target_uri: str, with_video: bool, encryption: int, mandatory: bool) -> int:
        return int(
            self.lib.zphone_engine_call_v2(
                self._handle, account_id, _b(target_uri), int(with_video), encryption, int(mandatory)
            )
        )

    def accept_call(self, call_id: int, with_video: bool, encryption: int, mandatory: bool) -> int:
        return int(self.lib.zphone_engine_accept_call_v2(
            self._handle, call_id, int(with_video), encryption, int(mandatory)
        ))

    def decline_call(self, call_id: int) -> int:
        return int(self.lib.zphone_engine_decline_call(self._handle, call_id))

    def hangup_call(self, call_id: int) -> int:
        return int(self.lib.zphone_engine_hangup_call(self._handle, call_id))

    def pause_call(self, call_id: int) -> int:
        return int(self.lib.zphone_engine_pause_call(self._handle, call_id))

    def resume_call(self, call_id: int) -> int:
        return int(self.lib.zphone_engine_resume_call(self._handle, call_id))

    def set_call_video(self, call_id: int, enable_video: bool) -> int:
        return int(self.lib.zphone_engine_set_call_video(self._handle, call_id, 1 if enable_video else 0))

    def is_camera_enabled(self, call_id: int) -> bool:
        return bool(self.lib.zphone_engine_is_camera_enabled(self._handle, call_id))

    def set_camera_enabled(self, call_id: int, enable: bool) -> int:
        return int(self.lib.zphone_engine_set_camera_enabled(self._handle, call_id, 1 if enable else 0))

    def send_dtmf(self, call_id: int, digit: str) -> int:
        if not digit:
            return -1
        return int(self.lib.zphone_engine_send_dtmf(self._handle, call_id, digit[0].encode("ascii")))

    def blind_transfer(self, call_id: int, target_uri: str) -> int:
        return int(self.lib.zphone_engine_blind_transfer(self._handle, call_id, _b(target_uri)))

    def attended_transfer(self, call_id: int, dest_call_id: int) -> int:
        return int(self.lib.zphone_engine_attended_transfer(self._handle, call_id, dest_call_id))

    def start_recording(self, call_id: int, filepath: str) -> int:
        return int(self.lib.zphone_engine_start_recording(self._handle, call_id, _b(filepath)))

    def stop_recording(self, call_id: int) -> int:
        return int(self.lib.zphone_engine_stop_recording(self._handle, call_id))

    def set_zrtp_verified(self, call_id: int, verified: bool) -> int:
        return int(self.lib.zphone_engine_set_zrtp_verified(self._handle, call_id, 1 if verified else 0))

    def set_mic_muted(self, muted: bool) -> None:
        self.lib.zphone_engine_set_mic_muted(self._handle, 1 if muted else 0)

    def is_mic_muted(self) -> bool:
        return bool(self.lib.zphone_engine_is_mic_muted(self._handle))

    def set_video_preview(self, enabled: bool) -> None:
        self.lib.zphone_engine_set_video_preview(self._handle, 1 if enabled else 0)

    def send_message(self, account_id: int, peer_uri: str, text: str) -> int:
        return int(self.lib.zphone_engine_send_message(self._handle, account_id, _b(peer_uri), _b(text)))

    def get_audio_devices(self) -> List[AudioDevice]:
        ptr = self.lib.zphone_engine_get_audio_devices_json(self._handle)
        if not ptr:
            return []
        try:
            raw = ctypes.cast(ptr, ctypes.c_char_p).value
            items = json.loads(_s(raw) or "[]")
            return [
                AudioDevice(
                    id=item.get("id", ""),
                    name=item.get("name", ""),
                    driver=item.get("driver", ""),
                    can_capture=bool(item.get("can_capture", False)),
                    can_play=bool(item.get("can_play", False)),
                )
                for item in items
            ]
        finally:
            self.lib.zphone_engine_free_string(ptr)

    def set_audio_input(self, device_id: str) -> None:
        self.lib.zphone_engine_set_audio_input(self._handle, _b(device_id))

    def set_audio_output(self, device_id: str) -> None:
        self.lib.zphone_engine_set_audio_output(self._handle, _b(device_id))

    def set_ringer_device(self, device_id: str) -> None:
        self.lib.zphone_engine_set_ringer_device(self._handle, _b(device_id))

    def get_video_devices(self) -> List[str]:
        ptr = self.lib.zphone_engine_get_video_devices_json(self._handle)
        if not ptr:
            return []
        try:
            raw = ctypes.cast(ptr, ctypes.c_char_p).value
            return list(json.loads(_s(raw) or "[]"))
        finally:
            self.lib.zphone_engine_free_string(ptr)

    def set_video_device(self, device_name: str) -> None:
        self.lib.zphone_engine_set_video_device(self._handle, _b(device_name))

    def get_codecs(self, is_video: bool) -> List[CodecInfo]:
        ptr = self.lib.zphone_engine_get_codecs_json(self._handle, 1 if is_video else 0)
        if not ptr:
            return []
        try:
            raw = ctypes.cast(ptr, ctypes.c_char_p).value
            items = json.loads(_s(raw) or "[]")
            return [
                CodecInfo(
                    mime=item.get("mime", ""),
                    clock_rate=int(item.get("clock_rate", 0)),
                    channels=int(item.get("channels", 1)),
                    enabled=bool(item.get("enabled", False)),
                    is_video=is_video,
                    description=item.get("description", ""),
                )
                for item in items
            ]
        finally:
            self.lib.zphone_engine_free_string(ptr)

    def set_codec_enabled(
        self, is_video: bool, mime: str, clock_rate: int, channels: int, enabled: bool
    ) -> int:
        return int(
            self.lib.zphone_engine_set_codec_enabled(
                self._handle,
                1 if is_video else 0,
                _b(mime),
                int(clock_rate),
                int(channels),
                1 if enabled else 0,
            )
        )

    def set_audio_ptime(self, upload_ptime: int, download_ptime: int) -> None:
        self.lib.zphone_engine_set_audio_ptime(self._handle, int(upload_ptime), int(download_ptime))

    def set_opus_params(
        self,
        max_rate_hz: int,
        use_fec: bool,
        use_dtx: bool,
        use_dred: bool = False,
        dred_duration_ms: int = 100,
        bitrate_kbps: int = 0,
        packet_loss_perc: int = 10,
        voip_mode: bool = True,
    ) -> None:
        if hasattr(self.lib, "zphone_engine_set_opus_params_v2"):
            self.lib.zphone_engine_set_opus_params_v2(
                self._handle,
                int(max_rate_hz),
                1 if use_fec else 0,
                1 if use_dtx else 0,
                1 if use_dred else 0,
                int(dred_duration_ms),
                int(bitrate_kbps),
                int(packet_loss_perc),
                1 if voip_mode else 0,
            )
        elif hasattr(self.lib, "zphone_engine_set_opus_params_ex"):
            self.lib.zphone_engine_set_opus_params_ex(
                self._handle,
                int(max_rate_hz),
                1 if use_fec else 0,
                1 if use_dtx else 0,
                1 if use_dred else 0,
                int(dred_duration_ms),
                int(bitrate_kbps),
                int(packet_loss_perc),
            )
        else:
            self.lib.zphone_engine_set_opus_params(
                self._handle, int(max_rate_hz), 1 if use_fec else 0, 1 if use_dtx else 0
            )

    def has_opus_dred(self) -> bool:
        if hasattr(self.lib, "zphone_engine_has_opus_dred"):
            return bool(self.lib.zphone_engine_has_opus_dred())
        return False

    def is_call_using_opus(self, call_id: int) -> bool:
        if hasattr(self.lib, "zphone_engine_is_call_using_opus"):
            return bool(self.lib.zphone_engine_is_call_using_opus(self._handle, int(call_id)))
        return False

    def get_call_sender_loss_rate(self, call_id: int) -> float:
        if hasattr(self.lib, "zphone_engine_get_call_sender_loss_rate"):
            return float(self.lib.zphone_engine_get_call_sender_loss_rate(self._handle, int(call_id)))
        return -1.0

    def get_call_record_path(self, call_id: int) -> str:
        if not hasattr(self.lib, "zphone_engine_get_call_record_path"):
            return ""
        ptr = self.lib.zphone_engine_get_call_record_path(self._handle, int(call_id))
        if not ptr:
            return ""
        try:
            raw = ctypes.cast(ptr, ctypes.c_char_p).value
            return _s(raw)
        finally:
            self.lib.zphone_engine_free_string(ptr)

    def get_call_codecs(self, call_id: int) -> Dict[str, Any]:
        if not hasattr(self.lib, "zphone_engine_get_call_codecs_json"):
            return {}
        ptr = self.lib.zphone_engine_get_call_codecs_json(self._handle, int(call_id))
        if not ptr:
            return {}
        try:
            raw = ctypes.cast(ptr, ctypes.c_char_p).value
            return json.loads(raw.decode("utf-8", errors="replace")) if raw else {}
        except Exception:
            return {}
        finally:
            self.lib.zphone_engine_free_string(ptr)

    def poll_video_frame(self, stream_kind: int) -> Optional[Tuple[bytes, int, int, int]]:
        buf = self._frame_bufs[stream_kind]
        w = ctypes.c_int(0)
        h = ctypes.c_int(0)
        stride = ctypes.c_int(0)
        rc = self.lib.zphone_engine_poll_video_frame(
            self._handle,
            stream_kind,
            buf,
            len(buf),
            ctypes.byref(w),
            ctypes.byref(h),
            ctypes.byref(stride),
            ctypes.byref(self._frame_seqs[stream_kind]),
        )
        if rc == 1 and w.value > 0 and h.value > 0:
            size = stride.value * h.value
            return (buf.raw[:size], w.value, h.value, stride.value)
        return None


# =============================================================================
# Demo / Preview Engine (runs without liblinphone-dev compiled yet)
# =============================================================================
class DemoEngine:
    """Simulated SIP/ZRTP/Video engine for testing and previewing UI before building C core."""

    is_demo = True

    def __init__(self, controller: "PhoneController") -> None:
        self.controller = controller
        self._next_call_id = 100
        self._next_msg_id = 1000
        self._mic_muted = False
        self._preview_enabled = False
        self._calls: Dict[int, dict] = {}
        self._frame_tick = 0
        self._last_stats_ts = 0.0
        self._demo_codecs: List[CodecInfo] = [
            CodecInfo("opus", 48000, 2, True, False, "Opus wideband audio"),
            CodecInfo("G722", 8000, 1, True, False, "G.722 HD audio"),
            CodecInfo("PCMA", 8000, 1, True, False, "G.711 A-law"),
            CodecInfo("PCMU", 8000, 1, True, False, "G.711 u-law"),
            CodecInfo("G729", 8000, 1, False, False, "G.729 low-bitrate"),
            CodecInfo("GSM", 8000, 1, False, False, "GSM 06.10"),
            CodecInfo("VP8", 90000, 0, True, True, "VP8 video"),
            CodecInfo("H264", 90000, 0, True, True, "H.264 / AVC video"),
        ]

    def start(self) -> int:
        return 0

    def iterate(self) -> None:
        now = time.time()
        if now - self._last_stats_ts >= 1.0:
            self._last_stats_ts = now
            for cid, info in list(self._calls.items()):
                if info["state"] == "streams_running":
                    dur = int(now - info["connected_at"])
                    self.controller._handle_call_stats(
                        cid, dur, 24.5, 0.0, 2.1, 64.2 if not info["video"] else 620.0,
                        63.8 if not info["video"] else 580.0, "AES-256-CFB", "ECDH-X25519"
                    )

    def destroy(self) -> None:
        self._calls.clear()

    def set_media_encryption(self, encryption: int, mandatory: bool) -> None:
        pass

    def set_nat_policy(self, stun_server: str, ice_enabled: bool) -> None:
        pass

    def set_ringtone(self, ring_path: str) -> None:
        pass

    def set_recordings_dir(self, recordings_dir: str) -> None:
        Path(recordings_dir).mkdir(parents=True, exist_ok=True)

    def sync_account(self, acc: SipAccount) -> int:
        if acc.enabled:
            _schedule_once(
                250,
                lambda: self.controller._handle_registration_state(
                    acc.id, "ok", "Demo mode (native engine not loaded)"
                ),
            )
        else:
            self.controller._handle_registration_state(acc.id, "cleared", "Disabled")
        return 0

    def remove_account(self, account_id: int) -> None:
        pass

    def set_default_account(self, account_id: int) -> None:
        pass

    def refresh_registers(self) -> None:
        for acc in self.controller.storage.list_accounts():
            self.sync_account(acc)

    def call(self, account_id: int, target_uri: str, with_video: bool, encryption: int, mandatory: bool) -> int:
        self._next_call_id += 1
        cid = self._next_call_id
        norm = normalize_sip_uri(target_uri, "demo.local")
        disp = extract_display_fallback(norm)
        self._calls[cid] = {
            "account_id": account_id,
            "uri": norm,
            "disp": disp,
            "dir": "outgoing",
            "video": with_video,
            "camera": with_video,
            "state": "outgoing_init",
            "sas": "K9X4",
            "verified": False,
            "connected_at": time.time(),
        }
        self.controller._handle_call_state(cid, account_id, "outgoing_init", "outgoing", norm, disp, with_video, False, "Dialing...")

        def _ring():
            if cid in self._calls and self._calls[cid]["state"] == "outgoing_init":
                self._calls[cid]["state"] = "ringing"
                self.controller._handle_call_state(cid, account_id, "ringing", "outgoing", norm, disp, with_video, False, "Ringing...")
            return False

        def _connect():
            if cid in self._calls and self._calls[cid]["state"] == "ringing":
                self._calls[cid]["state"] = "streams_running"
                self._calls[cid]["connected_at"] = time.time()
                self.controller._handle_call_state(cid, account_id, "streams_running", "outgoing", norm, disp, with_video, with_video, "Connected (Demo)")
                self.controller._handle_call_encryption(
                    cid, "ZRTP", True, self._calls[cid]["sas"], self._calls[cid]["verified"],
                    "AES-256-CFB", "ECDH-X25519"
                )
            return False

        _schedule_once(350, _ring)
        _schedule_once(1200, _connect)
        return cid

    def simulate_incoming_call(self, uri: str = "sip:alice@demo.local", name: str = "Alice (Demo)", with_video: bool = True) -> int:
        self._next_call_id += 1
        cid = self._next_call_id
        self._calls[cid] = {
            "account_id": 0,
            "uri": uri,
            "disp": name,
            "dir": "incoming",
            "video": with_video,
            "camera": with_video,
            "state": "incoming",
            "sas": "M7Q2",
            "verified": False,
            "connected_at": time.time(),
        }
        self.controller._handle_call_state(
            cid, 0, "incoming", "incoming", uri, name, False, with_video, "Incoming call (Demo)"
        )
        return cid

    def accept_call(self, call_id: int, with_video: bool, encryption: int, mandatory: bool) -> int:
        info = self._calls.get(call_id)
        if not info:
            return -1
        info["video"] = with_video
        info["camera"] = with_video
        info["state"] = "streams_running"
        info["connected_at"] = time.time()
        self.controller._handle_call_state(
            call_id, info["account_id"], "streams_running", info["dir"], info["uri"], info["disp"],
            with_video, with_video, "Connected (Demo)"
        )
        self.controller._handle_call_encryption(
            call_id, "ZRTP", True, info["sas"], info["verified"], "AES-256-CFB", "ECDH-X25519"
        )
        return 0

    def decline_call(self, call_id: int) -> int:
        return self._finish_call(call_id, "Declined")

    def hangup_call(self, call_id: int) -> int:
        return self._finish_call(call_id, "Call ended")

    def _finish_call(self, call_id: int, msg: str) -> int:
        info = self._calls.pop(call_id, None)
        if not info:
            return -1
        self.controller._handle_call_state(
            call_id, info["account_id"], "end", info["dir"], info["uri"], info["disp"],
            info["video"], False, msg
        )
        self.controller._handle_call_state(
            call_id, info["account_id"], "released", info["dir"], info["uri"], info["disp"],
            False, False, msg
        )
        return 0

    def pause_call(self, call_id: int) -> int:
        info = self._calls.get(call_id)
        if not info:
            return -1
        info["state"] = "paused"
        self.controller._handle_call_state(
            call_id, info["account_id"], "paused", info["dir"], info["uri"], info["disp"],
            info["video"], info["video"], "On hold"
        )
        return 0

    def resume_call(self, call_id: int) -> int:
        info = self._calls.get(call_id)
        if not info:
            return -1
        info["state"] = "streams_running"
        self.controller._handle_call_state(
            call_id, info["account_id"], "streams_running", info["dir"], info["uri"], info["disp"],
            info["video"], info["video"], "Resumed"
        )
        return 0

    def set_call_video(self, call_id: int, enable_video: bool) -> int:
        info = self._calls.get(call_id)
        if not info:
            return -1
        info["video"] = enable_video
        info["camera"] = enable_video
        self.controller._handle_call_state(
            call_id, info["account_id"], info["state"], info["dir"], info["uri"], info["disp"],
            enable_video, enable_video, "Video updated"
        )
        return 0

    def is_camera_enabled(self, call_id: int) -> bool:
        return bool(self._calls.get(call_id, {}).get("camera"))

    def set_camera_enabled(self, call_id: int, enable: bool) -> int:
        info = self._calls.get(call_id)
        if info:
            info["camera"] = enable
        return 0

    def send_dtmf(self, call_id: int, digit: str) -> int:
        return 0

    def blind_transfer(self, call_id: int, target_uri: str) -> int:
        return self._finish_call(call_id, f"Transferred to {target_uri}")

    def attended_transfer(self, call_id: int, dest_call_id: int) -> int:
        self._finish_call(call_id, "Attended transfer completed")
        self._finish_call(dest_call_id, "Attended transfer completed")
        return 0

    def start_recording(self, call_id: int, filepath: str) -> int:
        return 0

    def stop_recording(self, call_id: int) -> int:
        return 0

    def set_zrtp_verified(self, call_id: int, verified: bool) -> int:
        info = self._calls.get(call_id)
        if not info:
            return -1
        info["verified"] = verified
        self.controller._handle_call_encryption(
            call_id, "ZRTP", True, info["sas"], verified, "AES-256-CFB", "ECDH-X25519"
        )
        return 0

    def set_mic_muted(self, muted: bool) -> None:
        self._mic_muted = muted

    def is_mic_muted(self) -> bool:
        return self._mic_muted

    def set_video_preview(self, enabled: bool) -> None:
        self._preview_enabled = enabled

    def send_message(self, account_id: int, peer_uri: str, text: str) -> int:
        self._next_msg_id += 1
        mid = self._next_msg_id
        norm = normalize_sip_uri(peer_uri, "demo.local")
        _schedule_once(
            200,
            lambda: self.controller._handle_message_state(mid, "delivered"),
        )
        _schedule_once(
            900,
            lambda: self.controller._handle_message_received(
                account_id,
                norm,
                extract_display_fallback(norm),
                "sip:me@demo.local",
                f"[Demo SIP MESSAGE echo] {text}",
                int(time.time()),
            ),
        )
        return mid

    def get_audio_devices(self) -> List[AudioDevice]:
        return [
            AudioDevice("pulse:default", "Default PipeWire / PulseAudio", "PulseAudio", True, True),
            AudioDevice("alsa:hdmi", "Built-in Audio Stereo", "ALSA", False, True),
            AudioDevice("pulse:mic", "Built-in Microphone", "PulseAudio", True, False),
        ]

    def set_audio_input(self, device_id: str) -> None:
        pass

    def set_audio_output(self, device_id: str) -> None:
        pass

    def set_ringer_device(self, device_id: str) -> None:
        pass

    def get_video_devices(self) -> List[str]:
        return ["V4L2: /dev/video0 (Demo Camera)", "StaticImage: No picture"]

    def set_video_device(self, device_name: str) -> None:
        pass

    def get_codecs(self, is_video: bool) -> List[CodecInfo]:
        return [c for c in self._demo_codecs if c.is_video == is_video]

    def set_codec_enabled(
        self, is_video: bool, mime: str, clock_rate: int, channels: int, enabled: bool
    ) -> int:
        for c in self._demo_codecs:
            if (
                c.is_video == is_video
                and c.mime.lower() == mime.lower()
                and c.clock_rate == clock_rate
                and c.channels == channels
            ):
                c.enabled = enabled
                return 0
        return -1

    def set_audio_ptime(self, upload_ptime: int, download_ptime: int) -> None:
        pass

    def set_opus_params(self, max_rate_hz: int, use_fec: bool, use_dtx: bool, **_kwargs) -> None:
        pass

    def has_opus_dred(self) -> bool:
        return True

    def is_call_using_opus(self, call_id: int) -> bool:
        return any(c.mime.lower() == "opus" and c.enabled for c in self._demo_codecs)

    def get_call_sender_loss_rate(self, call_id: int) -> float:
        return 0.0

    def get_call_record_path(self, call_id: int) -> str:
        return ""

    def get_call_codecs(self, call_id: int) -> Dict[str, Any]:
        ac = next((c for c in self._demo_codecs if not c.is_video and c.enabled), None)
        return {
            "audio_codec": ac.mime if ac else "opus",
            "audio_clock": ac.clock_rate if ac else 48000,
            "audio_channels": ac.channels if ac else 2,
            "audio_fmtp": "useinbandfec=1",
            "video_codec": "",
            "video_clock": 0,
        }

    def poll_video_frame(self, stream_kind: int) -> Optional[Tuple[bytes, int, int, int]]:
        has_video_call = any(
            c["state"] == "streams_running" and c["video"] for c in self._calls.values()
        )
        if stream_kind == VIDEO_REMOTE and not has_video_call:
            return None
        if stream_kind == VIDEO_PREVIEW and not (has_video_call or self._preview_enabled):
            return None

        self._frame_tick += 1
        w, h = (320, 180) if stream_kind == VIDEO_REMOTE else (160, 90)
        t = self._frame_tick * 0.08
        data = bytearray(w * h * 3)
        # Smooth animated gradient wave pattern
        for y in range(h):
            yf = y / h
            row_off = y * w * 3
            for x in range(w):
                xf = x / w
                idx = row_off + x * 3
                if stream_kind == VIDEO_REMOTE:
                    r = int(45 + 35 * math.sin(xf * 4.0 + t))
                    g = int(75 + 45 * math.cos(yf * 3.5 - t * 0.7))
                    b = int(125 + 65 * math.sin((xf + yf) * 3.0 + t * 0.5))
                else:
                    r = int(70 + 40 * math.cos(xf * 5.0 - t))
                    g = int(105 + 40 * math.sin(yf * 4.0 + t))
                    b = int(95 + 35 * math.cos((xf - yf) * 4.0 + t))
                data[idx] = max(0, min(255, r))
                data[idx + 1] = max(0, min(255, g))
                data[idx + 2] = max(0, min(255, b))
        return (bytes(data), w, h, w * 3)


# =============================================================================
# Central Phone Controller
# =============================================================================
class PhoneController:
    """High-level application controller coordinating Engine, SQLite Storage, and UI observers."""

    def __init__(self, storage: Storage, force_demo: bool = False) -> None:
        self.storage = storage
        from . import i18n
        i18n.set_language(self.storage.get_setting("app_language", "ru"))
        self.remaining_call_limit_sec: Optional[int] = None
        self._limited_call_id: Optional[int] = None
        self._call_limit_deadlines: Dict[int, float] = {}
        self._limit_timer_id: Optional[int] = None
        self.data_dir = storage.db_path.parent
        self._live_rtcp_file = self.data_dir / "zphone_live_rtcp.txt"
        self._last_live_rtcp: Tuple[int, int] = (-1, -1)
        os.environ["ZPHONE_LIVE_RTCP_FILE"] = str(self._live_rtcp_file)
        self._write_live_rtcp(-1, -1, force=True)
        self.recordings_dir = Path(
            self.storage.get_setting("recordings_dir", str(self.data_dir / "recordings"))
        )
        self.recordings_dir.mkdir(parents=True, exist_ok=True)

        self._listeners: Dict[str, List[Callable]] = {}
        self.active_calls: Dict[int, ActiveCall] = {}
        self.selected_call_id: Optional[int] = None
        self.reg_states: Dict[int, Tuple[str, str]] = {}
        self._iterate_source_id: Optional[int] = None

        self.engine_error: str = ""
        lib_path = None if force_demo else find_engine_library()
        if lib_path:
            try:
                self.engine = NativeEngine(lib_path, self.data_dir, self)
            except Exception as exc:
                self.engine_error = str(exc)
                self.engine = DemoEngine(self)
        else:
            if not force_demo:
                self.engine_error = (
                    "Нативный движок libzphone_engine.so ещё не собран. "
                    "Запущен демо-режим. Для реальных SIP/ZRTP-звонков выполните: "
                    "./scripts/install_deps.sh && ./scripts/build.sh"
                )
            self.engine = DemoEngine(self)

    @property
    def is_demo(self) -> bool:
        return bool(getattr(self.engine, "is_demo", False))

    def get_language(self) -> str:
        return self.storage.get_setting("app_language", "ru")

    def set_language(self, lang: str) -> None:
        from . import i18n
        norm = "en" if (lang or "").lower().startswith("en") else "ru"
        self.storage.set_setting("app_language", norm)
        i18n.set_language(norm)

    # Event pub/sub
    def subscribe(self, event: str, callback: Callable) -> None:
        self._listeners.setdefault(event, []).append(callback)

    def emit(self, event: str, *args, **kwargs) -> None:
        for cb in list(self._listeners.get(event, [])):
            try:
                cb(*args, **kwargs)
            except Exception as exc:
                print(f"[ZPhone] Listener error on '{event}': {exc}")

    # Lifecycle
    def refresh_revocation_list_async(self) -> None:
        if self.storage.get_setting("update_check_enabled", "1") != "1":
            return
        import threading
        from . import license as lic

        def _worker():
            lic.refresh_revocation_list(self.storage)

        threading.Thread(target=_worker, daemon=True).start()

    def start(self) -> None:
        self.refresh_revocation_list_async()
        self.engine.set_recordings_dir(str(self.recordings_dir))
        self.apply_default_encryption()

        stun = self.storage.get_setting("global_stun", "")
        ice = self.storage.get_setting("global_ice", "1") == "1"
        self.engine.set_nat_policy(stun, ice)

        # Disable liblinphone's built-in ringtone on Desktop because UI SoundAlertPlayer/WindowsSoundAlerts plays it
        self.engine.set_ringtone("")

        start_status = self.engine.start()
        if start_status != 0:
            raise RuntimeError(f"Failed to start SIP engine ({start_status})")
        self.sync_all_accounts()
        self.apply_saved_devices()
        self.apply_saved_codecs()
        self.apply_saved_ptime()
        self.apply_saved_opus_params()

        if self._iterate_source_id is None:
            self._iterate_source_id = _schedule_repeat(20, self._on_iterate_tick)

    def _on_iterate_tick(self) -> bool:
        self.engine.iterate()
        return True

    def _write_live_rtcp(self, loss: int, dred_dur10: int, force: bool = False) -> None:
        val = (int(loss), int(dred_dur10))
        if not force and val == self._last_live_rtcp:
            return
        self._last_live_rtcp = val
        try:
            tmp = self._live_rtcp_file.with_suffix(".tmp")
            tmp.write_text(f"{val[0]} {val[1]}\n", encoding="ascii")
            os.replace(tmp, self._live_rtcp_file)
        except OSError:
            pass

    def stop(self) -> None:
        self._stop_opus_limit_timer(emit_change=False)
        self._write_live_rtcp(-1, -1, force=True)
        if self._iterate_source_id is not None:
            _cancel_timer(self._iterate_source_id)
            self._iterate_source_id = None
        for cid in list(self.active_calls.keys()):
            try:
                self.engine.hangup_call(cid)
            except Exception:
                pass
        self.engine.destroy()

    # Accounts
    def sync_all_accounts(self) -> None:
        for acc in self.storage.list_accounts():
            self.engine.sync_account(acc)
        self.emit("accounts_changed")

    def save_account(self, acc: SipAccount) -> SipAccount:
        saved = self.storage.save_account(acc)
        self.engine.sync_account(saved)
        if saved.is_default:
            self.engine.set_default_account(saved.id)
        self.emit("accounts_changed")
        return saved

    def delete_account(self, account_id: int) -> None:
        self.engine.remove_account(account_id)
        self.reg_states.pop(account_id, None)
        self.storage.delete_account(account_id)
        self.emit("accounts_changed")

    def set_default_account(self, account_id: int) -> None:
        self.storage.set_default_account(account_id)
        self.engine.set_default_account(account_id)
        self.emit("accounts_changed")

    def get_accounts_with_status(self) -> List[SipAccount]:
        accounts = self.storage.list_accounts()
        for acc in accounts:
            st, msg = self.reg_states.get(acc.id, ("none", ""))
            acc.reg_state = st
            acc.reg_message = msg
        return accounts

    # Devices & settings
    @staticmethod
    def pick_default_audio_device(devs: List[AudioDevice], is_capture: bool) -> Optional[AudioDevice]:
        filtered = [d for d in devs if (d.can_capture if is_capture else d.can_play)]
        if not filtered:
            return None
        if sys.platform == "win32":
            return next((d for d in filtered if d.driver.lower() == "wasapi"), filtered[0])
        # On Linux, prefer ALSA: default (avoids PulseAudio backend hissing/resampling artifacts),
        # then any ALSA device, then PipeWire / PulseAudio.
        alsa_default = next(
            (d for d in filtered if d.driver.lower() == "alsa" and d.name.lower() == "default"),
            None,
        )
        if alsa_default:
            return alsa_default
        alsa_any = next((d for d in filtered if d.driver.lower() == "alsa"), None)
        if alsa_any:
            return alsa_any
        pw_pa = next((d for d in filtered if d.driver.lower() in ("pipewire", "pulseaudio")), None)
        return pw_pa or filtered[0]

    def apply_saved_devices(self) -> None:
        in_dev = self.storage.get_setting("audio_input_id", "")
        out_dev = self.storage.get_setting("audio_output_id", "")
        ring_dev = self.storage.get_setting("audio_ringer_id", "")
        vid_dev = self.storage.get_setting("video_device", "")

        devs = self.engine.get_audio_devices()
        cap_ids = {d.id for d in devs if d.can_capture}
        play_ids = {d.id for d in devs if d.can_play}

        # Auto-select preferred driver (ALSA: default on Linux, WASAPI on Windows) when unset or unplugged
        if not in_dev or (cap_ids and in_dev not in cap_ids):
            best = self.pick_default_audio_device(devs, is_capture=True)
            in_dev = best.id if best else ""
        if not out_dev or (play_ids and out_dev not in play_ids):
            best = self.pick_default_audio_device(devs, is_capture=False)
            out_dev = best.id if best else ""
        if not ring_dev or (play_ids and ring_dev not in play_ids):
            best = self.pick_default_audio_device(devs, is_capture=False)
            ring_dev = best.id if best else ""

        if in_dev:
            self.engine.set_audio_input(in_dev)
        if out_dev:
            self.engine.set_audio_output(out_dev)
        if ring_dev:
            self.engine.set_ringer_device(ring_dev)
        if vid_dev:
            self.engine.set_video_device(vid_dev)

    def get_codecs(self, is_video: bool) -> List[CodecInfo]:
        return self.engine.get_codecs(is_video)

    def set_codec_enabled(self, codec: CodecInfo, enabled: bool) -> None:
        self.engine.set_codec_enabled(
            codec.is_video, codec.mime, codec.clock_rate, codec.channels, enabled
        )
        codec.enabled = enabled
        raw = self.storage.get_setting("codec_prefs", "{}")
        try:
            prefs = json.loads(raw) if raw else {}
        except Exception:
            prefs = {}
        prefs[codec.key] = bool(enabled)
        self.storage.set_setting("codec_prefs", json.dumps(prefs))

    def apply_saved_codecs(self) -> None:
        raw = self.storage.get_setting("codec_prefs", "")
        if not raw:
            return
        try:
            prefs = json.loads(raw)
        except Exception:
            return
        for is_video in (False, True):
            for c in self.engine.get_codecs(is_video):
                if c.key in prefs:
                    self.engine.set_codec_enabled(
                        is_video, c.mime, c.clock_rate, c.channels, bool(prefs[c.key])
                    )

    def apply_saved_ptime(self) -> None:
        up = int(self.storage.get_setting("audio_upload_ptime", "0") or "0")
        down = int(self.storage.get_setting("audio_download_ptime", "0") or "0")
        self.engine.set_audio_ptime(up, down)

    def get_audio_ptime(self) -> Tuple[int, int]:
        up = int(self.storage.get_setting("audio_upload_ptime", "0") or "0")
        down = int(self.storage.get_setting("audio_download_ptime", "0") or "0")
        return (up, down)

    def set_audio_ptime(self, upload_ptime: int, download_ptime: int) -> None:
        up = max(0, int(upload_ptime))
        down = max(0, int(download_ptime))
        self.storage.set_setting("audio_upload_ptime", str(up))
        self.storage.set_setting("audio_download_ptime", str(down))
        self.engine.set_audio_ptime(up, down)

    def get_opus_params(self) -> Tuple[int, bool, bool]:
        bw = int(self.storage.get_setting("opus_bandwidth", "0") or "0")
        fec = self.storage.get_setting("opus_fec", "1") == "1"
        dtx = self.storage.get_setting("opus_dtx", "0") == "1"
        return (bw, fec, dtx)

    def has_opus_dred(self) -> bool:
        fn = getattr(self.engine, "has_opus_dred", None)
        return bool(fn()) if fn else False

    def get_opus_settings(self) -> dict:
        bw = int(self.storage.get_setting("opus_bandwidth", "0") or "0")
        fec = self.storage.get_setting("opus_fec", "1") == "1"
        dtx = self.storage.get_setting("opus_dtx", "0") == "1"
        dred = self.has_opus_dred() and self.storage.get_setting("opus_dred", "0") == "1"
        dred_ms = max(10, min(1040, int(self.storage.get_setting("opus_dred_duration_ms", "100") or "100")))
        bitrate = max(0, min(510, int(self.storage.get_setting("opus_bitrate_kbps", "0") or "0")))
        loss = max(0, min(100, int(self.storage.get_setting("opus_packet_loss_perc", "10") or "10")))
        cplx = max(-1, min(10, int(self.storage.get_setting("opus_complexity", "-1") or "-1")))
        voip = self.storage.get_setting("opus_voip_mode", "1") == "1"
        dyn_dred = self.has_opus_dred() and self.storage.get_setting("opus_dynamic_dred", "0") == "1"
        auto_loss = self.storage.get_setting("opus_auto_loss", "0") == "1"
        return {
            "bandwidth": bw,
            "fec": fec,
            "dtx": dtx,
            "dred": dred,
            "dred_duration_ms": dred_ms,
            "bitrate_kbps": bitrate,
            "packet_loss_perc": loss,
            "complexity": cplx,
            "voip_mode": voip,
            "dynamic_dred": dyn_dred,
            "auto_loss": auto_loss,
        }

    def set_opus_params(
        self,
        max_rate_hz: int,
        use_fec: bool,
        use_dtx: bool,
        use_dred: Optional[bool] = None,
        dred_duration_ms: Optional[int] = None,
        bitrate_kbps: Optional[int] = None,
        packet_loss_perc: Optional[int] = None,
        complexity: Optional[int] = None,
        voip_mode: Optional[bool] = None,
        dynamic_dred: Optional[bool] = None,
        auto_loss: Optional[bool] = None,
    ) -> None:
        cur = self.get_opus_settings()
        bw = max(0, int(max_rate_hz))
        dred = cur["dred"] if use_dred is None else bool(use_dred)
        dred_ms = cur["dred_duration_ms"] if dred_duration_ms is None else max(10, min(1040, int(dred_duration_ms)))
        br_raw = cur["bitrate_kbps"] if bitrate_kbps is None else int(bitrate_kbps)
        br = 0 if br_raw <= 0 else max(6, min(510, br_raw))
        loss = cur["packet_loss_perc"] if packet_loss_perc is None else max(0, min(100, int(packet_loss_perc)))
        cplx_raw = cur["complexity"] if complexity is None else int(complexity)
        cplx = -1 if cplx_raw <= 0 else max(1, min(10, cplx_raw))
        voip = cur["voip_mode"] if voip_mode is None else bool(voip_mode)
        dyn_d = cur["dynamic_dred"] if dynamic_dred is None else bool(dynamic_dred)
        a_loss = cur["auto_loss"] if auto_loss is None else bool(auto_loss)

        self.storage.set_setting("opus_bandwidth", str(bw))
        self.storage.set_setting("opus_fec", "1" if use_fec else "0")
        self.storage.set_setting("opus_dtx", "1" if use_dtx else "0")
        self.storage.set_setting("opus_bitrate_kbps", str(br))
        self.storage.set_setting("opus_packet_loss_perc", str(loss))
        self.storage.set_setting("opus_complexity", str(cplx))
        self.storage.set_setting("opus_voip_mode", "1" if voip else "0")
        self.storage.set_setting("opus_auto_loss", "1" if a_loss else "0")
        if self.has_opus_dred():
            self.storage.set_setting("opus_dred", "1" if dred else "0")
            self.storage.set_setting("opus_dred_duration_ms", str(dred_ms))
            self.storage.set_setting("opus_dynamic_dred", "1" if dyn_d else "0")

        if 1 <= cplx <= 10:
            os.environ["MS2_OPUS_COMPLEXITY"] = str(cplx)
        else:
            os.environ.pop("MS2_OPUS_COMPLEXITY", None)

        cur_lv, cur_ld = self._last_live_rtcp
        self._write_live_rtcp(cur_lv if a_loss else -1, cur_ld if (dred and dyn_d) else -1)

        self.engine.set_opus_params(
            bw, use_fec, use_dtx,
            use_dred=dred,
            dred_duration_ms=dred_ms,
            bitrate_kbps=br,
            packet_loss_perc=loss,
            voip_mode=voip,
        )

    def apply_saved_opus_params(self) -> None:
        s = self.get_opus_settings()
        if 1 <= s["complexity"] <= 10:
            os.environ["MS2_OPUS_COMPLEXITY"] = str(s["complexity"])
        else:
            os.environ.pop("MS2_OPUS_COMPLEXITY", None)
        cur_lv, cur_ld = self._last_live_rtcp
        self._write_live_rtcp(
            cur_lv if s["auto_loss"] else -1,
            cur_ld if (s["dred"] and s["dynamic_dred"]) else -1,
        )
        self.engine.set_opus_params(
            s["bandwidth"],
            s["fec"],
            s["dtx"],
            use_dred=s["dred"],
            dred_duration_ms=s["dred_duration_ms"],
            bitrate_kbps=s["bitrate_kbps"],
            packet_loss_perc=s["packet_loss_perc"],
            voip_mode=s["voip_mode"],
        )

    # License / 45s Opus Call Limit
    def get_device_id_formatted(self) -> str:
        from . import license as lic
        return lic.get_formatted_device_id()

    def is_license_unlocked(self) -> bool:
        if not self.has_opus_dred():
            return True
        from . import license as lic
        return lic.is_unlocked(self.storage)

    def activate_license(self, key: str) -> bool:
        from . import license as lic
        ok = lic.activate(self.storage, key)
        if ok:
            self._stop_opus_limit_timer()
        return ok

    def get_call_remaining_limit(self, call_id: Optional[int]) -> Optional[int]:
        if call_id is None:
            return None
        dl = self._call_limit_deadlines.get(call_id)
        if dl is None:
            return None
        return max(0, int(dl - time.time() + 0.999))

    def _sync_selected_remaining_limit(self) -> None:
        if self.selected_call_id in self._call_limit_deadlines:
            self._limited_call_id = self.selected_call_id
            self.remaining_call_limit_sec = self.get_call_remaining_limit(self.selected_call_id)
        elif self._call_limit_deadlines:
            first_cid = next(iter(self._call_limit_deadlines.keys()))
            self._limited_call_id = first_cid
            self.remaining_call_limit_sec = self.get_call_remaining_limit(first_cid)
        else:
            self._limited_call_id = None
            self.remaining_call_limit_sec = None

    def _start_opus_limit_timer_if_needed(self, call_id: int) -> None:
        if call_id in self._call_limit_deadlines:
            return
        if not self.has_opus_dred() or not self.get_opus_settings()["dred"]:
            return
        from . import license as lic
        if not lic.has_call_time_limit() or lic.is_unlocked(self.storage):
            return
        check_fn = getattr(self.engine, "is_call_using_opus", None)
        if not check_fn or not check_fn(call_id):
            return

        limit_sec = lic.get_call_limit_seconds()
        self._call_limit_deadlines[call_id] = time.time() + limit_sec
        self._sync_selected_remaining_limit()

        if self._limit_timer_id is None:
            def _tick() -> bool:
                if lic.is_unlocked(self.storage):
                    self._stop_opus_limit_timer()
                    return False
                now = time.time()
                expired: List[int] = []
                for cid in list(self._call_limit_deadlines.keys()):
                    if cid not in self.active_calls:
                        self._call_limit_deadlines.pop(cid, None)
                        continue
                    if self._call_limit_deadlines[cid] <= now:
                        expired.append(cid)
                for cid in expired:
                    self._call_limit_deadlines.pop(cid, None)
                    c = self.active_calls.get(cid)
                    if c:
                        c.last_message = f"Лимит Opus DRED ({limit_sec} сек) — активируйте ZPhone"
                    self.emit("call_limit_reached", cid, limit_sec)
                    self.hangup_call(cid)
                if not self._call_limit_deadlines:
                    self._stop_opus_limit_timer()
                    return False
                self._sync_selected_remaining_limit()
                self.emit("calls_changed")
                return True

            self._limit_timer_id = _schedule_repeat(500, _tick)
        self.emit("calls_changed")

    def _stop_opus_limit_timer(self, call_id: Optional[int] = None, emit_change: bool = True) -> None:
        if call_id is not None:
            self._call_limit_deadlines.pop(call_id, None)
        else:
            self._call_limit_deadlines.clear()
        if not self._call_limit_deadlines:
            tid = getattr(self, "_limit_timer_id", None)
            if tid is not None:
                _cancel_timer(tid)
                self._limit_timer_id = None
        self._sync_selected_remaining_limit()
        if emit_change:
            self.emit("calls_changed")

    # Call actions
    def _media_policy(self, account: Optional[SipAccount]) -> Tuple[int, bool]:
        default = int(self.storage.get_setting("default_encryption", str(ENC_ZRTP)))
        required = self.storage.get_setting("mandatory_encryption", "0") == "1"
        encryption = account.encryption if account else default
        required = required or bool(account and account.mandatory_encryption)
        if required and encryption == ENC_NONE:
            encryption = default if default != ENC_NONE else ENC_ZRTP
        return encryption, required

    def apply_default_encryption(self) -> None:
        self.engine.set_media_encryption(*self._media_policy(None))

    def conversation_target(self, target: str, account_id: Optional[int] = None) -> Tuple[str, int]:
        account = None
        if account_id is not None:
            account = self.storage.get_account(account_id)
        elif not is_direct_sip_target(target):
            account = self.storage.get_default_account()
        return normalize_sip_target(target, account.domain if account else ""), account.id if account else 0

    def make_call(self, target: str, with_video: bool = False, account_id: Optional[int] = None) -> int:
        uri, acc_id = self.conversation_target(target, account_id)
        acc = self.storage.get_account(acc_id) if acc_id else None
        if not uri or (account_id and not acc) or (acc and not acc.enabled):
            return -1
        enc, mandatory = self._media_policy(acc)
        cid = self.engine.call(acc_id, uri, with_video, enc, mandatory)
        if cid > 0:
            self.selected_call_id = cid
        return cid

    def accept_call(self, call_id: int, with_video: bool = False) -> bool:
        call = self.active_calls.get(call_id)
        if call is None:
            return False
        account = self.storage.get_account(call.account_id) if call.account_id else None
        encryption, mandatory = self._media_policy(account)
        self.selected_call_id = call_id
        rc = self.engine.accept_call(call_id, with_video, encryption if mandatory else -1, mandatory)
        if rc == 0:
            self.emit("stop_ringing")
        return rc == 0

    def decline_call(self, call_id: int) -> None:
        self.emit("stop_ringing")
        self.engine.decline_call(call_id)

    def hangup_call(self, call_id: int) -> None:
        self.engine.hangup_call(call_id)

    def toggle_hold(self, call_id: int) -> None:
        call = self.active_calls.get(call_id)
        if not call:
            return
        if call.is_paused:
            self.engine.resume_call(call_id)
        else:
            self.engine.pause_call(call_id)

    def toggle_mute(self) -> bool:
        muted = not self.engine.is_mic_muted()
        self.engine.set_mic_muted(muted)
        self.emit("mic_muted_changed", muted)
        return muted

    def is_mic_muted(self) -> bool:
        return self.engine.is_mic_muted()

    def toggle_video(self, call_id: int) -> bool:
        call = self.active_calls.get(call_id)
        if not call or call.state != "streams_running":
            return False
        return self.engine.set_call_video(call_id, not call.has_video) == 0

    def toggle_camera(self, call_id: int) -> None:
        call = self.active_calls.get(call_id)
        if not call:
            return
        new_state = not call.camera_enabled
        if self.engine.set_camera_enabled(call_id, new_state) == 0:
            call.camera_enabled = new_state
            self.emit("calls_changed")

    def send_dtmf(self, call_id: int, digit: str) -> None:
        self.engine.send_dtmf(call_id, digit)

    def blind_transfer(self, call_id: int, target_uri: str) -> int:
        call = self.active_calls.get(call_id)
        acc = (
            self.storage.get_account(call.account_id)
            if (call and call.account_id)
            else None
        ) or self.storage.get_default_account()
        norm = normalize_sip_uri(target_uri, acc.domain if acc else "")
        return self.engine.blind_transfer(call_id, norm)

    def attended_transfer(self, call_id: int, dest_call_id: int) -> int:
        return self.engine.attended_transfer(call_id, dest_call_id)

    def toggle_recording(self, call_id: int) -> bool:
        call = self.active_calls.get(call_id)
        if not call:
            return False
        if call.is_recording:
            if self.engine.stop_recording(call_id) == 0:
                call.is_recording = False
        else:
            self.recordings_dir.mkdir(parents=True, exist_ok=True)
            get_rec_fn = getattr(self.engine, "get_call_record_path", None)
            existing_path = get_rec_fn(call_id) if get_rec_fn else ""
            rec_path = existing_path
            if not rec_path:
                ts = time.strftime("%Y%m%d_%H%M%S")
                safe_peer = "".join(c if c.isalnum() else "_" for c in call.remote_name)[:24]
                rec_path = str(self.recordings_dir / f"call_{ts}_{time.time_ns()}_{safe_peer}.mkv")
            if self.engine.start_recording(call_id, "" if existing_path else rec_path) == 0:
                call.recording_path = rec_path
                call.is_recording = True
        self.emit("calls_changed")
        return call.is_recording

    def set_zrtp_verified(self, call_id: int, verified: bool) -> None:
        self.engine.set_zrtp_verified(call_id, verified)

    # SIP MESSAGE
    def send_sip_message(self, peer_uri: str, text: str, account_id: Optional[int] = None) -> Optional[ChatMessage]:
        text = text.strip()
        if not text:
            return None
        uri, acc_id = self.conversation_target(peer_uri, account_id)
        acc = self.storage.get_account(acc_id) if acc_id else None
        if not uri or (account_id and not acc) or (acc and not acc.enabled):
            return None
        norm = normalize_sip_uri(uri)
        engine_msg_id = self.engine.send_message(acc_id, uri, text)
        msg = ChatMessage(
            account_id=acc_id,
            peer_uri=norm,
            peer_name=self.storage.resolve_name(norm),
            direction="out",
            body=text,
            timestamp=int(time.time()),
            status="in_progress" if engine_msg_id > 0 else "not_delivered",
            is_read=True,
            engine_msg_id=max(0, engine_msg_id),
        )
        saved = self.storage.add_message(msg)
        self.emit("messages_changed", norm, acc_id)
        return saved

    # =========================================================================
    # Engine Callback Handlers
    # =========================================================================
    def _handle_registration_state(self, account_id: int, state: str, message: str) -> None:
        self.reg_states[account_id] = (state, message)
        self.emit("registration_changed", account_id, state, message)
        self.emit("accounts_changed")

    def _handle_call_state(
        self,
        call_id: int,
        account_id: int,
        state: str,
        direction: str,
        remote_uri: str,
        remote_display: str,
        has_video: bool,
        remote_video: bool,
        message: str,
    ) -> None:
        norm_uri = normalize_sip_uri(remote_uri)
        resolved_name = self.storage.resolve_name(norm_uri, remote_display)

        call = self.active_calls.get(call_id)
        if call is None and state not in ("end", "released", "error"):
            call = ActiveCall(
                call_id=call_id,
                account_id=account_id,
                direction=direction,
                remote_uri=norm_uri,
                remote_name=resolved_name,
            )
            self.active_calls[call_id] = call
            if self.selected_call_id is None:
                self.selected_call_id = call_id

        if call is not None:
            call.account_id = account_id
            call.state = state
            call.remote_uri = norm_uri or call.remote_uri
            call.remote_name = resolved_name or call.remote_name
            call.has_video = has_video
            call.remote_video = remote_video
            call.camera_enabled = has_video and self.engine.is_camera_enabled(call_id)
            call.is_paused = state in ("paused", "pausing")
            call.last_message = message

            if state in ("connected", "streams_running") and call.connected_at is None:
                call.connected_at = int(time.time())

            if state in ("connected", "streams_running", "updating"):
                self._refresh_call_codecs(call)

            if state in ("connected", "streams_running"):
                self._start_opus_limit_timer_if_needed(call_id)
            elif state in ("end", "error", "released"):
                if call_id in self._call_limit_deadlines:
                    self._stop_opus_limit_timer(call_id=call_id, emit_change=False)

            if state in ("incoming", "incoming_early_media"):
                if not getattr(call, "_incoming_notified", False):
                    call._incoming_notified = True
                    self.emit("incoming_call", call)

            if state in ("end", "error", "released") and not call.logged:
                call.logged = True
                if call.connected_at is not None:
                    dur = max(call.duration_sec, int(time.time()) - call.connected_at)
                    status = "answered"
                elif state == "error":
                    dur = 0
                    status = "failed"
                elif call.direction == "incoming":
                    dur = 0
                    status = "declined" if "declin" in message.lower() else "missed"
                else:
                    dur = 0
                    status = "missed"

                rec = CallRecord(
                    account_id=call.account_id,
                    direction=call.direction,
                    remote_uri=call.remote_uri,
                    remote_name=call.remote_name,
                    started_at=call.started_at,
                    duration_sec=dur,
                    status=status,
                    has_video=call.has_video or call.remote_video,
                    encryption=call.encryption_mode,
                    zrtp_verified=call.sas_verified,
                    recording_path=call.recording_path,
                )
                self.storage.add_call_record(rec)
                self.emit("history_changed")

            if state == "released":
                self.active_calls.pop(call_id, None)
                if self.selected_call_id == call_id:
                    self.selected_call_id = next(iter(self.active_calls.keys()), None)
                self._sync_selected_remaining_limit()
                if not self.active_calls:
                    self._write_live_rtcp(-1, -1)

        self.emit("calls_changed")

    def _handle_call_encryption(
        self,
        call_id: int,
        mode: str,
        encrypted: bool,
        sas_token: str,
        sas_verified: bool,
        cipher_algo: str,
        key_agreement: str,
    ) -> None:
        call = self.active_calls.get(call_id)
        if not call:
            return
        call.encryption_mode = mode
        call.encrypted = encrypted
        call.sas_token = sas_token
        call.sas_verified = sas_verified
        if cipher_algo:
            call.cipher_algo = cipher_algo
        if key_agreement:
            call.key_agreement = key_agreement
        self.emit("call_encryption_changed", call)
        self.emit("calls_changed")

    def _refresh_call_codecs(self, call: ActiveCall) -> None:
        get_fn = getattr(self.engine, "get_call_codecs", None)
        if not get_fn:
            return
        info = get_fn(call.call_id) or {}
        mime = (info.get("audio_codec") or "").strip()
        clk = int(info.get("audio_clock") or 0)
        fmtp = (info.get("audio_fmtp") or "").strip()
        if mime:
            khz = f" {clk // 1000} кГц" if clk >= 1000 else (f" {clk} Гц" if clk > 0 else "")
            dred_tag = " (DRED)" if mime.lower() == "opus" and self.has_opus_dred() and self.get_opus_settings()["dred"] else ""
            call.audio_codec = f"{mime.upper()}{khz}{dred_tag}"
        if fmtp:
            call.audio_fmtp = fmtp
        vmime = (info.get("video_codec") or "").strip()
        if vmime:
            call.video_codec = vmime.upper()

    def _handle_call_stats(
        self,
        call_id: int,
        duration_sec: int,
        rtt_ms: float,
        loss_rate: float,
        jitter_ms: float,
        down_kbps: float,
        up_kbps: float,
        cipher_algo: str,
        key_agreement: str,
    ) -> None:
        call = self.active_calls.get(call_id)
        if not call:
            return
        self._refresh_call_codecs(call)
        call.duration_sec = duration_sec
        call.rtt_ms = rtt_ms
        call.loss_rate = max(0.0, float(loss_rate))
        call.jitter_ms = jitter_ms
        call.down_kbps = down_kbps
        call.up_kbps = up_kbps
        if cipher_algo:
            call.cipher_algo = cipher_algo
        if key_agreement:
            call.key_agreement = key_agreement
        # Thread-safe live RTCP-based dynamic adjustment via atomic file (no setenv race)
        opus_s = self.get_opus_settings()
        tx_fn = getattr(self.engine, "get_call_sender_loss_rate", None)
        tx_loss = float(tx_fn(call_id)) if tx_fn else -1.0
        new_lv = -1
        new_ld = -1
        if opus_s["auto_loss"] and tx_loss >= 0.0:
            new_lv = max(0, min(100, int(tx_loss) + (3 if tx_loss > 0.5 else 0)))
        if opus_s["dred"] and opus_s["dynamic_dred"] and tx_loss >= 0.0:
            if tx_loss < 1.0:
                new_ld = 10
            elif tx_loss < 5.0:
                new_ld = 20
            elif tx_loss < 15.0:
                new_ld = 40
            elif tx_loss < 30.0:
                new_ld = 60
            else:
                new_ld = 100
        if tx_loss >= 0.0 or (not opus_s["auto_loss"] and not (opus_s["dred"] and opus_s["dynamic_dred"])):
            self._write_live_rtcp(new_lv, new_ld)
        self.emit("call_stats_updated", call)

    def _handle_message_received(
        self,
        account_id: int,
        from_uri: str,
        from_display: str,
        to_uri: str,
        text: str,
        timestamp: int,
    ) -> None:
        norm_from = normalize_sip_uri(from_uri)
        name = self.storage.resolve_name(norm_from, from_display)
        msg = ChatMessage(
            account_id=account_id,
            peer_uri=norm_from,
            peer_name=name,
            direction="in",
            body=text,
            timestamp=timestamp or int(time.time()),
            status="received",
            is_read=False,
        )
        saved = self.storage.add_message(msg)
        self.emit("message_received", saved)
        self.emit("messages_changed", norm_from, account_id)

    def _handle_message_state(self, msg_id: int, state: str) -> None:
        self.storage.update_message_status_by_engine_id(msg_id, state)
        self.emit("messages_changed", "", 0)

    def _handle_dtmf_received(self, call_id: int, dtmf: str) -> None:
        self.emit("dtmf_received", call_id, dtmf)
