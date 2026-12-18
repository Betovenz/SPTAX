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
    '✔ สำเร็จ': '✔ Done',
    '⏭ ไม่มีบิล/ข้าม': '⏭ No Bill / Skipped',
    '✘ ผิดพลาด': '✘ Error',
  };
  const PH = {
    'เลือกโฟลเดอร์รวมเอกสาร หรือวาง Path...': 'Select document folder or paste path...',
    'ชื่อผู้อนุญาต': 'Authorized Signatory Name',
    'เลขเริ่มใบเสร็จ (RE...)': 'Starting Receipt No. (RE...)',
    'เลขเริ่มใบหัก (WHT...)': 'Starting WHT No. (WHT...)',
    'ค้นหาด้วย ref, ชื่อ Profile, หมายเลข Profile, ชื่อร้าน Shopee...': 'Search by ref, Profile name, ID, or Shopee store...',
    'ค้นหาชื่อ Profile, วันที่บิล, รหัสบิล, เลขภาษี...': 'Search Profile, bill date, bill ID, or tax ID...',
    'คลิกเพื่อเลือกไฟล์ PDF…': 'Click to select PDF file…',
    'เช่น RE202610-001': 'e.g. RE202610-001',
    'เช่น WHT2026100001': 'e.g. WHT2026100001',
    'คลิกเพื่ออัปโหลดหนังสือรับรอง…': 'Click to upload certificate…',
  };
  const origT = new WeakMap();
  const origP = new WeakMap();
  let lang = localStorage.getItem(STORAGE_KEY) === 'th' ? 'th' : 'en';
  let applying = false;

  function translateTree(root) {
    applying = true;
    try {
      const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
      let n;
      while ((n = w.nextNode())) {
        const tag = n.parentElement?.tagName;
        if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'TEXTAREA') continue;
        if (!origT.has(n)) origT.set(n, n.nodeValue);
        const raw = origT.get(n);
        const tr = raw.trim();
        if (tr && lang === 'en' && DICT[tr]) n.nodeValue = raw.replace(tr, DICT[tr]);
        else if (lang === 'th') n.nodeValue = raw;
      }
      root.querySelectorAll('input[placeholder], textarea[placeholder]').forEach((el) => {
        if (!origP.has(el)) origP.set(el, el.getAttribute('placeholder') || '');
        const raw = origP.get(el);
        el.setAttribute('placeholder', lang === 'en' && PH[raw] ? PH[raw] : raw);
      });
    } finally {
      applying = false;
    }
  }

  function applyLang(next) {
    lang = next === 'th' ? 'th' : 'en';
    localStorage.setItem(STORAGE_KEY, lang);
    document.documentElement.lang = lang;
    translateTree(document.body);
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
    new MutationObserver(() => {
      if (!applying && lang === 'en') translateTree(document.body);
    }).observe(document.body, { childList: true, subtree: true });
  });
})();
