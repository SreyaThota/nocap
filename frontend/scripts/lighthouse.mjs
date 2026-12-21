// Lighthouse's accessibility score for each page of a running stack, a real result page included.
// Fails under 95 (Phase D's "done when"). Run: npm run lighthouse   (NOCAP_WEB_URL says where.)
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";
import lighthouse from "lighthouse";

const base = process.env.NOCAP_WEB_URL ?? "http://127.0.0.1:3000";
const minimum = 95;
const port = 9333;
const invoice = fileURLToPath(new URL("../../data/broken/ubl-no-buyer-reference.xml", import.meta.url));

// A persistent context: Lighthouse opens its own tab in it, with the session cookie of the upload.
const profile = mkdtempSync(join(tmpdir(), "nocap-lighthouse-"));
const browser = await chromium.launchPersistentContext(profile, { args: [`--remote-debugging-port=${port}`] });
let failed = false;
try {
  const page = await browser.newPage();
  await page.goto(`${base}/`, { waitUntil: "networkidle" });
  await page.locator("#file").setInputFiles(invoice);
  await page.getByTestId("verdict").waitFor({ timeout: 120_000 });
  const result = new URL(page.url()).pathname;
  await page.close();

  // Without the cookie the result page would show "not found" and still score 100: count real reads.
  let resultsRead = 0;
  browser.on("response", (response) => {
    if (response.url().endsWith("/result") && response.status() === 200) resultsRead++;
  });

  for (const path of ["/", result, "/privacy", "/imprint"]) {
    const options = { port, onlyCategories: ["accessibility"], disableStorageReset: true, logLevel: "error" };
    const { lhr } = await lighthouse(`${base}${path}`, options);
    const score = Math.round((lhr.categories.accessibility.score ?? 0) * 100);
    const shown = path.startsWith("/check/") ? "/check/<a rejected invoice>" : path;
    console.log(`${String(score).padStart(3)}  ${shown}`);
    for (const { id } of lhr.categories.accessibility.auditRefs) {
      const audit = lhr.audits[id];
      if (audit.score !== null && audit.score < 1) console.log(`       ${id}: ${audit.title}`);
    }
    if (score < minimum || lhr.runtimeError) failed = true;
    if (path === result && resultsRead === 0) {
      console.log("       Lighthouse did not get the result, so this score is not of the result page");
      failed = true;
    }
  }
} finally {
  await browser.close();
  rmSync(profile, { recursive: true, force: true });
}
console.log(failed ? `below ${minimum}` : `all pages at least ${minimum} (Lighthouse accessibility)`);
process.exitCode = failed ? 1 : 0;
