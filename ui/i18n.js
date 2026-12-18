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
    'พร้อมใช้งาน': 'Ready',
    '📅 ทุกวันที่': '📅 All Dates',
    '🤖 ดึงข้อมูล & สร้างการ์ดร่าง': '🤖 Fetch & Create Drafts',
    '🌐 ดึง/อัพโหลด': '🌐 Fetch/Upload',
    '🗑️ ล้างประวัติ': '🗑️ Clear History',
    'วันที่ทำรายการ': 'Transaction Date',
    'วันที่บิล': 'Bill Date',
    'รหัสบิลทำจ่าย': 'Payment Bill ID',
    'ยอดเงิน': 'Amount',
    'เลขใบกำกับภาษี': 'Tax Invoice No.',
    'เลข ณ ที่จ่าย': 'WHT No.',
    'ผู้เซ็น': 'Signatory',
    'วันเวลา': 'Timestamp',
    'ประเภท': 'Type',
    'รหัสบิล': 'Bill ID',
    'สถานะ': 'Status',
    'รายละเอียด': 'Details',
    'ตัวอย่าง': 'Preview',
    'กำลังทำงาน…': 'Working…',
    '⏹ หยุดการทำงาน': '⏹ Stop',
    'ตกลง': 'OK',
    'ยกเลิก': 'Cancel',
    '📅 ยังไม่มีวันที่': '📅 No Date Yet',
    'ยังไม่มีชุดเอกสาร': 'No document batch yet',
    '+ เพิ่มการ์ดแรก': '+ Add First Card',
    '🌐 ผูกกับ Chrome:': '🌐 Bound to Chrome:',
    '📤 อัปโหลดกลับ Shopee': '📤 Upload Back to Shopee',
    'ลบการ์ด': 'Delete Card',
    'มีไฟล์': 'Attached',
    'ว่าง': 'Empty',
    'ไฟล์ PDF ต้นฉบับ': 'Source PDF File',
    '(คลิกที่ช่องเพื่อเลือก)': '(Click box to select)',
    'เลือก PDF': 'Select PDF',
    'เลขที่เอกสาร': 'Document No.',
    'ข้อมูลที่อ่านได้จาก PDF': 'Extracted PDF Data',
    'วันที่ — · ยอด —': 'Date — · Amount —',
    '(ไม่บังคับ)': '(Optional)',
    'ถ้าไม่อัปโหลด ระบบจะทำงานตามค่าของโปรแกรม': 'If omitted, default program settings will be used',
    'ยังไม่ได้อัปโหลดไฟล์ตรวจสอบ': 'No verification file uploaded yet',
    'ใบกำกับภาษี / ใบเสร็จ': 'Tax Invoice / Receipt',
    'หัก ณ ที่จ่าย': 'Withholding Tax (WHT)',
    'พอดีช่อง': 'Fit Box',
    'ต้นฉบับ': 'Original',
    'เอกสารที่สร้าง': 'Generated Documents',
    'ไม่มีข้อผิดพลาด': 'No errors',
    'กำลังโหลด Chrome Profiles...': 'Loading Chrome Profiles...',
    '✅ Extension พร้อม': '✅ Extension Ready',
    '⚠️ ยังไม่ลง Extension': '⚠️ Extension Not Installed',
    'ไม่มีข้อมูล Shopee': 'No Shopee data',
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
    'โฟลเดอร์ปลายทาง (เช่น D:\\TaxDeckOutput)': 'Output folder (e.g. D:\\TaxDeckOutput)',
  };
  const REGEX_RULES = [
    [/^📅 วันที่ (.+) \((\d+) การ์ด\)$/, '📅 Date $1 ($2 cards)'],
    [/^การ์ดที่ (\d+) \/ (\d+)$/, 'Card $1 / $2'],
    [/^folder: \(ระบุผ่านการค้นหา หรือเลือกไฟล์ PDF แต่ละฝั่ง\)$/, 'folder: (Specify via search or select PDF files for each side)'],
    [/^· บิล: (.+) · ยอด: (.+)$/, '· Bill: $1 · Amount: $2'],
    [/^บันทึกเอกสารสำเร็จ (\d+) ไฟล์$/, 'Saved $1 document(s) successfully'],
    [/^พบข้อผิดพลาด (\d+) การ์ด$/, 'Found $1 card error(s)'],
    [/^โหลด Profile ไม่สำเร็จ: (.+)$/, 'Failed to load profiles: $1'],
    [/^สำเร็จ (\d+) · ไม่มีบิล\/ข้าม (\d+) · ผิดพลาด\/ค้าง (\d+)$/, 'Done $1 · No Bill/Skipped $2 · Error/Stuck $3'],
    [/^(?:สร้างการ์ดร่างใหม่ (\d+) การ์ด · )?เรียงตามลำดับโปรไฟล์ A–Z$/, (_, n) => (n ? `Created ${n} draft card(s) · ` : '') + 'Sorted by profile A–Z'],
    [/^🔄 Retry \((\d+) โปรไฟล์ที่พลาด\/ค้าง\)$/, '🔄 Retry ($1 failed/stuck profiles)'],
    [/^📄 ไปหน้าสร้างเอกสาร \((\d+) การ์ด\)$/, '📄 Go to Document Generator ($1 cards)'],
  ];
  const origT = new WeakMap();
  const origP = new WeakMap();
  let lang = localStorage.getItem(STORAGE_KEY) === 'th' ? 'th' : 'en';
  let applying = false;

  function translateText(tr) {
    if (DICT[tr]) return DICT[tr];
    for (const [re, rep] of REGEX_RULES) {
      if (re.test(tr)) return tr.replace(re, rep);
    }
    return null;
  }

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
        if (tr && lang === 'en') {
          const out = translateText(tr);
          if (out) n.nodeValue = raw.replace(tr, out);
        } else if (lang === 'th') {
          n.nodeValue = raw;
        }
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
