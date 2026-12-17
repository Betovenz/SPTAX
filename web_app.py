"""Local HTML interface for the Shopee tax document tool."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, unquote, parse_qs
import json, mimetypes, os, tempfile, threading, webbrowser, time

import app as core

ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui"
SETTINGS_FILE = Path(os.environ.get("DEPT_SETTINGS_FILE", ROOT / "settings.json"))
PREVIEWS = {}
TASKS = {}
TASK_LOCK = threading.Lock()

DEFAULT_SETTINGS = {
    "signer": ""
}

def load_settings():
    if not SETTINGS_FILE.exists(): return json.loads(json.dumps(DEFAULT_SETTINGS, ensure_ascii=False))
    data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    merged = json.loads(json.dumps(DEFAULT_SETTINGS, ensure_ascii=False))
    if "signer" in data: merged["signer"] = str(data["signer"]).strip()
    elif isinstance(data.get("wht"), dict): merged["signer"] = str(data["wht"].get("signer", "")).strip()
    return merged

def save_settings(data):
    clean = load_settings()
    clean["signer"] = str(data.get("signer", "")).strip()
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SETTINGS_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, SETTINGS_FILE)
    return clean


def dialog(kind, initial=""):
    result = {"path": ""}
    def run():
        root = core.tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
        try:
            if kind == "folder":
                result["path"] = core.filedialog.askdirectory(initialdir=initial or None, title="เลือกโฟลเดอร์รวมเอกสาร Shopee")
            elif kind == "zip":
                result["path"] = core.filedialog.askopenfilename(initialdir=initial or None, title="เลือกไฟล์ Extension (.zip)", filetypes=[("Zip archive", "*.zip")])
            else:
                titles = {
                    "receipt": "เลือกใบแจ้งหนี้ Shopee",
                    "wht": "เลือกใบกำกับภาษีค่าบริการ Shopee",
                    "wht_certificate": "เลือกหนังสือรับรองการหักภาษี ณ ที่จ่ายจาก Shopee",
                }
                title = titles.get(kind, "เลือกไฟล์ PDF")
                result["path"] = core.filedialog.askopenfilename(initialdir=initial or None, title=title, filetypes=[("PDF", "*.pdf")])
        finally:
            root.destroy()
    worker = threading.Thread(target=run)
    worker.start(); worker.join()
    return result["path"]


def document_info(kind, path):
    parsers = {"receipt": core.parse_receipt, "wht": core.parse_wht, "wht_certificate": core.parse_wht_certificate}
    if kind not in parsers: raise ValueError("ไม่รู้จักประเภท PDF")
    data = parsers[kind](path)
    date = core.datetime.strptime(data["date"], "%Y-%m-%d").strftime("%d/%m/%Y")
    if kind == "receipt":
        text = f"วันที่ {date} · ยอดสุทธิ {data['net']:,.2f} บาท"
    elif kind == "wht":
        text = f"วันที่ {date} · ค่าบริการ {data['base']:,.2f} บาท · ภาษีหัก ณ ที่จ่าย {data['tax']:,.2f} บาท · {data['company_name']}"
    else:
        text = f"ตรวจสอบ: {data['certificate_number']} · วันที่ {date} · ฐานเงิน {data['base']:,.2f} บาท · ภาษี {data['tax']:,.2f} บาท · {data['company_name']} · เลขประจำตัว {data['company_tax_id']}"
    return {"path": str(path), "data": data, "summary": text}


def verify_document_info(job):
    receipt_path=str(job.get("receipt_path", "")).strip(); wht_path=str(job.get("wht_path", "")).strip()
    certificate_path=str(job.get("wht_certificate_path", "")).strip()
    if not certificate_path: raise ValueError("ยังไม่ได้เลือกหนังสือรับรองการหักภาษี")
    receipt=core.parse_receipt(receipt_path) if receipt_path else None
    wht=core.parse_wht(wht_path) if wht_path else None
    if not receipt and not wht: raise ValueError("เลือก PDF หลักอย่างน้อยหนึ่งฝั่งก่อนตรวจสอบ")
    certificate=core.parse_wht_certificate(certificate_path)
    core.verify_and_enrich(receipt, wht, certificate)
    date=core.datetime.strptime(certificate["date"], "%Y-%m-%d").strftime("%d/%m/%Y")
    return {"ok": True, "summary": f"ตรวจสอบตรงกันแล้ว · {certificate['certificate_number']} · วันที่ {date} · ฐานเงิน {certificate['base']:,.2f} บาท · ภาษี {certificate['tax']:,.2f} บาท · เติมข้อมูล {certificate['company_name']} อัตโนมัติ"}


def job_from_pair(pair):
    job={"folder":pair["folder"],"receipt":document_info("receipt",pair["receipt"][0]),"wht":document_info("wht",pair["wht"][0])}
    certificate=pair.get("wht_certificate")
    if certificate:
        info=document_info("wht_certificate",certificate[0])
        verified=verify_document_info({"receipt_path":pair["receipt"][0],"wht_path":pair["wht"][0],"wht_certificate_path":certificate[0]})
        info["summary"]=verified["summary"]
        job["wht_certificate"]=info
    try:
        import automation_service
        meta = automation_service.read_folder_meta(pair["folder"])
        if meta:
            for k in ("profile_dir", "profile_name", "bill_id", "bill_time", "bill_amount", "detail_url", "receipt_number", "wht_number", "generated_receipt_pdf", "generated_wht_pdf"):
                if meta.get(k):
                    job[k] = meta[k]
            if meta.get("done_dir"):
                job["output_dir"] = meta["done_dir"]
    except Exception:
        pass
    return job


def task_update(token, **values):
    with TASK_LOCK:
        if token in TASKS: TASKS[token].update(values)


def scan_worker(token, directory):
    try:
        def progress(found, valid, rejected, path):
            task_update(token, found=found, valid=valid, rejected_count=rejected,
                        status=f"พบแล้ว {found} ไฟล์ · ผ่านรูปแบบ {valid} ไฟล์ · ไม่ตรงเงื่อนไข {rejected} ไฟล์",
                        current_file=Path(path).name)
        pairs, rejected, issues = core.discover_documents(directory, progress=progress)
        jobs=[]
        for index, pair in enumerate(pairs, 1):
            task_update(token, status=f"กำลังจัดคู่เอกสาร {index}/{len(pairs)} ชุด")
            jobs.append(job_from_pair(pair))
        task_update(token, done=True, status=f"ค้นหาเสร็จแล้ว · พบ {len(jobs)} ชุด",
                    result={"jobs": jobs, "rejected": rejected, "issues": issues})
    except Exception as error:
        task_update(token, done=True, error=str(error), status="ค้นหาไม่สำเร็จ")


def generate_worker(token, payload):
    try:
        fmt = {"PDF": "pdf", "Excel": "xlsx", "PDF + Excel": "both"}[payload["format"]]
        signer = str(payload.get("signer", "")).strip()
        jobs=payload["jobs"]; outputs=[]; errors=[]; counts={"receipt":0,"wht":0,"xlsx":0}
        def show(index, extra=""):
            text=f"กำลังทำการ์ด {index}/{len(jobs)} · ใบเสร็จ {counts['receipt']} ไฟล์ · ใบหัก {counts['wht']} ไฟล์ · Excel {counts['xlsx']} ไฟล์"
            task_update(token, current_card=index, total_cards=len(jobs), counts=dict(counts), status=text+(" · "+extra if extra else ""))
        for index, job in enumerate(jobs, 1):
            try:
                show(index, "กำลังสร้างเอกสาร")
                def progress(kind, path):
                    counts[kind] += 1; show(index, f"บันทึก {Path(path).name} แล้ว")
                result, _, _ = core.generate(job, signer, fmt, progress=progress); outputs.extend(result)
                try:
                    import automation_service
                    automation_service.append_history_entry(job, signer, result)
                except Exception:
                    pass
            except Exception as error:
                errors.append(f"การ์ด {index}: {error}"); show(index, "การ์ดนี้ไม่สำเร็จ")
        task_update(token, done=True, counts=counts, status=f"สร้างเสร็จแล้ว {len(outputs)} ไฟล์",
                    result={"outputs":outputs,"errors":errors,"counts":counts})
    except Exception as error:
        task_update(token, done=True, error=str(error), status="สร้างเอกสารไม่สำเร็จ")


def start_task(kind, target, *args):
    token=next(tempfile._get_candidate_names())
    with TASK_LOCK:
        TASKS[token]={"kind":kind,"done":False,"error":"","status":"กำลังเริ่มทำงาน…","started":time.time()}
    threading.Thread(target=target,args=(token,*args),daemon=True).start()
    return token


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        return

    def send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def send_file(self, path):
        path = Path(path)
        if not path.is_file():
            self.send_error(404); return
        body = path.read_bytes(); mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200); self.send_header("Content-Type", mime); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            return self.send_file(UI / "index.html")
        if parsed.path.startswith("/assets/"):
            name = unquote(parsed.path.removeprefix("/assets/"))
            if name in {"logo-64.png", "favicon-32.png"}:
                return self.send_file(UI / "assets" / name)
        if parsed.path.startswith("/preview/"):
            parts = parsed.path.strip("/").split("/")
            if len(parts) == 3 and parts[1] in PREVIEWS:
                name = unquote(parts[2])
                if name in {"receipt.png", "receipt-original.png", "wht.png", "wht-original.png"}:
                    return self.send_file(PREVIEWS[parts[1]] / name)
        if parsed.path == "/api/auto-history/export.csv":
            import automation_service
            from datetime import datetime
            data = automation_service.export_auto_history_csv_bytes()
            fname = f"taxdeck_auto_history_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/history/export.csv":
            import automation_service
            from datetime import datetime
            data = automation_service.export_history_csv_bytes()
            fname = f"taxdeck_history_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/automation/file":
            qs = parse_qs(parsed.query)
            raw_path = (qs.get("path") or [""])[0]
            file_path = Path(raw_path)
            if raw_path and file_path.is_file() and file_path.suffix.lower() == ".pdf":
                return self.send_file(file_path)
            return self.send_error(404)
        self.send_error(404)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", "0")); payload = json.loads(self.rfile.read(length) or b"{}")
            route = urlparse(self.path).path
            if route == "/api/dialog":
                return self.send_json({"path": dialog(payload.get("kind", "folder"), payload.get("initial", ""))})
            if route == "/api/settings/load":
                return self.send_json(load_settings())
            if route == "/api/settings/save":
                return self.send_json(save_settings(payload))
            if route == "/api/parse":
                return self.send_json(document_info(payload["kind"], payload["path"]))
            if route == "/api/verify":
                return self.send_json(verify_document_info(payload["job"]))
            if route == "/api/task/status":
                token=payload.get("token", "")
                with TASK_LOCK: task=dict(TASKS.get(token, {}))
                if not task: return self.send_json({"error":"ไม่พบงานที่กำลังทำ"},404)
                task["elapsed"] = max(0, int(time.time()-task["started"]))
                return self.send_json(task)
            if route == "/api/scan/start":
                return self.send_json({"token":start_task("scan",scan_worker,payload["directory"])})
            if route == "/api/scan":
                pairs, rejected, issues = core.discover_documents(payload["directory"])
                jobs = []
                for pair in pairs:
                    jobs.append(job_from_pair(pair))
                return self.send_json({"jobs": jobs, "rejected": rejected, "issues": issues})
            if route == "/api/preview":
                token = next(tempfile._get_candidate_names()); folder = Path(tempfile.mkdtemp(prefix="dept-web-preview-"))
                signer = str(payload.get("signer", "")).strip()
                job = payload["job"]; core.generate(job, signer, "preview", folder); PREVIEWS[token] = folder
                kinds=[]
                if str(job.get("receipt_path","")).strip(): kinds.append("receipt")
                if str(job.get("wht_path","")).strip(): kinds.append("wht")
                return self.send_json({"token": token, "kinds": kinds})
            if route == "/api/generate":
                fmt = {"PDF": "pdf", "Excel": "xlsx", "PDF + Excel": "both"}[payload["format"]]
                signer = str(payload.get("signer", "")).strip()
                outputs, errors = [], []
                counts = {"receipt": 0, "wht": 0, "xlsx": 0}
                for index, job in enumerate(payload["jobs"], 1):
                    try:
                        def progress(kind, path): counts[kind] += 1
                        result, _, _ = core.generate(job, signer, fmt, progress=progress); outputs.extend(result)
                        try:
                            import automation_service
                            automation_service.append_history_entry(job, signer, result)
                        except Exception:
                            pass
                    except Exception as error:
                        errors.append(f"การ์ด {index}: {error}")
                return self.send_json({"outputs": outputs, "errors": errors, "counts": counts})
            if route == "/api/generate/start":
                return self.send_json({"token":start_task("generate",generate_worker,payload)})
            if route == "/api/shutdown":
                self.send_json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if route == "/api/auto-history/list":
                import automation_service
                return self.send_json({"items": automation_service.load_auto_history()})
            if route == "/api/auto-history/clear":
                import automation_service
                automation_service.clear_auto_history()
                return self.send_json({"ok": True})
            if route == "/api/history/list":
                import automation_service
                return self.send_json({"items": automation_service.load_history()})
            if route == "/api/history/clear":
                import automation_service
                automation_service.clear_history()
                return self.send_json({"ok": True})
            if route == "/api/profiles":
                import chrome_service, automation_service
                profiles = automation_service.enrich_profiles_with_extension(chrome_service.list_chrome_profiles())
                ext = automation_service.ensure_managed_extension()
                return self.send_json({
                    "profiles": profiles,
                    "extension": {"name": ext.name, "version": ext.version, "path": str(ext.path)},
                })
            if route == "/api/extension/update-zip":
                import automation_service
                zip_path = str(payload.get("path") or "").strip()
                if not zip_path: raise ValueError("ไม่ได้เลือกไฟล์ Zip")
                return self.send_json(automation_service.update_managed_extension_from_zip(zip_path))
            if route == "/api/profiles/install-extension":
                import automation_service
                directories = [str(d).strip() for d in (payload.get("directories") or []) if str(d).strip()]
                if not directories: raise ValueError("เลือก Chrome Profile อย่างน้อย 1 โปรไฟล์")
                return self.send_json({"token": start_task("install_ext", automation_service.install_extensions_worker, directories, task_update)})
            if route == "/api/automation/collect/start":
                import automation_service
                directories = [str(d).strip() for d in (payload.get("directories") or []) if str(d).strip()]
                output_root = str(payload.get("output_root") or "").strip()
                if not directories: raise ValueError("เลือก Chrome Profile อย่างน้อย 1 โปรไฟล์")
                if not output_root: raise ValueError("ระบุโฟลเดอร์ปลายทางสำหรับเก็บเอกสาร")
                port = self.server.server_port
                return self.send_json({"token": start_task("collect", automation_service.collect_worker, directories, output_root, port, task_update, job_from_pair)})
            if route == "/api/automation/upload-batch/start":
                import automation_service
                directories = [str(d).strip() for d in (payload.get("directories") or []) if str(d).strip()]
                output_root = str(payload.get("output_root") or "").strip()
                if not directories: raise ValueError("เลือก Chrome Profile อย่างน้อย 1 โปรไฟล์")
                if not output_root: raise ValueError("ระบุโฟลเดอร์ที่เก็บไฟล์เอกสาร")
                port = self.server.server_port
                return self.send_json({"token": start_task("upload_batch", automation_service.batch_upload_worker, directories, output_root, port, task_update)})
            if route == "/api/automation/report":
                import automation_service
                return self.send_json(automation_service.handle_extension_report(payload))
            if route == "/api/automation/resume":
                import automation_service
                token = str(payload.get("token") or "").strip()
                action = str(payload.get("action") or "resume").strip()
                if not token: raise ValueError("ไม่ได้ระบุรหัสคิวงาน")
                return self.send_json(automation_service.resume_collect_task(token, action))
            if route == "/api/automation/stop":
                import automation_service
                token = str(payload.get("token") or "").strip()
                if not token: raise ValueError("ไม่ได้ระบุรหัสคิวงาน")
                return self.send_json(automation_service.stop_automation_task(token))
            if route == "/api/automation/skip-current":
                import automation_service
                token = str(payload.get("token") or "").strip()
                if not token: raise ValueError("ไม่ได้ระบุรหัสคิวงาน")
                return self.send_json(automation_service.skip_current_step(token))
            if route == "/api/automation/upload":
                import automation_service
                directory = str(payload.get("directory") or "").strip()
                detail_url = str(payload.get("detail_url") or "").strip()
                file_path = str(payload.get("file_path") or "").strip()
                wht_file_path = str(payload.get("wht_file_path") or "").strip()
                invoice_no = str(payload.get("invoice_no") or "").strip()
                auto_submit = bool(payload.get("auto_submit", True))
                if not directory or not detail_url or (not file_path and not wht_file_path):
                    raise ValueError("ไม่พบไฟล์ หรือข้อมูล Profile/URL ไม่ครบ")
                return self.send_json(automation_service.open_upload_profile(directory, detail_url, file_path, invoice_no, self.server.server_port, auto_submit, wht_file_path))
            if route == "/api/chrome/open":
                import chrome_service
                directory = str(payload.get("directory", "")).strip()
                url = str(payload.get("url", "")).strip() or None
                if not directory: raise ValueError("ไม่ได้ระบุ Chrome Profile")
                return self.send_json(chrome_service.open_chrome_payout(directory, url))
            self.send_error(404)
        except Exception as error:
            self.send_json({"error": str(error)}, 400)


def main():
    if "--check" in os.sys.argv:
        if not (UI / "index.html").is_file(): raise SystemExit("UI missing")
        print("Web UI OK"); return
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"TaxDeck running at {url}")
    if os.environ.get("DEPT_NO_BROWSER") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__":
    main()
