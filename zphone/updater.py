from __future__ import annotations

import json
import urllib.request
from typing import Tuple

RELEASES_API = "https://api.github.com/repos/liberioroberto0-stack/zphone/releases/latest"
RELEASES_PAGE = "https://github.com/liberioroberto0-stack/zphone/releases"


def _parse_ver(v: str) -> Tuple[int, ...]:
    parts = []
    for tok in (v or "").lstrip("vV").split("."):
        try:
            parts.append(int(tok.split("-")[0]))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def check_latest_release(current_version: str) -> Tuple[str, str]:
    """Return (status_message, download_url_if_newer)."""
    try:
        req = urllib.request.Request(
            RELEASES_API,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"ZPhone/{current_version}",
            },
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        tag = (data.get("tag_name") or "").strip()
        html_url = data.get("html_url") or RELEASES_PAGE
        if not tag:
            return ("Релизы не найдены", "")
        if _parse_ver(tag) > _parse_ver(current_version):
            return (f"Доступна новая версия: {tag} (у вас v{current_version})", html_url)
        return (f"Установлена актуальная версия (v{current_version})", "")
    except Exception as exc:
        return (f"Ошибка проверки обновлений: {exc}", "")
