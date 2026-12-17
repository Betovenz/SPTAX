"""Extension management and sequential Chrome Profile automation service."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlencode

import app as core
import chrome_service
import ext_core

ROOT = Path(__file__).resolve().parent
BUNDLED_EXTENSION_DIR = ROOT / "extension"

REPORT_LOCK = threading.Lock()
PENDING_STEPS: dict[str, dict[str, Any]] = {}
RESUME_CONTROLS: dict[str, dict[str, Any]] = {}
STOP_EVENTS: dict[str, threading.Event] = {}


def _get_stop_event(token: str) -> threading.Event:
    with REPORT_LOCK:
        ev = STOP_EVENTS.get(token)
        if ev is None:
            ev = threading.Event()
            STOP_EVENTS[token] = ev
        return ev


def stop_automation_task(token: str) -> dict[str, Any]:
    with REPORT_LOCK:
        ev = STOP_EVENTS.get(token)
        if ev:
            ev.set()
        ctrl = RESUME_CONTROLS.get(token)
        if ctrl:
            ctrl["action"] = "stop"
            ctrl["event"].set()
        for step in PENDING_STEPS.values():
            if step.get("task_token") == token:
                step["report"] = {"status": "stopped"}
                step["event"].set()
    return {"ok": True}


def skip_current_step(token: str) -> dict[str, Any]:
    """Immediately skip the currently active browser profile step and advance to the next."""
    with REPORT_LOCK:
        ctrl = RESUME_CONTROLS.get(token)
        if ctrl:
            ctrl["action"] = "skip"
            ctrl["event"].set()
        for step in PENDING_STEPS.values():
            if step.get("task_token") == token:
                step["report"] = {
                    "status": "skipped",
                    "reason": "ผู้ใช้กดข้ามไปบราวเซอร์ถัดไปทันที",
                }
                step["event"].set()
    return {"ok": True}


def resume_collect_task(token: str, action: str = "resume") -> dict[str, Any]:
    with REPORT_LOCK:
        ctrl = RESUME_CONTROLS.get(token)
        if not ctrl:
            return {"ok": False, "error": "ไม่พบคิวที่หยุดรออยู่"}
        ctrl["action"] = "skip" if action == "skip" else "resume"
        ctrl["event"].set()
    return {"ok": True, "action": ctrl["action"]}


def managed_extension_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    base = Path(local_app_data) / "TaxDeck" if local_app_data else ROOT / ".taxdeck"
    return base / "Extension" / "taxdeck-shopee-helper"


def _version_key(value: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", value or "")) or (0,)


def _sync_dir_contents(src: Path, dest: Path) -> None:
    """Replace contents inside dest with src without deleting dest itself."""
    dest.mkdir(parents=True, exist_ok=True)
    for child in list(dest.iterdir()):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass
    for src_file in src.rglob("*"):
        rel = src_file.relative_to(src)
        dst_file = dest / rel
        if src_file.is_dir():
            dst_file.mkdir(parents=True, exist_ok=True)
        else:
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)


def ensure_managed_extension() -> ext_core.Extension:
    """Ensure the persistent managed folder holds an up-to-date extension."""
    dest = managed_extension_dir()
    existing = ext_core.read_extension(dest) if dest.is_dir() else None
    bundled = ext_core.read_extension(BUNDLED_EXTENSION_DIR) if BUNDLED_EXTENSION_DIR.is_dir() else None

    if existing is not None:
        if bundled is None or _version_key(existing.version) >= _version_key(bundled.version):
            return existing

    if not BUNDLED_EXTENSION_DIR.is_dir() or bundled is None:
        raise ext_core.InstallerError(f"ไม่พบโฟลเดอร์ Extension ต้นฉบับ: {BUNDLED_EXTENSION_DIR}")

    _sync_dir_contents(BUNDLED_EXTENSION_DIR, dest)
    ext = ext_core.read_extension(dest)
    if ext is None:
        raise ext_core.InstallerError(f"ไม่พบ manifest.json ใน {dest}")
    return ext


def update_managed_extension_from_zip(zip_path: str) -> dict[str, Any]:
    """Extract an Extension .zip into the persistent managed folder to update it."""
    src_zip = Path(zip_path).expanduser().resolve()
    if not src_zip.is_file() or src_zip.suffix.lower() != ".zip":
        raise ext_core.InstallerError("กรุณาเลือกไฟล์ .zip ที่ถูกต้อง")

    with tempfile.TemporaryDirectory(prefix="taxdeck-ext-zip-") as tmp:
        stage = Path(tmp)
        with zipfile.ZipFile(src_zip, "r") as zf:
            zf.extractall(stage)

        ext_root = stage if (stage / "manifest.json").is_file() else None
        if ext_root is None:
            subdirs = [d for d in stage.iterdir() if d.is_dir() and d.name != "__MACOSX"]
            for d in subdirs:
                if (d / "manifest.json").is_file():
                    ext_root = d
                    break
        if ext_root is None:
            raise ext_core.InstallerError("ไม่พบ manifest.json ในไฟล์ Zip นี้")

        parsed = ext_core.read_extension(ext_root)
        if parsed is None:
            raise ext_core.InstallerError("อ่าน manifest.json ในไฟล์ Zip ไม่สำเร็จ")

        dest = managed_extension_dir()
        _sync_dir_contents(ext_root, dest)
        updated = ext_core.read_extension(dest)
        if updated is None:
            raise ext_core.InstallerError("อัปเดต Extension ลงโฟลเดอร์ถาวรไม่สำเร็จ")
        return {
            "ok": True,
            "name": updated.name,
            "version": updated.version,
            "path": str(updated.path),
            "id": updated.id,
        }


def enrich_profiles_with_extension(profiles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach extension installation status to each profile dictionary."""
    try:
        user_data_dir = ext_core.default_user_data_dir()
        ext = ensure_managed_extension()
    except Exception:
        for p in profiles:
            p["ext_state"] = "unknown"
            p["ext_installed"] = False
        return profiles

    for p in profiles:
        directory = str(p.get("directory") or "")
        if not directory:
            p["ext_state"] = "missing"
            p["ext_installed"] = False
            continue
        state = ext_core.installation_state(user_data_dir, directory, ext)
        p["ext_state"] = state
        p["ext_installed"] = state in {"managed", "duplicate"}
    return profiles


def install_extensions_worker(
    token: str,
    directories: list[str],
    task_update: Callable[..., None],
) -> None:
    """Install/update TaxDeck Helper Extension into selected Chrome profiles one by one."""
    import pythoncom
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    except pythoncom.com_error:
        pass
    import ext_automation
    ext_automation.init_com_for_thread()
    logs: list[str] = []
    results: dict[str, str] = {}

    def add_log(line: str) -> None:
        logs.append(line)
        task_update(token, logs=list(logs[-120:]))

    try:
        chrome = ext_core.find_chrome_executable()
        user_data_dir = ext_core.default_user_data_dir()
        ext = ensure_managed_extension()
        all_profiles = {p.directory: p for p in ext_core.list_profiles(user_data_dir)}

        total = len(directories)
        add_log(f"เริ่มติดตั้ง {ext.name} v{ext.version} ({total} โปรไฟล์)")
        task_update(token, total=total, done_count=0, results=results)

        for idx, directory in enumerate(directories, 1):
            profile = all_profiles.get(
                directory, ext_core.ChromeProfile(directory=directory, name=directory)
            )
            add_log(f"[{idx}/{total}] เปิดโปรไฟล์: {profile.label} ({directory})")
            task_update(token, current=profile.label, done_count=idx - 1)
            try:
                ext_automation.install_into_profile(
                    chrome=chrome,
                    user_data_dir=user_data_dir,
                    profile=profile,
                    extension=ext,
                    close_on_success=True,
                    log=add_log,
                    is_default_dir=True,
                )
                results[directory] = "ok"
                add_log(f"  ✔ สำเร็จ: {profile.label}")
            except Exception as exc:
                results[directory] = str(exc)
                add_log(f"  ✘ ผิดพลาด ({profile.label}): {exc}")
            task_update(token, done_count=idx, results=dict(results))

        ok_count = sum(1 for v in results.values() if v == "ok")
        err_count = total - ok_count
        task_update(
            token,
            state="done",
            done=True,
            current="",
            summary=f"ติดตั้งสำเร็จ {ok_count}/{total} โปรไฟล์" + (f" (ผิดพลาด {err_count})" if err_count else ""),
        )
    except Exception as exc:
        add_log(f"เกิดข้อผิดพลาด: {exc}")
        task_update(token, state="error", done=True, error=str(exc))


def _sanitize_folder_name(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "_", (name or "").strip())
    return cleaned.strip(". ") or "Profile"


def _date_folder_from_bill_time(bill_time: str) -> str:
    txt = (bill_time or "").strip()
    # Try YYYY-MM-DD or DD-MM-YYYY or DD/MM/YYYY
    m_ymd = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", txt)
    if m_ymd:
        y, m, d = m_ymd.groups()
        return f"{int(d):02d}{int(m):02d}{y}"
    m_dmy = re.search(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", txt)
    if m_dmy:
        d, m, y = m_dmy.groups()
        return f"{int(d):02d}{int(m):02d}{y}"
    return datetime.now().strftime("%d%m%Y")


def handle_extension_report(payload: dict[str, Any]) -> dict[str, Any]:
    task_id = str(payload.get("taskId") or "").strip()
    if not task_id:
        return {"ok": False, "error": "missing taskId"}
    with REPORT_LOCK:
        step = PENDING_STEPS.get(task_id)
        if not step:
            return {"ok": False, "error": "unknown taskId"}
        status = str(payload.get("status") or "")
        if status == "started":
            step["started"] = True
            return {"ok": True}
        step["report"] = payload
        step["event"].set()
    return {"ok": True}


def _downloads_dir() -> Path:
    """Resolve the user's Windows Downloads folder dynamically on any machine."""
    try:
        import winreg
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            val, _ = winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")
            if val:
                return Path(os.path.expandvars(str(val)))
    except Exception:
        pass
    return Path.home() / "Downloads"


def collect_worker(
    token: str,
    directories: list[str],
    output_root: str,
    port: int,
    task_update: Callable[..., None],
    job_from_pair: Callable[[dict[str, Any]], dict[str, Any]],
) -> None:
    """Run sequential collection across selected Chrome profiles."""
    logs: list[str] = []
    collected_jobs: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []

    def add_log(line: str) -> None:
        logs.append(line)
        task_update(token, logs=list(logs[-150:]))

    import pythoncom
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    except pythoncom.com_error:
        pass
    import ext_automation
    ext_automation.init_com_for_thread()
    try:
        ext = ensure_managed_extension()
        chrome = ext_core.find_chrome_executable()
        user_data_dir = ext_core.default_user_data_dir()
        profiles_map = {
            p["directory"]: p for p in chrome_service.list_chrome_profiles()
        }
        root_dir = Path(output_root).expanduser().resolve()
        root_dir.mkdir(parents=True, exist_ok=True)
        downloads_inbox = _downloads_dir() / "TaxDeck_Inbox"

        total = len(directories)
        stop_ev = _get_stop_event(token)
        task_update(token, total=total, done_count=0, jobs=[], summary_rows=[])
        add_log(f"เริ่มดึงเอกสารจาก {total} โปรไฟล์ -> {root_dir}")

        for idx, directory in enumerate(directories, 1):
            if stop_ev.is_set():
                add_log("⏹ หยุดการทำงานโดยผู้ใช้แล้ว")
                for rem_dir in directories[idx - 1:]:
                    rp = profiles_map.get(rem_dir, {"directory": rem_dir, "name": rem_dir})
                    summary_rows.append({
                        "profile": str(rp.get("name") or rem_dir),
                        "directory": rem_dir,
                        "status": "error",
                        "bill_id": "",
                        "message": "หยุดกลางคัน (ยังไม่ได้ตรวจสอบ)",
                    })
                break
            pinfo = profiles_map.get(directory, {"directory": directory, "name": directory})
            pname = str(pinfo.get("name") or directory)
            add_log(f"[{idx}/{total}] ตรวจสอบโปรไฟล์: {pname} ({directory})")
            task_update(token, current=pname, done_count=idx - 1)

            # Auto-install TaxDeck Helper Extension if missing or legacy
            ext_state = ext_core.installation_state(user_data_dir, directory, ext)
            if ext_state != "managed":
                add_log(f"  🧩 ยังไม่ได้ติดตั้ง Extension ({ext_state}) — กำลังติดตั้งอัตโนมัติ...")
                try:
                    ext_automation.install_into_profile(
                        chrome=chrome,
                        user_data_dir=user_data_dir,
                        profile=ext_core.ChromeProfile(directory=directory, name=pname),
                        extension=ext,
                        close_on_success=True,
                        log=add_log,
                        is_default_dir=True,
                    )
                    add_log(f"  ✔ ติดตั้ง Extension สำเร็จ: {pname}")
                except Exception as inst_exc:
                    msg = f"ติดตั้ง Extension อัตโนมัติไม่สำเร็จ: {inst_exc}"
                    add_log(f"  ✘ {pname}: {msg}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "error", "message": msg})
                    task_update(token, done_count=idx, summary_rows=list(summary_rows))
                    continue

            add_log(f"  🌐 กำลังเปิด Shopee Affiliate: {pname}")

            while True:
                step_id = uuid.uuid4().hex[:12]
                ev = threading.Event()
                with REPORT_LOCK:
                    PENDING_STEPS[step_id] = {"event": ev, "started": False, "report": None, "task_token": token}

                query = urlencode(
                    {
                        "taxdeck_task": "collect",
                        "taxdeck_id": step_id,
                        "taxdeck_port": str(port),
                        "taxdeck_profile": directory,
                        "taxdeck_profile_name": pname,
                    }
                )
                url = f"{chrome_service.SHOPEE_PAYOUT_URL}?{query}"
                chrome_service.open_chrome_payout(directory, url)

                finished = ev.wait(timeout=180)
                with REPORT_LOCK:
                    step_data = PENDING_STEPS.pop(step_id, {})

                if not finished:
                    started = bool(step_data.get("started"))
                    msg = (
                        "หมดเวลาทำงานบนหน้าเว็บ Shopee (65 วินาที)"
                        if started
                        else "Extension ไม่ตอบสนอง (ตรวจสอบว่าติดตั้ง Extension ในโปรไฟล์นี้แล้ว)"
                    )
                    add_log(f"  ✘ {pname}: {msg}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "timeout", "message": msg})
                    task_update(token, done_count=idx, summary_rows=list(summary_rows))
                    report = None
                    break

                report = step_data.get("report") or {}
                status = report.get("status")
                if status == "stopped" or stop_ev.is_set():
                    add_log("⏹ หยุดการทำงานโดยผู้ใช้")
                    report = None
                    break
                if status in ("paused_captcha", "paused_login"):
                    reason = report.get("reason") or "ติด CAPTCHA / ยืนยันตัวตน"
                    add_log(f"  ⚠️ {pname}: {reason} — กรุณาแก้ในหน้าต่าง Chrome แล้วกด 'ทำต่อ'")
                    resume_ev = threading.Event()
                    with REPORT_LOCK:
                        RESUME_CONTROLS[token] = {"event": resume_ev, "action": "resume"}
                    task_update(
                        token,
                        state="paused",
                        pause_reason=f"โปรไฟล์ {pname}: {reason} — กรุณาแก้ใน Chrome แล้วกด 'ทำต่อ'",
                    )
                    resume_ev.wait()
                    with REPORT_LOCK:
                        ctrl = RESUME_CONTROLS.pop(token, {"action": "resume"})
                    if ctrl.get("action") == "stop" or stop_ev.is_set():
                        add_log("⏹ หยุดการทำงานโดยผู้ใช้")
                        task_update(token, state="running", pause_reason="")
                        report = None
                        break
                    if ctrl.get("action") == "skip":
                        add_log(f"  ⏭ ข้าม {pname} (ผู้ใช้กดข้ามหลังติด CAPTCHA)")
                        summary_rows.append({"profile": pname, "directory": directory, "status": "skipped", "message": reason})
                        task_update(token, state="running", pause_reason="", done_count=idx, summary_rows=list(summary_rows))
                        report = None
                        break
                    add_log(f"  ▶️ ทำต่อโปรไฟล์ {pname}...")
                    task_update(token, state="running", pause_reason="")
                    continue
                break

            if report is None:
                if stop_ev.is_set():
                    summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": "", "message": "หยุดกลางคันโดยผู้ใช้"})
                    for rem_dir in directories[idx:]:
                        rp = profiles_map.get(rem_dir, {"directory": rem_dir, "name": rem_dir})
                        summary_rows.append({
                            "profile": str(rp.get("name") or rem_dir),
                            "directory": rem_dir,
                            "status": "error",
                            "bill_id": "",
                            "message": "หยุดกลางคัน (ยังไม่ได้ตรวจสอบ)",
                        })
                    break
                continue

            status = report.get("status")
            if status == "skipped":
                reason = report.get("reason") or "ไม่มีบิลสถานะกำลังดำเนินการอัพโหลด"
                add_log(f"  ⏭ ข้าม {pname}: {reason}")
                summary_rows.append({"profile": pname, "directory": directory, "status": "skipped", "message": reason})
                append_auto_history_entry("ดึงข้อมูล", pname, directory, "", "", "", "", "ข้าม", reason)
                task_update(token, done_count=idx, summary_rows=list(summary_rows))
                continue

            if status != "ok":
                err = report.get("error") or "ไม่พบไฟล์"
                add_log(f"  ✘ {pname}: {err}")
                summary_rows.append({"profile": pname, "directory": directory, "status": "error", "message": err})
                append_auto_history_entry("ดึงข้อมูล", pname, directory, "", "", "", "", "ผิดพลาด", err)
                task_update(token, done_count=idx, summary_rows=list(summary_rows))
                continue

            bills = report.get("bills")
            if not isinstance(bills, list) or not bills:
                bills = [report]

            step_inbox = downloads_inbox / step_id
            safe_prof = _sanitize_folder_name(pname)
            multi_bill = len(bills) > 1
            any_moved = 0

            for b in bills:
                bill_id = str(b.get("billId") or "")
                bill_time = str(b.get("billTime") or "")
                amount = str(b.get("amount") or "")
                comm_inv_no = str(b.get("commissionInvoiceNo") or "")
                detail_url = str(b.get("detailUrl") or "")

                date_folder = _date_folder_from_bill_time(bill_time)
                target_base = root_dir / date_folder / safe_prof
                existing_meta = read_folder_meta(target_base)
                if multi_bill or (existing_meta and existing_meta.get("bill_id") and existing_meta.get("bill_id") != bill_id):
                    if bill_id:
                        target_base = target_base / _sanitize_folder_name(bill_id)

                orig_dir = target_base / "ไฟล์ต้นฉบับ" / safe_prof
                done_dir = target_base / "ไฟล์สำเร็จ"
                orig_dir.mkdir(parents=True, exist_ok=True)
                done_dir.mkdir(parents=True, exist_ok=True)

                meta_path = target_base / "taxdeck_meta.json"
                meta_payload = {
                    "date_folder": date_folder,
                    "bill_time": bill_time,
                    "bill_id": bill_id,
                    "bill_amount": amount,
                    "commission_invoice_no": comm_inv_no,
                    "profile_dir": directory,
                    "profile_name": pname,
                    "detail_url": detail_url,
                    "orig_dir": str(orig_dir),
                    "done_dir": str(done_dir),
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                }
                meta_path.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

                # Move files from Downloads/TaxDeck_Inbox/<step_id>/<bill_id> (or <step_id>)
                moved_count = 0
                bill_inbox = step_inbox / bill_id if (bill_id and (step_inbox / bill_id).is_dir()) else step_inbox
                if bill_inbox.is_dir():
                    for pdf_file in bill_inbox.glob("*.pdf"):
                        dest_pdf = orig_dir / pdf_file.name
                        shutil.move(str(pdf_file), str(dest_pdf))
                        moved_count += 1

                if moved_count == 0 and downloads_inbox.is_dir():
                    for dl in b.get("downloaded") or []:
                        fn = Path(str(dl.get("filename") or "")).name
                        if fn and (downloads_inbox / fn).is_file():
                            shutil.move(str(downloads_inbox / fn), str(orig_dir / fn))
                            moved_count += 1

                if moved_count == 0:
                    add_log(f"  ✘ {pname} (บิล {bill_id}): ไม่พบไฟล์ในโฟลเดอร์ดาวน์โหลด")
                    summary_rows.append({"profile": pname, "directory": directory, "bill_id": bill_id, "status": "error", "message": "ไม่พบไฟล์"})
                    continue

                any_moved += moved_count
                add_log(
                    f"  ✔ {pname}: บิล {bill_id} | ยอด {amount} | ย้ายไฟล์แล้ว {moved_count} ไฟล์ -> {orig_dir}"
                )

                pairs, _, _ = core.discover_documents(str(orig_dir))
                if pairs:
                    for pair in pairs:
                        job = job_from_pair(pair)
                        job["profile_dir"] = directory
                        job["profile_name"] = pname
                        job["bill_id"] = bill_id
                        job["bill_time"] = bill_time
                        job["bill_amount"] = amount
                        job["detail_url"] = detail_url
                        job["output_dir"] = str(done_dir)
                        collected_jobs.append(job)
                else:
                    invoice_pdf = orig_dir / "ใบแจ้งหนี้ของค่าคอมมิชชั่น.pdf"
                    wht_pdf = orig_dir / "หนังสือรับรองภาษีหัก ณ ที่จ่ายของค่าคอมมิชชั่น.pdf"
                    job = {
                        "receipt_path": str(invoice_pdf) if invoice_pdf.is_file() else "",
                        "wht_path": "",
                        "wht_certificate_path": str(wht_pdf) if wht_pdf.is_file() else "",
                        "receipt_number": "",
                        "wht_number": "",
                        "profile_dir": directory,
                        "profile_name": pname,
                        "bill_id": bill_id,
                        "bill_time": bill_time,
                        "bill_amount": amount,
                        "detail_url": detail_url,
                        "output_dir": str(done_dir),
                    }
                    collected_jobs.append(job)

                summary_rows.append(
                    {
                        "profile": pname,
                        "directory": directory,
                        "status": "ok",
                        "bill_id": bill_id,
                        "bill_time": bill_time,
                        "amount": amount,
                        "orig_dir": str(orig_dir),
                        "done_dir": str(done_dir),
                        "message": f"ดึงสำเร็จ {moved_count} ไฟล์",
                    }
                )
                append_auto_history_entry("ดึงข้อมูล", pname, directory, bill_id, bill_time, amount, "", "สำเร็จ", f"ย้ายไฟล์ {moved_count} ไฟล์")

            if step_inbox.is_dir():
                shutil.rmtree(step_inbox, ignore_errors=True)
            task_update(
                token,
                done_count=idx,
                jobs=list(collected_jobs),
                summary_rows=list(summary_rows),
            )

        task_update(
            token,
            state="done",
            done=True,
            current="",
            jobs=list(collected_jobs),
            summary_rows=list(summary_rows),
        )
    except Exception as exc:
        add_log(f"เกิดข้อผิดพลาด: {exc}")
        task_update(token, state="error", done=True, error=str(exc))


def _find_all_profile_metas(output_root: Path, directory: str, pname: str) -> list[dict[str, Any]]:
    """Find all taxdeck_meta.json files matching this profile under output_root (newest first)."""
    safe_prof = _sanitize_folder_name(pname)
    candidates: list[tuple[float, dict[str, Any]]] = []
    for meta_file in output_root.rglob("taxdeck_meta.json"):
        try:
            data = json.loads(meta_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            if (
                data.get("profile_dir") == directory
                or data.get("profile_name") == pname
                or meta_file.parent.name == safe_prof
                or meta_file.parent.parent.name == safe_prof
            ):
                candidates.append((meta_file.stat().st_mtime, data))
        except Exception:
            continue
    candidates.sort(key=lambda x: x[0], reverse=True)
    return [item[1] for item in candidates]


def _find_profile_meta(output_root: Path, directory: str, pname: str) -> dict[str, Any] | None:
    """Find the newest taxdeck_meta.json matching this profile under output_root."""
    metas = _find_all_profile_metas(output_root, directory, pname)
    return metas[0] if metas else None


def batch_upload_worker(
    token: str,
    directories: list[str],
    output_root: str,
    port: int,
    task_update: Callable[..., None],
) -> None:
    """Validate local files + check Shopee Pending status + upload & submit per profile."""
    import pythoncom
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_MULTITHREADED)
    except pythoncom.com_error:
        pass
    import ext_automation
    ext_automation.init_com_for_thread()

    logs: list[str] = []
    summary_rows: list[dict[str, Any]] = []

    def add_log(line: str) -> None:
        logs.append(line)
        task_update(token, logs=list(logs[-150:]))

    try:
        ext = ensure_managed_extension()
        chrome = ext_core.find_chrome_executable()
        user_data_dir = ext_core.default_user_data_dir()
        profiles_map = {p["directory"]: p for p in chrome_service.list_chrome_profiles()}
        root_dir = Path(output_root).expanduser().resolve()
        if not root_dir.is_dir():
            raise ValueError(f"ไม่พบโฟลเดอร์: {root_dir}")

        total = len(directories)
        stop_ev = _get_stop_event(token)
        task_update(token, total=total, done_count=0, summary_rows=[])
        add_log(f"เริ่มตรวจสอบและอัปโหลด {total} โปรไฟล์ จาก {root_dir}")

        for idx, directory in enumerate(directories, 1):
            if stop_ev.is_set():
                add_log("⏹ หยุดการทำงานโดยผู้ใช้แล้ว")
                for rem_dir in directories[idx - 1:]:
                    rp = profiles_map.get(rem_dir, {"directory": rem_dir, "name": rem_dir})
                    summary_rows.append({
                        "profile": str(rp.get("name") or rem_dir),
                        "directory": rem_dir,
                        "status": "error",
                        "bill_id": "",
                        "message": "หยุดกลางคัน (ยังไม่ได้ตรวจสอบ)",
                    })
                break
            pinfo = profiles_map.get(directory, {"directory": directory, "name": directory})
            pname = str(pinfo.get("name") or directory)
            add_log(f"[{idx}/{total}] ตรวจสอบข้อมูลโปรไฟล์: {pname} ({directory})")
            task_update(token, current=pname, done_count=idx - 1)

            metas = _find_all_profile_metas(root_dir, directory, pname)
            if not metas:
                msg = "ไม่พบข้อมูล taxdeck_meta.json ในโฟลเดอร์ที่เลือก"
                add_log(f"  ⏭ ข้าม {pname}: {msg}")
                summary_rows.append({"profile": pname, "directory": directory, "status": "skipped", "bill_id": "", "receipt_number": "", "wht_number": "", "message": msg})
                task_update(token, done_count=idx, summary_rows=list(summary_rows))
                continue

            for meta in metas:
                if stop_ev.is_set():
                    break
                bill_id = str(meta.get("bill_id") or "").strip()
                rn = str(meta.get("receipt_number") or "").strip()
                wn = str(meta.get("wht_number") or "").strip()
                done_dir = Path(str(meta.get("done_dir") or ""))

                rec_pdf = str(meta.get("generated_receipt_pdf") or "").strip()
                if (not rec_pdf or not Path(rec_pdf).is_file()) and done_dir.is_dir():
                    found_rec = sorted(done_dir.glob("ใบเสร็จรับเงิน_*.pdf"))
                    if found_rec:
                        rec_pdf = str(found_rec[0])

                wht_pdf = str(meta.get("generated_wht_pdf") or "").strip()
                if (not wht_pdf or not Path(wht_pdf).is_file()) and done_dir.is_dir():
                    found_wht = sorted(done_dir.glob("ใบหักณที่จ่าย_*.pdf"))
                    if found_wht:
                        wht_pdf = str(found_wht[0])

                if not rec_pdf or not Path(rec_pdf).is_file():
                    msg = "ไม่พบไฟล์ใบเสร็จรับเงินในโฟลเดอร์ ไฟล์สำเร็จ"
                    add_log(f"  ✘ {pname} ({bill_id}): {msg}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": msg})
                    continue

                if not rn:
                    msg = "ข้อมูลไม่ครบ: ยังไม่พบเลขใบกำกับภาษี (receipt_number)"
                    add_log(f"  ✘ {pname} ({bill_id}): {msg}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": bill_id, "receipt_number": "", "wht_number": wn, "message": msg})
                    continue

                # Ensure extension is installed
                ext_state = ext_core.installation_state(user_data_dir, directory, ext)
                if ext_state != "managed":
                    add_log(f"  🧩 ยังไม่ได้ติดตั้ง Extension ({ext_state}) — กำลังติดตั้งอัตโนมัติ...")
                    try:
                        ext_automation.install_into_profile(
                            chrome=chrome,
                            user_data_dir=user_data_dir,
                            profile=ext_core.ChromeProfile(directory=directory, name=pname),
                            extension=ext,
                            close_on_success=True,
                            log=add_log,
                            is_default_dir=True,
                        )
                    except Exception as inst_exc:
                        msg = f"ติดตั้ง Extension ไม่สำเร็จ: {inst_exc}"
                        add_log(f"  ✘ {pname}: {msg}")
                        summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": msg})
                        break

                add_log(f"  🌐 เช็ก Pending & อัปโหลด: {pname} (บิล {bill_id or 'ล่าสุด'} · เลข {rn})")

                while True:
                    step_id = uuid.uuid4().hex[:12]
                    ev = threading.Event()
                    with REPORT_LOCK:
                        PENDING_STEPS[step_id] = {"event": ev, "started": False, "report": None}

                    query = urlencode(
                        {
                            "taxdeck_task": "verify_and_upload",
                            "taxdeck_id": step_id,
                            "taxdeck_port": str(port),
                            "taxdeck_profile": directory,
                            "taxdeck_profile_name": pname,
                            "taxdeck_bill_id": bill_id,
                            "taxdeck_file": rec_pdf,
                            "taxdeck_wht_file": wht_pdf if (wht_pdf and Path(wht_pdf).is_file()) else "",
                            "taxdeck_invoice": str(meta.get("commission_invoice_no") or ""),
                            "taxdeck_submit": "1",
                        }
                    )
                    chrome_service.open_chrome_payout(directory, f"{chrome_service.SHOPEE_PAYOUT_URL}?{query}")

                    finished = ev.wait(timeout=75)
                    with REPORT_LOCK:
                        step_data = PENDING_STEPS.pop(step_id, {})

                    if not finished:
                        started = bool(step_data.get("started"))
                        msg = "หมดเวลาทำงานบนหน้าเว็บ Shopee (75 วินาที)" if started else "Extension ไม่ตอบสนอง"
                        add_log(f"  ✘ {pname} ({bill_id}): {msg}")
                        summary_rows.append({"profile": pname, "directory": directory, "status": "timeout", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": msg})
                        report = None
                        break

                    report = step_data.get("report") or {}
                    status = report.get("status")
                    if status == "stopped" or stop_ev.is_set():
                        add_log("⏹ หยุดการทำงานโดยผู้ใช้")
                        report = None
                        break
                    if status in ("paused_captcha", "paused_login"):
                        reason = report.get("reason") or "ติด CAPTCHA / ยืนยันตัวตน"
                        add_log(f"  ⚠️ {pname}: {reason} — กรุณาแก้ในหน้าต่าง Chrome แล้วกด 'ทำต่อ'")
                        resume_ev = threading.Event()
                        with REPORT_LOCK:
                            RESUME_CONTROLS[token] = {"event": resume_ev, "action": "resume"}
                        task_update(
                            token,
                            state="paused",
                            pause_reason=f"โปรไฟล์ {pname}: {reason} — กรุณาแก้ใน Chrome แล้วกด 'ทำต่อ'",
                        )
                        resume_ev.wait()
                        with REPORT_LOCK:
                            ctrl = RESUME_CONTROLS.pop(token, {"action": "resume"})
                        if ctrl.get("action") == "stop" or stop_ev.is_set():
                            add_log("⏹ หยุดการทำงานโดยผู้ใช้")
                            task_update(token, state="running", pause_reason="")
                            report = None
                            break
                        if ctrl.get("action") == "skip":
                            add_log(f"  ⏭ ข้าม {pname} ({bill_id})")
                            summary_rows.append({"profile": pname, "directory": directory, "status": "skipped", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": reason})
                            task_update(token, state="running", pause_reason="")
                            report = None
                            break
                        task_update(token, state="running", pause_reason="")
                        continue
                    break

                if report is None:
                    if stop_ev.is_set():
                        summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": "หยุดกลางคันโดยผู้ใช้"})
                        break
                    continue

                status = report.get("status")
                if status == "skipped":
                    reason = report.get("reason") or "ไม่อยู่ในสถานะ Pending"
                    add_log(f"  ⏭ ข้าม {pname} ({bill_id}): {reason}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "skipped", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": reason})
                    append_auto_history_entry("อัปโหลด", pname, directory, bill_id, str(meta.get("bill_time") or ""), str(meta.get("bill_amount") or ""), rn, "ข้าม", reason)
                elif status == "ok":
                    add_log(f"  ✔ อัปโหลดและกดส่งสำเร็จ: {pname} · บิล {bill_id} · เลข {rn}" + (f" · WHT {wn}" if wn else ""))
                    summary_rows.append({"profile": pname, "directory": directory, "status": "ok", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": "อัปโหลดและกดส่งสำเร็จ"})
                    append_auto_history_entry("อัปโหลด", pname, directory, bill_id, str(meta.get("bill_time") or ""), str(meta.get("bill_amount") or ""), rn, "สำเร็จ", "อัปโหลดและกดส่งสำเร็จ")
                else:
                    err = report.get("error") or "เกิดข้อผิดพลาด"
                    add_log(f"  ✘ {pname} ({bill_id}): {err}")
                    summary_rows.append({"profile": pname, "directory": directory, "status": "error", "bill_id": bill_id, "receipt_number": rn, "wht_number": wn, "message": err})
                    append_auto_history_entry("อัปโหลด", pname, directory, bill_id, str(meta.get("bill_time") or ""), str(meta.get("bill_amount") or ""), rn, "ผิดพลาด", err)
            task_update(token, done_count=idx, summary_rows=list(summary_rows))

        task_update(token, state="done", done=True, current="", summary_rows=list(summary_rows))
    except Exception as exc:
        add_log(f"เกิดข้อผิดพลาด: {exc}")
        task_update(token, state="error", done=True, error=str(exc))


def open_upload_profile(
    directory: str,
    detail_url: str,
    file_path: str,
    invoice_no: str,
    port: int,
    auto_submit: bool = True,
    wht_file_path: str = "",
) -> dict[str, Any]:
    """Open the bound Chrome profile on the detail page and trigger PDF upload helper."""
    has_receipt = bool(file_path and Path(file_path).is_file())
    has_wht = bool(wht_file_path and Path(wht_file_path).is_file())
    if not has_receipt and not has_wht:
        raise ValueError("ไม่พบไฟล์")
    step_id = uuid.uuid4().hex[:12]
    query = urlencode(
        {
            "taxdeck_task": "upload",
            "taxdeck_id": step_id,
            "taxdeck_port": str(port),
            "taxdeck_profile": directory,
            "taxdeck_file": file_path if has_receipt else "",
            "taxdeck_wht_file": wht_file_path if has_wht else "",
            "taxdeck_invoice": invoice_no,
            "taxdeck_submit": "1" if auto_submit else "0",
        }
    )
    sep = "&" if "?" in detail_url else "?"
    target_url = f"{detail_url}{sep}{query}"
    return chrome_service.open_chrome_payout(directory, target_url)


# ------------------------------------------------------------------ History ---

HISTORY_LOCK = threading.Lock()


def history_file_path() -> Path:
    settings_path = Path(os.environ.get("DEPT_SETTINGS_FILE", ROOT / "settings.json"))
    return settings_path.parent / "history.json"


def load_history() -> list[dict[str, Any]]:
    path = history_file_path()
    with HISTORY_LOCK:
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []


def _save_history(items: list[dict[str, Any]]) -> None:
    path = history_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def append_history_entry(job: dict[str, Any], signer: str, outputs: list[str]) -> dict[str, Any]:
    entry = {
        "id": uuid.uuid4().hex[:12],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "profile_name": str(job.get("profile_name") or "").strip(),
        "profile_dir": str(job.get("profile_dir") or "").strip(),
        "bill_time": str(job.get("bill_time") or "").strip(),
        "bill_id": str(job.get("bill_id") or "").strip(),
        "bill_amount": str(job.get("bill_amount") or "").strip(),
        "receipt_number": str(job.get("receipt_number") or "").strip(),
        "wht_number": str(job.get("wht_number") or "").strip(),
        "signer": str(signer or "").strip(),
        "outputs": list(outputs or []),
        "detail_url": str(job.get("detail_url") or "").strip(),
    }
    with HISTORY_LOCK:
        items = []
        path = history_file_path()
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    items = loaded
            except Exception:
                items = []
        items.insert(0, entry)
        _save_history(items[:2000])

    # Also update taxdeck_meta.json in the profile folder if output_dir is known
    out_dir_str = str(job.get("output_dir") or "").strip()
    if out_dir_str:
        meta_file = Path(out_dir_str).parent / "taxdeck_meta.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                meta["receipt_number"] = entry["receipt_number"]
                meta["wht_number"] = entry["wht_number"]
                for out_p in outputs or []:
                    fn = Path(out_p).name
                    if fn.startswith("ใบเสร็จรับเงิน_") and fn.endswith(".pdf"):
                        meta["generated_receipt_pdf"] = out_p
                    elif fn.startswith("ใบหักณที่จ่าย_") and fn.endswith(".pdf"):
                        meta["generated_wht_pdf"] = out_p
                meta["updated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                meta_file.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
    return entry


def read_folder_meta(folder_path: str | Path) -> dict[str, Any]:
    """Read taxdeck_meta.json from folder, parent, or grandparent (e.g. ไฟล์ต้นฉบับ/<Profile> -> parent.parent)."""
    p = Path(folder_path)
    for candidate in (
        p / "taxdeck_meta.json",
        p.parent / "taxdeck_meta.json",
        p.parent.parent / "taxdeck_meta.json",
    ):
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
    return {}


def clear_history() -> None:
    with HISTORY_LOCK:
        _save_history([])


def export_history_csv_bytes() -> bytes:
    items = load_history()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "วันที่ทำรายการ",
        "ชื่อ Profile",
        "โฟลเดอร์ Profile",
        "วันที่บิล",
        "รหัสบิลทำจ่าย",
        "ยอดเงิน",
        "เลขใบกำกับภาษี",
        "เลข ณ ที่จ่าย",
        "ผู้เซ็น",
        "ไฟล์ผลลัพธ์",
    ])
    for item in items:
        writer.writerow([
            item.get("created_at", ""),
            item.get("profile_name", ""),
            item.get("profile_dir", ""),
            item.get("bill_time", ""),
            item.get("bill_id", ""),
            item.get("bill_amount", ""),
            item.get("receipt_number", ""),
            item.get("wht_number", ""),
            item.get("signer", ""),
            " | ".join(item.get("outputs") or []),
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ------------------------------------------------------- Automation History ---

AUTO_HISTORY_LOCK = threading.Lock()


def auto_history_file_path() -> Path:
    settings_path = Path(os.environ.get("DEPT_SETTINGS_FILE", ROOT / "settings.json"))
    return settings_path.parent / "auto_history.json"


def load_auto_history() -> list[dict[str, Any]]:
    path = auto_history_file_path()
    with AUTO_HISTORY_LOCK:
        if not path.is_file():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:
            return []


def _save_auto_history(items: list[dict[str, Any]]) -> None:
    path = auto_history_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def append_auto_history_entry(
    action: str,
    profile_name: str,
    profile_dir: str,
    bill_id: str,
    bill_time: str,
    amount: str,
    receipt_number: str,
    status: str,
    message: str,
) -> dict[str, Any]:
    entry = {
        "id": uuid.uuid4().hex[:12],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "profile_name": profile_name,
        "profile_dir": profile_dir,
        "bill_id": bill_id,
        "bill_time": bill_time,
        "amount": amount,
        "receipt_number": receipt_number,
        "status": status,
        "message": message,
    }
    with AUTO_HISTORY_LOCK:
        items = []
        path = auto_history_file_path()
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, list):
                    items = loaded
            except Exception:
                items = []
        items.insert(0, entry)
        _save_auto_history(items[:3000])
    return entry


def clear_auto_history() -> None:
    with AUTO_HISTORY_LOCK:
        _save_auto_history([])


def export_auto_history_csv_bytes() -> bytes:
    items = load_auto_history()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "วันเวลา",
        "ประเภท",
        "ชื่อ Profile",
        "โฟลเดอร์ Profile",
        "รหัสบิล",
        "วันที่บิล",
        "ยอดเงิน",
        "เลขใบกำกับภาษี",
        "สถานะ",
        "รายละเอียด",
    ])
    for it in items:
        writer.writerow([
            it.get("created_at", ""),
            it.get("action", ""),
            it.get("profile_name", ""),
            it.get("profile_dir", ""),
            it.get("bill_id", ""),
            it.get("bill_time", ""),
            it.get("amount", ""),
            it.get("receipt_number", ""),
            it.get("status", ""),
            it.get("message", ""),
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")
