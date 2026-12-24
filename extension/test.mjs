import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { createRequire } from "node:module";

const dir = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);

test("extension manifest is valid MV3 with zero network permissions", () => {
  const manifest = JSON.parse(readFileSync(join(dir, "manifest.json"), "utf8"));
  assert.equal(manifest.manifest_version, 3);
  assert.ok(manifest.permissions.includes("contextMenus"));
  assert.ok(manifest.permissions.includes("storage"));
  assert.equal(manifest.host_permissions, undefined);
  assert.equal(manifest.background.service_worker, "background.js");
  assert.ok(manifest.browser_specific_settings?.gecko?.id);
});

test("extension engine and rules match shared test cases", () => {
  const { createChecker } = require(join(dir, "engine.js"));
  const rules = JSON.parse(readFileSync(join(dir, "rules.json"), "utf8"));
  const cases = JSON.parse(readFileSync(join(dir, "..", "tests", "cases.json"), "utf8"));
  const checker = createChecker(rules);

  const sampleNames = [
    "FR real product: gummy sweets with gelatin",
    "FR pork gelatin",
    "FR ham",
    "FR wine vinegar is fine",
    "FR peanuts",
    "FR eggs",
  ];
  for (const name of sampleNames) {
    const tc = cases.find((c) => c.name === name);
    assert.ok(tc, `missing case: ${name}`);
    const out = checker.check(tc.ingredients || "", {
      labels: tc.labels || [],
      additives: tc.additives || [],
      tags: tc.tags || [],
    });
    assert.equal(out.verdict, tc.expect, name);
  }
});
