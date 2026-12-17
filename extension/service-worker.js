// TaxDeck Shopee Helper - Background Service Worker

let activeDownloadMeta = null; // { taskId, subFolder, targetName }
const pendingUrlTargets = new Map(); // url -> { taskId, subFolder, targetName }
const completedDownloads = [];

chrome.downloads.onDeterminingFilename.addListener((item, suggest) => {
  const meta =
    pendingUrlTargets.get(item.url) ||
    pendingUrlTargets.get(item.finalUrl) ||
    activeDownloadMeta;
  if (meta && meta.taskId) {
    const safeSub = meta.taskId.replace(/[^a-zA-Z0-9_-]/g, "_");
    const safeBill = meta.subFolder
      ? meta.subFolder.replace(/[^a-zA-Z0-9_-]/g, "_") + "/"
      : "";
    const filename = `TaxDeck_Inbox/${safeSub}/${safeBill}${meta.targetName}.pdf`;
    suggest({ filename, conflictAction: "overwrite" });
    return;
  }
  suggest();
});

chrome.downloads.onChanged.addListener((delta) => {
  if (delta.state && delta.state.current === "complete") {
    chrome.downloads.search({ id: delta.id }, (items) => {
      if (items && items[0]) {
        completedDownloads.push({
          id: delta.id,
          filename: items[0].filename,
          url: items[0].url,
        });
      }
    });
  }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return false;

  if (msg.type === "TAXDECK_API_POST") {
    fetch(msg.url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(msg.payload || {}),
    })
      .then(async (res) => {
        const data = await res.json().catch(() => ({}));
        sendResponse({ ok: res.ok, status: res.status, data });
      })
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "TAXDECK_FETCH_FILE_B64") {
    fetch(msg.url)
      .then(async (res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const buf = await res.arrayBuffer();
        const bytes = new Uint8Array(buf);
        let binary = "";
        const chunkSize = 0x8000;
        for (let i = 0; i < bytes.length; i += chunkSize) {
          binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunkSize));
        }
        sendResponse({ ok: true, base64: btoa(binary), size: bytes.length });
      })
      .catch((err) => sendResponse({ ok: false, error: String(err) }));
    return true;
  }

  if (msg.type === "TAXDECK_PREPARE_DOWNLOAD") {
    activeDownloadMeta = {
      taskId: msg.taskId,
      targetName: msg.targetName,
    };
    sendResponse({ ok: true });
    return false;
  }

  if (msg.type === "TAXDECK_CLEAR_DOWNLOAD") {
    activeDownloadMeta = null;
    sendResponse({ ok: true });
    return false;
  }

  if (msg.type === "TAXDECK_DOWNLOAD_URL") {
    const safeSub = (msg.taskId || "default").replace(/[^a-zA-Z0-9_-]/g, "_");
    const safeBill = msg.subFolder ? msg.subFolder.replace(/[^a-zA-Z0-9_-]/g, "_") + "/" : "";
    const filename = `TaxDeck_Inbox/${safeSub}/${safeBill}${msg.targetName}.pdf`;
    const meta = { taskId: msg.taskId, subFolder: msg.subFolder || "", targetName: msg.targetName };
    activeDownloadMeta = meta;
    pendingUrlTargets.set(msg.url, meta);
    chrome.downloads.download(
      {
        url: msg.url,
        filename,
        conflictAction: "overwrite",
        saveAs: false,
      },
      (downloadId) => {
        if (chrome.runtime.lastError || !downloadId) {
          activeDownloadMeta = null;
          pendingUrlTargets.delete(msg.url);
          sendResponse({
            ok: false,
            error: chrome.runtime.lastError ? chrome.runtime.lastError.message : "Download failed",
          });
          return;
        }
        const timer = setInterval(() => {
          chrome.downloads.search({ id: downloadId }, (items) => {
            const item = items && items[0];
            if (!item) return;
            if (item.state === "complete") {
              clearInterval(timer);
              activeDownloadMeta = null;
              pendingUrlTargets.delete(msg.url);
              sendResponse({ ok: true, filename: item.filename });
            } else if (item.state === "interrupted") {
              clearInterval(timer);
              activeDownloadMeta = null;
              pendingUrlTargets.delete(msg.url);
              sendResponse({ ok: false, error: item.error || "Download interrupted" });
            }
          });
        }, 300);
      }
    );
    return true;
  }

  if (msg.type === "TAXDECK_CLOSE_TAB") {
    if (sender && sender.tab && sender.tab.id) {
      chrome.tabs.remove(sender.tab.id);
    }
    sendResponse({ ok: true });
    return false;
  }

  return false;
});
