const MENU_ID = "openhalal-check-selection";
const STORAGE_KEY = "openhalal_pending_text";

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU_ID,
      title: "Check with OpenHalal",
      contexts: ["selection"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info) => {
  if (info.menuItemId !== MENU_ID) return;
  const text = (info.selectionText || "").trim();
  chrome.storage.local.set({ [STORAGE_KEY]: text }, () => {
    if (chrome.action && typeof chrome.action.openPopup === "function") {
      chrome.action.openPopup().catch(() => {
        openFallbackWindow();
      });
    } else {
      openFallbackWindow();
    }
  });
});

function openFallbackWindow() {
  chrome.windows.create({
    url: chrome.runtime.getURL("popup.html"),
    type: "popup",
    width: 390,
    height: 480,
  });
}
