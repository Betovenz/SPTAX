// TaxDeck Shopee Helper - Content Script for affiliate.shopee.co.th & shopee.co.th
(() => {
  const TARGET_STATUSES = ["กำลังดำเนินการอัพโหลด", "pending upload"];
  const GENERATED_STATUSES = ["สร้างสำเร็จ", "generated"];
  const DETAIL_LINK_TEXTS = ["ดูรายละเอียด", "view details"];
  const UPLOAD_CARD_TITLES = ["ใบกำกับภาษีคอมมิชชั่น", "commission tax invoice"];
  const WHT_UPLOAD_CARD_TITLES = [
    "หนังสือรับรองภาษีหัก ณ ที่จ่ายของค่าบริการ",
    "service fee wht certificate",
  ];
  const DOC_SPECS = [
    {
      targetName: "ใบแจ้งหนี้ของค่าคอมมิชชั่น",
      titles: ["ใบแจ้งหนี้ของค่าคอมมิชชั่น", "commission invoice"],
    },
    {
      targetName: "ใบกำกับภาษีของค่าบริการ",
      titles: ["ใบกำกับภาษีของค่าบริการ", "service fee tax invoice"],
    },
    {
      targetName: "หนังสือรับรองภาษีหัก ณ ที่จ่ายของค่าคอมมิชชั่น",
      titles: ["หนังสือรับรองภาษีหัก ณ ที่จ่ายของค่าคอมมิชชั่น", "commission wht certificate"],
    },
  ];

  const hasAny = (text, list) => {
    const low = (text || "").trim().toLowerCase();
    return list.some((needle) => low.includes(needle.toLowerCase()));
  };

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function getTaskParams() {
    const url = new URL(window.location.href);
    const task = url.searchParams.get("taxdeck_task");
    if (task) {
      const params = {
        task,
        taskId: url.searchParams.get("taxdeck_id") || "",
        port: url.searchParams.get("taxdeck_port") || "",
        profile: url.searchParams.get("taxdeck_profile") || "",
        profileName: url.searchParams.get("taxdeck_profile_name") || "",
        invoiceNo: url.searchParams.get("taxdeck_invoice") || "",
        billId: url.searchParams.get("taxdeck_bill_id") || "",
        filePath: url.searchParams.get("taxdeck_file") || "",
        whtFilePath: url.searchParams.get("taxdeck_wht_file") || "",
        autoSubmit: url.searchParams.get("taxdeck_submit") === "1",
        savedAt: Date.now(),
      };
      sessionStorage.setItem("taxdeck_active_task", JSON.stringify(params));
      try {
        await chrome.storage.local.set({ activeTaxDeckTask: params });
      } catch (_) {}
      return params;
    }
    const saved = sessionStorage.getItem("taxdeck_active_task");
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch (_) {}
    }
    try {
      const res = await chrome.storage.local.get(["activeTaxDeckTask"]);
      const st = res && res.activeTaxDeckTask;
      if (st && Date.now() - (st.savedAt || 0) < 180000) {
        return st;
      }
    } catch (_) {}
    return null;
  }

  function clearTaskParams() {
    sessionStorage.removeItem("taxdeck_active_task");
    sessionStorage.removeItem("taxdeck_no_unload");
    try {
      chrome.storage.local.remove(["activeTaxDeckTask"]);
    } catch (_) {}
  }

  function savePopupStatus(info) {
    try {
      chrome.storage.local.set({ lastTaxDeckStatus: { ...info, updatedAt: Date.now() } });
    } catch (_) {}
  }

  async function apiPost(port, path, payload) {
    return new Promise((resolve) => {
      chrome.runtime.sendMessage(
        {
          type: "TAXDECK_API_POST",
          url: `http://127.0.0.1:${port}${path}`,
          payload,
        },
        (resp) => resolve(resp || { ok: false })
      );
    });
  }

  async function waitFor(fn, timeoutMs = 20000, intervalMs = 400) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
      const res = fn();
      if (res) return res;
      await sleep(intervalMs);
    }
    return null;
  }

  function showBanner(text, color = "#ee4d2d") {
    let banner = document.getElementById("taxdeck-helper-banner");
    if (!banner) {
      banner = document.createElement("div");
      banner.id = "taxdeck-helper-banner";
      banner.style.cssText = [
        "position:fixed",
        "top:12px",
        "right:12px",
        "z-index:999999",
        "padding:10px 16px",
        "border-radius:10px",
        "color:#fff",
        "font-family:system-ui,sans-serif",
        "font-size:13px",
        "font-weight:600",
        "box-shadow:0 4px 16px rgba(0,0,0,0.2)",
      ].join(";");
      document.body.appendChild(banner);
    }
    banner.style.background = color;
    banner.textContent = "TaxDeck: " + text;
  }

  async function handleCollectList(params) {
    showBanner("กำลังรอโหลดตารางบิล...");
    const rowsReady = await waitFor(() => {
      const rows = document.querySelectorAll(
        ".ant-table-scroll tr.ant-table-row[data-row-key], tr.ant-table-row[data-row-key]"
      );
      return rows.length > 0 ? Array.from(rows) : null;
    }, 25000);

    if (!rowsReady) {
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "error",
        error: "ไม่พบตารางข้อมูลบิล (อาจยังไม่ได้ Login หรือหน้าโหลดไม่สำเร็จ)",
      });
      clearTaskParams();
      return;
    }

    await sleep(800);
    const rows = Array.from(
      document.querySelectorAll(
        ".ant-table-scroll tr.ant-table-row[data-row-key], tr.ant-table-row[data-row-key]"
      )
    );

    const pendingQueue = [];
    for (const row of rows) {
      const cells = Array.from(row.querySelectorAll("td"));
      const invStat = cells[3] ? (cells[3].innerText || "").trim() : "";
      const whtStat = cells[4] ? (cells[4].innerText || "").trim() : "";
      if (hasAny(invStat, TARGET_STATUSES) || hasAny(whtStat, TARGET_STATUSES)) {
        const cellTexts = cells.map((td) => (td.innerText || "").trim());
        const rowKey = row.getAttribute("data-row-key") || cellTexts[1] || "";
        if (rowKey) {
          pendingQueue.push({
            billTime: cellTexts[0] || "",
            billId: rowKey,
            amount: cellTexts[2] || "",
          });
        }
      }
    }

    if (pendingQueue.length === 0) {
      showBanner("ไม่พบบิลสถานะ 'กำลังดำเนินการอัพโหลด / Pending Upload' — ข้าม", "#64748b");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "skipped",
        reason: 'ไม่พบรายการที่มีสถานะ "กำลังดำเนินการอัพโหลด" หรือ "Pending Upload"',
      });
      clearTaskParams();
      await sleep(1000);
      chrome.runtime.sendMessage({ type: "TAXDECK_CLOSE_TAB" });
      return;
    }

    params.pendingQueue = pendingQueue;
    params.currentIndex = 0;
    params.collectedResults = [];
    sessionStorage.setItem("taxdeck_active_task", JSON.stringify(params));
    try {
      await chrome.storage.local.set({ activeTaxDeckTask: { ...params, savedAt: Date.now() } });
    } catch (_) {}

    const first = pendingQueue[0];
    sessionStorage.setItem("taxdeck_bill_meta", JSON.stringify(first));
    showBanner(
      `พบ ${pendingQueue.length} บิล Pending — กำลังเปิดบิล 1/${pendingQueue.length} (${first.billId})...`,
      "#0ea5e9"
    );

    const detailLink =
      document.querySelector(`.ant-table-fixed-right tr.ant-table-row[data-row-key="${first.billId}"] a`) ||
      Array.from(document.querySelectorAll(`.ant-table-fixed-right a, a`)).find((el) =>
        hasAny(el.innerText, DETAIL_LINK_TEXTS)
      );

    if (detailLink && pendingQueue.length === 1) {
      detailLink.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, view: window }));
      detailLink.click();
      const navigated = await waitFor(
        () => window.location.href.includes("/payout_record/detail/"),
        2500
      );
      if (navigated) {
        await handleCollectDetail(params);
        return;
      }
    }

    window.location.href = `${window.location.origin}/payment/payout_record/detail/${first.billId}`;
  }

  async function handleCollectDetail(params) {
    const queue = Array.isArray(params.pendingQueue) ? params.pendingQueue : [];
    const idx = typeof params.currentIndex === "number" ? params.currentIndex : 0;
    const totalPending = queue.length || 1;
    const currentMeta = queue[idx] || (() => {
      try {
        return JSON.parse(sessionStorage.getItem("taxdeck_bill_meta") || "{}");
      } catch (_) {
        return {};
      }
    })();

    showBanner(`กำลังตรวจเอกสารบิล ${idx + 1}/${totalPending}...`);
    const ready = await waitFor(() => {
      const blocks = document.querySelectorAll(".payout-payment-inline-file-block");
      return blocks.length > 0 ? Array.from(blocks) : null;
    }, 20000);

    const urlParts = window.location.pathname.split("/").filter(Boolean);
    const detailId = urlParts[urlParts.length - 1] || currentMeta.billId || "";
    const downloaded = [];
    let commissionInvoiceNo = "";

    if (ready) {
      await sleep(700);
      const blocks = Array.from(document.querySelectorAll(".payout-payment-inline-file-block"));

      const commBlock = blocks.find((b) => {
        const titleEl = b.querySelector(".payout-payment-inline-file-block-title");
        const txt = titleEl ? (titleEl.innerText || "").trim().toLowerCase() : "";
        return DOC_SPECS[0].titles.some((t) => txt === t.toLowerCase());
      });
      if (commBlock) {
        const valEl = commBlock.querySelector(".invoice-number-th .invoice-description-value, .invoice-description-value");
        if (valEl) commissionInvoiceNo = (valEl.innerText || "").trim();
      }

      for (const spec of DOC_SPECS) {
        const block = blocks.find((b) => {
          const titleEl = b.querySelector(".payout-payment-inline-file-block-title");
          const txt = titleEl ? (titleEl.innerText || "").trim().toLowerCase() : "";
          return spec.titles.some((t) => txt === t.toLowerCase());
        });
        if (!block) continue;

        const blockText = block.innerText || "";
        if (!hasAny(blockText, GENERATED_STATUSES)) {
          continue;
        }

        const anchor = block.querySelector("a.ant-upload-list-item-thumbnail[href], a[href*='/api/v3/file']");
        if (!anchor) continue;

        const rawHref = anchor.getAttribute("href");
        if (!rawHref) continue;
        const fullUrl = new URL(rawHref, window.location.origin).href;

        showBanner(`[บิล ${idx + 1}/${totalPending}] กำลังโหลด: ${spec.targetName}`);
        const dlRes = await new Promise((resolve) => {
          chrome.runtime.sendMessage(
            {
              type: "TAXDECK_DOWNLOAD_URL",
              taskId: params.taskId,
              subFolder: detailId,
              targetName: spec.targetName,
              url: fullUrl,
            },
            resolve
          );
        });
        if (dlRes && dlRes.ok) {
          downloaded.push({ title: spec.targetName, filename: dlRes.filename, url: fullUrl });
        }
      }
    }

    const results = Array.isArray(params.collectedResults) ? [...params.collectedResults] : [];
    results.push({
      billId: detailId,
      billTime: currentMeta.billTime || "",
      amount: currentMeta.amount || "",
      commissionInvoiceNo,
      detailUrl: window.location.origin + window.location.pathname,
      downloaded,
    });

    const nextIdx = idx + 1;
    if (nextIdx < queue.length) {
      params.currentIndex = nextIdx;
      params.collectedResults = results;
      sessionStorage.setItem("taxdeck_active_task", JSON.stringify(params));
      try {
        await chrome.storage.local.set({ activeTaxDeckTask: { ...params, savedAt: Date.now() } });
      } catch (_) {}
      const nextBill = queue[nextIdx];
      showBanner(`บิล ${idx + 1}/${totalPending} เสร็จแล้ว — กำลังไปบิล ${nextIdx + 1}/${totalPending} (${nextBill.billId})...`, "#0ea5e9");
      await sleep(400);
      window.location.href = `${window.location.origin}/payment/payout_record/detail/${nextBill.billId}`;
      return;
    }

    const totalFiles = results.reduce((sum, b) => sum + (b.downloaded ? b.downloaded.length : 0), 0);
    const lastBill = results[results.length - 1] || {};
    await apiPost(params.port, "/api/automation/report", {
      taskId: params.taskId,
      profile: params.profile,
      profileName: params.profileName,
      status: totalFiles > 0 ? "ok" : "error",
      bills: results,
      detailUrl: lastBill.detailUrl || "",
      billId: lastBill.billId || "",
      billTime: lastBill.billTime || "",
      amount: lastBill.amount || "",
      error: totalFiles === 0 ? "ไม่พบไฟล์" : "",
    });

    showBanner(
      totalFiles > 0 ? `ดาวน์โหลดครบ ${results.length} บิล (${totalFiles} ไฟล์)!` : "ไม่พบไฟล์",
      totalFiles > 0 ? "#16a34a" : "#dc2626"
    );
    savePopupStatus({
      profileName: params.profileName || params.profile,
      heading: `ดึงข้อมูลแล้ว (${results.length} บิล)`,
      billId: lastBill.billId || detailId,
      amount: lastBill.amount || "—",
      filesCount: totalFiles,
      statusText: totalFiles > 0 ? `โหลดแล้ว ${totalFiles} ไฟล์` : "ไม่พบไฟล์",
    });
    clearTaskParams();
    await sleep(1000);
    chrome.runtime.sendMessage({ type: "TAXDECK_CLOSE_TAB" });
  }

  async function uploadPdfToCard(cardEl, filePath, port) {
    const inputEl = cardEl.querySelector('input[type="file"]');
    if (!inputEl) {
      throw new Error("ไม่พบช่องอัปโหลดไฟล์ (input[type=file])");
    }
    const fileUrl = `http://127.0.0.1:${port}/api/automation/file?path=${encodeURIComponent(filePath)}`;
    const fileResp = await new Promise((resolve) => {
      chrome.runtime.sendMessage({ type: "TAXDECK_FETCH_FILE_B64", url: fileUrl }, resolve);
    });
    if (!fileResp || !fileResp.ok) {
      throw new Error("ไม่พบไฟล์ หรือดึงไฟล์ PDF จาก TaxDeck ไม่สำเร็จ: " + (fileResp && fileResp.error));
    }
    const binStr = atob(fileResp.base64);
    const bytes = new Uint8Array(binStr.length);
    for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);
    const fileName = filePath.split(/[\\/]/).pop() || "document.pdf";
    const fileObj = new File([bytes], fileName, { type: "application/pdf" });

    const dt = new DataTransfer();
    dt.items.add(fileObj);
    inputEl.files = dt.files;
    inputEl.dispatchEvent(new Event("change", { bubbles: true }));
    inputEl.dispatchEvent(new Event("input", { bubbles: true }));

    await waitFor(() => cardEl.querySelector(".ant-upload-list-item-done"), 15000, 300);
  }

  async function handleUploadDetail(params) {
    showBanner("กำลังเตรียมวางไฟล์ PDF และกรอกเลขใบแจ้งหนี้...", "#0ea5e9");
    await waitFor(() => document.querySelector(".payout-payment-file-block"), 20000);
    const allBlocks = Array.from(document.querySelectorAll(".payout-payment-file-block"));

    const findCard = (titles) =>
      allBlocks.find((b) => {
        const titleEl = b.querySelector(".payout-payment-file-block-title");
        const txt = titleEl ? (titleEl.innerText || "").trim().toLowerCase() : "";
        return titles.some((t) => txt.startsWith(t.toLowerCase()));
      }) || null;

    const receiptCard = findCard(UPLOAD_CARD_TITLES);
    const whtCard = findCard(WHT_UPLOAD_CARD_TITLES);
    let uploadedCount = 0;

    // Always read the Commission Invoice Number ("เลขใบแจ้งหนี้" / "Invoice Number") directly from the page's Commission Invoice block
    let pageCommissionInvNo = "";
    const inlineBlocks = Array.from(document.querySelectorAll(".payout-payment-inline-file-block"));
    const commInlineBlock = inlineBlocks.find((b) => {
      const titleEl = b.querySelector(".payout-payment-inline-file-block-title");
      const txt = titleEl ? (titleEl.innerText || "").trim().toLowerCase() : "";
      return DOC_SPECS[0].titles.some((t) => txt === t.toLowerCase());
    });
    if (commInlineBlock) {
      const valEl = commInlineBlock.querySelector(".invoice-number-th .invoice-description-value, .invoice-description-value");
      if (valEl) pageCommissionInvNo = (valEl.innerText || "").trim();
    }
    const targetInvoiceNo = pageCommissionInvNo || params.invoiceNo || "";

    try {
      if (params.filePath && receiptCard) {
        const headerTxt = receiptCard.querySelector(".payout-payment-file-block-header")?.innerText || "";
        if (!receiptCard.querySelector('input[type="file"]') && !hasAny(headerTxt, TARGET_STATUSES)) {
          // Box 1 already uploaded/passed
        } else {
          showBanner("กำลังอัปโหลด: ใบกำกับภาษีคอมมิชชั่น...", "#0ea5e9");
          await uploadPdfToCard(receiptCard, params.filePath, params.port);
          if (targetInvoiceNo) {
            await sleep(400);
            const invInput =
              receiptCard.querySelector("#upload-commission-tax-invoice_invoiceNumber") ||
              receiptCard.querySelector('input[placeholder="กรุณาระบุ"], input[placeholder="Please enter"]');
            if (invInput) {
              const nativeSetter = Object.getOwnPropertyDescriptor(
                window.HTMLInputElement.prototype,
                "value"
              ).set;
              nativeSetter.call(invInput, targetInvoiceNo);
              invInput.dispatchEvent(new Event("input", { bubbles: true }));
              invInput.dispatchEvent(new Event("change", { bubbles: true }));
            }
          }
          if (params.autoSubmit) {
            await sleep(600);
            const submitBtn = receiptCard.querySelector(".payment-file-th-action-bar button.ant-btn.ant-btn-primary");
            if (submitBtn && !submitBtn.disabled) {
              submitBtn.click();
              await sleep(1000);
            }
          }
          uploadedCount++;
        }
      }

      if (params.whtFilePath && whtCard) {
        const headerTxt = whtCard.querySelector(".payout-payment-file-block-header")?.innerText || "";
        if (!whtCard.querySelector('input[type="file"]') && !hasAny(headerTxt, TARGET_STATUSES)) {
          // Box 2 already uploaded/passed
        } else {
          showBanner("กำลังอัปโหลด: หนังสือรับรองภาษีหัก ณ ที่จ่ายของค่าบริการ...", "#0ea5e9");
          await uploadPdfToCard(whtCard, params.whtFilePath, params.port);
          if (params.autoSubmit) {
            await sleep(600);
            const submitBtn = whtCard.querySelector(".payment-file-th-action-bar button.ant-btn.ant-btn-primary");
            if (submitBtn && !submitBtn.disabled) {
              submitBtn.click();
              await sleep(1000);
            }
          }
          uploadedCount++;
        }
      }
    } catch (err) {
      showBanner("❌ " + (err.message || err), "#dc2626");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "error",
        error: err.message || String(err),
      });
      clearTaskParams();
      return;
    }

    if (uploadedCount === 0) {
      showBanner("❌ ไม่พบไฟล์ หรือไม่มีกล่องสถานะ Pending ให้อัปโหลด", "#dc2626");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "error",
        error: "ไม่พบไฟล์ หรือไม่มีกล่องสถานะ Pending ให้อัปโหลด",
      });
      clearTaskParams();
      return;
    }

    showBanner(
      params.autoSubmit ? `อัปโหลดและกดส่งเรียบร้อย (${uploadedCount} รายการ)!` : `วางไฟล์ PDF เรียบร้อย (${uploadedCount} รายการ)!`,
      "#16a34a"
    );
    savePopupStatus({
      profileName: params.profileName || params.profile,
      heading: params.autoSubmit ? "อัปโหลดและส่งเอกสารแล้ว" : "วางไฟล์อัปโหลดแล้ว (รอตรวจ)",
      billId: window.location.pathname.split("/").pop() || "—",
      amount: "—",
      filesCount: uploadedCount,
      statusText: params.autoSubmit ? `ส่งแล้ว (${params.invoiceNo || ""})` : `วางไฟล์แล้ว (${params.invoiceNo || ""})`,
    });
    await apiPost(params.port, "/api/automation/report", {
      taskId: params.taskId,
      profile: params.profile,
      status: "ok",
    });
    clearTaskParams();
    if (params.autoSubmit) {
      await sleep(1500);
      chrome.runtime.sendMessage({ type: "TAXDECK_CLOSE_TAB" });
    }
  }

  async function handleVerifyAndUploadList(params) {
    showBanner("กำลังตรวจสอบสถานะ Pending บนตารางบิล...", "#0ea5e9");
    const rowsReady = await waitFor(() => {
      const rows = document.querySelectorAll(
        ".ant-table-scroll tr.ant-table-row[data-row-key], tr.ant-table-row[data-row-key]"
      );
      return rows.length > 0 ? Array.from(rows) : null;
    }, 25000);

    if (!rowsReady) {
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "error",
        error: "ไม่พบตารางข้อมูลบิล (อาจยังไม่ได้ Login หรือหน้าโหลดไม่สำเร็จ)",
      });
      clearTaskParams();
      return;
    }

    await sleep(800);
    const rows = Array.from(
      document.querySelectorAll(
        ".ant-table-scroll tr.ant-table-row[data-row-key], tr.ant-table-row[data-row-key]"
      )
    );

    let targetRow = null;
    for (const row of rows) {
      const rowKey = row.getAttribute("data-row-key") || "";
      if (params.billId && rowKey !== params.billId) continue;
      const cells = Array.from(row.querySelectorAll("td"));
      const invStat = cells[3] ? (cells[3].innerText || "").trim() : "";
      const whtStat = cells[4] ? (cells[4].innerText || "").trim() : "";
      if (hasAny(invStat, TARGET_STATUSES) || hasAny(whtStat, TARGET_STATUSES)) {
        targetRow = row;
        break;
      }
    }

    if (!targetRow) {
      showBanner("ไม่พบบิลสถานะ Pending Upload — ข้าม", "#64748b");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "skipped",
        reason: params.billId
          ? `บิล ${params.billId} ไม่ได้อยู่ในสถานะ Pending / กำลังดำเนินการอัพโหลด`
          : "ไม่พบรายการที่มีสถานะ Pending / กำลังดำเนินการอัพโหลด",
      });
      clearTaskParams();
      await sleep(1000);
      chrome.runtime.sendMessage({ type: "TAXDECK_CLOSE_TAB" });
      return;
    }

    const rowKey = targetRow.getAttribute("data-row-key") || params.billId || "";
    showBanner(`พบบิล Pending (${rowKey}) กำลังเปิดดูรายละเอียดเพื่ออัปโหลด...`, "#0ea5e9");
    const detailLink =
      document.querySelector(`.ant-table-fixed-right tr.ant-table-row[data-row-key="${rowKey}"] a`) ||
      Array.from(document.querySelectorAll(`.ant-table-fixed-right a, a`)).find((el) =>
        hasAny(el.innerText, DETAIL_LINK_TEXTS)
      );

    if (detailLink) {
      detailLink.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, view: window }));
      detailLink.click();
    }

    const navigated = await waitFor(
      () => window.location.href.includes("/payout_record/detail/"),
      2500
    );
    if (!navigated && rowKey) {
      window.location.href = `${window.location.origin}/payment/payout_record/detail/${rowKey}`;
      return;
    }
    if (navigated) {
      await handleUploadDetail(params);
    }
  }

  async function init() {
    const params = await getTaskParams();
    if (!params) return;

    const href = window.location.href;
    if (href.includes("/verify/captcha")) {
      showBanner("⚠️ ติดหน้า CAPTCHA — กรุณาแก้ในหน้านี้ แล้วกดปุ่ม 'ทำต่อ' ใน TaxDeck", "#d97706");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "paused_captcha",
        reason: "ติดหน้า CAPTCHA ยืนยันตัวตน",
      });
      return;
    }
    if (href.includes("/buyer/login")) {
      showBanner("⚠️ ยังไม่ได้ Login — กรุณาเข้าสู่ระบบในหน้านี้ แล้วกดปุ่ม 'ทำต่อ' ใน TaxDeck", "#d97706");
      await apiPost(params.port, "/api/automation/report", {
        taskId: params.taskId,
        profile: params.profile,
        status: "paused_login",
        reason: "Session หลุด (ต้อง Login ใหม่)",
      });
      return;
    }

    await apiPost(params.port, "/api/automation/report", {
      taskId: params.taskId,
      profile: params.profile,
      status: "started",
    });

    if (params.task === "collect") {
      if (href.includes("/payout_record/detail/")) {
        await handleCollectDetail(params);
      } else {
        await handleCollectList(params);
      }
    } else if (params.task === "upload") {
      await handleUploadDetail(params);
    } else if (params.task === "verify_and_upload") {
      if (href.includes("/payout_record/detail/")) {
        await handleUploadDetail(params);
      } else {
        await handleVerifyAndUploadList(params);
      }
    }
  }

  init();
})();
