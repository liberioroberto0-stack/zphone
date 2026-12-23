from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from .i18n import tr

RELEASES_API = "https://api.github.com/repos/liberioroberto0-stack/zphone/releases/latest"
RELEASES_PAGE = "https://github.com/liberioroberto0-stack/zphone/releases"


@dataclass
class ReleaseInfo:
    is_newer: bool
    tag: str
    message: str
    html_url: str = ""
    asset_url: str = ""
    asset_name: str = ""
    asset_size: int = 0


def _parse_ver(v: str) -> Tuple[int, ...]:
    parts = []
    for tok in (v or "").lstrip("vV").split("."):
        try:
            parts.append(int(tok.split("-")[0]))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def _is_windows_portable() -> bool:
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    # Inno Setup creates unins000.exe in the installation directory
    return not os.path.exists(os.path.join(exe_dir, "unins000.exe"))


def _select_platform_asset(assets: List[dict]) -> Tuple[str, str, int]:
    """Select the best downloadable asset (url, name, size) for the current OS."""
    if sys.platform.startswith("linux"):
        for a in assets:
            name = (a.get("name") or "").lower()
            if name.endswith("amd64.deb"):
                return (a.get("browser_download_url") or "", a.get("name") or "", int(a.get("size") or 0))
        for a in assets:
            name = (a.get("name") or "").lower()
            if name.endswith(".deb"):
                return (a.get("browser_download_url") or "", a.get("name") or "", int(a.get("size") or 0))
    elif sys.platform == "win32":
        want_portable = _is_windows_portable()
        preferred = "portable.zip" if want_portable else "setup.exe"
        fallback = "setup.exe" if want_portable else "portable.zip"
        for suffix in (preferred, fallback):
            for a in assets:
                name = (a.get("name") or "").lower()
                if name.endswith(suffix):
                    return (a.get("browser_download_url") or "", a.get("name") or "", int(a.get("size") or 0))
    return ("", "", 0)


def fetch_latest_release(current_version: str) -> ReleaseInfo:
    """Query GitHub Releases API and return structured ReleaseInfo."""
    try:
        req = urllib.request.Request(
            RELEASES_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"ZPhone/{current_version}",
            },
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        tag = (data.get("tag_name") or "").strip()
        html_url = data.get("html_url") or RELEASES_PAGE
        if not tag:
            return ReleaseInfo(False, "", tr("Релизы не найдены"), html_url)
        if _parse_ver(tag) > _parse_ver(current_version):
            asset_url, asset_name, asset_size = _select_platform_asset(data.get("assets") or [])
            return ReleaseInfo(
                is_newer=True,
                tag=tag,
                message=tr(f"Доступна новая версия: {tag} (у вас v{current_version})"),
                html_url=html_url,
                asset_url=asset_url,
                asset_name=asset_name,
                asset_size=asset_size,
            )
        return ReleaseInfo(
            is_newer=False,
            tag=tag,
            message=tr(f"Установлена актуальная версия (v{current_version})"),
            html_url="",
        )
    except Exception as exc:
        return ReleaseInfo(False, "", tr(f"Ошибка проверки обновлений: {exc}"))


def check_latest_release(current_version: str) -> Tuple[str, str]:
    """Legacy wrapper returning (status_message, download_url_if_newer)."""
    info = fetch_latest_release(current_version)
    return (info.message, info.html_url if info.is_newer else "")


def download_release_asset(
    info: ReleaseInfo,
    on_progress: Optional[Callable[[int, int], None]] = None,
) -> str:
    """Download the release asset to a private/safe temp directory and return its path."""
    if not info.asset_url or not info.asset_name:
        raise RuntimeError(tr("В релизе не найден установочный файл для вашей ОС"))

    safe_name = os.path.basename(info.asset_name)
    out_dir = tempfile.mkdtemp(prefix="zphone-update-")
    if not sys.platform == "win32":
        try:
            os.chmod(out_dir, 0o755)
        except OSError:
            pass
    final_path = os.path.join(out_dir, safe_name)
    part_path = final_path + ".part"

    req = urllib.request.Request(
        info.asset_url,
        headers={"User-Agent": "ZPhone-Updater"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        total = int(resp.headers.get("Content-Length") or info.asset_size or 0)
        downloaded = 0
        last_report = 0.0
        with open(part_path, "wb") as fp:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                fp.write(chunk)
                downloaded += len(chunk)
                if on_progress is not None:
                    now = time.monotonic()
                    if now - last_report >= 0.12 or (total > 0 and downloaded >= total):
                        last_report = now
                        on_progress(downloaded, total)

    if downloaded <= 0 or (total > 0 and downloaded < total):
        try:
            os.remove(part_path)
        except OSError:
            pass
        raise RuntimeError(tr("Загрузка прервалась неполностью"))

    os.replace(part_path, final_path)
    if sys.platform != "win32":
        try:
            os.chmod(final_path, 0o644)
        except OSError:
            pass
    return final_path


def apply_downloaded_update(file_path: str) -> Tuple[bool, str, bool]:
    """
    Install a downloaded update package for the current OS.
    Returns (success, status_message, should_exit_app).
    """
    if not os.path.isfile(file_path):
        return (False, tr("Скачанный файл обновления не найден"), False)

    if sys.platform.startswith("linux"):
        return _apply_linux_deb(file_path)
    if sys.platform == "win32":
        if file_path.lower().endswith(".exe"):
            return _apply_windows_installer(file_path)
        if file_path.lower().endswith(".zip"):
            return _apply_windows_portable_zip(file_path)
    return (False, tr(f"Автоустановка не поддерживается для файла: {os.path.basename(file_path)}"), False)


def _apply_linux_deb(deb_path: str) -> Tuple[bool, str, bool]:
    pkexec = shutil.which("pkexec")
    apt_get = shutil.which("apt-get")
    env_bin = shutil.which("env") or "/usr/bin/env"
    if not pkexec or not apt_get:
        return (
            False,
            tr(f"Не найден pkexec/apt-get. Установите вручную: sudo apt install {deb_path}"),
            False,
        )
    try:
        res = subprocess.run(
            [pkexec, env_bin, "DEBIAN_FRONTEND=noninteractive", apt_get, "install", "-y", "--allow-downgrades", deb_path],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if res.returncode != 0:
            err = (res.stderr or res.stdout or "").strip().splitlines()
            tail = err[-1] if err else f"code {res.returncode}"
            if res.returncode in (126, 127):
                return (False, tr("Установка отменена пользователем"), False)
            return (False, tr(f"Ошибка установки пакета: {tail}"), False)

        parent_dir = os.path.dirname(deb_path)
        try:
            os.remove(deb_path)
            if os.path.basename(parent_dir).startswith("zphone-update-"):
                os.rmdir(parent_dir)
        except OSError:
            pass

        # Wait for the old single-instance GTK/D-Bus process to exit before launching the new zphone
        zphone_bin = shutil.which("zphone") or "/usr/bin/zphone"
        if os.path.exists(zphone_bin):
            old_pid = os.getpid()
            subprocess.Popen(
                [
                    "/bin/sh",
                    "-c",
                    f'i=0; while kill -0 {old_pid} 2>/dev/null && [ $i -lt 150 ]; do sleep 0.1; i=$((i+1)); done; exec "{zphone_bin}"',
                ],
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        return (True, tr("Обновление установлено! Перезапуск ZPhone..."), True)
    except Exception as exc:
        return (False, tr(f"Ошибка запуска установки: {exc}"), False)


def _apply_windows_installer(exe_path: str) -> Tuple[bool, str, bool]:
    try:
        flags = 0
        for attr in ("CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
            flags |= getattr(subprocess, attr, 0)
        subprocess.Popen(
            [exe_path, "/SILENT", "/CLOSEAPPLICATIONS", "/NORESTARTAPPLICATIONS", "/NORESTART", "/LAUNCH"],
            creationflags=flags,
            close_fds=True,
        )
        return (True, tr("Запуск установщика обновления..."), True)
    except Exception as exc:
        return (False, tr(f"Ошибка запуска установщика: {exc}"), False)


def _cmd_escape(path: str) -> str:
    return path.replace("%", "%%")


def _apply_windows_portable_zip(zip_path: str) -> Tuple[bool, str, bool]:
    if not getattr(sys, "frozen", False):
        return (False, tr(f"Архив скачан: {zip_path}"), False)
    try:
        app_dir = os.path.dirname(os.path.abspath(sys.executable))
        extract_dir = tempfile.mkdtemp(prefix="zphone-portable-")
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)

        src_dir = extract_dir
        for root, _dirs, files in os.walk(extract_dir):
            if any(f.lower() == "zphone.exe" for f in files):
                src_dir = root
                break

        pid = os.getpid()
        bat_fd, bat_path = tempfile.mkstemp(prefix="zphone_apply_update_", suffix=".cmd")
        os.close(bat_fd)
        s_src = _cmd_escape(src_dir)
        s_app = _cmd_escape(app_dir)
        s_exe = _cmd_escape(os.path.join(app_dir, "ZPhone.exe"))
        s_ext = _cmd_escape(extract_dir)
        s_zip = _cmd_escape(zip_path)
        s_zip_dir = _cmd_escape(os.path.dirname(zip_path))

        script = (
            "@echo off\r\n"
            "chcp 65001 >nul\r\n"
            "setlocal\r\n"
            "set COUNT=0\r\n"
            ":wait_loop\r\n"
            f'tasklist /FI "PID eq {pid}" 2>nul | find "{pid}" >nul\r\n'
            "if errorlevel 1 goto do_copy\r\n"
            "set /a COUNT+=1\r\n"
            "if %COUNT% GEQ 30 goto do_copy\r\n"
            "ping -n 2 127.0.0.1 >nul\r\n"
            "goto wait_loop\r\n"
            ":do_copy\r\n"
            f'robocopy "{s_src}" "{s_app}" /E /R:10 /W:1 >nul\r\n'
            f'start "" /D "{s_app}" "{s_exe}"\r\n'
            f'rmdir /S /Q "{s_ext}" >nul 2>&1\r\n'
            f'del /Q "{s_zip}" >nul 2>&1\r\n'
            f'rmdir "{s_zip_dir}" >nul 2>&1\r\n'
            'del /Q "%~f0" >nul 2>&1\r\n'
        )
        with open(bat_path, "w", encoding="utf-8", newline="") as fp:
            fp.write(script)

        flags = 0
        for attr in ("CREATE_NEW_PROCESS_GROUP", "CREATE_NO_WINDOW"):
            flags |= getattr(subprocess, attr, 0)
        subprocess.Popen(
            ["cmd.exe", "/C", bat_path],
            creationflags=flags,
            close_fds=True,
        )
        return (True, tr("Применение портативного обновления..."), True)
    except Exception as exc:
        return (False, tr(f"Ошибка распаковки обновления: {exc}"), False)
