"""Chrome Profile discovery and Shopee Affiliate Payout launcher."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

SHOPEE_PAYOUT_URL = "https://affiliate.shopee.co.th/payment/payout_record"


def find_chrome() -> str:
    """Locate Google Chrome executable on the Windows machine."""
    candidates = []
    for var in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        val = os.environ.get(var)
        if val:
            p = Path(val) / "Google" / "Chrome" / "Application" / "chrome.exe"
            candidates.append(p)
    for p in candidates:
        if p.is_file():
            return str(p)
    return "chrome.exe"


def list_chrome_profiles(custom_cookies_dir: str | Path | None = None) -> list[dict[str, Any]]:
    """Enumerate Chrome profiles combining Local State and Cookies auto logs."""
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    chrome_state = Path(local_app_data) / "Google" / "Chrome" / "User Data" / "Local State"

    profiles: dict[str, dict[str, Any]] = {}

    # 1. Read Chrome's native Local State
    if chrome_state.is_file():
        try:
            state = json.loads(chrome_state.read_text(encoding="utf-8"))
            info = state.get("profile", {}).get("info_cache", {})
            for directory, item in info.items():
                if not isinstance(directory, str) or not isinstance(item, dict):
                    continue
                profiles[directory] = {
                    "directory": directory,
                    "name": str(item.get("name") or item.get("gaia_name") or ""),
                    "email": str(item.get("user_name") or ""),
                    "shopee_user": "",
                    "is_online": None,
                }
        except Exception:
            pass

    # 2. Read Cookies auto's profile logs
    cookie_logs: list[Path] = []
    if custom_cookies_dir:
        c_path = Path(custom_cookies_dir)
        cookie_logs.append(c_path / "data" / "shopee_profile_log.json")
        cookie_logs.append(c_path / "shopee_profile_log.json")

    cookie_logs.extend([
        Path.home() / "Documents" / "Test" / "Cookies auto" / "data" / "shopee_profile_log.json",
        Path(local_app_data) / "ChromeProfileManager" / "shopee_profile_log.json"
    ])

    for p in cookie_logs:
        if p.is_file():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                for d, prof in data.get("profiles", {}).items():
                    if not isinstance(d, str) or not isinstance(prof, dict):
                        continue
                    if d not in profiles:
                        profiles[d] = {
                            "directory": d,
                            "name": "",
                            "email": "",
                            "shopee_user": "",
                            "is_online": None,
                        }
                    uname = str(prof.get("userName") or "").strip()
                    if uname and not profiles[d]["shopee_user"]:
                        profiles[d]["shopee_user"] = uname
                    if prof.get("isOnline") is not None and profiles[d]["is_online"] is None:
                        profiles[d]["is_online"] = bool(prof.get("isOnline"))
                for d, uname in data.get("profileNames", {}).items():
                    if isinstance(d, str) and d in profiles and not profiles[d]["shopee_user"]:
                        profiles[d]["shopee_user"] = str(uname or "").strip()
            except Exception:
                pass

    def sort_key(d: str) -> tuple[int, int | str]:
        if d == "Default":
            return (0, 0)
        if d.startswith("Profile "):
            suffix = d.removeprefix("Profile ")
            if suffix.isdigit():
                return (1, int(suffix))
        return (2, d.lower())

    results: list[dict[str, Any]] = []
    for d in sorted(profiles.keys(), key=sort_key):
        item = profiles[d]
        num = d.removeprefix("Profile ") if d.startswith("Profile ") else d
        item["number"] = num
        item["command"] = f'start chrome.exe --profile-directory="{d}" {SHOPEE_PAYOUT_URL}'
        results.append(item)

    return results


def open_chrome_payout(profile_directory: str, url: str | None = None) -> dict[str, Any]:
    """Launch Chrome with specified profile directory pointing to Shopee Payout Record."""
    target_url = url.strip() if url and url.strip() else SHOPEE_PAYOUT_URL
    chrome_path = find_chrome()
    command = [chrome_path, f"--profile-directory={profile_directory}", target_url]
    
    # Safe launch without showing black console window
    subprocess.Popen(command, close_fds=True)
    cmd_str = f'start chrome.exe --profile-directory="{profile_directory}" {target_url}'
    return {"ok": True, "command": cmd_str, "profile": profile_directory, "url": target_url}
