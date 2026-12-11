// The real stack (docker compose up): one valid and one broken invoice, in German and English.
// KoSIT gives the verdict; nothing here is mocked. SCREENSHOTS=1 also saves the walkthrough pictures.
import { readFileSync } from "node:fs";

import { expect, test } from "@playwright/test";

import { expectAccessible, messages, repoFile } from "./helpers";

const FILES = [
  { kind: "valid", path: "validator/fixtures/01.01a-INVOICE_ubl.xml", outcome: "valid", assessment: "accept" },
  { kind: "broken", path: "data/broken/ubl-no-buyer-reference.xml", outcome: "invalid", assessment: "reject" },
] as const;

for (const locale of ["de", "en"] as const) {
  for (const file of FILES) {
    test(`${locale}: KoSIT ${file.assessment}s the ${file.kind} invoice`, async ({ page, context, baseURL }, info) => {
      test.setTimeout(150_000); // one worker checks one file at a time
      const t = messages(locale);
      await context.addCookies([{ name: "nocap_lang", value: locale, url: baseURL! }]);
      await page.goto("/");
      await page.waitForLoadState("networkidle");
      await page.locator("#file").setInputFiles(repoFile(file.path));

      const verdict = page.getByTestId("verdict");
      await expect(verdict).toHaveAttribute("data-outcome", file.outcome, { timeout: 120_000 });
      await expect(verdict).toContainText(t.result.verdict[file.assessment]);
      const toFix = page.locator("[data-group]");
      if (file.kind === "broken") await expect(toFix).toContainText("BR-DE-15");
      else await expect(toFix).toHaveCount(0);

      if (process.env.SCREENSHOTS && locale === "de") {
        const name = `D-${info.project.name}-${file.kind}.png`;
        await page.screenshot({ path: repoFile(`docs/walkthroughs/img/${name}`), fullPage: true, scale: "css" });
      }
      await expectAccessible(page);

      const report = (await page.getByRole("link", { name: t.evidence.reportXml }).getAttribute("href"))!;
      const evidence = await page.request.get(report);
      expect(evidence.status()).toBe(200);
      expect(await evidence.text()).toContain(file.assessment === "accept" ? "rep:accept" : "rep:reject");

      await page.getByRole("button", { name: t.delete.button }).click();
      await page.getByRole("button", { name: t.delete.yes }).click();
      await expect(page.getByText(t.upload.deleted)).toBeVisible();
      expect((await page.request.get(report)).status()).toBe(404);
    });
  }
}

test("a file just under the 10 MB limit gets through the web server to the API", async ({ page }) => {
  test.setTimeout(90_000); // a cut-off upload hangs for 30 s before the server gives up
  // The upload's wrapping makes the request a little larger than the file, and the web server in the
  // middle has a size limit of its own.
  const invoice = readFileSync(repoFile(FILES[0].path), "utf-8").trimEnd();
  const padding = 10 * 1024 * 1024 - 1 - Buffer.byteLength(invoice) - "<!---->".length;
  const buffer = Buffer.from(`${invoice}<!--${"x".repeat(padding)}-->`);
  const file = { name: "large.xml", mimeType: "text/xml", buffer };
  const response = await page.request.post("/v1/checks", { multipart: { file }, timeout: 60_000 });
  expect(response.status()).toBe(202);
  expect((await page.request.delete(`/v1/checks/${(await response.json()).id}`)).status()).toBe(204);
});
