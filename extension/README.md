# OpenHalal Browser Extension (Chrome & Firefox, Manifest V3)

Check selected ingredient lists on any grocery website directly in your browser. Everything runs offline using the synced `js/engine.js` and `data/rules.json` files — no tracking, no host permissions, and no external network calls.

## Sync shared engine & rules

From the repository root:

```bash
python3 scripts/sync.py
```

## Install unpacked in Chrome

1. Open `chrome://extensions`.
2. Enable **Developer mode** (top right).
3. Click **Load unpacked** and select the `extension/` folder.

## Install temporarily in Firefox

1. Open `about:debugging#/runtime/this-firefox`.
2. Click **Load Temporary Add-on…** and select `extension/manifest.json`.

## Usage & quick test

Open `extension/test_page.html`, highlight any ingredient list, right-click, and pick **Check with OpenHalal**. You can also click the toolbar icon and paste text directly.

## Run automated check

```bash
python3 scripts/sync.py
node --test extension/test.mjs
```
