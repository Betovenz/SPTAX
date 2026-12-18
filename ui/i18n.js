(() => {
  const STORAGE_KEY = 'sptax_ui_lang';
  const DICT = {
    '📄 สร้างเอกสาร': '📄 Generate Docs',
    '🌐 โหลด/อัพใบกำกับภาษี': '🌐 Download/Upload Tax Invoices',
    '📜 ประวัติการทำ': '📜 History',
    'โฟลเดอร์': 'Folder',
    'เลือก': 'Browse',
    'ไม่ตรงเงื่อนไข (0)': 'Unmatched (0)',
    'ยังไม่ได้ค้นหา': 'Not searched yet',
    'ผู้ลงชื่อใบหัก ณ ที่จ่าย': 'WHT Signatory',
    'ส่งออก': 'Export',
    'รันตัวเลข': 'Auto-Number',
    'เพิ่มทีละ 1': 'Increment +1',
    'คงเลขนำหน้า': 'Keep Prefix',
    'รายการชุดเอกสาร': 'Document Batch List',
    'พร้อม 0/0': 'Ready 0/0',
    'ล้าง': 'Clear',
    '+ เพิ่มการ์ด': '+ Add Card',
    '← กลับหน้าสร้างเอกสาร': '← Back to Generator',
    '🌐 Chrome Profiles — โหลด/อัพใบกำกับภาษี': '🌐 Chrome Profiles — Tax Invoices',
    '🔤 เรียง A-Z ✓': '🔤 Sort A-Z ✓',
    '🔄 รีเฟรช': '🔄 Refresh',
    '✖ ยกเลิกทั้งหมด': '✖ Cancel All',
    'เลือกโฟลเดอร์': 'Choose Folder',
    '📦 อัปเดต Extension (.zip)': '📦 Update Extension (.zip)',
    '🧩 ติดตั้ง Extension (ที่เลือก)': '🧩 Install Extension',
    '🤖 ดึงข้อมูล & สร้างการ์ดร่าง': '🤖 Fetch & Create Drafts',
    '📤 อัปโหลดใบกำกับภาษี': '📤 Upload Tax Invoices',
    '⏳ กำลังทำงานในพื้นหลัง...': '⏳ Running in background...',
    '⏭ ไปบราวเซอร์ถัดไปทันที': '⏭ Next Browser Now',
    '⏹ หยุดทันที': '⏹ Stop Immediately',
    '⚠️ ติดหน้า CAPTCHA — กรุณาแก้ในหน้าต่าง Chrome แล้วกดปุ่ม "ทำต่อ"': '⚠️ CAPTCHA detected — solve it in Chrome then click Resume',
    '▶️ แก้ CAPTCHA แล้ว — ทำต่อ': '▶️ CAPTCHA Solved — Resume',
  };
  const origT = new WeakMap();
  let lang = localStorage.getItem(STORAGE_KEY) === 'th' ? 'th' : 'en';

  function applyLang(next) {
    lang = next === 'th' ? 'th' : 'en';
    localStorage.setItem(STORAGE_KEY, lang);
    document.documentElement.lang = lang;
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = w.nextNode())) {
      const tag = n.parentElement?.tagName;
      if (tag === 'SCRIPT' || tag === 'STYLE') continue;
      if (!origT.has(n)) origT.set(n, n.nodeValue);
      const raw = origT.get(n);
      const tr = raw.trim();
      if (tr && lang === 'en' && DICT[tr]) n.nodeValue = raw.replace(tr, DICT[tr]);
      else if (lang === 'th') n.nodeValue = raw;
    }
    const th = document.getElementById('sp-tax-th');
    const en = document.getElementById('sp-tax-en');
    if (th && en) {
      th.style.background = lang === 'th' ? '#ee4d2d' : 'transparent';
      th.style.color = lang === 'th' ? '#fff' : '#64748b';
      en.style.background = lang === 'en' ? '#ee4d2d' : 'transparent';
      en.style.color = lang === 'en' ? '#fff' : '#64748b';
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    const hdr = document.querySelector('header, nav, .tabs, body > div');
    if (hdr && !document.getElementById('sp-tax-toggle')) {
      const box = document.createElement('div');
      box.id = 'sp-tax-toggle';
      box.style.cssText = 'display:inline-flex;background:#f1f5f9;border:1px solid #cbd5e1;border-radius:8px;padding:2px;gap:2px;margin-left:auto;';
      box.innerHTML =
        '<button type="button" id="sp-tax-th" style="border:none;padding:4px 8px;border-radius:6px;font-size:11px;font-weight:700;cursor:pointer;">TH</button>' +
        '<button type="button" id="sp-tax-en" style="border:none;padding:4px 8px;border-radius:6px;font-size:11px;font-weight:700;cursor:pointer;">ENG</button>';
      hdr.appendChild(box);
      document.getElementById('sp-tax-th').addEventListener('click', () => applyLang('th'));
      document.getElementById('sp-tax-en').addEventListener('click', () => applyLang('en'));
    }
    applyLang(lang);
  });
})();
