"""Local HTML interface for the Shopee tax document tool."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlparse, unquote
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
                    except Exception as error:
                        errors.append(f"การ์ด {index}: {error}")
                return self.send_json({"outputs": outputs, "errors": errors, "counts": counts})
            if route == "/api/generate/start":
                return self.send_json({"token":start_task("generate",generate_worker,payload)})
            if route == "/api/shutdown":
                self.send_json({"ok": True})
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            self.send_error(404)
        except Exception as error:
            self.send_json({"error": str(error)}, 400)


def main():
    if "--check" in os.sys.argv:
        if not (UI / "index.html").is_file(): raise SystemExit("UI missing")
        print("Web UI OK"); return
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(f"Shopee Tax Tool running at {url}")
    if os.environ.get("DEPT_NO_BROWSER") != "1":
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()


if __name__ == "__main__":
    main()
