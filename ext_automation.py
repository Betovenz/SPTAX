"""Drive chrome://extensions with Windows UI Automation to Load unpacked."""

from __future__ import annotations

import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

import pythoncom
import win32api
import win32con
import win32gui
import win32process
from pywinauto import Desktop, keyboard
from pywinauto.findwindows import ElementNotFoundError

from ext_core import (
    ChromeProfile,
    Extension,
    InstallerError,
    installation_state,
    is_installed,
    legacy_extension_ids,
)

EXTENSIONS_URL = "chrome://extensions/"
WINDOW_TIMEOUT = 15.0
PAGE_TIMEOUT = 15.0
DIALOG_TIMEOUT = 8.0
VERIFY_TIMEOUT = 20.0

_SCALE = 1.0


def set_speed(multiplier: int) -> None:
    global _SCALE
    try:
        factor = int(multiplier)
    except (TypeError, ValueError):
        factor = 1
    _SCALE = 1.0 / max(1, min(5, factor))


def _d(seconds: float) -> float:
    return max(0.03, seconds * _SCALE)


Log = Callable[[str], None]


def init_com_for_thread() -> None:
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    except pythoncom.com_error:
        pass


def _is_chrome_process(hwnd: int) -> bool:
    try:
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if not pid:
            return False
        handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        try:
            exe = win32process.GetModuleFileNameEx(handle, 0)
            return Path(exe).name.casefold() == "chrome.exe"
        finally:
            win32api.CloseHandle(handle)
    except Exception:
        return True


def _chrome_windows() -> set[int]:
    handles: set[int] = set()

    def callback(hwnd: int, _: object) -> bool:
        if (
            win32gui.IsWindowVisible(hwnd)
            and win32gui.GetClassName(hwnd).startswith("Chrome_WidgetWin")
            and win32gui.GetWindowText(hwnd)
            and _is_chrome_process(hwnd)
        ):
            handles.add(hwnd)
        return True

    win32gui.EnumWindows(callback, None)
    return handles


def _owned_dialog(owner: int) -> int | None:
    found: list[int] = []

    def callback(hwnd: int, _: object) -> bool:
        if (
            win32gui.IsWindowVisible(hwnd)
            and win32gui.GetClassName(hwnd) == "#32770"
            and win32gui.GetWindow(hwnd, win32con.GW_OWNER) == owner
        ):
            found.append(hwnd)
        return True

    win32gui.EnumWindows(callback, None)
    return found[0] if found else None


def _wait(condition: Callable[[], object], timeout: float, step: float | None = None) -> object:
    poll = _d(0.25) if step is None else step
    deadline = time.monotonic() + timeout
    while True:
        value = condition()
        if value or time.monotonic() >= deadline:
            return value
        time.sleep(poll)


def close_window(hwnd: int) -> None:
    if win32gui.IsWindow(hwnd):
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


class ExtensionsPage:
    """One Chrome window showing chrome://extensions for a profile."""

    def __init__(self, hwnd: int) -> None:
        self.hwnd = hwnd
        self.window = Desktop(backend="uia").window(handle=hwnd)

    @classmethod
    def open(
        cls, chrome: Path, user_data_dir: Path, profile: ChromeProfile, is_default_dir: bool = True
    ) -> "ExtensionsPage":
        before = _chrome_windows()
        command = [str(chrome)]
        if not is_default_dir:
            command += [f"--user-data-dir={user_data_dir}", "--no-first-run"]
        command += [f"--profile-directory={profile.directory}", "--new-window"]
        subprocess.Popen(command, close_fds=True)

        hwnd = _wait(lambda: next(iter(_chrome_windows() - before), None), WINDOW_TIMEOUT)
        if not hwnd:
            raise InstallerError("ไม่พบหน้าต่าง Chrome ใหม่")
        page = cls(int(hwnd))
        page._navigate()
        return page

    def _navigate(self) -> None:
        time.sleep(_d(0.8))
        for _ in range(2):
            self.window.set_focus()
            time.sleep(_d(0.2))
            win32api.keybd_event(win32con.VK_CONTROL, 0, 0, 0)
            win32api.keybd_event(ord("L"), 0, 0, 0)
            win32api.keybd_event(ord("L"), 0, win32con.KEYEVENTF_KEYUP, 0)
            win32api.keybd_event(win32con.VK_CONTROL, 0, win32con.KEYEVENTF_KEYUP, 0)
            time.sleep(_d(0.2))
            keyboard.send_keys(EXTENSIONS_URL + "{DELETE}{ENTER}", pause=0.02)
            time.sleep(_d(0.2))
            if _wait(lambda: self._find("devMode"), PAGE_TIMEOUT / 2):
                return
        raise InstallerError("เปิดหน้า chrome://extensions ไม่สำเร็จ")

    def _find(self, auto_id: str):
        try:
            return self.window.child_window(auto_id=auto_id).wrapper_object()
        except (ElementNotFoundError, RuntimeError):
            return None

    def card_names(self) -> list[str]:
        try:
            return [
                text.window_text()
                for text in self.window.descendants(control_type="Text")
                if text.element_info.automation_id == "name"
            ]
        except Exception:
            return []

    def _error_dialog(self):
        dialog = self._find("dialog")
        if dialog is None or dialog.element_info.control_type != "Window":
            return None
        return dialog

    def load_error_text(self) -> str | None:
        dialog = self._error_dialog()
        if dialog is None:
            return None
        try:
            texts = [t.window_text().strip() for t in dialog.descendants(control_type="Text")]
            texts = [t for t in texts if t]
            messages = texts[4:] if len(texts) > 4 else texts[1:]
            return "โหลดไม่สำเร็จ: " + " ".join(messages)
        except Exception:
            return "Chrome แจ้งว่าโหลด Extension ไม่สำเร็จ"

    def dismiss_load_error(self) -> None:
        dialog = self._error_dialog()
        if dialog is None:
            return
        try:
            dialog.descendants(control_type="Button")[0].invoke()
        except Exception:
            pass
        _wait(lambda: self._error_dialog() is None, 3)

    def ensure_developer_mode(self, log: Log) -> None:
        toggle = self._find("devMode")
        if toggle is None:
            raise InstallerError("ไม่พบสวิตช์ Developer mode")
        if toggle.get_toggle_state() == 1:
            return
        log("  เปิด Developer mode")
        toggle.toggle()
        if not _wait(lambda: toggle.get_toggle_state() == 1, 5):
            raise InstallerError("เปิด Developer mode ไม่สำเร็จ")

    def load_unpacked(self, folder: Path) -> None:
        button = _wait(lambda: self._find("loadUnpacked"), PAGE_TIMEOUT)
        if button is None:
            raise InstallerError("ไม่พบปุ่ม Load unpacked")

        button.invoke()
        dialog = _wait(lambda: _owned_dialog(self.hwnd), DIALOG_TIMEOUT)
        if not dialog:
            self.window.set_focus()
            button.click_input()
            dialog = _wait(lambda: _owned_dialog(self.hwnd), DIALOG_TIMEOUT)
        if not dialog:
            raise InstallerError("หน้าต่างเลือกโฟลเดอร์ไม่เปิดขึ้นมา")
        self._pick_folder(int(dialog), folder)

    def reload_unpacked(self, extension_id: str, extension_name: str) -> None:
        current = self._extension_card(extension_id)
        if current is None:
            raise InstallerError(f"ไม่พบ Extension: {extension_name} ({extension_id})")
        reload_button = None
        for _ in range(7):
            try:
                buttons = current.descendants(control_type="Button")
            except Exception:
                buttons = []
            reload_button = next(
                (b for b in buttons if b.element_info.automation_id == "dev-reload-button"),
                None,
            )
            if reload_button is not None:
                break
            try:
                current = current.parent()
            except Exception:
                break

        if reload_button is None:
            raise InstallerError(
                f"ไม่พบปุ่ม Reload ของ {extension_name} • ตรวจว่าเปิด Developer mode แล้ว"
            )
        reload_button.invoke()
        time.sleep(_d(0.5))
        error = self.load_error_text()
        if error:
            self.dismiss_load_error()
            raise InstallerError(error)

    def _extension_card(self, extension_id: str):
        needle = extension_id.casefold()
        try:
            id_text = next(
                (
                    text
                    for text in self.window.descendants(control_type="Text")
                    if needle in text.window_text().casefold()
                ),
                None,
            )
        except Exception as exc:
            raise InstallerError(f"อ่าน ID Extension ไม่สำเร็จ: {exc}") from exc
        if id_text is None:
            return None

        current = id_text
        for _ in range(8):
            try:
                buttons = current.descendants(control_type="Button")
            except Exception:
                buttons = []
            if any(
                b.element_info.automation_id in {"removeButton", "dev-reload-button"}
                for b in buttons
            ):
                return current
            try:
                current = current.parent()
            except Exception:
                break
        return None

    def remove_extension(self, extension_id: str) -> None:
        card = self._extension_card(extension_id)
        if card is None:
            raise InstallerError(f"ไม่พบการ์ด Extension ID {extension_id}")
        try:
            remove_button = next(
                b
                for b in card.descendants(control_type="Button")
                if b.element_info.automation_id == "removeButton"
            )
            remove_button.invoke()
        except Exception as exc:
            raise InstallerError(f"กดปุ่ม Remove ของ {extension_id} ไม่สำเร็จ: {exc}") from exc

        dialog = _wait(lambda: self._find("dialog"), DIALOG_TIMEOUT)
        if dialog is None:
            raise InstallerError(f"หน้าต่างยืนยันการลบ {extension_id} ไม่ปรากฏ")
        try:
            buttons = dialog.descendants(control_type="Button")
            confirm = next(
                (
                    b
                    for b in buttons
                    if b.element_info.automation_id == "confirm"
                    or b.window_text().strip().casefold() in {"remove", "ลบ"}
                ),
                None,
            )
            if confirm is None:
                confirm = next(
                    (
                        b
                        for b in reversed(buttons)
                        if b.element_info.automation_id not in {"cancel", "close"}
                        and b.window_text().strip().casefold() not in {"cancel", "ยกเลิก"}
                    ),
                    None,
                )
            if confirm is None:
                raise InstallerError("ไม่พบปุ่มยืนยัน Remove")
            confirm.invoke()
        except InstallerError:
            raise
        except Exception as exc:
            raise InstallerError(f"ยืนยันการลบ {extension_id} ไม่สำเร็จ: {exc}") from exc

        if not _wait(lambda: self._extension_card(extension_id) is None, VERIFY_TIMEOUT):
            raise InstallerError(f"Chrome ยังแสดง Extension ID {extension_id} หลังสั่งลบ")

    def extension_version(self, extension_id: str) -> str | None:
        card = self._extension_card(extension_id)
        if card is None:
            return None
        try:
            version = next(
                (
                    text.window_text().strip()
                    for text in card.descendants(control_type="Text")
                    if text.element_info.automation_id == "version"
                ),
                "",
            )
        except Exception:
            return None
        return version or None

    def _pick_folder(self, dialog_hwnd: int, folder: Path) -> None:
        dialog = Desktop(backend="uia").window(handle=dialog_hwnd)
        try:
            edit = dialog.child_window(auto_id="1152", control_type="Edit")
            edit.wait("exists ready", timeout=5)
            edit.set_edit_text(str(folder))
            ok = dialog.child_window(auto_id="1", control_type="Button")
            for _ in range(3):
                ok.invoke()
                if _wait(
                    lambda: not win32gui.IsWindow(dialog_hwnd)
                    or not win32gui.IsWindowVisible(dialog_hwnd),
                    3,
                ):
                    return
        except Exception as exc:
            self._cancel_dialog(dialog_hwnd)
            raise InstallerError(f"กรอกโฟลเดอร์ในหน้าต่างเลือกโฟลเดอร์ไม่สำเร็จ: {exc}") from exc
        self._cancel_dialog(dialog_hwnd)
        raise InstallerError("หน้าต่างเลือกโฟลเดอร์ไม่ยอมปิด (path อาจไม่ถูกต้อง)")

    @staticmethod
    def _cancel_dialog(dialog_hwnd: int) -> None:
        if win32gui.IsWindow(dialog_hwnd):
            win32gui.PostMessage(dialog_hwnd, win32con.WM_COMMAND, win32con.IDCANCEL, 0)


def install_into_profile(
    *,
    chrome: Path,
    user_data_dir: Path,
    profile: ChromeProfile,
    extension: Extension,
    close_on_success: bool = True,
    log: Log = print,
    stop: threading.Event | None = None,
    is_default_dir: bool = True,
) -> str:
    """Install one extension into one profile. Returns 'ok' or raises InstallerError."""
    stop_ev = stop or threading.Event()
    page = ExtensionsPage.open(chrome, user_data_dir, profile, is_default_dir)
    page.ensure_developer_mode(log)

    if stop_ev.is_set():
        return "stopped"

    log(f"  ตรวจสอบ Extension: {extension.name}")
    before_state = installation_state(user_data_dir, profile.directory, extension)
    if before_state not in {"managed", "duplicate"}:
        cards_before = page.card_names().count(extension.name)
        page.load_unpacked(extension.path)

        def settled() -> str | None:
            if page.card_names().count(extension.name) > cards_before or is_installed(
                user_data_dir, profile.directory, extension
            ):
                return "ok"
            return page.load_error_text()

        outcome = _wait(settled, VERIFY_TIMEOUT, step=0.5)
        if outcome != "ok":
            if outcome:
                page.dismiss_load_error()
            raise InstallerError(
                str(outcome or "ยืนยันการติดตั้งไม่ได้ภายในเวลาที่กำหนด")
            )
        log(f"  ✔ โหลด Extension แล้ว ({extension.id})")
    else:
        log(f"  ↻ Reload Extension เวอร์ชันล่าสุด")
        page.reload_unpacked(extension.id, extension.name)

    for legacy_id in legacy_extension_ids(user_data_dir, profile.directory, extension):
        log(f"  ถอนสำเนาเก่า: {legacy_id}")
        page.remove_extension(legacy_id)

    final_state = _wait(
        lambda: installation_state(user_data_dir, profile.directory, extension) == "managed",
        VERIFY_TIMEOUT,
        step=0.5,
    )
    if not final_state:
        raise InstallerError("ติดตั้งแล้วแต่ยังพบ Extension ซ้ำหรือ path เก่า")

    if close_on_success:
        time.sleep(_d(0.5))
        close_window(page.hwnd)
    return "ok"
