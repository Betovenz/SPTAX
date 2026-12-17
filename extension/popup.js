(() => {
  const PAYOUT_URL = "https://affiliate.shopee.co.th/payment/payout_record";
  const manifest = chrome.runtime.getManifest();
  const verEl = document.getElementById("verBadge");
  if (verEl && manifest.version) {
    verEl.textContent = "v" + manifest.version;
  }

  function renderStatus(data) {
    const profileLine = document.getElementById("profileLine");
    const statusHeading = document.getElementById("statusHeading");
    const billIdVal = document.getElementById("billIdVal");
    const billAmountVal = document.getElementById("billAmountVal");
    const filesCountVal = document.getElementById("filesCountVal");

    if (!data) {
      profileLine.textContent = "เชื่อมต่อแล้ว · รอคำสั่งจาก TaxDeck";
      statusHeading.textContent = "สถานะล่าสุด";
      billIdVal.textContent = "—";
      billAmountVal.textContent = "—";
      filesCountVal.textContent = "ยังไม่มีงานล่าสุด";
      filesCountVal.className = "muted";
      return;
    }

    if (data.profileName) {
      profileLine.textContent = `Profile: ${data.profileName} · เชื่อมต่อแล้ว`;
    }
    if (data.heading) {
      statusHeading.textContent = data.heading;
    }
    billIdVal.textContent = data.billId || "—";
    billAmountVal.textContent = data.amount || "—";
    if (typeof data.filesCount === "number" && data.filesCount > 0) {
      filesCountVal.textContent = `${data.filesCount} / 3 ไฟล์ ✓`;
      filesCountVal.className = "ok";
    } else if (data.statusText) {
      filesCountVal.textContent = data.statusText;
      filesCountVal.className = "muted";
    }
  }

  chrome.storage.local.get(["lastTaxDeckStatus"], (res) => {
    renderStatus(res && res.lastTaxDeckStatus);
  });

  document.getElementById("openPayoutBtn").addEventListener("click", () => {
    chrome.tabs.create({ url: PAYOUT_URL });
  });

  document.getElementById("clearCacheBtn").addEventListener("click", () => {
    chrome.storage.local.remove(["lastTaxDeckStatus"], () => {
      renderStatus(null);
    });
  });
})();
