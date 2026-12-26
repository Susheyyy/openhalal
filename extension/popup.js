(function () {
  "use strict";

  const STORAGE_KEY = "openhalal_pending_text";
  const VERDICT_LABELS = {
    haram: "Contains forbidden (haram) ingredient",
    doubtful: "Doubtful — check source or certification",
    no_forbidden: "No forbidden ingredients found",
    halal_certified: "Halal certified",
    unknown: "No ingredients detected",
  };

  const textarea = document.getElementById("ingredients");
  const checkBtn = document.getElementById("check-btn");
  const clearBtn = document.getElementById("clear-btn");
  const resultBox = document.getElementById("result");
  const verdictEl = document.getElementById("verdict");
  const reasonsEl = document.getElementById("reasons");

  let checkerPromise = null;

  function getChecker() {
    if (!checkerPromise) {
      checkerPromise = fetch(chrome.runtime.getURL("rules.json"))
        .then((res) => res.json())
        .then((rules) => window.OpenHalal.createChecker(rules));
    }
    return checkerPromise;
  }

  function renderResult(outcome) {
    resultBox.hidden = false;
    verdictEl.className = `verdict verdict-${outcome.verdict}`;
    verdictEl.textContent = VERDICT_LABELS[outcome.verdict] || outcome.verdict;
    reasonsEl.textContent = "";

    if (!outcome.reasons.length) {
      const li = document.createElement("li");
      li.textContent =
        outcome.verdict === "unknown"
          ? "Paste or select an ingredient list to screen it."
          : outcome.verdict === "halal_certified"
            ? "The product carries a halal certification label."
            : "Not certified: this only means nothing on the list is forbidden or doubtful.";
      reasonsEl.appendChild(li);
      return;
    }

    for (const reason of outcome.reasons) {
      const li = document.createElement("li");
      const strong = document.createElement("strong");
      strong.textContent = reason.found;
      li.appendChild(strong);
      const text = (reason.explanation && reason.explanation.en) || "";
      li.appendChild(document.createTextNode(` (${reason.level}): ${text}`));
      reasonsEl.appendChild(li);
    }
  }

  async function runCheck() {
    const text = textarea.value.trim();
    const checker = await getChecker();
    renderResult(checker.check(text));
  }

  checkBtn.addEventListener("click", () => {
    runCheck().catch((err) => {
      resultBox.hidden = false;
      verdictEl.className = "verdict verdict-haram";
      verdictEl.textContent = "Could not load local rules";
      reasonsEl.textContent = "";
      const li = document.createElement("li");
      li.textContent = String(err && err.message ? err.message : err);
      reasonsEl.appendChild(li);
    });
  });

  clearBtn.addEventListener("click", () => {
    textarea.value = "";
    resultBox.hidden = true;
    reasonsEl.textContent = "";
    if (chrome.storage && chrome.storage.local) {
      chrome.storage.local.remove(STORAGE_KEY);
    }
  });

  if (chrome.storage && chrome.storage.local) {
    chrome.storage.local.get([STORAGE_KEY], (data) => {
      const pending = data && typeof data[STORAGE_KEY] === "string" ? data[STORAGE_KEY] : "";
      if (pending) {
        textarea.value = pending;
        runCheck().catch(() => {});
      }
    });
  }
})();
