// Takes the three README screenshots from the real web app, fed with the contract's recorded
// answers (as in screens.spec.ts). Not part of the normal run: only with NOCAP_SHOTS=1.
//   NOCAP_SHOTS=1 npx playwright test e2e/readme-shots.spec.ts --project desktop
import { expect, test } from "@playwright/test";

import { example, messages } from "./helpers";

const ID = "7b2e9d4c-1a3f-4e8b-9c5d-6f0a2b1c3d50";
const de = messages("de");
const OUT = "../docs/img";

test.skip(!process.env.NOCAP_SHOTS, "only when taking the README screenshots");
test.use({ viewport: { width: 1280, height: 900 } });

test("README screenshots", async ({ page }) => {
  await page.route("**/v1/checks/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/correction-request")) return route.fulfill({ json: example("correction-draft") });
    if (path.endsWith("/result")) return route.fulfill({ json: example("result-invalid") });
    return route.fulfill({ json: example("check-status-done") });
  });
  const hideDevBadge = () => page.addStyleTag({ content: "nextjs-portal { display: none !important; }" });
  await page.goto("/");
  await hideDevBadge();
  await page.screenshot({ path: `${OUT}/web-upload.png` });
  await page.goto(`/check/${ID}`);
  await expect(page.getByTestId("verdict")).toBeVisible();
  await hideDevBadge();
  await page.screenshot({ path: `${OUT}/web-result-invalid.png`, fullPage: true });
  await page.getByRole("button", { name: de.askSender.button }).click();
  await expect(page.getByLabel(de.askSender.subject)).toBeVisible();
  const box = page.locator("section", { has: page.getByRole("heading", { name: de.askSender.title }) });
  await box.screenshot({ path: `${OUT}/web-draft-email.png` });
});
