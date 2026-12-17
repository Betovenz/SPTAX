// Runs in MAIN world at document_start to suppress Shopee's "Leave site?" beforeunload prompt during TaxDeck automation.
(() => {
  const isTaxDeckActive = () =>
    window.location.search.includes("taxdeck_task=") ||
    sessionStorage.getItem("taxdeck_no_unload") === "1";

  if (window.location.search.includes("taxdeck_task=")) {
    try {
      sessionStorage.setItem("taxdeck_no_unload", "1");
    } catch (_) {}
  }

  const origAdd = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    if (type === "beforeunload" && isTaxDeckActive()) {
      return;
    }
    return origAdd.call(this, type, listener, options);
  };

  try {
    Object.defineProperty(window, "onbeforeunload", {
      configurable: true,
      get() {
        return null;
      },
      set() {
        // Blocked while TaxDeck automation is running
      },
    });
  } catch (_) {}
})();
