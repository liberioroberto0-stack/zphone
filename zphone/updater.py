from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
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
    asset_sha256: str = ""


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


def _select_platform_asset(assets: List[dict]) -> Tuple[str, str, int, str]:
    if sys.platform.startswith("linux") and platform.machine().lower() in {"x86_64", "amd64"}:
        suffix = "_amd64.deb"
    elif sys.platform == "win32" and getattr(sys, "frozen", False):
        suffix = "-win64-portable.zip" if _is_windows_portable() else "-win64-setup.exe"
    else:
        return "", "", 0, ""

    for asset in assets:
        name = asset.get("name") or ""
        url = asset.get("browser_download_url") or ""
        size = int(asset.get("size") or 0)
        digest = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", asset.get("digest") or "")
        if (name.lower().endswith(suffix) and re.fullmatch(r"[a-zA-Z0-9_.-]+", name)
                and url.startswith(RELEASES_PAGE + "/download/") and size > 0 and digest):
            return url, name, size, digest.group(1).lower()
    return "", "", 0, ""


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
            asset_url, asset_name, asset_size, asset_sha256 = _select_platform_asset(data.get("assets") or [])
            return ReleaseInfo(
                is_newer=True,
                tag=tag,
                message=tr(f"Доступна новая версия: {tag} (у вас v{current_version})"),
                html_url=html_url,
                asset_url=asset_url,
                asset_name=asset_name,
                asset_size=asset_size,
                asset_sha256=asset_sha256,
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
    if (not info.asset_url.startswith(RELEASES_PAGE + "/download/")
            or not re.fullmatch(r"[a-zA-Z0-9_.-]+", info.asset_name)
            or not re.fullmatch(r"[a-f0-9]{64}", info.asset_sha256)
            or info.asset_name in {".", ".."} or info.asset_size <= 0):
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
    try:
        total = info.asset_size
        downloaded = 0
        last_report = 0.0
        digest = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=60) as resp, open(part_path, "wb") as fp:
            while chunk := resp.read(65536):
                downloaded += len(chunk)
                if downloaded > total:
                    raise RuntimeError(tr("Размер обновления не совпадает с данными релиза"))
                digest.update(chunk)
                fp.write(chunk)
                if on_progress is not None:
                    now = time.monotonic()
                    if now - last_report >= 0.12 or downloaded == total:
                        last_report = now
                        on_progress(downloaded, total)

        if downloaded != total:
            raise RuntimeError(tr("Загрузка прервалась неполностью"))
        if digest.hexdigest() != info.asset_sha256:
            raise RuntimeError(tr("Контрольная сумма обновления не совпадает с данными релиза"))
        os.replace(part_path, final_path)
    except Exception:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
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
            [pkexec, env_bin, "DEBIAN_FRONTEND=noninteractive", apt_get, "install", "-y", deb_path],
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
                    'i=0; while kill -0 "$1" 2>/dev/null; do '
                    'if [ "$i" -ge 150 ]; then exit 1; fi; sleep 0.1; i=$((i+1)); done; exec "$2"',
                    "zphone-restart", str(old_pid), zphone_bin,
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


def _apply_windows_portable_zip(zip_path: str) -> Tuple[bool, str, bool]:
    if not getattr(sys, "frozen", False):
        return (False, tr(f"Архив скачан: {zip_path}"), False)
    stage = None
    try:
        app_dir = Path(sys.executable).resolve().parent
        stage = Path(tempfile.mkdtemp(prefix=".zphone-update-", dir=app_dir))
        extracted = stage / "extracted"
        with zipfile.ZipFile(zip_path) as archive:
            for member in archive.infolist():
                parts = member.filename.replace("\\", "/").rstrip("/").split("/")
                if (parts[0].lower() != "zphone" or any(
                    part in {"", ".", ".."} or part.endswith((".", " "))
                    or any(char in part for char in ':*?"<>|') for part in parts
                )):
                    raise ValueError(tr("В архиве обновления неверная структура"))
            archive.extractall(extracted)
        if not (extracted / "ZPhone" / "ZPhone.exe").is_file():
            raise ValueError(tr("В архиве обновления отсутствует ZPhone.exe"))

        # Run the helper outside the installation directory so all existing files can be replaced.
        helper = stage / "apply.ps1"
        shutil.copyfile(Path(__file__).with_name("portable_update.ps1"), helper)
        powershell = Path(os.environ["SystemRoot"]) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        subprocess.Popen(
            [
                str(powershell), "-NoProfile", "-ExecutionPolicy", "RemoteSigned", "-File", str(helper),
                "-Stage", str(stage), "-AppExe", str(Path(sys.executable).resolve()),
                "-AppPid", str(os.getpid()), "-Archive", zip_path,
            ],
            cwd=tempfile.gettempdir(),
            creationflags=subprocess.CREATE_NO_WINDOW,
            close_fds=True,
        )
        return (True, tr("Применение портативного обновления..."), True)
    except Exception as exc:
        if stage is not None:
            shutil.rmtree(stage, ignore_errors=True)
        return (False, tr(f"Ошибка подготовки портативного обновления: {exc}"), False)
